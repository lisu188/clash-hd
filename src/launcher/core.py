#!/usr/bin/env python3
"""Core logic for the Clash95 HD launcher: verify, patch, deploy, launch.

Launch policy: the game process starts only on an explicit user action.
``launch_game`` requires confirmed=True (the GUI Play button or the CLI
``--launch --yes-launch`` double flag) and refuses everything else. This
module writes only under the launcher candidates root and the per-user
settings directory; it never modifies ``C:\\Clash\\clash95.exe`` and is never
part of the evidence refresh.
"""

from __future__ import annotations

from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from typing import Any, Callable

import bootstrap

REPO_ROOT = bootstrap.ensure_repo_paths()

import patch_clash95_hd  # noqa: E402
import process_hygiene_guard  # noqa: E402

import gog  # noqa: E402
import ini as ini_mod  # noqa: E402
import presentation  # noqa: E402
import presets  # noqa: E402
import settings as settings_mod  # noqa: E402
from src.display_plan import DisplayPlan, DisplayPlanError, deployment_identity, resolve_display_plan
from src.display_plan import is_multires_selection


LAUNCHER_VERSION = "1.0.0-rc.2"
DEFAULT_CLASH_DIR = settings_mod.DEFAULT_CLASH_DIR
DEFAULT_CANDIDATES_ROOT = settings_mod.DEFAULT_CANDIDATES_ROOT
BASE_EXE_NAME = "clash95.exe"
WRAPPER_DLL_NAME = "ddraw.dll"
DXCFG_NAME = "dxcfg.ini"
MANIFEST_NAME = "candidate-manifest.json"
MANIFEST_SCHEMA = 1
MIN_FREE_BYTES = 50 * 1024 * 1024
LAUNCH_POLICY = (
    "user-initiated visible launch only; launch_game requires confirmed=True; "
    "the launcher is never part of the evidence refresh"
)
WRITE_POLICY = (
    "writes only under the launcher candidates root and the per-user settings "
    "directory; never modifies the base game executable"
)
PROCESS_EXACT_NAMES = ("cdb.exe",)
PROCESS_PREFIXES = ("clash95",)


class LauncherError(RuntimeError):
    """A launcher precondition failed; the message is user-facing."""


class FolderError(LauncherError):
    """The selected output folder cannot safely hold an HD build."""


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    detail: dict[str, Any]


@dataclass(frozen=True)
class EnvironmentReport:
    base_exe: CheckResult
    gog_installation: CheckResult
    wrapper_dll: CheckResult
    candidates_root: CheckResult
    running_processes: CheckResult

    @property
    def ready_to_patch(self) -> bool:
        return self.base_exe.passed and self.gog_installation.passed and self.candidates_root.passed

    def to_dict(self) -> dict[str, Any]:
        return {
            check.name: {"passed": check.passed, **check.detail}
            for check in (
                self.base_exe,
                self.gog_installation,
                self.wrapper_dll,
                self.candidates_root,
                self.running_processes,
            )
        }


@dataclass(frozen=True)
class CandidatePlan:
    stage: str
    resolution: str
    scaling_mode: str
    clash_dir: Path
    candidates_root: Path
    candidate_dir: Path
    candidate_exe: Path
    wrapper_source: Path
    wrapper_target: Path
    dxcfg_target: Path
    manifest_path: Path
    base_exe: Path
    expected_base_sha: str
    renderer: str = "classic"

    def in_directory(self, directory: Path) -> CandidatePlan:
        return replace(self, candidate_dir=directory,
                       candidate_exe=directory / f"clash95_hd_{self.resolution}.exe",
                       wrapper_target=directory / WRAPPER_DLL_NAME, dxcfg_target=directory / DXCFG_NAME,
                       manifest_path=directory / MANIFEST_NAME)

    @property
    def working_directory(self) -> Path:
        return self.clash_dir

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "resolution": self.resolution,
            "scaling_mode": self.scaling_mode,
            "clash_dir": str(self.clash_dir),
            "candidates_root": str(self.candidates_root),
            "candidate_dir": str(self.candidate_dir),
            "candidate_exe": str(self.candidate_exe),
            "wrapper_source": str(self.wrapper_source),
            "wrapper_target": str(self.wrapper_target),
            "dxcfg_target": str(self.dxcfg_target),
            "manifest_path": str(self.manifest_path),
            "base_exe": str(self.base_exe),
            "expected_base_sha": self.expected_base_sha,
            "renderer": self.renderer,
            "display_plan": display_for_plan(self).to_dict(),
        }


def display_for_plan(plan: CandidatePlan) -> DisplayPlan:
    try:
        return resolve_display_plan(renderer=plan.renderer, resolution=plan.resolution,
                                    stage=plan.stage, scaling_mode=plan.scaling_mode)
    except DisplayPlanError as exc:
        raise LauncherError(f"{exc.code}: {exc}") from exc


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _norm(path: Path | str) -> str:
    return os.path.normcase(str(Path(path).resolve()))


def is_under(path: Path | str, root: Path | str) -> bool:
    norm_path = _norm(path)
    norm_root = _norm(root)
    if norm_path == norm_root:
        return True
    return norm_path.startswith(norm_root.rstrip("\\/") + os.sep)


def _existing_ancestor(path: Path) -> Path | None:
    for candidate in (path, *path.resolve().parents):
        if candidate.exists():
            return candidate
    return None


