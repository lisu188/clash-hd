"""Windowed fullscreen policy. All rectangles are physical pixels with exclusive right/bottom."""
from __future__ import annotations

from dataclasses import dataclass
from time import monotonic

import presets
from src.display_plan import DisplayPlanError, PresentationTransform


Rect = tuple[int, int, int, int]
PROFILE_NAMES = {"classic": "Classic", "framed": "Framed", "completehd": "Complete HD",
                 "modalwidgets": "Modal Widgets"}


class DisplayError(ValueError):
    """A display request cannot be met safely."""


@dataclass(frozen=True)
class Monitor:
    identity: str
    name: str
    left: int
    top: int
    width: int
    height: int
    primary: bool = False

    @property
    def bounds(self) -> Rect:
        return self.left, self.top, self.left + self.width, self.top + self.height

    @property
    def size(self) -> str:
        return f"{self.width}x{self.height}"

    def picture(self, resolution: str) -> Rect:
        width, height = presets.parse_resolution_key(resolution)
        try:
            fit = PresentationTransform.integer_fit(width, height, self.width, self.height, self.left, self.top)
        except DisplayPlanError as error:
            raise DisplayError(f"{resolution} cannot fit on {self.name} ({self.size}) at integer scale.") from error
        return fit.left, fit.top, fit.left + fit.width, fit.top + fit.height


@dataclass(frozen=True)
class Selection:
    monitor: Monitor
    temporary: bool = False

    @property
    def notice(self) -> str:
        return ("The saved monitor is unavailable or ambiguous. Using Automatic for this game "
                f"({self.monitor.size}). Your saved choice is unchanged.")


def choose_monitor(monitors: list[Monitor], saved: str, launcher: Rect | None = None) -> Selection:
    """Match one device, otherwise use the largest overlap with the launcher or the primary."""
    if not monitors:
        raise DisplayError("No monitor is available. Check the display connection or use Windowed.")
    if saved != "auto":
        matched = [m for m in monitors if m.identity and m.identity == saved]
        if len(matched) == 1:
            return Selection(matched[0])

    def rank(monitor):
        if launcher is None:
            return 0, monitor.primary
        left, top, right, bottom = monitor.bounds
        width = min(right, launcher[2]) - max(left, launcher[0])
        height = min(bottom, launcher[3]) - max(top, launcher[1])
        return max(0, width) * max(0, height), monitor.primary

    return Selection(max(monitors, key=rank), temporary=saved != "auto")


@dataclass(frozen=True)
class SizeOffer:
    resolution: str
    profile: str
    stage: str | None
    experimental: bool

    def describe(self, original_profile: str, *, cli: bool = False) -> str:
        message = (f"Try --resolution {self.resolution} ({PROFILE_NAMES[self.profile]})." if cli else
                   f"Use {self.resolution} ({PROFILE_NAMES[self.profile]}) for this game?")
        if original_profile != self.profile:
            message += f" This changes the preset from {PROFILE_NAMES[original_profile]} to {PROFILE_NAMES[self.profile]}."
        if self.experimental:
            message += " This preset is experimental."
        return message + " Your saved resolution will stay the same."


def compatible_size(monitor: Monitor, manifest: dict, *, profile: str | None = None,
                    stage: str | None = None) -> SizeOffer | None:
    """Only automatic selection can change renderer. Recheck the exact recipe for each size."""
    options = presets.hd_options(manifest) if profile is None else presets.load_options(manifest, profile)
    for option in sorted(options, key=lambda opt: opt.width * opt.height, reverse=True):
        if option.width > monitor.width or option.height > monitor.height:
            continue
        renderer, selected = presets.hd_recipe(option.key) if profile is None else (profile, stage)
        info = presets.resolution_info(option.key, renderer=renderer, stage=selected, manifest=manifest)
        if info["recipe_eligible"]:
            return SizeOffer(option.key, renderer, selected, info["status"] == "experimental")
    return None


def check_fit(monitor: Monitor, resolution: str, *, profile: str | None = None, stage: str | None = None,
              required: str = "", manifest: dict | None = None) -> SizeOffer | None:
    """Return no offer for an exact fit. Never silently change a selected feature."""
    try:
        monitor.picture(resolution)
    except DisplayError as error:
        if required:
            raise DisplayError(f"{error} {required} requires {resolution}. "
                               "Choose a larger monitor or use Windowed.") from error
        offer = compatible_size(monitor, manifest if manifest is not None else presets.load_manifest(),
                                profile=profile, stage=stage)
        if offer is None:
            minimum = "800x600" if profile is None or stage is None else resolution
            raise DisplayError(f"{error} No compatible preset fits. Choose a monitor of at least "
                               f"{minimum} or use Windowed.") from error
        return offer
    return None


@dataclass(frozen=True)
class GameWindow:
    handle: int
    pid: int
    client: Rect
    frameless: bool
    focused: bool
    minimized: bool


def follow_game(process, target: Monitor, resolution: str, desktop, *, clock=monotonic) -> None:
    """Track only the launched child. The caller still owns waiting and save collection."""
    width, height = presets.parse_resolution_key(resolution)
    window = None
    missing_since = clock()
    attempts, retry_at = 0, 0
    try:
        while process.poll() is None:
            previous, window = window, None  # A failed observation invalidates the last handle.
            window = desktop.observe()
            if window is None or window.pid != process.pid:
                desktop.release()
                window = None
                if clock() - missing_since >= 20:
                    raise DisplayError("Could not find the game's main window within 20 seconds.")
            else:
                missing_since = clock()
                if previous is None or window.handle != previous.handle:
                    attempts, retry_at = 0, 0
                if previous != window or not window.focused or window.minimized:
                    desktop.release()
                if not window.minimized:
                    displays = desktop.displays()
                    if target not in displays:
                        desktop.release()
                        fitting = [m for m in displays if m.width >= width and m.height >= height]
                        target = choose_monitor(fitting or displays, target.identity, target.bounds).monitor
                        attempts, retry_at = 0, 0
                    picture = target.picture(resolution)
                    if not window.frameless or window.client != picture:
                        desktop.release()
                        if clock() >= retry_at:
                            if attempts >= 8:
                                raise DisplayError("The wrapper could not keep the requested window size.")
                            desktop.place(window, picture)
                            # DirectDraw can spend seconds setting up before it processes a resize.
                            attempts += 1
                            retry_at = clock() + min(attempts, 2)
                    else:
                        # Only a fresh measurement after placement permits confinement.
                        attempts, retry_at = 0, 0
                        if window.focused:
                            if picture != target.bounds:
                                desktop.show_margins(window, target.bounds)
                            desktop.confine(window, picture)
            desktop.pause()
    except Exception:
        desktop.release()
        if window is not None and window.pid == process.pid and process.poll() is None:
            desktop.restore(window, target)
        raise
    finally:
        desktop.release()
