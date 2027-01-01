"""Private, two-generation save records for the integrated XL experiment.

The native writer and the launcher agree on a row, a generation and the
exact two byte streams. This checksum detects damaged or swapped files.
The launcher still validates the public container and game records. These
markers are never part of a Standard DAT/FAC or an exported CHDSAV.
"""
from __future__ import annotations

import struct
import zlib

from .model import integer
from .native_start import FIXED_BYTES, LABEL_BYTES, SLOT_BYTES
from .persistence import MAX_FAC_BYTES

STANDARD, XL = 0, 1
ROWS = 10
MAGIC = b"XLS1"
HEADER = struct.Struct("<16s4s7I")
MARKER_BYTES = HEADER.size + 4
DAT_BYTES = LABEL_BYTES + FIXED_BYTES
SIZES = (DAT_BYTES, SLOT_BYTES)


def stem(mode: int, slot: int, bank: int) -> str:
    """A fixed-size basename below the running game's private slots directory."""
    integer(mode, STANDARD, XL, "map mode")
    integer(slot, 0, ROWS - 1, "save row")
    integer(bank, 0, 1, "save bank")
    return f"{'sx'[mode]}{slot}{bank}"


def extension(mode: int) -> str:
    return ("dat", "bin")[integer(mode, STANDARD, XL, "map mode")]


def encode_marker(mode: int, slot: int, generation: int, binary: bytes, fac: bytes) -> bytes:
    """Bind the title and both payloads after a completed generation."""
    integer(generation, 0, 0xFFFFFFFF, "save generation")
    stem(mode, slot, generation & 1)
    if type(binary) is not bytes or len(binary) != SIZES[mode]:
        raise ValueError("wrong binary length for save type")
    if type(fac) is not bytes or not 1 <= len(fac) <= MAX_FAC_BYTES or b"\0" in fac:
        raise ValueError("invalid save facts")
    width, height = struct.unpack_from("<II", binary, LABEL_BYTES + 140000)
    mission, = struct.unpack_from("<i", binary, LABEL_BYTES + 140017)
    if mode == STANDARD:
        if not (1 <= width <= 100 and 1 <= height <= 100 and -1 <= mission <= 19):
            raise ValueError("invalid Standard dimensions or mission")
    elif (width, height, mission) != (200, 200, -1):
        raise ValueError("invalid XL dimensions or mission")
    # Keep all 16 bytes, even after the first NUL in a native label.
    # The display reader provides its own seventeenth terminator.
    header = HEADER.pack(binary[:LABEL_BYTES], MAGIC, mode, slot, generation,
                         len(binary), zlib.crc32(binary), len(fac), zlib.crc32(fac))
    return header + struct.pack("<I", zlib.crc32(header))


def check_marker(marker: bytes, mode: int, slot: int, bank: int, binary: bytes, fac: bytes) -> int:
    """Return the committed generation only for this exact private file pair."""
    stem(mode, slot, bank)
    if type(marker) is not bytes or len(marker) != MARKER_BYTES:
        raise ValueError("wrong private save marker size")
    generation = HEADER.unpack_from(marker)[4]
    if generation & 1 != bank or marker != encode_marker(mode, slot, generation, binary, fac):
        raise ValueError("private save generation or file pair differs")
    return generation