def find_running_clash(
    snapshot_rows: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    if snapshot_rows is None:
        rows, returncode, error = process_hygiene_guard.process_snapshot_rows()
        if returncode != 0:
            return [{"image_name": "<snapshot-error>", "pid": "", "error": error}]
    else:
        rows = snapshot_rows
    return [
        row
        for row in rows
        if process_hygiene_guard.is_target_process(
            str(row.get("image_name", "")).lower(),
            PROCESS_EXACT_NAMES,
            PROCESS_PREFIXES,
        )
    ]


def in_use(exe: Path) -> bool:
    """Whether the game with this file still runs.

    The system does not let anybody write to the file of a running program.
    Opening it changes neither the file nor its date.
    """
    try:
        with exe.open("r+b"):
            return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


def running_games(check: CheckResult) -> list[str]:
    """File names of running games. A debugger or a failed listing is no game."""
    names = [] if check.passed else [str(row.get("image_name", "")) for row in check.detail["matches"]]
    return sorted({name for name in names if name.lower().startswith(PROCESS_PREFIXES)})


def pid_alive(pid: int) -> bool:
    rows, returncode, _error = process_hygiene_guard.process_snapshot_rows()
    if returncode != 0:
        return True
    return any(str(pid) == str(row.get("pid", "")) for row in rows)


def _windows(library: str, name: str, result, *arguments):
    function = getattr(ctypes.WinDLL(library, use_last_error=True), name)
    function.restype, function.argtypes = result, arguments
    return function


@contextmanager
def _physical_pixels():
    """Scope per-monitor DPI awareness to the caller. Never change Tk's process defaults."""
    if sys.platform != "win32":
        raise LauncherError("Windowed fullscreen requires Windows. Choose Windowed to play on this system.")
    try:
        change = _windows("user32", "SetThreadDpiAwarenessContext", ctypes.c_void_p, ctypes.c_void_p)
    except AttributeError as exc:
        raise LauncherError("Windowed fullscreen requires per-monitor DPI support. Choose Windowed.") from exc
    previous = change(-4)  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
    if not previous:
        raise LauncherError("Cannot measure physical screen pixels. Choose Windowed.")
    try:
        yield
    finally:
        change(previous)


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT), ("work", wintypes.RECT),
                ("flags", wintypes.DWORD), ("device", ctypes.c_wchar * 32)]


class _DisplayDevice(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("name", ctypes.c_wchar * 32),
                ("label", ctypes.c_wchar * 128), ("flags", wintypes.DWORD),
                ("interface", ctypes.c_wchar * 128), ("key", ctypes.c_wchar * 128)]


def _monitor_device(device: str) -> tuple[str, str]:
    enum = _windows("user32", "EnumDisplayDevicesW", wintypes.BOOL,
                    wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(_DisplayDevice), wintypes.DWORD)
    outputs = []
    item = _DisplayDevice()
    item.size = ctypes.sizeof(item)
    index = 0
    while enum(device, index, ctypes.byref(item), 1):  # EDD_GET_DEVICE_INTERFACE_NAME
        if item.flags & 1 and item.interface:
            outputs.append((item.interface, item.label))
        index += 1
    # Mirrored / virtual outputs without one stable interface are Automatic only.
    if len(outputs) != 1:
        return "", "Display"
    interface, name = outputs[0]
    return "monitor-" + sha256_bytes(interface.casefold().encode("utf-8")), name or "Display"


def _monitors() -> list[presentation.Monitor]:
    void = ctypes.c_void_p
    info = _windows("user32", "GetMonitorInfoW", wintypes.BOOL, void, void)
    monitors = []
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, void, void, void, void)

    @callback
    def collect(handle, _dc, _rect, _context):
        item = _MonitorInfo()
        item.size = ctypes.sizeof(item)
        if not info(handle, ctypes.byref(item)):
            return False
        monitors.append(item)
        return True

    if not _windows("user32", "EnumDisplayMonitors", wintypes.BOOL, void, void, callback, void)(
            None, None, collect, None) or not monitors:
        raise LauncherError("Cannot enumerate monitors. Check the display connection or choose Windowed.")
    result = []
    for item in monitors:
        identity, name = _monitor_device(item.device)
        rect = item.monitor
        result.append(presentation.Monitor(identity, name, rect.left, rect.top,
                      rect.right - rect.left, rect.bottom - rect.top, bool(item.flags & 1)))
    return result


def monitors() -> list[presentation.Monitor]:
    with _physical_pixels():
        return _monitors()


def select_monitor(saved: str, launcher: int | None = None) -> presentation.Selection:
    with _physical_pixels():
        bounds = None
        if launcher is not None:
            void = ctypes.c_void_p
            root = _windows("user32", "GetAncestor", void, void, wintypes.UINT)(launcher, 2)
            rect = wintypes.RECT()
            if not root or not _windows("user32", "GetWindowRect", wintypes.BOOL, void, void)(
                    root, ctypes.byref(rect)):
                raise LauncherError("Cannot locate the launcher on a monitor. Choose Windowed or try again.")
            bounds = rect.left, rect.top, rect.right, rect.bottom
        return presentation.choose_monitor(_monitors(), saved, bounds)


def recheck_monitor(monitor: presentation.Monitor | None, resolution: str, notify,
                    launcher: int | None = None) -> presentation.Monitor | None:
    """Keep the Play-time target through preparation, including a one-time size choice."""
    if monitor is None:
        return None
    selected = select_monitor(monitor.identity or "auto", launcher)
    if selected.temporary:
        notify(selected.notice)
    selected.monitor.picture(resolution)
    return selected.monitor


