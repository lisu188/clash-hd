"""Translate one private World200 work directory to and from HD-only saves.

The launcher stages trusted, validated snapshots in a fresh directory before
starting the game, then collects completed slots after it exits. Native files
are scratch for one session. Only .chdsav files are retained as user saves.
The marker is written last by the producer and checked before any publication.
"""

from __future__ import annotations

from contextlib import contextmanager
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
import errno
from functools import partial
import hashlib
import os
from pathlib import Path
import shutil
import stat
import struct
import tempfile
import time

from .generator import GENERATOR_REVISION, XL_GENERATOR_REVISION
from .model import WorldBuffers, WorldLayout, integer
from .native_routes import ARMIES, LEGACY_QUEUE, ROUTE_BYTES, TILE
from .native_start import (LABEL_BYTES, LAYOUT_TAGS, MARKER, PLANES, SEED_OFFSET, SLOT_BYTES,
                           SLOT_COUNT, TAG_BYTES, transpose_cells)
from .persistence import (ARMY_BASE, ARMY_STRIDE, MAX_FAC_BYTES, MAX_FILE_BYTES,
                          MAX_HEADER_BYTES, ROUTE_ENTRY, SaveDestinationChanged,
                          SaveSnapshot, XL_PRIVATE_PARTICIPANTS_OFFSET, XL_PRIVATE_TAG,
                          XL_PRIVATE_TAG_OFFSET, decode_save, encode_save, native_route_summary,
                          save_atomic, validate_snapshot)

MARGIN = 64 * 1024**2
_RETAIL_SAVE = Path(r"C:\Clash\save") if os.name == "nt" else None
_BASELINE = ".world200.session"
_MAGIC = b"W200SL01"
_RECEIPT = b"W200SL02"
_NUMBERED = 4
_RECOVERED = 8
RESUME_SLOT = SLOT_COUNT - 1
_LOCK_TIMEOUT = 30
_ROW = struct.Struct("<B32s32s")  # presence bits, destination hash, staged hash
_BASELINE_SIZE = len(_MAGIC) + 32 + SLOT_COUNT * _ROW.size + 32


@dataclass(frozen=True)
class _Fingerprint:
    destination: bytes | None
    staged: bytes | None
    kept: int = 0  # Receipt for a collected turn. Staged inputs need no receipt.


@dataclass(frozen=True)
class Collection:
    """What became of the finished saves in one private session folder."""

    written: tuple[Path, ...] = ()
    # The protected numbered file and the separate new turn.
    recovered: tuple[tuple[Path, Path], ...] = ()
    problems: tuple[str, ...] = ()

    def lines(self) -> tuple[str, ...]:
        return (*(f"HD save written to {path}" for path in self.written),
                *(f"{path.name} was left alone. "
                  f"This game was saved separately as {copy}" for path, copy in self.recovered),
                *(f"Could not keep the save in {problem}" for problem in self.problems))


def slot_path(save_directory: Path, slot: int) -> Path:
    integer(slot, 0, SLOT_COUNT - 1, "World200 slot")
    return Path(save_directory) / f"{slot}.chdsav"


def _transpose_visibility(data: bytes) -> bytes:
    """Transpose all five bit planes. The inverse uses the same permutation."""
    if len(data) != 25000:
        raise ValueError("invalid World200 visibility length")
    output = bytearray(len(data))
    for base in range(0, len(data), 5000):
        for x in range(200):
            mask = 1 << (x & 7)
            dest = base + (x >> 3)
            row = base + 25 * x
            for n in range(25):
                bits = data[row + n]
                while bits:
                    bit = bits & -bits
                    y = n * 8 + bit.bit_length() - 1
                    output[dest + 25 * y] |= mask
                    bits ^= bit
    return bytes(output)


