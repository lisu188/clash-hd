"""Private folders of 200×200 games and the saves that are still inside them.

Every prepared game gets its own folder. The launcher collects finished saves
when the game exits. A killed launcher or a power cut can prevent that, so each
later start looks through the earlier folders again.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import stat
import tempfile

import core
from src.world200 import candidate, live_slots, publication

RECORD = "launcher-session.json"
SCHEMA = "clash_hd_world200_session_v1"
STATES = ("preparing", "prepared", "started")
_KEYS = {"schema": str, "folder": str, "seed": int, "play": bool, "state": str,
         "launcher_pid": int, "launcher_started": float}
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
                        launcher_pid=pid, launcher_started=float(core.process_started(pid) or 0)))


def update(folder: Path, *, state: str) -> None:
    record = read(folder)
    if record is None or state not in STATES:
        raise ValueError(f"The launcher record of {folder} is missing.")
    _write(folder, {**record, "state": state})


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
    run: Path
    record: dict | None
    saved: int

    def busy(self) -> bool:
        """The game runs, or another open launcher still looks after this folder."""
        if in_use(self.run / candidate.FILENAME):
            return True
        return (self.record is not None and self.record["launcher_pid"] != os.getpid()
                and core.same_process(self.record["launcher_pid"], self.record["launcher_started"]))


def _folders(parent: Path, name: re.Pattern) -> list[Path]:
    return [path for path in parent.iterdir()
            if name.fullmatch(path.name) and _ordinary(path.lstat(), stat.S_ISDIR)]


def earlier(output: Path) -> list[Earlier]:
    """Session folders with launcher fingerprints, the most recent save first."""
    root = publication.checked_directory(output / "sessions")
    found = []
    for folder in _folders(root, _FOLDER) if root.is_dir() else ():
        try:
            runs = _folders(folder, _RUN)
            if len(runs) != 1 or not (runs[0] / "world200" / live_slots._BASELINE).is_file():
                continue
            dates = [path.lstat().st_mtime_ns for path in (runs[0] / "world200").glob("*.ok")]
            found.append(Earlier(folder, runs[0], read(folder), max(dates, default=0)))
        except OSError:
            continue
    return sorted(found, key=lambda item: item.saved, reverse=True)


@dataclass
class Sweep:
    """What a launcher start found in the folders of earlier games."""

    written: list[Path] = field(default_factory=list)
    recovered: list[Path] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    running: int = 0

    def sentence(self) -> str:
        parts = []
        kept = len(self.written) + len(self.recovered)
        if kept:
            parts.append(f"Kept {kept} {'save' if kept == 1 else 'saves'} from an earlier 200 × 200 game.")
        if self.problems:
            parts.append("A save from an earlier 200 × 200 game could not be kept. See Diagnostics.")
        return " ".join(parts)


def collect(output: Path, saves: Path, *, progress=lambda message: None) -> Sweep:
    """Collect finished saves of games that no longer run.

    The most recent save gets its numbered file. An older save for the same
    number is then a conflict and becomes a separate file, never a replacement.
    """
    result = Sweep()
    for item in earlier(output):
        if item.busy():
            result.running += 1
            continue
        slots = item.run / "world200"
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
    return result