class _BlackMargins:
    """A non-activating, launcher-owned black window directly behind the game."""

    def __init__(self, user):
        void, number, uint, text = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_wchar_p

        class WindowClass(ctypes.Structure):
            _fields_ = [("style", uint), ("proc", void), ("class_extra", number), ("window_extra", number),
                        ("instance", void), ("icon", void), ("cursor", void), ("background", void),
                        ("menu", text), ("name", text)]

        self._user = user
        self._instance = _windows("kernel32", "GetModuleHandleW", void, text)(None)
        self._name = f"ClashHD.Margins.{id(self)}"
        self._shown = None
        self._unregister = _windows("user32", "UnregisterClassW", number, text, void)
        self._destroy = _windows("user32", "DestroyWindow", number, void)
        self._hide = _windows("user32", "ShowWindow", number, void, number)
        self._update = _windows("user32", "UpdateWindow", number, void)
        self._dispatch = _windows("user32", "DispatchMessageW", ctypes.c_ssize_t, void)
        wc = WindowClass()
        wc.instance, wc.name = self._instance, self._name
        wc.proc = ctypes.cast(user.DefWindowProcW, void)
        wc.background = _windows("gdi32", "GetStockObject", void, number)(4)  # BLACK_BRUSH
        if not wc.background or not _windows("user32", "RegisterClassW", wintypes.ATOM, void)(ctypes.byref(wc)):
            raise ctypes.WinError(ctypes.get_last_error())
        create = _windows("user32", "CreateWindowExW", void, uint, text, text, uint,
                          number, number, number, number, void, void, void, void)
        # NOACTIVATE | TOOLWINDOW, initially hidden POPUP. No entry in Alt+Tab.
        self.handle = create(0x08000080, self._name, "", 0x80000000, 0, 0, 0, 0,
                             None, None, self._instance, None)
        if not self.handle:
            error = ctypes.WinError(ctypes.get_last_error())
            self._unregister(self._name, self._instance)
            raise error

    def show(self, game, bounds):
        if self._shown == (game, bounds):
            return
        left, top, right, bottom = bounds
        # NOACTIVATE | SHOWWINDOW. Preserve the game's own position in the Z order.
        if not self._user.SetWindowPos(self.handle, game, left, top, right - left, bottom - top, 0x0050):
            raise ctypes.WinError(ctypes.get_last_error())
        self._shown = game, bounds
        self._update(self.handle)

    def pump(self, message):
        if self._user.PeekMessageW(ctypes.byref(message), self.handle, 0, 0, 1):
            self._dispatch(ctypes.byref(message))

    def hide(self):
        if self._shown:
            self._hide(self.handle, 0)
            self._shown = None

    def close(self):
        self._destroy(self.handle)
        self._unregister(self._name, self._instance)


