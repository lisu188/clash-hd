"""World200-only adaptations of the game's strategic movement cost functions.

The live planes retain native X-major order.  Keep the original merge (413920),
terrain class table, hidden-army check, road and bridge rules, and religious-site
switch.  In particular 413DD0 is a boolean test when bridges are enabled on a
non-road.  It cannot replace the weighted stack callback at 413F50.
"""

from __future__ import annotations

import struct

from .patch_plan import OCCUPANCY, TERRAIN, TRAPS, PatchPlan


def _word(value: int) -> bytes:
    return struct.pack("<I", value)


def _bounds(plan, va: int, prologue: str, x: str, y: str) -> None:
    # Each invalid coordinate returns zero before touching a plane. Unsigned
    # comparisons reject the -1 sentinels passed by some edge-neighbor scans.
    before = bytes.fromhex(prologue)
    guard = b"".join(bytes.fromhex("81" + reg + " c8000000 7203 31c0 c3")
                     for reg in (x, y))
    plan.hook(va, before, lambda _: guard + before, "Reject out-of-world movement coordinates")


def _terrain_rows(plan: PatchPlan) -> None:
    # X*1400 used to be synthesized with X*25*8*7.  Replace the arithmetic
    # only.  The subsequent gameData HIGHLOW relocation stays in place.
    for va, src, index, subtract, add in (
        (0x413E99, "c6", "b5", "f0", "f0"),  # ESI, unit type
        (0x4140A0, "c3", "9d", "d8", "d8"),  # EBX, merged profile
        (0x41429F, "c6", "b5", "f0", "f0"),  # ESI, stack
        (0x424376, "c2", "85", "d0", "d0"),  # EDX, bridge
        (0x43FB16, "c2", "85", "d0", "d0"),  # EDX, religious site
    ):
        old = bytes.fromhex(
            f"8d04{index}00000000 29{subtract} 8d04c500000000 01{add} "
            "8d04c500000000"
        )
        # The merged callback uses EDI as its temporary.  In the stack
        # callback the final subtraction follows the gameData load.
        if va == 0x4140A0:
            old += bytes.fromhex("89c7 8d04c500000000 29f8")
        elif va == 0x41429F:
            old += bytes.fromhex("89c2 8d04c500000000")
            plan.edit(0x4142C7, b"\x29\xd0", b"\x90\x90", "Use computed stack terrain offset")
        else:
            old += bytes.fromhex("89c2 8d04c500000000 29d0")
        new = bytes.fromhex("69" + src) + _word(2800) + b"\x05" + _word(TERRAIN)
        plan.edit(va, old, new.ljust(len(old), b"\x90"), "Address World200 terrain row for movement")


def _occupancy(plan: PatchPlan) -> None:
    # At each of these sites the input is X*25. Use *16 instead of *8.
    for va in (0x413DF8, 0x413F74, 0x41400C, 0x414172, 0x414205, 0x4143B0):
        old, new = ("8d2ced00000000", "69ed1000000090") if va == 0x4143B0 else (
            "8d04c500000000", "69c01000000090")
        plan.edit(va, bytes.fromhex(old), bytes.fromhex(new), "Movement occupancy stride 400")
    for va in (0x413E0F, 0x413F90, 0x41401F, 0x414180, 0x414212,
               0x4143C5, 0x4143CD, 0x4143E8):
        plan.edit(va, _word(0x87D56), _word(OCCUPANCY), "Read or restore World200 movement occupancy")
    # Only the 500 army slots have owner/hidden fields. Other occupancy
    # encodings (including buildings) block a route without indexing armies.
    for va in (0x413E1F, 0x413FA6, 0x41402F, 0x414196, 0x414228):
        plan.edit(va, bytes.fromhex("81faff7f0000"), b"\x81\xfa" + _word(499),
                  "Bound occupancy lookup to the native army table")


def _traps(plan: PatchPlan) -> None:
    # LEA [edx+eax*2] doubles X*100.  MOVZX replaces XOR/MOV DL and makes
    # room for the longer LEA without displacing the native player load.
    for va, player, xy in ((0x413E66, "8a0c24", "03"), (0x41406F, "8a4f04", "06"),
                           (0x41426B, "81e1ff000000", "03")):
        old = bytes.fromhex(f"01d0 31d2 {player} 8a94{xy}") + _word(0x8CB76)
        new = bytes.fromhex(f"8d0442 {player} 0fb694{xy}") + _word(TRAPS)
        plan.edit(va, old, new, "World200 player trap mask at X*200+Y")


def _corners(plan: PatchPlan) -> None:
    # Native road-corner insertion checks all four cells in a diagonal.
    for va in (0x4144D0, 0x41450A, 0x41467D, 0x414705):
        plan.edit(va, _word(1400), _word(2800), "Double road corner terrain stride")
    for va, mov, add in ((0x4144D4, "8b15", "81c2"), (0x414681, "8b1d", "81c3"),
                         (0x414709, "8b1d", "81c3")):
        before = bytes.fromhex(mov + "e4025200")
        body = before + bytes.fromhex(add) + _word(TERRAIN)
        plan.hook(va, before, lambda _, code=body: code, "World200 road corner terrain base", fixups=(2,))


def install(plan: PatchPlan) -> None:
    """Install cost callbacks on the dedicated World200 parent only."""
    before = bytes.fromhex("5156 89d1 89c2")
    plan.hook(0x414350, before, lambda _: bytes.fromhex("3df4010000 7203 31c0 c3") + before,
              "Reject invalid army slots before converting them to stack pointers")
    for va, before, x, y in (
        (0x413DD0, "565783ec04", "fb", "f9"),    # player/type, EBX X, ECX Y
        (0x413F50, "56575583ec04", "fb", "f9"),  # stack/profile, EBX X, ECX Y
        (0x414150, "51565783ec58", "fa", "fb"),  # stack, EDX X, EBX Y
        (0x414390, "5156575589c6", "fa", "fb"),  # temporary vacancy
        (0x424370, "535189d189c2", "f8", "fa"),  # EAX X, EDX Y
        (0x43FB10, "535189d189c2", "f8", "fa"),
    ):
        _bounds(plan, va, before, x, y)
    _terrain_rows(plan)
    _occupancy(plan)
    _traps(plan)
    _corners(plan)
