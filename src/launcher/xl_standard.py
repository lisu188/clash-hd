"""Publish a Standard save pair after an integrated game has exited.

The collector holds the shared profile lock. A slot-specific N.tmp directory
also excludes the optional Standard save repair. A matching owner record is
necessary to resume our own interrupted moves. No other temporary directory
belongs to this adapter.
"""

from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import tempfile

from src.launcher import xl_sessions as sessions
from src.world200 import live_slots as live, persistence, publication, xl_slots as slots


@dataclass(frozen=True)
class Published:
    path: Path
    recovered: bool


def _paths(folder: Path, stem: str) -> tuple[Path, Path]:
    return folder / f"{stem}.dat", folder / f"{stem}.fac"


def _read(path: Path, limit: int) -> bytes:
    data, = sessions._read_files((path,), (limit,))
    return data


def _digest(path: Path) -> bytes:
    size = slots.DAT_BYTES if path.suffix == ".dat" else persistence.MAX_FAC_BYTES
    return hashlib.sha256(_read(path, size)).digest()


def _move(source: Path, target: Path) -> None:
    if os.name == "nt":
        source.rename(target)  # MoveFile refuses an occupied target.
        return
    # POSIX rename can silently replace a concurrent writer's destination.
    # Use Linux's no-replace operation on a Wine installation.
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    if not hasattr(libc, "renameat2"):
        raise OSError("Standard saves need no-replace renames on this system")
    if libc.renameat2(-100, os.fsencode(source), -100, os.fsencode(target), 1):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(target))


def _install(folder: Path, stem: str, turn: sessions.Turn, proof: bytes | None = None) -> None:
    """Claim N.tmp or a recovery name only after writing and verifying all files."""
    pieces = {stem + ".dat": turn.binary, stem + ".fac": turn.fac}
    if proof:
        pieces[".xl-pair"] = proof
    live._reserve(folder.parent, sum(map(len, pieces.values())))
    pending = Path(tempfile.mkdtemp(prefix=".xl-prepare-", dir=folder.parent))
    identity = pending.lstat()
    written = []
    try:
        for name, data in pieces.items():
            path = pending / name
            with path.open("xb") as stream:
                written.append((path, os.fstat(stream.fileno())))
                live._write(stream, data)
            if _read(path, len(data)) != data:
                raise ValueError(f"staged save differs at {path}")
            os.utime(path, ns=(turn.saved, turn.saved))
        _move(pending, folder)
    except BaseException:
        with suppress(ValueError, OSError):
            publication._plain(pending)
            if os.path.samestat(pending.lstat(), identity):
                for path, created in written:
                    if os.path.samestat(path.lstat(), created):
                        path.unlink()
                pending.rmdir()
        raise


def recovery_folder(session: sessions.Session, slot: int, turn: sessions.Turn) -> Path:
    return session.saves.parent / "standard" / f"recovered-slot-{slot}-{turn.digest.hex()}"


def _recover(session: sessions.Session, slot: int, turn: sessions.Turn) -> Published:
    """Make both files visible together, without touching the numbered pair."""
    folder = recovery_folder(session, slot, turn)
    publication._plain(folder)
    if not os.path.lexists(folder):
        folder.parent.mkdir(parents=True, exist_ok=True)
        _install(folder, str(slot), turn)
    if sessions._standard(folder, slot) != (turn.binary, turn.fac):
        raise ValueError(f"another file occupies {folder}")
    return Published(folder / f"{slot}.dat", True)