class _GameDesktop:
    """One Windows worker for one retained game process. No game input is translated here."""

    _FRAME = 0x00CF0000  # WS_OVERLAPPEDWINDOW
    _MAXIMIZED = 0x01000000
    _EDGES = 0x00020301  # dialog, window, client and static edges
    _POPUP = 0x80000000

    def __init__(self, process):
        self.process = process
        self._clip = self._original = self._margins = None
        self._refresh = 0
        self._screens = []
        self._last = None
        self._user = ctypes.WinDLL("user32", use_last_error=True)
        void, number, uint = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint
        self._enum_proc = ctypes.WINFUNCTYPE(number, void, void)
        self._event_proc = ctypes.WINFUNCTYPE(None, void, uint, void, number, number, uint, uint)
        signatures = {
            "EnumWindows": (number, self._enum_proc, void),
            "GetWindowThreadProcessId": (uint, void, void),
            "GetWindow": (void, void, uint),
            "IsWindowVisible": (number, void),
            "IsWindowEnabled": (number, void),
            "WaitForInputIdle": (uint, void, uint),
            "IsIconic": (number, void),
            "GetClassNameW": (number, void, ctypes.c_wchar_p, number),
            "GetForegroundWindow": (void,),
            "GetClientRect": (number, void, void),
            "ClientToScreen": (number, void, void),
            "GetWindowLongW": (uint, void, number),
            "SetWindowLongW": (uint, void, number, uint),
            "SetWindowPos": (number, void, void, number, number, number, number, uint),
            "GetClipCursor": (number, void),
            "ClipCursor": (number, void),
            "SetWinEventHook": (void, uint, uint, void, self._event_proc, uint, uint, uint),
            "UnhookWinEvent": (number, void),
            "MsgWaitForMultipleObjectsEx": (uint, uint, void, uint, uint, uint),
            "PeekMessageW": (number, void, void, uint, uint, uint),
        }
        for name, (result, *arguments) in signatures.items():
            fn = getattr(self._user, name)
            fn.restype, fn.argtypes = result, arguments

    def wait_for_startup(self):
        # A wrapper may be changing styles before the game first pumps its queue.
        # A busy render loop need never go idle. Still allow observation after 5s.
        self._user.WaitForInputIdle(int(self.process._handle), 5000)

    @contextmanager
    def focus_events(self):
        # Out-of-context foreground notifications wake this worker even between polls.
        # Only the notification is needed. No code runs inside another application.
        self._focus_changed = False

        @self._event_proc
        def changed(*_):
            self._focus_changed = True

        hook = self._user.SetWinEventHook(3, 3, None, changed, 0, 0, 0)  # EVENT_SYSTEM_FOREGROUND
        if not hook:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            yield
        finally:
            self._user.UnhookWinEvent(hook)
            try:
                self.release()
            finally:
                if self._margins:
                    self._margins.close()

    def pause(self):
        # The worker has no GUI windows. Pump events here, never on the Tk thread.
        if self._user.MsgWaitForMultipleObjectsEx(0, None, 32, 0x04FF, 4) == 0xFFFFFFFF:
            raise ctypes.WinError(ctypes.get_last_error())
        message = wintypes.MSG()
        # A persistent WM_PAINT must never prevent the next focus check.
        self._user.PeekMessageW(ctypes.byref(message), -1, 0, 0, 1)
        if self._margins:
            self._margins.pump(message)
        if self._focus_changed:
            self._focus_changed = False
            self.release()
            self._refresh = 0

    def displays(self):
        if monotonic() >= self._refresh:
            self._screens = _monitors()
            self._refresh = monotonic() + .25
        return self._screens

    def _owned(self, handle):
        pid = wintypes.DWORD()
        self._user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        if (pid.value != self.process.pid or self.process.poll() is not None or not self._user.IsWindowEnabled(handle)
                or not self._user.IsWindowVisible(handle) or self._user.GetWindow(handle, 4)):  # GW_OWNER
            return False
        name = ctypes.create_unicode_buffer(64)
        self._user.GetClassNameW(handle, name, len(name))
        return name.value == "Clash"

    def _style(self, handle, index):
        ctypes.set_last_error(0)
        value = self._user.GetWindowLongW(handle, index)
        if not value and ctypes.get_last_error():
            raise ctypes.WinError(ctypes.get_last_error())
        return value

    def _client(self, handle):
        rect = wintypes.RECT()
        if (self._user.GetClientRect(handle, ctypes.byref(rect))
                and self._user.ClientToScreen(handle, ctypes.byref(rect))
                and self._user.ClientToScreen(handle, ctypes.byref(rect, 2 * ctypes.sizeof(wintypes.LONG)))):
            return rect.left, rect.top, rect.right, rect.bottom
        return None

    def observe(self):
        handle = self._last
        if not handle or not self._owned(handle):
            self._last = self._original = None
            matches = []

            @self._enum_proc
            def collect(hwnd, _):
                if self._owned(hwnd):
                    matches.append(hwnd)
                return True

            if not self._user.EnumWindows(collect, None) or len(matches) != 1:
                return None
            self._last = handle = matches[0]
        client = self._client(handle)
        if not client or not self._owned(handle):
            return None
        style, extended = self._style(handle, -16), self._style(handle, -20)
        frameless = bool(style & self._POPUP) and not (style & (self._FRAME | self._MAXIMIZED) or extended & self._EDGES)
        return presentation.GameWindow(handle, self.process.pid, client, frameless,
                                       self._user.GetForegroundWindow() == handle, bool(self._user.IsIconic(handle)))

    def _position(self, handle, style, extended, bounds):
        for index, value in ((-16, style), (-20, extended)):
            if not self._owned(handle):
                return
            if value != self._style(handle, index):
                ctypes.set_last_error(0)
                if not self._user.SetWindowLongW(handle, index, value) and ctypes.get_last_error():
                    raise ctypes.WinError(ctypes.get_last_error())
        left, top, right, bottom = bounds
        # NOZORDER | NOACTIVATE | FRAMECHANGED | ASYNCWINDOWPOS
        if self._owned(handle) and not self._user.SetWindowPos(
                handle, None, left, top, right - left, bottom - top, 0x4034):
            raise ctypes.WinError(ctypes.get_last_error())

    def place(self, window, bounds):
        handle = window.handle
        if not self._owned(handle):
            return
        style, extended = self._style(handle, -16), self._style(handle, -20)
        if self._original is None:
            self._original = style, extended, window.client
        self._position(handle, (style & ~(self._FRAME | self._MAXIMIZED)) | self._POPUP, extended & ~self._EDGES, bounds)

    def restore(self, window, monitor):
        if self._last != window.handle or not self._owned(window.handle):
            return
        style, extended, previous = self._original or (self._style(window.handle, -16), 0, window.client)
        style = (style & ~(self._POPUP | self._MAXIMIZED)) | self._FRAME
        left, top, right, bottom = monitor.bounds
        self._position(window.handle, style, extended,
                       (left, top, min(right, left + previous[2] - previous[0]),
                        min(bottom, top + previous[3] - previous[1])))

    def _restriction(self):
        rect = wintypes.RECT()
        if not self._user.GetClipCursor(ctypes.byref(rect)):
            raise ctypes.WinError(ctypes.get_last_error())
        return rect.left, rect.top, rect.right, rect.bottom

    def show_margins(self, window, bounds):
        if self._margins is None:
            self._margins = _BlackMargins(self._user)
        if self._owned(window.handle) and self._user.GetForegroundWindow() == window.handle:
            self._margins.show(window.handle, bounds)

    def release(self):
        # A newly focused application may already have set its own restriction.
        if self._clip is not None:
            if self._restriction() == self._clip and not self._user.ClipCursor(None):
                raise ctypes.WinError(ctypes.get_last_error())
            self._clip = None
        if self._margins:
            self._margins.hide()

    def confine(self, window, picture):
        handle = window.handle
        # The wrapper may already own the exact picture. Avoid duplicate writes.
        if self._restriction() == picture:
            return
        self._clip = None
        if (self._client(handle) != window.client or not self._owned(handle)
                or self._user.IsIconic(handle) or self._user.GetForegroundWindow() != handle):
            return
        if not self._user.ClipCursor(ctypes.byref(wintypes.RECT(*picture))):
            raise ctypes.WinError(ctypes.get_last_error())
        self._clip = picture
        if self._user.GetForegroundWindow() != handle or not self._owned(handle):
            self.release()


def wait_for_game(process, monitor: presentation.Monitor | None, resolution: str, notify) -> int:
    """A display error must never abandon a running game or its pending save collection."""
    if monitor is not None:
        try:
            with _physical_pixels():
                desktop = _GameDesktop(process)
                desktop.wait_for_startup()
                with desktop.focus_events():
                    presentation.follow_game(process, monitor, resolution, desktop)
        except Exception as exc:
            notify(f"Windowed fullscreen stopped. {exc} The launcher will still wait for the game to exit.")
    return process.wait()


