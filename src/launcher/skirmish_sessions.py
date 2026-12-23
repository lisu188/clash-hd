"""Private folders of 200×200 games and the saves that are still inside them.

Every prepared game gets its own folder. The launcher collects finished saves
when the game exits and then removes the folder. A killed launcher or a power
cut can prevent that, so each later start looks through the earlier folders
again. Folders without the launcher's record are never removed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile

import core
import large_world_assets as assets
from src.world200 import candidate, live_slots, publication

RECORD = "launcher-session.json"
SCHEMA = "clash_hd_world200_session_v1"
STATES = ("preparing", "prepared", "started", "removing")
OPTIONS = "options.cfg"
_KEYS = {"schema": str, "folder": str, "seed": int, "play": bool, "state": str,
         "launcher_pid": int, "launcher_started": float, "options_size": int, "options_sha256": str}
# Everything that the launcher or the game itself writes into a play folder.
_DIRECTORIES = {"save", "gfx", "gfx/cache", "data", "avi", "strateg", "world200"}
_FILES = {name.lower() for name in (*assets.ARCHIVES, *assets.PRIVATE, candidate.FILENAME, candidate.MANIFEST,
                                    core.WRAPPER_DLL_NAME, core.DXCFG_NAME)}
_WRITTEN = re.compile(r"gfx/cache/[a-z0-9]{7,8}\.s32|world200/(?:[0-9]|10)\.(?:bin|fac|ok)"
                      r"|world200/\.world200\.session(?:\.[a-z0-9_]{8})?")
_FOLDER = re.compile(r"seed-[0-9]{1,10}-[a-z0-9_]{8}")
_RUN = re.compile(r"[0-9a-f]{12}")


def in_use(exe: Path) -> bool:
    """Whether the game in a private folder still runs.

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


def _write(folder: Path, record: dict) -> None:
    fd, name = tempfile.mkstemp(prefix=RECORD + ".", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="ascii", newline="\n") as stream:
            json.dump(record, stream, indent=1)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, folder / RECORD)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def create(folder: Path, *, seed: int, play: bool) -> None:
    """Mark a new folder as the launcher's own before anything else is in it."""
    pid = os.getpid()
    _write(folder, dict(schema=SCHEMA, folder=folder.name, seed=seed, play=play, state=STATES[0],
                        launcher_pid=pid, launcher_started=float(core.process_started(pid) or 0),
                        options_size=0, options_sha256=""))


def update(folder: Path, *, state: str, **values) -> None:
    record = read(folder)
    if record is None or state not in STATES or not set(values) <= set(_KEYS):
        raise ValueError(f"The launcher record of {folder} is missing.")
    _write(folder, {**record, **values, "state": state})


