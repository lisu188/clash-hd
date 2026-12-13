"""Authenticated-layout adapter for the native 200x200 map envelope.

This source-only emitter does not patch, launch or admit a game session. The
caller must supply a mapped, immutable-for-the-call native map buffer and an
exclusively owned expanded bank. It validates the complete envelope and trap
mask before mutating the bank, initializes all expanded planes, then transposes
the three native X-major WORD layers and trap bytes into row-major storage.

EAX is the bank base, EDX the map buffer and ECX its exact byte length. EAX
returns theme + 1 on success (zero on rejection). Other registers, EFLAGS and
the caller stack are preserved. A mapped source and bank must be disjoint.
"""

from __future__ import annotations

from dataclasses import dataclass
import struct

from src.patcher.partial_tile_clip import _Assembler
from . import native_bank as bank
from .model import WorldBuffers, WorldLayout


WORLD_SIZE = 200
WORD_LAYER_BYTES = WORLD_SIZE * WORLD_SIZE * 2
TRAP_LAYER_BYTES = WORLD_SIZE * WORLD_SIZE
MAP_THEME_OFFSET = WORD_LAYER_BYTES * 3 + TRAP_LAYER_BYTES
MAP_BYTES = MAP_THEME_OFFSET + 1
NATIVE_LAYER_OFFSETS = (0, WORD_LAYER_BYTES, WORD_LAYER_BYTES * 2)
TERRAIN_FIELD_OFFSETS = (0, 2, 4)
TRAP_OFFSET = WORD_LAYER_BYTES * 3
TRAP_MASK = 0x1F


@dataclass(frozen=True)
class ImportedMap:
    buffers: WorldBuffers
    theme: int


@dataclass(frozen=True)
class MapImportCode:
    base_va: int
    code: bytes
    entries: tuple[tuple[str, int], ...]
    bank_offset: int

    def offset(self, name: str) -> int:
        return dict(self.entries)[name]


def import_native_map(raw: bytes) -> ImportedMap:
    """Transpose a complete native envelope into checked expanded buffers.

    Native map cells are X-major (x * 200 + y). Expanded terrain and trap
    planes are row-major (y * 200 + x). Native entities are intentionally not
    manufactured here: occupancy begins empty and visibility remains hidden.
    """
    if type(raw) is not bytes or len(raw) != MAP_BYTES:
        raise ValueError(f"native map must contain exactly {MAP_BYTES} bytes")
    native_traps = raw[TRAP_OFFSET:MAP_THEME_OFFSET]
    if any(value & ~TRAP_MASK for value in native_traps):
        raise ValueError("native trap masks must fit the five player bits")

    layout = WorldLayout()
    terrain = bytearray(layout.terrain_size)
    traps = bytearray(layout.traps_size)
    for y in range(WORLD_SIZE):
        for x in range(WORLD_SIZE):
            native_index = x * WORLD_SIZE + y
            expanded_index = y * WORLD_SIZE + x
            source = native_index * 2
            target = expanded_index * 14
            tile = struct.unpack_from("<H", raw, NATIVE_LAYER_OFFSETS[0] + source)[0]
            overlay = struct.unpack_from("<H", raw, NATIVE_LAYER_OFFSETS[1] + source)[0]
            road = struct.unpack_from("<H", raw, NATIVE_LAYER_OFFSETS[2] + source)[0]
            struct.pack_into("<HHHII", terrain, target, tile, overlay, road, 0, 0)
            traps[expanded_index] = native_traps[native_index]

    return ImportedMap(
        WorldBuffers(
            layout,
            bytes(terrain),
            b"\xff\xff" * layout.cell_count,
            bytes(traps),
            bytes(layout.visibility_size),
        ),
        raw[MAP_THEME_OFFSET],
    )