def process_started(pid: int) -> float | None:
    """Unix time at which a process of this user started. None if it is gone.

    Windows reuses process numbers, above all after a restart. The number and
    the start time together identify one process.
    """
    if type(pid) is not int or pid <= 0:
        return None
    if os.name != "nt":
        try:
            fields = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace").rsplit(")", 1)[-1].split()
            boot = next(int(line.split()[1]) for line in Path("/proc/stat").read_text(encoding="ascii").splitlines()
                        if line.startswith("btime "))
            return None if fields[0] in "ZX" else boot + int(fields[19]) / os.sysconf("SC_CLK_TCK")
        except (OSError, ValueError, IndexError, StopIteration):
            return None
    void, dword = ctypes.c_void_p, ctypes.c_uint32
    close = _windows("kernel32", "CloseHandle", ctypes.c_int, void)
    # Query limited information and wait. Another account's process refuses
    # this. It cannot be a launcher that shares this user's profile folder.
    handle = _windows("kernel32", "OpenProcess", void, dword, ctypes.c_int, dword)(0x00101000, 0, pid)
    if not handle:
        return None
    try:
        if _windows("kernel32", "WaitForSingleObject", dword, void, dword)(handle, 0) == 0:
            return None
        times = (ctypes.c_uint64 * 4)()
        pointers = [ctypes.byref(times, 8 * n) for n in range(4)]
        if not _windows("kernel32", "GetProcessTimes", ctypes.c_int, void, *[void] * 4)(handle, *pointers):
            return None
        return (times[0] - 116444736000000000) / 1e7
    finally:
        close(handle)


def same_process(pid: int, started: float) -> bool:
    now = process_started(pid)
    return now is not None and abs(now - started) < 2


def wrote_file(pid: int, path: Path) -> bool:
    """Whether the process that left its number in a lock file still runs.

    A younger process with the same number did not write the file.
    """
    try:
        written = Path(path).stat().st_mtime
    except OSError:
        return pid_alive(pid)
    started = process_started(pid)
    return started is not None and started <= written + 2


def launcher_in_front() -> bool:
    """Windows gives the foreground to a new game only if its launcher has it.

    Without the foreground the original game does not receive the mouse.
    An unknown state counts as in front and starts the game as usual.
    """
    if os.name != "nt":
        return True
    window = _windows("user32", "GetForegroundWindow", ctypes.c_void_p)()
    owner = ctypes.c_uint32()
    if not window or not _windows("user32", "GetWindowThreadProcessId", ctypes.c_uint32, ctypes.c_void_p,
                                  ctypes.c_void_p)(window, ctypes.byref(owner)):
        return True
    return owner.value == os.getpid()


def window_of(pid: int, title: str) -> int | None:
    """The visible main window of another launcher of the same user."""
    if os.name != "nt":
        return None
    void = ctypes.c_void_p
    owner_of = _windows("user32", "GetWindowThreadProcessId", ctypes.c_uint32, void, void)
    visible = _windows("user32", "IsWindowVisible", ctypes.c_int, void)
    text_of = _windows("user32", "GetWindowTextW", ctypes.c_int, void, ctypes.c_wchar_p, ctypes.c_int)
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_int, void, void)
    def each(window, _):
        owner = ctypes.c_uint32()
        owner_of(window, ctypes.byref(owner))
        if owner.value == pid and visible(window):
            text = ctypes.create_unicode_buffer(len(title) + 2)
            text_of(window, text, len(text))
            if text.value == title:
                found.append(window)
        return 1

    _windows("user32", "EnumWindows", ctypes.c_int, void, void)(each, None)
    return found[0] if found else None


def raise_window(window: int) -> None:
    """Works only while this program has the foreground, for example after a click."""
    void = ctypes.c_void_p
    if _windows("user32", "IsIconic", ctypes.c_int, void)(window):
        _windows("user32", "ShowWindow", ctypes.c_int, void, ctypes.c_int)(window, 9)
    _windows("user32", "SetForegroundWindow", ctypes.c_int, void)(window)


def allow_foreground(pid: int) -> None:
    """Let the given process bring its window to the front. Harmless if denied."""
    if os.name == "nt":
        _windows("user32", "AllowSetForegroundWindow", ctypes.c_int, ctypes.c_uint32)(pid)


