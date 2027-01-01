"""Windowed fullscreen policy. All rectangles are physical pixels with exclusive right/bottom."""
from __future__ import annotations

from dataclasses import dataclass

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

    def describe(self, original_profile: str) -> str:
        message = f"Use {self.resolution} ({PROFILE_NAMES[self.profile]}) for this game?"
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
