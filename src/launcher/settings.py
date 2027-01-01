#!/usr/bin/env python3
"""Per-user launcher settings and single-instance lock.

State lives under ``%LOCALAPPDATA%\\ClashHD`` (never inside the repository or
``C:\\ClashTests``, which is disposable test space). Corrupt or missing
settings silently reset to defaults. Repo-only file handling; starts no
process and opens no window.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
from typing import Any, Callable


# A Windows drive name is a relative filename on POSIX. Resolving it from
# the source checkout would put generated game files inside the repository.
_WINDOWS_GAME = r"C:\Clash"
_WINDOWS_OUTPUT = r"C:\ClashTests\launcher"
if os.name == "nt":
    DEFAULT_CLASH_DIR = Path(_WINDOWS_GAME)
    DEFAULT_CANDIDATES_ROOT = Path(_WINDOWS_OUTPUT)
else:
    _home = Path.home().resolve()
    DEFAULT_CLASH_DIR = _home / "GOG Games" / "Clash"
    DEFAULT_CANDIDATES_ROOT = _home / ".local" / "share" / "ClashHD" / "builds" / "launcher"
BUILD_ROOT = DEFAULT_CANDIDATES_ROOT.parent

SETTINGS_SCHEMA = 1
PROFILES = ("classic", "framed", "completehd", "modalwidgets")
DEFAULT_SETTINGS: dict[str, Any] = {
    "schema": SETTINGS_SCHEMA,
    "hd_resolution": "",
    "last_profile": "classic",
    "last_resolution": "800x600",
    "profile_resolutions": {profile: "800x600" for profile in PROFILES},
    "battle_resolutions": {},
    "scaling_mode": "integer",
    "display_mode": "windowed",
    "monitor": "auto",
    "clash_dir": str(DEFAULT_CLASH_DIR),
    "candidates_root": str(DEFAULT_CANDIDATES_ROOT),
    "window_geometry": "",
}


def defaults() -> dict[str, Any]:
    return {key: value.copy() if isinstance(value, dict) else value for key, value in DEFAULT_SETTINGS.items()}


def resolution_for_profile(data: dict[str, Any], profile: str) -> str:
    if profile not in PROFILES:
        raise ValueError("Unknown launcher profile.")
    # The historical Classic field remains authoritative for existing settings.
    if profile == "classic":
        return data.get("last_resolution", "800x600")
    return data.get("profile_resolutions", {}).get(profile, "800x600")


def _battle_supported(profile: str, resolution: str) -> bool:
    # Settings are also imported before the launcher bootstraps the source tree.
    from src.display_plan import BATTLE_RECIPES
    return (profile, resolution) in BATTLE_RECIPES


def remember_selection(data: dict[str, Any], profile: str, resolution: str, *, battle: bool = False) -> None:
    if profile not in PROFILES or type(resolution) is not str or not resolution:
        raise ValueError("A known profile and resolution are required.")
    data["last_profile"] = profile
    data["profile_resolutions"] = {**DEFAULT_SETTINGS["profile_resolutions"],
                                   **data.get("profile_resolutions", {}), profile: resolution}
    if profile == "classic":
        data["last_resolution"] = resolution
    # Remember a checkbox for one size per profile, never a stage or executable.
    battles = dict(data.get("battle_resolutions", {}))
    battles.pop(profile, None)
    if battle is True and _battle_supported(profile, resolution):
        battles[profile] = resolution
    data["battle_resolutions"] = battles


def settings_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        base = str(Path.home() / "AppData" / "Local")
    return Path(base) / "ClashHD"


def settings_path() -> Path:
    return settings_dir() / "settings.json"


def lock_path() -> Path:
    return settings_dir() / "launcher.lock"


def load_settings(path: Path | None = None) -> dict[str, Any]:
    return load_with_folder(path)[0]


def load_with_folder(path: Path | None = None) -> tuple[dict[str, Any], bool]:
    """Distinguish a remembered game folder from a fallback after missing or broken settings."""
    path = path if path is not None else settings_path()
    data = defaults()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError):
        return data, False
    if not isinstance(raw, dict) or raw.get("schema") != SETTINGS_SCHEMA:
        return data, False
    for key in DEFAULT_SETTINGS:
        if not isinstance(DEFAULT_SETTINGS[key], dict) and key in raw and type(raw[key]) is type(DEFAULT_SETTINGS[key]):
            data[key] = raw[key]
    # Migrate only the previous built-in defaults, independently. Leave the
    # file untouched until the user actually saves a change.
    if os.name != "nt":
        for key, old in (("clash_dir", _WINDOWS_GAME), ("candidates_root", _WINDOWS_OUTPUT)):
            if data[key].replace("/", "\\").rstrip("\\").casefold() == old.casefold():
                data[key] = DEFAULT_SETTINGS[key]
    if data["last_profile"] not in PROFILES:
        data["last_profile"] = "classic"
    if data["display_mode"] not in ("windowed", "borderless"):
        data["display_mode"] = "windowed"
    if not re.fullmatch(r"monitor-[0-9a-f]{64}", data["monitor"]):
        data["monitor"] = "auto"
    stored = raw.get("profile_resolutions")
    if type(stored) is dict:
        data["profile_resolutions"].update({profile: stored[profile] for profile in PROFILES
            if type(stored.get(profile)) is str and stored[profile]})
    data["profile_resolutions"]["classic"] = data["last_resolution"]
    battles = raw.get("battle_resolutions")
    if type(battles) is dict and raw.get("last_profile") in PROFILES and type(raw["schema"]) is int:
        for profile, resolution in data["profile_resolutions"].items():
            if battles.get(profile) == resolution and _battle_supported(profile, resolution):
                data["battle_resolutions"][profile] = resolution
    folder = raw.get("clash_dir")
    return data, type(raw["schema"]) is int and isinstance(folder, str) and Path(folder).is_absolute()


def save_settings(data: dict[str, Any], path: Path | None = None) -> None:
    path = path if path is not None else settings_path()
    payload = defaults()
    payload.update({key: data[key] for key in DEFAULT_SETTINGS if key in data})
    payload["schema"] = SETTINGS_SCHEMA
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def lock_owner(path: Path | None = None) -> int:
    """Process number in the lock file, 0 if there is none."""
    try:
        return int((path if path is not None else lock_path()).read_text(encoding="utf-8").strip() or "0")
    except (OSError, ValueError):
        return 0


def acquire_lock(
    path: Path | None = None,
    pid: int | None = None,
    pid_alive: Callable[[int], bool] | None = None,
) -> bool:
    """Create the single-instance lock; True on success.

    A stale lock (the recorded PID is no longer alive per ``pid_alive``) is
    replaced. Without a ``pid_alive`` callback an existing lock is respected.
    """
    path = path if path is not None else lock_path()
    pid = pid if pid is not None else os.getpid()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        handle = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        stale = False
        if pid_alive is not None:
            old_pid = lock_owner(path)
            stale = old_pid <= 0 or not pid_alive(old_pid)
        if not stale:
            return False
        try:
            path.unlink()
            handle = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except OSError:
            return False
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        stream.write(f"{pid}\n")
    return True


def release_lock(path: Path | None = None, pid: int | None = None) -> None:
    path = path if path is not None else lock_path()
    pid = pid if pid is not None else os.getpid()
    if lock_owner(path) == pid:
        try:
            path.unlink()
        except OSError:
            pass