def _for_game(snapshot: SaveSnapshot) -> SaveSnapshot:
    """Upgrade reference move orders without inventing extra destinations."""
    validate_snapshot(snapshot)
    if snapshot.native_routes is not None:
        return snapshot
    native = bytearray(snapshot.native_state)
    book = bytearray(ROUTE_BYTES)
    # Legacy generations are per-army. Live orders need distinct nonzero
    # generations under one counter. Avoid importing an exhausted per-army
    # generation as a global lock on further orders.
    used = set()
    reserved = {route["army_generation"] for route in snapshot.routes}
    next_id = 1
    for route in sorted(snapshot.routes, key=lambda r: r["army_id"]):
        slot = route["army_id"]
        army = ARMY_BASE + slot * ARMY_STRIDE
        generation = route["army_generation"]
        if generation in (0, 0xffffffff) or generation in used:
            while next_id in reserved or next_id in used:
                next_id += 1
            generation = next_id
        used.add(generation)
        count, = struct.unpack_from("<i", native, army + 316)
        if count:
            hx, hy = struct.unpack_from("<BB", native, army + 320)
        else:
            # Empty v2 orders await a first search. Mark the unused last
            # tuple for a one-time replan and distinguish an explicit stop.
            hx, hy = struct.unpack_from("<hh", native, army)
            struct.pack_into("<BB", native, army + 320, hx, hy)
            struct.pack_into("<I", native, army + 716, LEGACY_QUEUE)
        ROUTE_ENTRY.pack_into(book, ROUTE_ENTRY.size * slot, TILE, route["owner"],
                              route["x"], route["y"], hx, hy, 0, 0, generation, 0)
    struct.pack_into("<I", book, ROUTE_ENTRY.size * ARMIES, max(used, default=0))
    native, book = bytes(native), bytes(book)
    return replace(snapshot, native_state=native, routes=native_route_summary(book, native),
                   native_routes=book)


def _pack(snapshot: SaveSnapshot) -> bytes:
    item = _for_game(snapshot)
    world = item.world
    book = item.native_routes
    if item.generator_revision == XL_GENERATOR_REVISION:
        book = bytearray(book)
        struct.pack_into("<I", book, XL_PRIVATE_PARTICIPANTS_OFFSET, item.participants)
        book[XL_PRIVATE_TAG_OFFSET:] = XL_PRIVATE_TAG
    elif item.generator_revision in LAYOUT_TAGS:
        book = book[:-TAG_BYTES] + LAYOUT_TAGS[item.generator_revision]
    payload = b"".join((item.label, item.native_state, transpose_cells(world.terrain, 14),
                        transpose_cells(world.occupancy, 2), transpose_cells(world.traps, 1),
                        _transpose_visibility(world.visibility), struct.pack("<I", item.seed), book))
    if len(payload) != SLOT_BYTES:
        raise ValueError("invalid World200 payload length")
    return payload


def _unpack(data: bytes, fac: bytes) -> SaveSnapshot:
    if len(data) != SLOT_BYTES:
        raise ValueError("invalid World200 payload length")
    position = LABEL_BYTES
    sections = []
    for _, size in PLANES:
        sections.append(data[position:position + size])
        position += size
    native, terrain, occupancy, traps, visibility = sections
    world = WorldBuffers(WorldLayout(), transpose_cells(terrain, 14),
                         transpose_cells(occupancy, 2), transpose_cells(traps, 1),
                         _transpose_visibility(visibility))
    seed, = struct.unpack_from("<I", data, SEED_OFFSET)
    book = data[SEED_OFFSET + 4:]
    revision = GENERATOR_REVISION
    participants = None
    if book[XL_PRIVATE_TAG_OFFSET:] == XL_PRIVATE_TAG:
        revision = XL_GENERATOR_REVISION
        participants, = struct.unpack_from("<I", book, XL_PRIVATE_PARTICIPANTS_OFFSET)
        book = book[:XL_PRIVATE_PARTICIPANTS_OFFSET].ljust(ROUTE_BYTES, b"\0")
    else:
        for layout, tag in LAYOUT_TAGS.items():
            if book.endswith(tag):
                revision = layout
                book = book[:-TAG_BYTES] + bytes(TAG_BYTES)
                break
    # Unknown tags remain nonzero and fail the route book padding check.
    item = SaveSnapshot(data[:LABEL_BYTES], native, world, fac, seed, revision,
                        routes=native_route_summary(book, native, participants=participants),
                        native_routes=book, participants=participants)
    # The shared validator checks packed units, native owners, exact occupied
    # footprints (including invisible stacks), FAC references and turn state.
    validate_snapshot(item)
    return item