def unlink_name(path: Path) -> None:
    """Remove one name of a file. Read-only hard links elsewhere stay read-only.

    All names of a file share the read-only flag. Clearing it here would make
    the archives of other play folders writable too.
    """
    path = Path(path)
    if os.name != "nt" or path.lstat().st_mode & 0o200:
        path.unlink()
        return
    void, dword = ctypes.c_void_p, ctypes.c_uint32
    # DELETE access, all sharing, existing file, never through a link.
    handle = _windows("kernel32", "CreateFileW", void, ctypes.c_wchar_p, dword, dword, void, dword, dword, void)(
        str(path), 0x10000, 7, None, 3, 0x00200000, None)
    if handle in (None, void(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        # Delete, POSIX semantics and ignore the read-only flag (Windows 10 1809).
        flags = dword(0x13)
        if not _windows("kernel32", "SetFileInformationByHandle", ctypes.c_int, void, ctypes.c_int, void, dword)(
                handle, 21, ctypes.byref(flags), 4):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        _windows("kernel32", "CloseHandle", ctypes.c_int, void)(handle)


def require_installation(clash_dir: Path) -> None:
    try:
        gog.require_original(Path(clash_dir) / BASE_EXE_NAME, patch_clash95_hd.EXPECTED_SHA256)
    except gog.InstallationError as exc:
        raise LauncherError(str(exc)) from exc


def check_environment(
    clash_dir: Path = DEFAULT_CLASH_DIR,
    candidates_root: Path = DEFAULT_CANDIDATES_ROOT,
    expected_sha: str | None = None,
    snapshot_rows: list[dict[str, str]] | None = None,
) -> EnvironmentReport:
    expected = expected_sha or patch_clash95_hd.EXPECTED_SHA256
    base = Path(clash_dir) / BASE_EXE_NAME
    if base.is_file():
        actual = sha256_bytes(base.read_bytes())
        base_check = CheckResult(
            "base_exe",
            actual == expected,
            {"path": str(base), "sha256": actual, "expected_sha256": expected},
        )
    else:
        base_check = CheckResult(
            "base_exe",
            False,
            {"path": str(base), "error": "base game executable not found"},
        )

    try:
        gog.check_data(Path(clash_dir))
    except gog.InstallationError as exc:
        installation = CheckResult("gog_installation", False, {"error": str(exc)})
    else:
        installation = CheckResult("gog_installation", True, {"game_id": gog.GAME_ID})

    wrapper = Path(clash_dir) / WRAPPER_DLL_NAME
    wrapper_check = CheckResult(
        "wrapper_dll", wrapper.is_file(), {"path": str(wrapper)}
    )

    anchor = _existing_ancestor(Path(candidates_root))
    if anchor is None:
        root_check = CheckResult(
            "candidates_root",
            False,
            {"path": str(candidates_root), "error": "no existing ancestor"},
        )
    else:
        try:
            usage = shutil.disk_usage(anchor)
            root_check = CheckResult(
                "candidates_root",
                usage.free >= MIN_FREE_BYTES,
                {"path": str(candidates_root), "free_bytes": usage.free},
            )
        except OSError as exc:
            root_check = CheckResult(
                "candidates_root",
                False,
                {"path": str(candidates_root), "error": str(exc)},
            )

    running = find_running_clash(snapshot_rows=snapshot_rows)
    running_check = CheckResult(
        "running_processes", not running, {"matches": running}
    )
    return EnvironmentReport(base_check, installation, wrapper_check, root_check, running_check)


def plan_candidate(
    stage: str | None = None,
    resolution: str = "800x600",
    scaling_mode: str = ini_mod.DEFAULT_SCALING_MODE,
    clash_dir: Path = DEFAULT_CLASH_DIR,
    candidates_root: Path = DEFAULT_CANDIDATES_ROOT,
    manifest: dict[str, Any] | None = None,
    expected_base_sha: str | None = None,
    allow_repo_candidates: bool = False,
    renderer: str = "classic",
) -> CandidatePlan:
    manifest = manifest if manifest is not None else presets.load_manifest()
    if renderer == "classic":
        selected_successor = (stage is not None and
            bool(manifest.get("profiles", {}).get("classic", {}).get("multires_recipe")) and
            is_multires_selection(renderer, resolution, stage))
        stage = presets.stable_stage(manifest) if stage is None else stage
        if type(stage) is not str or (stage not in patch_clash95_hd.STAGE_GROUPS and not selected_successor):
            raise LauncherError(f"Unknown patch stage: {stage}")
    try:
        display = presets.resolve_plan(renderer=renderer, resolution=resolution, stage=stage,
                                       scaling_mode=scaling_mode, manifest=manifest)
    except (DisplayPlanError, presets.ManifestError) as exc:
        raise LauncherError(f"{getattr(exc, 'code', 'invalid_manifest')}: {exc}") from exc
    stage = display.stage

    clash_dir = Path(clash_dir)
    candidates_root = Path(candidates_root)
    if is_under(candidates_root, clash_dir):
        raise FolderError(
            f"Cannot save HD builds inside the game directory. Choose a folder under {settings_mod.BUILD_ROOT}."
        )
    if is_under(candidates_root, REPO_ROOT) and not allow_repo_candidates:
        raise FolderError(
            f"Cannot save HD builds inside the repository. Choose a folder under {settings_mod.BUILD_ROOT}."
        )

    candidate_dir = candidates_root / resolution
    candidate_exe = candidate_dir / f"clash95_hd_{resolution}.exe"
    base_exe = clash_dir / BASE_EXE_NAME
    if _norm(candidate_exe) == _norm(base_exe):
        raise LauncherError("Refusing to target the base game executable.")
    return CandidatePlan(
        stage=stage,
        resolution=resolution,
        scaling_mode=scaling_mode,
        clash_dir=clash_dir,
        candidates_root=candidates_root,
        candidate_dir=candidate_dir,
        candidate_exe=candidate_exe,
        wrapper_source=clash_dir / WRAPPER_DLL_NAME,
        wrapper_target=candidate_dir / WRAPPER_DLL_NAME,
        dxcfg_target=candidate_dir / DXCFG_NAME,
        manifest_path=candidate_dir / MANIFEST_NAME,
        base_exe=base_exe,
        expected_base_sha=expected_base_sha or patch_clash95_hd.EXPECTED_SHA256,
        renderer=renderer,
    )


def assert_plan_paths(plan: CandidatePlan) -> None:
    for target in (
        plan.candidate_dir,
        plan.candidate_exe,
        plan.wrapper_target,
        plan.dxcfg_target,
        plan.manifest_path,
    ):
        if not is_under(target, plan.candidates_root):
            raise LauncherError(f"Refusing write outside candidates root: {target}")
        if is_under(target, plan.clash_dir):
            raise LauncherError(f"Refusing write inside the game directory: {target}")


def assert_unlinked_output(target: Path, label: str) -> None:
    if target.exists() and target.is_file() and target.stat().st_nlink != 1:
        raise LauncherError(f"{label} outputs must not use hard links: {target}")
    if any(path.is_symlink() or getattr(path, "is_junction", lambda: False)()
           for path in (target, *target.parents)):
        raise LauncherError(f"{label} outputs must not follow symbolic links: {target}")


def classify_candidate_bytes(
    data: bytes, patches: list[Any]
) -> dict[str, Any]:
    counts: dict[str, Any] = {"patched": 0, "original": 0, "unexpected": 0}
    failures: list[str] = []
    for patch in patches:
        actual = data[patch.offset : patch.offset + len(patch.new)]
        if actual == patch.new:
            counts["patched"] += 1
        elif actual == patch.old:
            counts["original"] += 1
            failures.append(
                f"0x{patch.offset:06X}: still original bytes ({patch.note})"
            )
        else:
            counts["unexpected"] += 1
            failures.append(
                f"0x{patch.offset:06X}: unexpected bytes ({patch.note})"
            )
    counts["failures"] = failures
    return counts


def read_candidate_manifest(plan: CandidatePlan) -> dict[str, Any] | None:
    try:
        manifest = json.loads(plan.manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError):
        return None
    return manifest if isinstance(manifest, dict) else None


def deployed_manifest(plan: CandidatePlan, label: str) -> dict[str, Any]:
    manifest = read_candidate_manifest(plan)
    if (not isinstance(manifest, dict) or manifest.get("schema") != MANIFEST_SCHEMA
            or manifest.get("stage") != plan.stage or manifest.get("resolution") != plan.resolution
            or manifest.get("scaling_mode") != plan.scaling_mode):
        raise LauncherError(f"{label} launch requires a matching deployed manifest.")
    return manifest


def _manifest_matches(plan: CandidatePlan, output_sha: str) -> bool:
    manifest = read_candidate_manifest(plan)
    if not manifest:
        return False
    return (
        manifest.get("schema") == MANIFEST_SCHEMA
        and manifest.get("stage") == plan.stage
        and manifest.get("resolution") == plan.resolution
        and manifest.get("output_sha256") == output_sha
    )


def _check_classic_candidate(plan: CandidatePlan, digest: str) -> None:
    if (plan.renderer == "classic" and plan.stage == patch_clash95_hd.DEFAULT_STAGE
            and plan.resolution == "800x600" and plan.expected_base_sha == presets.CLASSIC_INPUT
            and digest != presets.CLASSIC_CANDIDATE):
        raise LauncherError("The 800 × 600 executable differs from the checked build. Prepare it again.")


def ensure_candidate(
    plan: CandidatePlan, progress: Callable[[str], None] | None = None
) -> dict[str, Any]:
    say = progress or (lambda message: None)
    assert_plan_paths(plan)
    if plan.renderer != "classic":
        raise LauncherError("Use the matching renderer backend to prepare this profile.")
    display = display_for_plan(plan)
    if not plan.base_exe.is_file():
        raise LauncherError(f"Base game executable not found: {plan.base_exe}")
    data = plan.base_exe.read_bytes()
    base_sha = sha256_bytes(data)
    if base_sha != plan.expected_base_sha:
        raise LauncherError(
            "Base executable SHA-256 mismatch; refusing to patch.\n"
            f"Expected: {plan.expected_base_sha}\n"
            f"Actual:   {base_sha}\n"
            "The launcher has no override; restore an original clash95.exe."
        )
    say(f"Base SHA-256 verified: {base_sha[:16]}…")

    try:
        profile = patch_clash95_hd.parse_resolution(plan.resolution)
        patches = patch_clash95_hd.select_patches_for(plan.stage, profile)
    except patch_clash95_hd.ResolutionError as exc:
        raise LauncherError(str(exc)) from exc
    try:
        patch_clash95_hd.validate_input(data, patches)
    except SystemExit as exc:
        raise LauncherError(f"Base byte validation failed: {exc}") from exc
    patched = patch_clash95_hd.apply_patches(data, patches)
    output_sha = sha256_bytes(patched)
    _check_classic_candidate(plan, output_sha)

    reused = False
    if plan.candidate_exe.is_file() and _manifest_matches(plan, output_sha):
        if sha256_bytes(plan.candidate_exe.read_bytes()) == output_sha:
            reused = True
            say(f"Reusing existing candidate: {plan.candidate_exe}")
    if not reused:
        plan.candidate_dir.mkdir(parents=True, exist_ok=True)
        plan.candidate_exe.write_bytes(patched)
        say(f"Wrote candidate: {plan.candidate_exe}")

    disk = plan.candidate_exe.read_bytes()
    if sha256_bytes(disk) != output_sha:
        raise LauncherError(
            f"Candidate on disk does not match the expected output SHA: "
            f"{plan.candidate_exe}"
        )
    gate = classify_candidate_bytes(disk, patches)
    if gate["original"] or gate["unexpected"]:
        details = "\n".join(gate["failures"][:10])
        raise LauncherError(
            f"Byte-manifest gate failed for {plan.candidate_exe}:\n{details}"
        )
    say(
        f"Byte gate: {gate['patched']} patched, {gate['original']} original, "
        f"{gate['unexpected']} unexpected"
    )
    return {
        "reused": reused,
        "base_sha256": base_sha,
        "output_sha256": output_sha,
        "patch_count": len(patches),
        "byte_gate": gate,
        "profile": plan.renderer,
        "display_plan": display.to_dict(),
        "build_inputs": {"generated/scalar-patches.json": display.scalar_patch_sha256},
        "build_id": display.build_identity(base_sha, {"generated/scalar-patches.json": display.scalar_patch_sha256}),
    }


def deploy_runtime_files(
    plan: CandidatePlan,
    candidate_result: dict[str, Any] | None = None,
    progress: Callable[[str], None] | None = None,
    *,
    profile_manifest: tuple[str, Callable[[dict[str, Any]], bytes]] | None = None,
) -> dict[str, Any]:
    say = progress or (lambda message: None)
    assert_plan_paths(plan)
    result: dict[str, Any] = {"wrapper": "missing", "wrapper_dll_sha256": None}
    has_wrapper = plan.wrapper_source.is_file()
    if profile_manifest is not None:
        if not isinstance(candidate_result, dict):
            raise LauncherError("Prepare a verified candidate before deployment.")
        if not has_wrapper:
            return dict(result, manifest="not_written")
    plan.candidate_dir.mkdir(parents=True, exist_ok=True)
    if has_wrapper:
        shutil.copyfile(plan.wrapper_source, plan.wrapper_target)
        result["wrapper"] = "copied"
        result["wrapper_dll_sha256"] = sha256_bytes(
            plan.wrapper_target.read_bytes()
        )
        say(f"Copied wrapper {WRAPPER_DLL_NAME} next to the candidate.")
    else:
        say(
            f"Wrapper {WRAPPER_DLL_NAME} not found in {plan.clash_dir}; "
            "the launcher never ships or downloads DLLs."
        )

    plan.dxcfg_target.write_text(
        ini_mod.render_dxcfg(plan.scaling_mode), encoding="utf-8"
    )
    result["dxcfg"] = "written"

    manifest = {
        "schema": MANIFEST_SCHEMA,
        "generated_at": datetime.now(timezone.utc)
        .astimezone()
        .isoformat(timespec="seconds"),
        "launcher_version": LAUNCHER_VERSION,
        "stage": plan.stage,
        "resolution": plan.resolution,
        "scaling_mode": plan.scaling_mode,
        "base_sha256": (candidate_result or {}).get("base_sha256"),
        "output_sha256": (candidate_result or {}).get("output_sha256"),
        "patch_count": (candidate_result or {}).get("patch_count"),
        "wrapper_dll_sha256": result["wrapper_dll_sha256"],
    }
    if candidate_result is not None:
        manifest.update({key: candidate_result[key] for key in
                         ("profile", "display_plan", "build_id", "build_inputs") if key in candidate_result})
        if result["wrapper_dll_sha256"] and manifest.get("build_id"):
            manifest["deployment_id"] = deployment_identity(manifest["build_id"], result["wrapper_dll_sha256"],
                                                           sha256_bytes(plan.dxcfg_target.read_bytes()))
    if profile_manifest is None:
        plan.manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    else:
        # Bind the deployed files before writing the profile's final JSON format.
        warning, encode = profile_manifest
        manifest.update((key, value) for key, value in candidate_result.items() if key != "reused")
        manifest["artifact_sha256"] = {
            **candidate_result["artifact_sha256"],
            **{path.name: sha256_bytes(path.read_bytes()) for path in (plan.wrapper_target, plan.dxcfg_target)}}
        manifest["warning"] = warning
        plan.manifest_path.write_bytes(encode(manifest))
    result["manifest"] = "written"
    return result


def launch_game(
    plan: CandidatePlan,
    *,
    confirmed: bool,
    popen: Callable[..., Any] | None = None,
) -> Any:
    if confirmed is not True:
        raise PermissionError(
            "launch_game requires confirmed=True from an explicit user action "
            "(the GUI Play button or the CLI --launch --yes-launch double flag)."
        )
    assert_plan_paths(plan)
    if not plan.candidate_exe.is_file():
        raise LauncherError(f"Candidate not built yet: {plan.candidate_exe}")
    if not plan.wrapper_target.is_file():
        raise LauncherError(
            f"Wrapper {WRAPPER_DLL_NAME} is not deployed next to the candidate. "
            f"Copy your DirectDraw wrapper {WRAPPER_DLL_NAME} into "
            f"{plan.clash_dir} and retry; the launcher never ships DLLs."
        )
    require_installation(plan.clash_dir)
    argv = [str(plan.candidate_exe)]
    if plan.renderer == "classic" and plan.resolution == "800x600":
        _check_classic_candidate(plan, sha256_bytes(plan.candidate_exe.read_bytes()))
        if plan.stage == patch_clash95_hd.DEFAULT_STAGE:
            # Keep Classic byte-identical. Its native switch skips all movies.
            # HD builds skip only the intro inside the verified candidate.
            argv.append("-n")
    starter = popen if popen is not None else _start
    return starter(argv, cwd=str(plan.working_directory))


def _linux_tool(name: str) -> str | None:
    # Never look in the game or extraction directory for an executable.
    return shutil.which(name, path="/usr/local/bin:/usr/bin:/bin")


def open_build_folder(directory: Path) -> None:
    directory = directory.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(directory))  # noqa: S606 - explicit Open folder action
        return
    opener = _linux_tool("xdg-open") if sys.platform == "linux" else None
    if not opener:
        raise LauncherError(f"Open this folder in your file manager: {directory}")
    subprocess.Popen([opener, str(directory)])


def _start(argv: list[str], cwd: str) -> subprocess.Popen:
    """Start the verified Windows executable after the user has chosen Play."""
    if sys.platform == "linux":
        wine = _linux_tool("wine")
        if not wine:
            raise LauncherError("To play on Linux, install Wine with 32-bit Windows support. "
                                "You can still use Create HD exe without Wine.")
        argv = [wine, str(Path(argv[0]).resolve()), *argv[1:]]
    packaged = os.name == "nt" and getattr(sys, "frozen", False) and getattr(sys, "_MEIPASS", None)
    if packaged:
        # The packaged launcher searches its own folder for 64-bit DLLs and a
        # child inherits that. The 32-bit game must only see its usual folders.
        search = _windows("kernel32", "SetDllDirectoryW", ctypes.c_int, ctypes.c_wchar_p)
        search(None)
    try:
        process = subprocess.Popen(argv, cwd=cwd)
    finally:
        if packaged:
            search(str(packaged))
    allow_foreground(process.pid)
    return process


def clean_candidate_dir(plan: CandidatePlan) -> list[str]:
    assert_plan_paths(plan)
    removed: list[str] = []
    if plan.candidate_dir.is_dir():
        for child in sorted(plan.candidate_dir.iterdir()):
            removed.append(str(child))
        shutil.rmtree(plan.candidate_dir)
    return removed
