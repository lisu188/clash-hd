"""Own one private Standard/XL run and collect only when its game has exited."""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile

import core
import large_world_assets as assets
import skirmish_sessions as skirmishes
from src.launcher import xl_collection, xl_sessions
from src.world200 import live_slots as live, publication


ROOT = "xl-sessions"
EXE = "clash95_xl.exe"
MANIFEST = "xl-manifest.json"
RECORD = "xl-run.json"
SCHEMA = "clash_hd_xl_run_v1"
_STATIC = (EXE, MANIFEST, core.WRAPPER_DLL_NAME, core.DXCFG_NAME)
_RUN = re.compile(r"(play|prepare)-[a-z0-9_]{8}")
_SLOT = re.compile(r"s[0-9][01]\.dat|x[0-9][01]\.bin|[sx][0-9][01]\.(?:fac|ok)"
                   r"|\.[sx][0-9]\.(?:numbered|recovered)")


def check_output(candidates: Path, game: Path, saves: Path, *, play: bool) -> Path:
    root = publication.checked_directory(candidates / ROOT)
    xl_sessions.Session(root, game, saves).check_directories(creating=True)
    prefix = "play-" if play else "prepare-"
    xl_sessions.check_executable_path(root / (prefix + "0" * 8) / EXE)
    return root


def new(candidates: Path, game: Path, saves: Path, *, play: bool) -> xl_sessions.Session:
    root = check_output(candidates, game, saves, play=play)
    prefix = "play-" if play else "prepare-"
    root.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix=prefix, dir=root))
    session = xl_sessions.Session(run, game, saves)
    session.check_directories()
    return session


def _process(pid: int) -> list:
    return [pid, float(core.process_started(pid) or 0)]


def _alive(identity: list) -> bool:
    pid, started = identity
    return bool(pid) and (core.same_process(pid, started) if started else core.pid_alive(pid))


def _identity(session: xl_sessions.Session) -> str:
    run = publication.checked_directory(session.run)
    if run.parent.name != ROOT or not _RUN.fullmatch(run.name):
        raise ValueError(f"unrecognized integrated game directory at {run}")
    return hashlib.sha256(session._header()).hexdigest()


def _digest(path: Path) -> str:
    before = live._identity(path.lstat())
    digest = assets.measure(path.parent, path.name).sha256
    if live._identity(path.lstat()) != before:
        raise ValueError(f"file changed while verifying {path}")
    return digest


def _encode(record: dict) -> bytes:
    raw = json.dumps(record, sort_keys=True, allow_nan=False).encode("ascii")
    return json.dumps(dict(record, sha256=hashlib.sha256(raw).hexdigest()),
                      sort_keys=True, indent=1).encode("ascii") + b"\n"


def register(session: xl_sessions.Session) -> None:
    """Only a complete deployment with a checked staging record can become a run."""
    identity = _identity(session)
    session.baselines()
    data = dict(schema=SCHEMA, identity=identity, launcher=_process(os.getpid()), game=_process(0), pending=True,
                initial=_digest(session.directory / xl_sessions._INITIAL),
                files={name: _digest(session.run / name) for name in _STATIC})
    with (session.run / RECORD).open("xb") as stream:
        live._write(stream, _encode(data))


def read(session: xl_sessions.Session) -> dict:
    identity = _identity(session)
    path = session.run / RECORD
    data, = xl_sessions._read_files((path,), (4096,))
    record = json.loads(data.decode("ascii"))
    # Earlier records predate pending. Keep those already played turns recoverable.
    if (type(record) is not dict or type(record.get("pending", False)) is not bool
            or set(record) - {"pending"} != {"schema", "identity", "launcher", "game", "initial", "files", "sha256"}
            or record["schema"] != SCHEMA or record["identity"] != identity
            or type(record["files"]) is not dict or set(record["files"]) != set(_STATIC)):
        raise ValueError(f"unrecognized launcher record at {path}")
    for who in ("launcher", "game"):
        process = record[who]
        if (type(process) is not list or len(process) != 2 or type(process[0]) is not int
                or not 0 <= process[0] <= 0xffffffff or type(process[1]) is not float
                or not math.isfinite(process[1]) or process[1] < 0):
            raise ValueError(f"invalid process record at {path}")
    del record["sha256"]
    if data != _encode(record) or record["initial"] != _digest(session.directory / xl_sessions._INITIAL):
        raise ValueError(f"changed launcher or staging record at {path}")
    return record