def _plain(info: os.stat_result) -> bool:
    return not (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400)


def _directory(directory: Path, *, create: bool = False) -> Path:
    root = Path(os.path.abspath(os.fspath(directory)))
    for parent in reversed((root, *root.parents)):
        if _RETAIL_SAVE is not None:
            # Resolve short names and volume aliases before creating even a
            # missing component. A Windows extended path may retain its prefix.
            resolved = Path(str(parent.resolve()).removeprefix("\\\\?\\"))
            if parent.is_relative_to(_RETAIL_SAVE) or resolved.is_relative_to(_RETAIL_SAVE):
                raise ValueError("retail save directory cannot hold World200 slots")
        try:
            info = parent.lstat()
        except FileNotFoundError:
            if not create:
                raise
            parent.mkdir(exist_ok=True)
            info = parent.lstat()
        if not _plain(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError("World200 slots require a directory without links or reparse points")
    return root


def _identity(info: os.stat_result) -> tuple:
    if not _plain(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("World200 slots require ordinary single-link files")
    # From Python 3.12 on, st_ctime means two things on Windows: lstat gives the time of
    # creation, fstat the time of the last change. Both agree about the time of birth.
    born = getattr(info, "st_birthtime_ns", None)
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns if born is None else born)


def _reserve(directory: Path, size: int) -> None:
    # Preparation keeps a much larger reserve before the game starts. A turn
    # that the player has already saved must also fit on a nearly full drive.
    if shutil.disk_usage(directory).free - size < MARGIN:
        raise ValueError("not enough free disk space for this save")


@contextmanager
def collection_lock(save_directory: Path):
    """Keep cooperating launcher processes on one side of the final comparison.

    The empty sibling file stays in place. Removing it could let a third process
    lock a different file while another collector was waiting for this one.
    Closing the handle, including on process exit, releases the operating system lock.
    """
    output = Path(save_directory).absolute()
    try:
        _directory(output)
    except FileNotFoundError:
        _directory(output.parent, create=True)
    lock = output.resolve().with_name(".world200.collection.lock")
    if os.path.lexists(lock):
        _identity(lock.lstat())
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(lock, flags, 0o600), "r+b", buffering=0) as handle:
        fd = handle.fileno()
        deadline = time.monotonic() + _LOCK_TIMEOUT
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                if time.monotonic() >= deadline:
                    raise TimeoutError("another launcher is collecting World200 saves") from exc
                time.sleep(0.05)
        if _identity(os.fstat(fd)) != _identity(lock.lstat()):
            raise ValueError("World200 collection lock changed")
        yield


def _files(directory: Path, slot: int) -> tuple[Path, Path, Path]:
    integer(slot, 0, SLOT_COUNT - 1, "World200 slot")
    return (directory / f"{slot}.bin", directory / f"{slot}.fac", directory / f"{slot}.ok")


def stage_slot(directory: Path, slot: int, snapshot: SaveSnapshot) -> None:
    """Stage a validated slot exclusively. The caller owns the fresh directory."""
    _stage(directory, slot, snapshot)


def _live_digest(binary: bytes, fac: bytes) -> bytes:
    # The binary has a fixed length, so the FAC boundary is unambiguous.
    digest = hashlib.sha256(binary)
    digest.update(fac)
    return digest.digest()