def emit(*, base_va: int) -> MapImportCode:
    """Emit a position-independent x86-32 importer with a relocatable base.

    The native source layers are transposed by walking native X for each
    expanded Y row. The three WORD fields are copied independently; bank
    initialization leaves both DWORD timers zero and occupancy empty. Trap
    bytes are copied only after a full preflight confirms all five-player bits.
    """
    if type(base_va) is not int or not 0 < base_va < 2**32:
        raise ValueError("code base must be a positive PE32 address")

    a = _Assembler(base_va)
    entries: list[tuple[str, int]] = []
    entries.append(("import_map", 0))
    a.label("import_map")
    a.emit("9c60")
    a.emit("8b44241c")  # EAX = bank base from saved caller registers.
    a.emit("85c0")
    a.branch("0f84", "import_fail")
    a.emit("a903000000")
    a.branch("0f85", "import_fail")
    a.emit("3d")
    a.u32(0xFFFFFFFF - bank.BANK_BYTES)
    a.branch("0f87", "import_fail")
    a.emit("8b542418")  # EDX = source length.
    a.emit("81fa")
    a.u32(MAP_BYTES)
    a.branch("0f85", "import_fail")
    a.emit("8b542414")  # EDX = source pointer.
    a.emit("85d2")
    a.branch("0f84", "import_fail")
    a.emit("81fa")
    a.u32(0xFFFFFFFF - MAP_BYTES)
    a.branch("0f87", "import_fail")

    # Reject overlapping source/destination ranges before initializing bank.
    a.emit("8b44241c 05")
    a.u32(bank.BANK_BYTES)
    a.emit("8b542414 39d0")
    a.branch("0f86", "import_disjoint")
    a.emit("8b442414 05")
    a.u32(MAP_BYTES)
    a.emit("8b54241c 39d0")
    a.branch("0f86", "import_disjoint")
    a.branch("e9", "import_fail")
    a.label("import_disjoint")

    # Trap masks are validated before any destination byte is changed.
    a.emit("8b742414 81c6")
    a.u32(TRAP_OFFSET)
    a.emit("b9")
    a.u32(TRAP_LAYER_BYTES)
    a.label("validate_traps")
    a.emit("8a06 a8e0")
    a.branch("0f85", "import_fail")
    a.emit("46 49")
    a.branch("0f85", "validate_traps")

    # Initialize the whole bank only after every rejectable input check.
    a.emit("8b44241c b9")
    a.u32(bank.BANK_BYTES)
    a.branch("e8", "bank_initialize")
    a.emit("83f801")
    a.branch("0f85", "import_fail")

    def copy_word_layer(source_offset: int, destination_offset: int, label: str) -> None:
        a.emit("8b742414")
        if source_offset:
            a.emit("81c6")
            a.u32(source_offset)
        a.emit("8b7c241c 81c7")
        a.u32(bank.TERRAIN + destination_offset)
        a.emit("31db")
        a.label(label + "_row")
        a.emit("31c9")
        a.label(label + "_cell")
        a.emit("668b06 668907")
        a.emit("81c690010000 83c70e 41 81f9")
        a.u32(WORLD_SIZE)
        a.branch("0f82", label + "_cell")
        a.emit("81ee")
        a.u32(WORD_LAYER_BYTES)
        a.emit("83c602 43 81fb")
        a.u32(WORLD_SIZE)
        a.branch("0f82", label + "_row")

    copy_word_layer(NATIVE_LAYER_OFFSETS[0], TERRAIN_FIELD_OFFSETS[0], "copy_terrain")
    copy_word_layer(NATIVE_LAYER_OFFSETS[1], TERRAIN_FIELD_OFFSETS[1], "copy_overlay")
    copy_word_layer(NATIVE_LAYER_OFFSETS[2], TERRAIN_FIELD_OFFSETS[2], "copy_roads")

    # Trap source is X-major; destination is one byte per row-major cell.
    a.emit("8b742414 81c6")
    a.u32(TRAP_OFFSET)
    a.emit("8b7c241c 81c7")
    a.u32(bank.TRAPS)
    a.emit("31db")
    a.label("copy_traps_row")
    a.emit("31c9")
    a.label("copy_traps_cell")
    a.emit("8a06 8807 81c6c8000000 47 41 81f9")
    a.u32(WORLD_SIZE)
    a.branch("0f82", "copy_traps_cell")
    a.emit("81ee")
    a.u32(TRAP_LAYER_BYTES)
    a.emit("83c601 43 81fb")
    a.u32(WORLD_SIZE)
    a.branch("0f82", "copy_traps_row")

    # Return theme + 1 in EAX; zero is reserved for failure.
    a.emit("8b742414 0fb686")
    a.u32(MAP_THEME_OFFSET)
    a.emit("40 8944241c")
    a.branch("e9", "import_done")

    a.label("import_fail")
    a.emit("31c0 8944241c")
    a.label("import_done")
    a.emit("619dc3")

    bank_code = bank.emit()
    bank_offset = len(a.code)
    a.labels["bank_initialize"] = bank_offset + bank_code.offset("initialize")
    a.code.extend(bank_code.code)
    return MapImportCode(base_va, a.finish(), tuple(entries), bank_offset)
