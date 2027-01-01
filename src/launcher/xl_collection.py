"""Collect inactive integrated sessions under the shared save-profile lock."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import partial
import hashlib
import os
from pathlib import Path
import struct
import tempfile

from src.launcher import xl_sessions as sessions, xl_standard as standard
from src.world200 import live_slots as live, persistence, xl_slots as slots


def _receipt_path(session: sessions.Session, mode: int, slot: int, recovered: bool) -> Path:
    stem = slots.stem(mode, slot, 0)[:2]
    return session.directory / f".{stem}.{'recovered' if recovered else 'numbered'}"


@dataclass(frozen=True)
class _Receipt:
    """A numbered copy and a later recovery can coexist. Both are immutable."""

    session: sessions.Session
    mode: int
    slot: int
    turn: sessions.Turn
    recovered: bool

    @property
    def path(self) -> Path:
        return _receipt_path(self.session, self.mode, self.slot, self.recovered)

    def header(self) -> bytes:
        row = struct.pack("<BBBI", self.mode, self.slot, self.recovered, self.turn.generation)
        return b"XLCOPY01" + hashlib.sha256(self.session._header() + row + self.turn.digest).digest()

    def read(self) -> bytes | None:
        if not os.path.lexists(self.path):
            return None
        prefix = self.header()
        data, = sessions._read_files((self.path,), (len(prefix) + 64,))
        if (len(data) != len(prefix) + 64 or not data.startswith(prefix)
                or hashlib.sha256(data[:-32]).digest() != data[-32:]):
            raise ValueError(f"mismatched save receipt at {self.path}")
        return data[-64:-32]

    def write(self, digest: bytes) -> None:
        if self.read() is None:
            data = self.header() + digest
            fd, name = tempfile.mkstemp(prefix=".xl-copy-", dir=self.session.directory)
            path = Path(name)
            created = os.fstat(fd)
            try:
                with os.fdopen(fd, "wb") as stream:
                    live._write(stream, data + hashlib.sha256(data).digest())
                standard._move(path, self.path)
            except BaseException:
                live._remove_created(path, created)
                raise
        if self.read() != digest:
            raise ValueError(f"cannot confirm save receipt at {self.path}")

    def kept(self, digest: bytes) -> bool:
        try:
            if self.mode == slots.STANDARD:
                folder = (standard.recovery_folder(self.session, self.slot, self.turn) if self.recovered
                          else self.session.standard)
                pair = sessions._standard(folder, self.slot)
                return digest == self.turn.digest and pair == (self.turn.binary, self.turn.fac)
            path = (live._recovery_path(self.session.saves, self.slot, digest) if self.recovered
                    else live.slot_path(self.session.saves, self.slot))
            return live._digest(live._managed(path)[0]) == digest
        except (ValueError, OSError):
            return False


def _receipts(session, mode, slot, turn) -> tuple[bool, bool]:
    """Return whether a receipt exists and whether its copy is still present."""
    recorded = kept = False
    for recovered in (False, True):
        receipt = _Receipt(session, mode, slot, turn, recovered)
        digest = receipt.read()
        if digest is not None:
            recorded = True
            kept |= receipt.kept(digest)
    return recorded, kept


def _pending(session, mode, slot, baseline, turn) -> bool:
    if turn and turn.generation:
        return True
    if (turn.digest if turn else None) != baseline.staged:
        raise ValueError("the staged generation changed or disappeared")
    if any(os.path.lexists(_receipt_path(session, mode, slot, recovered)) for recovered in (False, True)):
        raise ValueError("a recorded turn is missing")
    return False


@dataclass
class _Report:
    written: list[Path] = field(default_factory=list)
    recovered: list[tuple[Path, Path]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    def problem(self, mode, slot, reason):
        self.problems.append(f"{'Standard' if mode == slots.STANDARD else 'XL'} row {slot} ({reason})")

    def take(self, session, mode, slot, baseline, turn):
        prior, kept = _receipts(session, mode, slot, turn)
        if kept:
            return

        def remember(recovered, digest):
            _Receipt(session, mode, slot, turn, recovered).write(digest)

        if mode == slots.STANDARD:
            result = standard.publish_locked(session, slot, turn,
                                              lambda output: remember(output.recovered, turn.digest),
                                              preserve_numbered=prior)
            if result.recovered:
                self.recovered.append((session.standard / f"{slot}.dat", result.path))
            else:
                self.written.append(result.path)
            return

        output = live._directory(session.saves, create=True)
        path = live.slot_path(output, slot)
        snapshot = live._unpack(turn.binary, turn.fac)
        try:
            if prior or baseline.destination is None:
                raise persistence.SaveDestinationChanged("protected or already collected row")
            before = live._Fingerprint(next(iter(baseline.destination), None), baseline.staged)
            written, digest = live._publish(path, snapshot, before, turn.saved)
        except persistence.SaveDestinationChanged:
            copy, digest = live._recover(output, slot, snapshot, turn.saved)
            remember(True, digest)
            self.recovered.append((path, copy))
        else:
            remember(False, digest)
            if written:
                self.written.append(path)


def collect_together_locked(inactive: list[sessions.Session], saves: Path, skirmishes: list[Path]):
    """Compare every completed XL turn with both private formats under one lock."""
    reports, jobs = {}, []
    for session in inactive:
        if session.run in reports or session.saves != saves:
            raise ValueError("collection requires distinct runs of one save profile")
        report = reports[session.run] = _Report()
        try:
            rows = session.baselines()
        except (ValueError, OSError) as exc:
            report.problems.append(f"launch record ({exc})")
            continue
        for (mode, slot), baseline in rows.items():
            try:
                selected = sessions.read_slot(session.directory, mode, slot)
                for reason in selected.problems:
                    report.problem(mode, slot, reason)
                turn = selected.current
                if _pending(session, mode, slot, baseline, turn):
                    # Remember the fingerprint, never all sessions' full payloads.
                    jobs.append((mode, slot, -turn.saved, session.run, turn.generation,
                                 turn.digest, session, baseline))
            except (ValueError, OSError) as exc:
                report.problem(mode, slot, exc)
    def publish(mode, slot, stamp, run, generation, digest, session, baseline):
        try:
            turn = sessions.read_slot(session.directory, mode, slot).current
            if turn is None or (-turn.saved, turn.generation, turn.digest) != (stamp, generation, digest):
                raise ValueError("private save changed during collection")
            reports[run].take(session, mode, slot, baseline, turn)
        except (ValueError, OSError) as exc:
            reports[run].problem(mode, slot, exc)

    integrated = []
    for job in sorted(jobs):
        mode, slot, stamp, run = job[:4]
        if mode == slots.STANDARD:
            publish(*job)
        else:
            integrated.append(live.PendingTurn(slot, -stamp, run, partial(publish, *job)))
    legacy = live.collect_locked(skirmishes, saves, integrated=integrated)
    return ({path: live.Collection(tuple(r.written), tuple(r.recovered), tuple(r.problems))
             for path, r in reports.items()}, legacy)


def collect_locked(inactive: list[sessions.Session], saves: Path) -> dict[Path, live.Collection]:
    return collect_together_locked(inactive, saves, [])[0]


def collect(session: sessions.Session) -> live.Collection:
    with live.collection_lock(session.saves):
        return collect_locked([session], session.saves)[session.run]


def settled_locked(session: sessions.Session) -> bool:
    """Immediately before cleanup, require a verified copy of every changed turn."""
    try:
        for (mode, slot), baseline in session.baselines().items():
            selected = sessions.read_slot(session.directory, mode, slot)
            if selected.problems:
                return False
            turn = selected.current
            if _pending(session, mode, slot, baseline, turn) and not _receipts(session, mode, slot, turn)[1]:
                return False
        return True
    except (ValueError, OSError):
        return False