def _write(stream, data: bytes | bytearray) -> None:
    if stream.write(data) != len(data):
        raise OSError("short World200 staging write")
    stream.flush()
    os.fsync(stream.fileno())


def _remove_created(path: Path, created: os.stat_result) -> None:
    # Never remove an existing slot or a substituted file during rollback.
    try:
        if _directory(path.parent) == path.parent and os.path.samestat(path.lstat(), created):
            path.unlink()
    except (OSError, ValueError):
        pass


def _stage(directory: Path, slot: int, snapshot: SaveSnapshot) -> bytes:
    integer(slot, 0, SLOT_COUNT - 1, "World200 slot")
    binary = _pack(snapshot)
    root = _directory(directory, create=True)
    targets = _files(root, slot)
    if any(os.path.lexists(path) for path in targets):
        raise FileExistsError(f"World200 slot {slot} already staged")
    pieces = (binary, snapshot.fac, snapshot.label + MARKER)
    _reserve(root, sum(map(len, pieces)))
    written = []
    try:
        for path, data in zip(targets, pieces):
            with path.open("xb") as stream:
                written.append((path, os.fstat(stream.fileno())))
                _write(stream, data)
    except BaseException:
        for path, created in reversed(written):
            _remove_created(path, created)
        raise
    return _live_digest(binary, snapshot.fac)


def _read(path: Path, identity: tuple, limit: int) -> bytes:
    size = identity[2]
    if not 0 < size <= limit:
        raise ValueError("invalid World200 staging file size")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if _identity(os.fstat(stream.fileno())) != identity:
            raise ValueError("World200 slot changed before reading")
        data = stream.read(size + 1)
        if len(data) != size or _identity(os.fstat(stream.fileno())) != identity:
            raise ValueError("World200 slot changed while reading")
    return data


def read_slot(directory: Path, slot: int) -> SaveSnapshot:
    """Read one complete private slot and translate it to the HD save contract."""
    integer(slot, 0, SLOT_COUNT - 1, "World200 slot")
    root = _directory(directory)
    return _unpack(*_read_pair(root, slot))


def _read_pair(root: Path, slot: int) -> tuple[bytes, bytes]:
    files = _files(root, slot)
    identities = tuple(_identity(p.lstat()) for p in files)
    marker = _read(files[2], identities[2], LABEL_BYTES + len(MARKER))
    if marker[LABEL_BYTES:] != MARKER:
        raise ValueError("incomplete World200 slot")
    binary = _read(files[0], identities[0], SLOT_BYTES)
    if binary[:LABEL_BYTES] != marker[:LABEL_BYTES]:
        raise ValueError("World200 label differs from the commit marker")
    fac = _read(files[1], identities[1], MAX_FAC_BYTES)
    _directory(root)
    if identities != tuple(_identity(p.lstat()) for p in files):
        raise ValueError("World200 slot changed between reads")
    return binary, fac


def _managed(path: Path) -> tuple[bytes | None, tuple | None]:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None, None
    identity = _identity(info)
    data = _read(path, identity, MAX_FILE_BYTES)
    if _identity(path.lstat()) != identity:
        raise SaveDestinationChanged("World200 destination changed during comparison")
    return data, identity[:4]


def _digest(data: bytes | None) -> bytes | None:
    return None if data is None else hashlib.sha256(data).digest()


def _output_key(path: Path) -> bytes:
    return hashlib.sha256(os.fsencode(os.path.normcase(Path(path).resolve()))).digest()


def skirmish_input(snapshot: SaveSnapshot) -> SaveSnapshot:
    """The direct-start game recognizes the old two-player layouts only."""
    if snapshot.generator_revision == XL_GENERATOR_REVISION:
        raise ValueError("This save needs the integrated XL map build.")
    return snapshot


