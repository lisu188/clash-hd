"""Private Standard and XL save banks beside one integrated game executable."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import struct

from src.world200 import live_slots as live, persistence, publication, xl_slots as slots

_INITIAL = ".xl-initial"
_MAGIC = b"XLSTAG01"
_ROW = struct.Struct("<B32s32s32s")  # status, destination file(s), private pair
_EMPTY, _BLOCKED, _STAGED = range(3)
_ROWS = tuple((mode, slot) for mode in (slots.STANDARD, slots.XL) for slot in range(slots.ROWS))
_ANSI = "mbcs" if os.name == "nt" else "utf-8"


def check_executable_path(path: Path) -> None:
    """Reserve room for private slot names in the game's ANSI path buffer."""
    name = str(path)
    if not path.is_absolute() or ".." in path.parts or "\0" in name:
        raise ValueError("the XL game needs an absolute executable path")
    try:
        encoded = name.encode(_ANSI)
        if encoded.decode(_ANSI) != name:
            raise UnicodeError("Windows changed the path during conversion")
    except UnicodeError as exc:
        raise ValueError("the XL game needs a folder name supported by Windows ANSI") from exc
    if len(encoded) > 240:
        raise ValueError("choose a shorter XL game folder (the executable path exceeds 240 bytes)")


@dataclass(frozen=True)
class Turn:
    binary: bytes
    fac: bytes
    generation: int
    saved: int

    @property
    def digest(self) -> bytes:
        # The binary has a fixed length for each map type.
        return live._live_digest(self.binary, self.fac)


@dataclass(frozen=True)
class Selection:
    current: Turn | None
    problems: tuple[str, ...]


def _paths(directory: Path, mode: int, slot: int, bank: int) -> tuple[Path, ...]:
    name = slots.stem(mode, slot, bank)
    return tuple(directory / f"{name}.{ext}" for ext in (slots.extension(mode), "fac", "ok", "tmp"))


def _read_files(paths: tuple[Path, ...], bounds: tuple[int, ...]) -> tuple[bytes, ...]:
    identities = tuple(live._identity(path.lstat()) for path in paths)
    data = tuple(live._read(path, identity, limit)
                 for path, identity, limit in zip(paths, identities, bounds, strict=True))
    publication._plain(paths[0].parent)
    if identities != tuple(live._identity(path.lstat()) for path in paths):
        raise ValueError("save changed between reads")
    return data


def _validate_pair(mode: int, binary: bytes, fac: bytes) -> None:
    if mode == slots.XL:
        live._unpack(binary, fac)
    else:
        persistence.validate_standard(binary[slots.LABEL_BYTES:], fac)


def read_slot(directory: Path, mode: int, slot: int) -> Selection:
    """Choose the latest completed generation. Keep diagnostics for the other bank."""
    root = live._directory(directory)
    turns, problems = [], []
    for bank in (0, 1):
        binary, fac, marker, temporary = _paths(root, mode, slot, bank)
        if os.path.lexists(temporary):
            problems.append(f"unfinished marker at {temporary}")
        if not any(os.path.lexists(path) for path in (binary, fac, marker)):
            continue
        try:
            identity = live._identity(marker.lstat())
            data, facts, commit = _read_files((binary, fac, marker),
                                             (slots.SIZES[mode], persistence.MAX_FAC_BYTES, slots.MARKER_BYTES))
            if identity != live._identity(marker.lstat()):
                raise ValueError("save marker changed")
            generation = slots.check_marker(commit, mode, slot, bank, data, facts)
            _validate_pair(mode, data, facts)
            turns.append(Turn(data, facts, generation, identity[3]))
        except (ValueError, OSError) as exc:
            problems.append(f"{marker.stem} ({exc})")
    return Selection(max(turns, key=lambda turn: turn.generation, default=None), tuple(problems))


def stage_pair(directory: Path, mode: int, slot: int, binary: bytes, fac: bytes) -> None:
    """Exclusively seed one empty private row. The caller owns the inactive directory."""
    marker = slots.encode_marker(mode, slot, 0, binary, fac)
    _validate_pair(mode, binary, fac)
    root = live._directory(directory, create=True)
    if any(os.path.lexists(path) for bank in (0, 1) for path in _paths(root, mode, slot, bank)):
        raise FileExistsError("private save row is already occupied")
    pieces = (binary, fac, marker)
    paths = _paths(root, mode, slot, 0)[:3]
    live._reserve(root, sum(map(len, pieces)))
    written = []
    try:
        for path, data in zip(paths, pieces, strict=True):
            with path.open("xb") as stream:
                written.append((path, os.fstat(stream.fileno())))
                live._write(stream, data)
        if _read_files(paths, tuple(map(len, pieces))) != pieces:
            raise ValueError("private save differs from staged input")
    except BaseException:
        for path, created in reversed(written):
            live._remove_created(path, created)
        raise


@dataclass(frozen=True)
class Baseline:
    # None means unsafe to overwrite. An empty tuple means absent at launch.
    destination: tuple[bytes, ...] | None
    staged: bytes | None