def read(folder: Path) -> dict | None:
    """The launcher's record, or None for a folder that is not its own."""
    path = folder / RECORD
    try:
        info = path.lstat()
        if not _ordinary(info, stat.S_ISREG) or info.st_nlink != 1 or info.st_size > 4096:
            return None
        record = json.loads(path.read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None
    if (type(record) is not dict or set(record) != set(_KEYS)
            or any(type(record[key]) is not kind for key, kind in _KEYS.items())
            or record["schema"] != SCHEMA or record["folder"] != folder.name or record["state"] not in STATES):
        return None
    return record


def _ordinary(info: os.stat_result, kind) -> bool:
    return kind(info.st_mode) and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


@dataclass(frozen=True)
class Earlier:
    folder: Path
    run: Path | None
    record: dict | None
    saved: int = 0

    def busy(self) -> bool:
        """The game runs, or another open launcher still looks after this folder."""
        if self.run is not None and in_use(self.run / candidate.FILENAME):
            return True
        return (self.record is not None and self.record["launcher_pid"] != os.getpid()
                and core.same_process(self.record["launcher_pid"], self.record["launcher_started"]))


def _folders(parent: Path, name: re.Pattern) -> list[Path]:
    return [path for path in parent.iterdir()
            if name.fullmatch(path.name) and _ordinary(path.lstat(), stat.S_ISDIR)]


def earlier(output: Path) -> list[Earlier]:
    """Folders with the launcher's record or fingerprints, the most recent save first."""
    root = publication.checked_directory(output / "sessions")
    found = []
    for folder in _folders(root, _FOLDER) if root.is_dir() else ():
        try:
            runs, record = _folders(folder, _RUN), read(folder)
            if len(runs) > 1 or record is None and not (
                    runs and (runs[0] / "world200" / live_slots._BASELINE).is_file()):
                continue
            run = runs[0] if runs else None
            dates = [path.lstat().st_mtime_ns for path in (run / "world200").glob("*.ok")] if run else []
            found.append(Earlier(folder, run, record, max(dates, default=0)))
        except OSError:
            continue
    return sorted(found, key=lambda item: item.saved, reverse=True)


def keep_options(item: Earlier, kept: Path) -> bool:
    """Remember options that the player changed in this game for the next 200×200 game."""
    record = item.record
    if item.run is None or record is None or record["state"] != "started":
        return False
    source = item.run / OPTIONS
    try:
        info = source.lstat()
        if not _ordinary(info, stat.S_ISREG) or not 0 < info.st_size == record["options_size"]:
            return False
        data = source.read_bytes()
        if hashlib.sha256(data).hexdigest() == record["options_sha256"]:
            return False
        if kept.exists() and kept.lstat().st_mtime_ns >= info.st_mtime_ns:
            return False
        kept.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=kept.name + ".", dir=kept.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
            os.utime(name, ns=(info.st_mtime_ns, info.st_mtime_ns))
            os.replace(name, kept)
        except BaseException:
            Path(name).unlink(missing_ok=True)
            raise
    except OSError:
        return False
    return True


def _contents(folder: Path) -> tuple[list[Path], list[Path]] | None:
    """Files and folders inside, or None if anything is unknown or a link."""
    files, folders, pending = [], [], [folder]
    while pending:
        for path in pending.pop().iterdir():
            info, inside = path.lstat(), path.relative_to(folder).as_posix().lower()
            run, _, name = inside.partition("/")
            if _ordinary(info, stat.S_ISDIR) and _RUN.fullmatch(run) and (not name or name in _DIRECTORIES):
                folders.append(path)
                pending.append(path)
            elif _ordinary(info, stat.S_ISREG) and (
                    not name and re.fullmatch(re.escape(RECORD) + r"(?:\.[a-z0-9_]{8})?", run)
                    or _RUN.fullmatch(run) and (name in _FILES or _WRITTEN.fullmatch(name))):
                files.append(path)
            else:
                return None
    return files, folders


def _finished(item: Earlier, saves: Path) -> bool:
    """Every save of this folder is in the save folder, or it never had any."""
    slots = item.run and item.run / "world200"
    if not slots or not slots.is_dir() or not any(slots.iterdir()):
        return True
    return saves.is_dir() and live_slots.settled(slots, saves)


def remove(item: Earlier, saves: Path) -> bool:
    """Delete the play folder of a finished game. False if anything speaks against it.

    Needs the launcher's record, a game that ended, verified saves and only
    known files. Folders from "Prepare only" stay. The shared archives keep
    their write protection because only this folder's names are removed.
    """
    record = read(item.folder)
    try:
        if record is None or not record["play"] or item.busy():
            return False
        if record["state"] != "removing" and not _finished(item, saves):
            return False
        contents = _contents(item.folder)
        if contents is None:
            return False
        update(item.folder, state="removing")
        files, folders = contents
        for path in files:
            if path.name != RECORD:
                core.unlink_name(path)
        for path in reversed(folders):
            path.rmdir()
        (item.folder / RECORD).unlink()
        item.folder.rmdir()
    except (OSError, ValueError):
        # The record stays until the end. The next start continues here.
        return False
    return True


@dataclass
class Sweep:
    """What a launcher start found in the folders of earlier games."""

    written: list[Path] = field(default_factory=list)
    recovered: list[Path] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    running: int = 0
    removed: int = 0

    def sentence(self) -> str:
        parts = []
        kept = len(self.written) + len(self.recovered)
        if kept:
            parts.append(f"Kept {kept} {'save' if kept == 1 else 'saves'} from an earlier 200 × 200 game.")
        if self.problems:
            parts.append("A save from an earlier 200 × 200 game could not be kept. See Diagnostics.")
        return " ".join(parts)


def collect(output: Path, saves: Path, *, options: Path | None = None,
            progress=lambda message: None) -> Sweep:
    """Collect finished saves of games that no longer run, then remove their folders.

    The most recent save gets its numbered file. An older save for the same
    number is then a conflict and becomes a separate file, never a replacement.
    """
    result = Sweep()
    for item in earlier(output):
        if item.busy():
            result.running += 1
            continue
        slots = item.run and item.run / "world200"
        if slots and slots.is_dir() and any(slots.iterdir()) and (item.record or {}).get("state") != "removing":
            try:
                got = live_slots.collect(slots, saves, require_baseline=True)
            except (ValueError, OSError) as exc:
                # An interrupted preparation or a game that saves to another folder.
                progress(f"No saves taken from {item.folder}. {exc}")
                continue
            result.written.extend(got.written)
            result.recovered.extend(copy for _, copy in got.recovered)
            result.problems.extend(f"{problem} in {slots}" for problem in got.problems)
            for line in got.lines():
                progress(line)
        if options is not None and keep_options(item, options):
            progress("Kept the options of that game for the next one.")
        if remove(item, saves):
            result.removed += 1
            progress(f"Removed the finished play folder {item.folder}.")
    return result