def prepare_slots(directory: Path, save_directory: Path, *, external: SaveSnapshot | None = None,
                  skipped: list[tuple[Path, str]] | None = None) -> tuple[int, ...]:
    """Stage all saved slots, recording both sides of the launch transaction.

    An external resume occupies private slot 10. The player chooses an ordinary
    row to save it. A private write to 10 never replaces a managed save.

    One damaged save, or one of a newer version, must not block every game. With
    a ``skipped`` list its place starts empty and the list gets the file and the
    reason. The file then counts as unknown to this session. Collection leaves it
    alone and keeps a turn for the same place separately. Without a list this is
    an error.
    """
    if external is not None:
        validate_snapshot(external)
        skirmish_input(external)
    root = _directory(directory, create=True)
    output = _directory(save_directory, create=True)
    if root == output or any(root.iterdir()):
        raise ValueError("World200 needs a fresh private session directory")
    _reserve(root, _BASELINE_SIZE)
    with collection_lock(output):
        return _stage_session(root, output, external, skipped)


def _stage_session(root: Path, output: Path, external: SaveSnapshot | None,
                   skipped: list[tuple[Path, str]] | None) -> tuple[int, ...]:
    rows, staged = [], []
    # Opening exclusively before staging also makes an interrupted preparation
    # distinguishable from a standalone synthetic slot with no session.
    with (root / _BASELINE).open("xb") as stream:
        for slot in range(SLOT_COUNT):
            path, item = slot_path(output, slot), external if slot == RESUME_SLOT else None
            try:
                data, _ = _managed(path)
                if item is None and data is not None:
                    item = skirmish_input(decode_save(data))
            except (ValueError, OSError) as exc:
                if skipped is None:
                    raise ValueError(f"{path} cannot be read ({exc})") from exc
                skipped.append((path, str(exc)))
                data = None
            live = None
            if item is not None:
                live = _stage(root, slot, item)
                staged.append(slot)
            rows.append(_Fingerprint(_digest(data), live))
        _write(stream, _fingerprints(output, rows))
    return tuple(staged)


def _fingerprints(output: Path, rows: list[_Fingerprint]) -> bytes:
    magic = _RECEIPT if any(row.kept for row in rows) else _MAGIC
    payload = bytearray(magic + _output_key(output))
    for row in rows:
        flags = int(row.destination is not None) | (int(row.staged is not None) << 1) | row.kept
        payload.extend(_ROW.pack(flags, row.destination or bytes(32), row.staged or bytes(32)))
    return bytes(payload + hashlib.sha256(payload).digest())


def _remember(root: Path, output: Path, rows: list[_Fingerprint]) -> None:
    """Note collected turns, so that a later launcher does not keep them twice."""
    fd, name = tempfile.mkstemp(prefix=_BASELINE + ".", dir=root)
    try:
        with os.fdopen(fd, "wb") as stream:
            _write(stream, _fingerprints(output, rows))
        os.replace(name, root / _BASELINE)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def _baseline(root: Path, output: Path, required: bool) -> list[_Fingerprint] | None:
    path = root / _BASELINE
    try:
        info = path.lstat()
    except FileNotFoundError:
        if required:
            raise ValueError(f"missing World200 session fingerprints at {path}") from None
        return None
    data = _read(path, _identity(info), _BASELINE_SIZE)
    if (len(data) != _BASELINE_SIZE or not data.startswith((_MAGIC, _RECEIPT))
            or hashlib.sha256(data[:-32]).digest() != data[-32:]):
        raise ValueError(f"invalid World200 session fingerprints at {path}")
    if data[len(_MAGIC):len(_MAGIC) + 32] != _output_key(output):
        raise ValueError("World200 session belongs to a different save directory")
    rows = []
    for flags, managed, live in _ROW.iter_unpack(data[len(_MAGIC) + 32:-32]):
        if flags not in (0, 2, 3) and not (data.startswith(_RECEIPT)
                                          and flags in (3 | _NUMBERED, 3 | _RECOVERED)):
            raise ValueError("invalid World200 session slot flags")
        rows.append(_Fingerprint(managed if flags & 1 else None, live if flags & 2 else None, flags & ~3))
    return rows