class _Transaction:
    """The valid states are exactly the prefixes of this ordered move list."""

    def __init__(self, session, slot, turn, previous):
        self.folder = session.standard / f"{slot}.tmp"
        self.owner = self.folder / ".xl-pair"
        self.numbered = _paths(session.standard, str(slot))
        self.new = _paths(self.folder, "new")
        self.old = _paths(self.folder, "old")
        self.turn = turn
        self.proof = b"XLPAIR01" + hashlib.sha256(
            session._header() + bytes([slot]) + turn.generation.to_bytes(4, "little")
            + b"".join(previous) + turn.digest).digest()
        # Park DAT before touching FAC. Restore visibility only after FAC is installed.
        backups = list(zip(self.numbered, self.old)) if previous else []
        self.moves = backups + [(self.new[1], self.numbered[1]), (self.new[0], self.numbered[0])]
        start = dict(zip(self.numbered, previous))
        start.update(zip(self.new, sessions._digests(turn.binary, turn.fac)))
        self.states = [start]
        for source, target in self.moves:
            state = self.states[-1].copy()
            state[target] = state.pop(source)
            self.states.append(state)

    def owned(self) -> bool:
        try:
            publication._plain(self.folder)
            return _read(self.owner, len(self.proof)) == self.proof
        except (ValueError, OSError):
            return False

    def start(self) -> None:
        _install(self.folder, "new", self.turn, self.proof)

    def _state(self) -> dict[Path, bytes]:
        if not self.owned():
            raise ValueError(f"cannot verify the Standard save transaction at {self.folder}")
        inside = set(self.folder.iterdir()) - {self.owner}
        if inside.difference(self.old, self.new):
            raise ValueError(f"unexpected files in {self.folder}")
        return {p: _digest(p) for p in (*inside, *self.numbered) if os.path.lexists(p)}

    def _discard(self, expected: dict[Path, bytes]) -> None:
        # Release N.tmp in one move. A crash while deleting redundant backups
        # must not leave the user's slot locked by a directory without an owner.
        if self._state() != expected:
            raise ValueError(f"the Standard save transaction changed at {self.folder}")
        retired = self.folder.with_name(".xl-done-" + os.urandom(16).hex())
        _move(self.folder, retired)
        for path, digest in expected.items():
            if path.parent == self.folder:
                backup = retired / path.name
                if _digest(backup) != digest:
                    raise ValueError(f"changed backup at {backup}")
                backup.unlink()
        owner = retired / self.owner.name
        if _read(owner, len(self.proof)) == self.proof:
            owner.unlink()
            retired.rmdir()

    def _restore(self) -> None:
        step = self.states.index(self._state())
        while step:
            source, target = self.moves[step - 1]
            _move(target, source)
            step -= 1
            if self._state() != self.states[step]:
                raise ValueError("Standard files changed during rollback")
        self._discard(self.states[0])

    def finish(self, record) -> Published | None:
        """Return None if a different writer won before the first move."""
        result = Published(self.numbered[0], False)
        current = self._state()
        final = self.states[-1]
        if current == final:
            # An earlier collector may have exited after installing both files.
            # Require all original backups before recording and releasing the slot.
            record(result)
            self._discard(current)
            return result
        if current not in self.states:
            if (not set(self.old).intersection(current)
                    and all(current.get(p) == self.states[0][p] for p in self.new)):
                # Another writer changed the numbered files before our first move.
                self._discard(current)
                return None
            raise ValueError(f"the Standard save transaction changed at {self.folder}")
        try:
            step = self.states.index(current)
            for source, target in self.moves[step:]:
                _move(source, target)
                step += 1
                if self._state() != self.states[step]:
                    # Preserve a writer who changed an original at the rename.
                    if source in self.numbered and not os.path.lexists(source):
                        _move(target, source)
                    raise ValueError("Standard files changed during publication")
            record(result)
        except (ValueError, OSError):
            try:
                self._restore()
            except (ValueError, OSError) as exc:
                raise ValueError(f"keep the interrupted Standard save at {self.folder} ({exc})") from exc
            raise
        self._discard(final)
        return result


def publish_locked(session: sessions.Session, slot: int, turn: sessions.Turn, record, *,
                   preserve_numbered: bool = False) -> Published:
    """Install a verified turn, retaining both backups until record(result) succeeds."""
    slots.encode_marker(slots.STANDARD, slot, turn.generation, turn.binary, turn.fac)
    before = session.baselines()[(slots.STANDARD, slot)]
    if not turn.generation or sessions.read_slot(session.directory, slots.STANDARD, slot).current != turn:
        raise ValueError("the completed Standard turn changed")
    if before.destination is not None:
        transaction = _Transaction(session, slot, turn, before.destination)
        ready = transaction.owned()
        # A previous receipt protects the numbered path even if it is empty
        # again. Always finish an owned transaction interrupted after receipt.
        if not ready and not preserve_numbered:
            try:
                current = sessions._standard(session.standard, slot)
            except (ValueError, OSError):
                pass  # Preserve an unreadable or busy destination.
            else:
                if current == (turn.binary, turn.fac):
                    result = Published(transaction.numbered[0], False)
                    record(result)
                    return result
                if sessions._digests(*(current or ())) == before.destination:
                    session.standard.mkdir(exist_ok=True)
                    with suppress(FileExistsError):  # A competing N.tmp appeared.
                        transaction.start()
                        ready = True
        if ready:
            result = transaction.finish(record)
            if result is not None:
                return result
    result = _recover(session, slot, turn)
    record(result)
    return result