@dataclass(frozen=True)
class Staging:
    staged: tuple[tuple[int, int], ...]
    skipped: tuple[tuple[int, int, str], ...]


def _standard(directory: Path, slot: int) -> tuple[bytes, bytes] | None:
    """Leave a pending Standard save transaction for its owner to recover."""
    publication._plain(directory)
    if os.path.lexists(directory / f"{slot}.tmp"):
        raise ValueError(f"{slot}.tmp already exists in the Standard save folder")
    paths = (directory / f"{slot}.dat", directory / f"{slot}.fac")
    if not any(os.path.lexists(path) for path in paths):
        return None
    binary, fac = _read_files(paths, (slots.DAT_BYTES, persistence.MAX_FAC_BYTES))
    slots.encode_marker(slots.STANDARD, slot, 0, binary, fac)
    _validate_pair(slots.STANDARD, binary, fac)
    return binary, fac


def _digests(*data: bytes) -> tuple[bytes, ...]:
    return tuple(hashlib.sha256(part).digest() for part in data)


@dataclass(frozen=True)
class Session:
    run: Path
    clash_dir: Path
    saves: Path  # The same HD save directory as the direct-start skirmish.

    @property
    def directory(self) -> Path:
        return self.run / "slots"

    @property
    def standard(self) -> Path:
        return self.clash_dir / "save"

    def check_directories(self, *, creating: bool = False) -> None:
        roots = (self.run, self.clash_dir, self.saves.parent)
        for path in (*roots, self.standard, self.saves):
            if not path.is_absolute() or ".." in path.parts or path.is_relative_to(publication.REPOSITORY):
                raise ValueError("save sessions need absolute paths outside the source tree")
            publication._plain(path)
            if path.exists() and not path.is_dir():
                raise ValueError(f"expected a directory at {path}")
        if (not creating and not self.run.is_dir()) or not self.clash_dir.is_dir():
            raise ValueError("the private run and game folders must exist")
        if any(a.is_relative_to(b) for i, a in enumerate(roots) for j, b in enumerate(roots) if i != j):
            raise ValueError("the game, private run and save profile must be separate")

    def _header(self) -> bytes:
        self.check_directories()
        return _MAGIC + b"".join(live._output_key(p) for p in (self.run, self.standard, self.saves))

    def _input(self, mode: int, slot: int) -> tuple[bytes, bytes, tuple[bytes, ...]] | None:
        if mode == slots.STANDARD:
            pair = _standard(self.standard, slot)
            return (*pair, _digests(*pair)) if pair is not None else None
        data, _ = live._managed(live.slot_path(self.saves, slot))
        if data is None:
            return None
        snapshot = persistence.decode_save(data)
        return live._pack(snapshot), snapshot.fac, _digests(data)

    def stage(self) -> Staging:
        """Create one private set before launch. A map switch never restages it."""
        header = self._header()
        staged, skipped = [], []
        with live.collection_lock(self.saves):
            self.directory.mkdir()
            payload = bytearray(header)
            for mode, slot in _ROWS:
                try:
                    item = self._input(mode, slot)
                except (ValueError, OSError) as exc:
                    skipped.append((mode, slot, str(exc)))
                    payload.extend(_ROW.pack(_BLOCKED, b"", b"", b""))
                    continue
                if item is None:
                    payload.extend(_ROW.pack(_EMPTY, b"", b"", b""))
                    continue
                binary, fac, destination = item
                stage_pair(self.directory, mode, slot, binary, fac)
                staged.append((mode, slot))
                payload.extend(_ROW.pack(_STAGED, destination[0], destination[1] if len(destination) == 2 else b"",
                                         live._live_digest(binary, fac)))
            with (self.directory / _INITIAL).open("xb") as stream:
                live._write(stream, payload + hashlib.sha256(payload).digest())
            self.baselines()
        return Staging(tuple(staged), tuple(skipped))

    def baselines(self) -> dict[tuple[int, int], Baseline]:
        """Reject incomplete staging and attempts to collect into a different profile."""
        header = self._header()
        size = len(header) + _ROW.size * len(_ROWS) + 32
        path = live._directory(self.directory) / _INITIAL
        data, = _read_files((path,), (size,))
        if len(data) != size or not data.startswith(header) or hashlib.sha256(data[:-32]).digest() != data[-32:]:
            raise ValueError("invalid XL launch fingerprints or changed destination")
        result = {}
        for row, fields in zip(_ROWS, _ROW.iter_unpack(data[len(header):-32]), strict=True):
            status, first, second, staged = fields
            if status == _STAGED:
                destination = (first, second) if row[0] == slots.STANDARD else (first,)
                result[row] = Baseline(destination, staged)
            elif status in (_EMPTY, _BLOCKED):
                result[row] = Baseline(() if status == _EMPTY else None, None)
            else:
                raise ValueError("unknown XL launch fingerprint state")
        return result