def _date(path: Path, saved: int) -> None:
    """Show the time of the player's own save, not of its collection."""
    os.utime(path, ns=(saved, saved))


def _recovery_path(output: Path, slot: int, digest: bytes) -> Path:
    return output / f"recovered-slot-{slot}-{digest.hex()}.chdsav"


def _kept(output: Path, slot: int, row: _Fingerprint) -> bool:
    """Recheck the file recorded for this turn immediately before cleanup."""
    if not row.kept:
        return True
    try:
        path = (_recovery_path(output, slot, row.destination) if row.kept == _RECOVERED
                else slot_path(output, slot))
        return _digest(_managed(path)[0]) == row.destination
    except (ValueError, OSError):
        return False


def _recover(output: Path, slot: int, snapshot: SaveSnapshot, saved: int) -> tuple[Path, bytes]:
    """Retry the same name if publication finished before the receipt did."""
    data = encode_save(snapshot)
    digest = hashlib.sha256(data).digest()
    path = _recovery_path(output, slot, digest)
    existing, _ = _managed(path)
    created = existing is None
    if created:
        _reserve(output, len(data))
        save_atomic(path, snapshot, expected_identity=None)
        existing, _ = _managed(path)
    if existing != data:
        raise ValueError(f"{path} differs from the recovered turn")
    if created:
        _date(path, saved)
    return path, digest


def _publish(path: Path, snapshot: SaveSnapshot, before: _Fingerprint | None, saved: int) -> tuple[bool, bytes]:
    try:
        current, identity = _managed(path)
    except (ValueError, OSError) as exc:
        if before is None:
            raise
        # A previously readable (or absent) destination is now unreadable.
        # Preserve both the file and the new turn.
        raise SaveDestinationChanged("cannot verify original destination") from exc
    data = encode_save(snapshot)
    if before is not None and _digest(current) != before.destination:
        if current == data:
            return False, hashlib.sha256(data).digest()  # Already collected.
        raise SaveDestinationChanged("destination differs from launch")
    if current is not None and _for_game(decode_save(current)) == snapshot:
        return False, hashlib.sha256(current).digest()
    _reserve(path.parent, SLOT_BYTES + len(snapshot.fac) + MAX_HEADER_BYTES)
    save_atomic(path, snapshot, expected_identity=identity)
    if _managed(path)[0] != data:
        raise ValueError(f"{path} differs from the save that was written")
    _date(path, saved)
    return True, hashlib.sha256(data).digest()


def collect_slots(directory: Path, save_directory: Path, *,
                  require_baseline: bool = False) -> tuple[Path, ...]:
    """Collect every slot or raise with all conflicts and rejected slots."""
    result = collect(directory, save_directory, require_baseline=require_baseline)
    errors = [f"slot {path.stem} ({path} changed outside the game or is reserved. Your new turn was saved "
              f"separately. Resume it from {copy})" for path, copy in result.recovered]
    errors.extend(result.problems)
    if errors:
        raise ValueError("could not collect World200 saves " + ", ".join(errors)
                         + f". Private session files remain in {directory}")
    return result.written


def collect(directory: Path, save_directory: Path, *, require_baseline: bool = False) -> Collection:
    """Publish changed, completed saves individually and report rejected slots.

    An absent or truncated marker means no completed save. Malformed committed
    slots are reported after processing other slots. Existing files are replaced
    atomically only after successful validation of the new payload. Launcher
    sessions require their launch-time fingerprints, including empty slots.
    A repeated call finds nothing new until the game writes to a slot again.
    """
    with collection_lock(save_directory):
        result = collect_locked([directory], save_directory, require_baseline=require_baseline)[directory]
    if isinstance(result, Exception):
        raise result
    return result