def _update(session: xl_sessions.Session, **fields) -> None:
    if not session.run.name.startswith("play-"):
        raise ValueError("a prepared copy is outside automatic collection")
    record = read(session)
    if record["launcher"][0] != os.getpid():
        raise ValueError("this launcher does not own the integrated game")
    fd, name = tempfile.mkstemp(prefix=".xl-run-", dir=session.run)
    created = os.fstat(fd)
    try:
        with os.fdopen(fd, "wb") as stream:
            live._write(stream, _encode(record | fields))
        if read(session) != record:
            raise ValueError("launcher record changed before update")
        os.replace(name, session.run / RECORD)
    except BaseException:
        live._remove_created(Path(name), created)
        raise


def release(session: xl_sessions.Session) -> None:
    """Make this play folder eligible for collection only after final verification."""
    with live.collection_lock(session.saves):
        if not read(session).get("pending"):
            raise ValueError("the XL deployment was already released")
        _update(session, pending=False)


def attach(session: xl_sessions.Session, pid: int) -> None:
    """Record the child immediately after the user-initiated launch."""
    if type(pid) is not int or not 1 <= pid <= 0xffffffff:
        raise ValueError("invalid game process number")
    with live.collection_lock(session.saves):
        if read(session).get("pending"):
            raise ValueError("the XL deployment has not passed final verification")
        _update(session, game=_process(pid))


def _busy(session: xl_sessions.Session, record: dict) -> bool:
    return core.in_use(session.run / EXE) or _alive(record["game"]) or _alive(record["launcher"])


def _remove(session: xl_sessions.Session, record: dict) -> bool:
    """Require a known run, unmodified program files and verified copies of every save."""
    if (not session.run.name.startswith("play-") or read(session) != record or _busy(session, record)
            or set(p.name for p in session.run.iterdir()) != {*_STATIC, "slots", RECORD}):
        return False
    paths = list(session.directory.iterdir())
    if any(p.name != xl_sessions._INITIAL and not _SLOT.fullmatch(p.name) for p in paths):
        return False
    files = [session.run / name for name in _STATIC] + paths
    identities = {p: live._identity(p.lstat()) for p in [*files, session.run / RECORD]}
    if any(_digest(session.run / name) != record["files"][name] for name in _STATIC):
        return False
    if not xl_collection.settled_locked(session) or _busy(session, record):
        return False
    for path in files:
        if live._identity(path.lstat()) != identities[path]:
            return False
        path.unlink()
    session.directory.rmdir()
    owner = session.run / RECORD
    if live._identity(owner.lstat()) != identities[owner]:
        return False
    owner.unlink()
    session.run.rmdir()
    return True


def collect(candidates: Path, game: Path, saves: Path, *, options: Path | None = None,
            finished: xl_sessions.Session | None = None, progress=lambda message: None) -> skirmishes.Sweep:
    """Recover inactive games and direct-start skirmishes before the next staging."""
    root = check_output(candidates, game, saves, play=True)
    with live.collection_lock(saves):
        if finished is not None:
            if finished != xl_sessions.Session(root / finished.run.name, game, saves):
                raise ValueError("the finished game belongs to another installation or profile")
            record = read(finished)
            if record.get("pending"):
                raise ValueError("the XL deployment has not passed final verification")
            if core.in_use(finished.run / EXE) or _alive(record["game"]):
                raise ValueError("wait for the integrated game to exit before collecting its saves")
            _update(finished, launcher=_process(0))
        inactive, busy, problems = {}, 0, []
        for run in root.iterdir() if root.is_dir() else ():
            if not (_RUN.fullmatch(run.name) and run.name.startswith("play-")):
                continue
            session = xl_sessions.Session(run, game, saves)
            try:
                record = read(session)
                if _busy(session, record):
                    busy += 1
                elif record.get("pending"):
                    progress(f"Kept an unverified, unstarted game for inspection at {run}.")
                else:
                    inactive[session] = record
            except (OSError, ValueError, RecursionError) as exc:
                problems.append(f"Kept {run}. {exc}")
        report = skirmishes._collect_locked(candidates / "world200", saves, options, progress,
                                             integrated=list(inactive))
        report.running += busy
        for session, record in inactive.items():
            if report.integrated[session.run].problems:
                continue
            try:
                if _remove(session, record):
                    report.removed += 1
                    progress(f"Removed the finished play folder {session.run}.")
                else:
                    progress(f"Kept the play folder for inspection at {session.run}.")
            except (OSError, ValueError, RecursionError) as exc:
                problems.append(f"Kept {session.run}. {exc}")
        report.problems.extend(problems)
        for message in problems:
            progress(message)
        return report
