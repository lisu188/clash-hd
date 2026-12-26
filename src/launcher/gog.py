"""Recognize the supported GOG installation locally, without Galaxy or a network.

These compatibility checks identify files. They cannot establish account ownership.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

GAME_ID = "2056790662"
MANIFEST = f"goggame-{GAME_ID}.info"
REQUIRED = ("GFX3.RES", "IS.RES", "minimum.res", "normal.res")
FRAME_SHA256 = "31489538e8b98d180b434151db8260d00edf5ce9dd98e9f80e1d4e0607e3f525"
MAX_INFO_BYTES = 1024 * 1024


class InstallationError(ValueError):
    """The selected folder is missing a required part of the installation."""


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _manifest(root: Path) -> None:
    try:
        with (root / MANIFEST).open("rb") as stream:
            raw = stream.read(MAX_INFO_BYTES + 1)
        if len(raw) > MAX_INFO_BYTES:
            raise ValueError("Unexpected manifest size")
        data = json.loads(raw.decode("utf-8-sig"))
    except (OSError, ValueError, RecursionError) as exc:
        raise InstallationError(f"Select the GOG Clash folder containing {MANIFEST}.") from exc
    if (not isinstance(data, dict) or data.get("gameId") != GAME_ID
            or data.get("rootGameId", GAME_ID) != GAME_ID):
        raise InstallationError("The GOG manifest does not identify Clash. Verify your installation.")
    # Never use a command, working directory or executable path from JSON.


def check_data(root: Path) -> None:
    """Require the GOG marker and the local archives used by the HD renderer."""
    _manifest(root)
    for name in REQUIRED:
        path = root / "DATA" / name
        try:
            if not path.is_file() or path.stat().st_size == 0:
                raise InstallationError(f"Missing DATA/{name}. Verify the GOG installation.")
            if name == "GFX3.RES" and _digest(path) != FRAME_SHA256:
                raise InstallationError("Unrecognized DATA/GFX3.RES. Verify the GOG installation.")
        except OSError as exc:
            raise InstallationError(f"Cannot read DATA/{name}. Verify the GOG installation.") from exc


def require_original(path: Path, expected_sha: str) -> None:
    """Check the input again immediately before preparation and launch."""
    try:
        if path.name.casefold() != "clash95.exe" or not path.is_file() or _digest(path) != expected_sha:
            raise InstallationError("Select the original GOG clash95.exe. Expected SHA-256 " + expected_sha)
    except OSError as exc:
        raise InstallationError("Cannot read the original GOG clash95.exe.") from exc
    check_data(path.parent)


def _registry_folders():
    """Only the machine-wide installation directory for this exact GOG game."""
    import winreg

    key = rf"SOFTWARE\GOG.com\Games\{GAME_ID}"
    for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0,
                                winreg.KEY_QUERY_VALUE | view) as game:
                folder, kind = winreg.QueryValueEx(game, "path")
            if kind == winreg.REG_SZ and isinstance(folder, str):
                yield Path(folder)
        except OSError:
            continue


def _local_folder(folder: Path) -> bool:
    """Never follow a network share, mapped drive or junction during discovery."""
    import ctypes
    import stat

    if (not folder.is_absolute() or len(folder.drive) != 2 or ".." in folder.parts
            or ctypes.windll.kernel32.GetDriveTypeW(folder.anchor) != 3):
        return False
    for part in (*reversed(folder.parents), folder):
        if part.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return False
    for name in ("clash95.exe", MANIFEST, "ddraw.dll", "DATA", *("DATA/" + item for item in REQUIRED)):
        if (folder / name).lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return False
    return True


def find_installation(default: Path, expected_sha: str) -> Path | None:
    """Suggest a verified local copy on first GUI startup. Never write or launch."""
    import sys

    if sys.platform != "win32":
        return None
    choices = (default, *_registry_folders(), Path("C:/GOG Games/Clash"),
               Path("C:/Program Files (x86)/GOG Galaxy/Games/Clash"))
    for folder in dict.fromkeys(choices):
        try:
            if _local_folder(folder) and (folder / "ddraw.dll").is_file():
                require_original(folder / "clash95.exe", expected_sha)
                return folder
        except (OSError, ValueError):
            continue
    return None