@dataclass
class _Session:
    root: Path
    baseline: list[_Fingerprint] | None
    written: list[Path] = field(default_factory=list)
    recovered: list[tuple[Path, Path]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    changed: bool = False

    def take(self, slot: int, save_directory: Path, marker: tuple) -> None:
        binary, fac = _read_pair(self.root, slot)
        if _identity(_files(self.root, slot)[2].lstat()) != marker:
            raise ValueError("World200 marker changed during collection")
        before = None if self.baseline is None else self.baseline[slot]
        live = _live_digest(binary, fac)
        if before is not None and live == before.staged and _kept(save_directory, slot, before):
            return
        snapshot = _unpack(binary, fac)
        output = _directory(save_directory, create=True)
        path = slot_path(output, slot)
        try:
            # Old sessions have no flag distinguishing an imported turn from
            # the contents of slot 10. Only the ten ordinary rows are writable.
            if before is not None and (slot == RESUME_SLOT or before.kept == _RECOVERED):
                raise SaveDestinationChanged("private resume or recovery slot")
            written, destination = _publish(path, snapshot, before, marker[3])
            if written:
                self.written.append(path)
            kept = _NUMBERED
        except SaveDestinationChanged:
            copy, destination = _recover(output, slot, snapshot, marker[3])
            self.recovered.append((path, copy))
            kept = _RECOVERED
        if self.baseline is not None:
            self.baseline[slot] = _Fingerprint(destination, live, kept)
            self.changed = True


@dataclass(frozen=True)
class PendingTurn:
    """A completed save in either private format sharing a public XL row."""

    slot: int
    saved: int
    directory: Path
    publish: Callable[[], None]


def collect_locked(directories: list[Path], save_directory: Path, *,
                   require_baseline: bool = True,
                   integrated: Iterable[PendingTurn] = ()) -> dict[Path, Collection | OSError | ValueError]:
    """Collect all inactive sessions under one collection_lock, newest turn per slot first."""
    sessions, results, jobs = {}, {}, list(integrated)

    def publish(session, slot, marker):
        try:
            session.take(slot, save_directory, marker)
        except (ValueError, OSError) as exc:
            session.problems.append(f"slot {slot} ({exc})")

    for path in directories:
        try:
            root = _directory(path)
            session = _Session(root, _baseline(root, save_directory, require_baseline))
        except (ValueError, OSError) as exc:
            results[path] = exc
            continue
        sessions[path] = session
        for slot in range(SLOT_COUNT):
            try:
                marker = _identity(_files(root, slot)[2].lstat())
            except FileNotFoundError:
                continue
            except (ValueError, OSError) as exc:
                session.problems.append(f"slot {slot} ({exc})")
                continue
            if marker[2] >= LABEL_BYTES + len(MARKER):
                jobs.append(PendingTurn(slot, marker[3], path, partial(publish, session, slot, marker)))
    for job in sorted(jobs, key=lambda x: (x.slot, -x.saved, x.directory)):
        job.publish()
    for path, session in sessions.items():
        if session.changed:
            try:
                _remember(session.root, _directory(save_directory), session.baseline)
            except (ValueError, OSError) as exc:
                session.problems.append(f"session fingerprints ({exc})")
        results[path] = Collection(tuple(session.written), tuple(session.recovered), tuple(session.problems))
    return results


def settled(directory: Path, save_directory: Path) -> bool:
    """Whether nothing in a session folder is missing from the save folder.

    Every slot must be exactly the one staged at the start or the one that was
    collected later. An interrupted or rejected save makes the answer no.
    """
    root = _directory(directory)
    rows = _baseline(root, save_directory, True)
    for slot in range(SLOT_COUNT):
        present = [os.path.lexists(path) for path in _files(root, slot)]
        try:
            if not _kept(save_directory, slot, rows[slot]):
                return False
            if any(present) and _live_digest(*_read_pair(root, slot)) != rows[slot].staged:
                return False
        except (ValueError, OSError):
            return False
    return True
