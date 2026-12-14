"""Authored x86 primitives for a caller-owned expanded-world bank.

No executable is read, patched or launched here. A future native adapter must
own a writable allocation of exactly BANK_BYTES and its lifetime. These entry
points are not installed hooks and cannot make the game world200-capable.
EAX is the bank base, EDX the column, ECX the row, and EBX the visibility slot.
Address routines return EAX=address (zero on invalid input); visibility also
returns EDX=bit mask (zero on failure). Other registers and EFLAGS survive.
The initializer instead takes ECX=allocation length and returns EAX=1/0.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.patcher.partial_tile_clip import _Assembler
from .model import WorldLayout, integer

LAYOUT = WorldLayout()
MAGIC = int.from_bytes(b"W200", "little")
REVISION = 1
HEADER_BYTES = 16
TERRAIN = HEADER_BYTES
OCCUPANCY = TERRAIN + LAYOUT.terrain_size
TRAPS = OCCUPANCY + LAYOUT.occupancy_size
VISIBILITY = TRAPS + LAYOUT.traps_size
BANK_BYTES = VISIBILITY + LAYOUT.visibility_size


@dataclass(frozen=True)
class BankCode:
    code: bytes
    entries: tuple[tuple[str, int], ...]

    def offset(self, name: str) -> int:
        return dict(self.entries)[name]


def emit() -> BankCode:
    """Position-independent x86-32 code, with no external calls or globals.

    The pointer/length contract is the caller's responsibility: the emitted
    checks prevent arithmetic wraparound, not access to unmapped memory.
    An initialized bank is empty storage, not a validated playable scenario.
    """
    a = _Assembler(0)
    entries = []

    def begin(name):
        entries.append((name, len(a.code)))
        a.emit("9c60")  # PUSHFD/PUSHAD; saved EAX at ESP+28, EDX at ESP+20.
        a.emit("31db")
        a.emit("895c241c")  # Fail closed unless the result is committed.
        if name == "visibility":
            a.emit("895c2414")
        a.emit("85c0")
        a.branch("0f84", name + "_done")
        a.emit("a903000000")  # Bank alignment.
        a.branch("0f85", name + "_done")
        a.emit("3d")
        a.u32(0xFFFFFFFF - BANK_BYTES)
        a.branch("0f87", name + "_done")

    def done(name):
        a.label(name + "_done")
        a.emit("619dc3")

    begin("initialize")
    a.emit("81f9")
    a.u32(BANK_BYTES)
    a.branch("0f85", "initialize_done")
    a.emit("89c6 89c7 31c0 fc b9")  # ESI=base; CLD regardless of caller DF.
    a.u32(BANK_BYTES // 4)
    a.emit("f3ab")  # Clear all storage before publishing the header.
    a.emit("8dbe")
    a.u32(OCCUPANCY)
    a.emit("b8ffffffff b9")
    a.u32(LAYOUT.occupancy_size // 4)
    a.emit("f3ab")  # No army or building occupies the empty world.
    a.emit("8dbe")
    a.u32(TERRAIN + 2)
    a.emit("b9")
    a.u32(LAYOUT.cell_count)
    a.label("terrain_empty_layers")
    a.emit("8907 83c70e 49")  # Overlay/road WORDs both FFFF.
    a.branch("0f85", "terrain_empty_layers")
    for offset, value in ((4, REVISION), (8, BANK_BYTES), (0, MAGIC)):
        a.emit("c746" + f"{offset:02x}")
        a.u32(value)
    a.emit("c744241c01000000")
    done("initialize")

    for name, plane, size in (("terrain", TERRAIN, 14), ("occupancy", OCCUPANCY, 2),
                              ("traps", TRAPS, 1), ("visibility", VISIBILITY, 1)):
        begin(name)
        for offset, value in ((0, MAGIC), (4, REVISION), (8, BANK_BYTES), (12, 0)):
            a.emit("8178" + f"{offset:02x}")
            a.u32(value)
            a.branch("0f85", name + "_done")
        for opcode in ("81fa", "81f9"):  # Unsigned rejects negative coordinates too.
            a.emit(opcode)
            a.u32(200)
            a.branch("0f83", name + "_done")
        if name == "visibility":
            a.emit("8b5c2410 83fb05")  # Restore caller's EBX from PUSHAD frame.
            a.branch("0f83", name + "_done")
            a.emit("69db")
            a.u32(LAYOUT.player_visibility_size)
            a.emit("6bc919 01cb 89d1 c1ea03 01d3 83e107 ba01000000 d3e2")
            a.emit("89542414")  # Return mask while preserving row/player.
        else:
            a.emit("69d9")  # EBX = row * 200 + column.
            a.u32(200)
            a.emit("01d3")
            if size != 1:
                a.emit("6bdb" + f"{size:02x}")
        a.emit("8d8418")  # EAX = bank + index/byte offset + plane.
        a.u32(plane)
        a.emit("8944241c")
        done(name)
    return BankCode(a.finish(), tuple(entries))


def expected_address(base: int, plane: str, column: int, row: int, player: int = 0) -> tuple[int, int]:
    """Checked host-side contract used by adapters/probes, not CPU simulation."""
    integer(base, 4, 0xFFFFFFFF - BANK_BYTES, "bank base")
    if base % 4:
        raise ValueError("bank base must be four-byte aligned")
    index = LAYOUT.index(column, row)
    if plane == "visibility":
        offset, bit = LAYOUT.visibility_address(player, column, row)
        return base + VISIBILITY + offset, bit
    choices = {"terrain": (TERRAIN, 14), "occupancy": (OCCUPANCY, 2), "traps": (TRAPS, 1)}
    if plane not in choices:
        raise ValueError("unknown expanded-world plane")
    offset, stride = choices[plane]
    return base + offset + index * stride, 0
