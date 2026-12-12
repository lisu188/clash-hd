"""Translate the map menu at the boundary between the local menu surface and the screen."""

import struct

from . import battle_hd_complete_startup_slots as startup

# The visible trim covers [32,599) on the original 640-wide work surface.
SHIFT = (1920 - (599 - 32)) // 2 - 32
CODE = 0x62F600
LIMIT = 0x62F700


def coordinate_edits():
    edits = []
    code = bytearray()

    def adapter(body, target=None):
        entry = CODE + len(code)
        code.extend(bytes.fromhex(body))
        if target is None:
            code.append(0xC3)
        else:
            code.extend(startup._branch(0xE9, CODE + len(code), target))
        return entry

    def redirect(va, original, target, purpose):
        edits.append((va, startup._branch(0xE8, va, original), startup._branch(0xE8, va, target), purpose))

    delta = struct.pack("<I", SHIFT).hex()
    # The menu keeps its 640x400 backing and local text layout. Translate
    # only the primary side of each copy. PUSHFD adds four to stack offsets.
    save = adapter("9c 81c3 " + delta + " 81442408 " + delta + " 9d", startup.RESTORE)
    copy = adapter("9c 81442410 " + delta + " 9d", startup.RESTORE)
    sprite = adapter("9c 81442410 " + delta + " 9d", 0x402850)
    redirect(0x40E948, startup.RESTORE, save, "capture the map under the centered menu")
    for va in (0x40E3FE, 0x40E725, 0x40E7EA, 0x40EBD8):
        redirect(va, startup.RESTORE, copy, "translate dropdown highlights and restore the primary")
    for va in (0x40E288, 0x40E434, 0x40EA53):
        redirect(va, 0x402850, sprite, "present menu trim or dropdown at the translated X")

    # The two trigger checks use a disposable pixel X in EDX. An unsigned
    # comparison excludes points left of the menu after subtraction.
    inside = adapter("81ea " + delta + " 81fa80020000")
    for va, signed, unsigned in ((0x40E8D6, "7f05", "7705"), (0x40EA91, "0f8fff000000", "0f87ff000000")):
        old = bytes.fromhex("81fa80020000" + signed)
        new = startup._branch(0xE8, va, inside) + b"\x90" + bytes.fromhex(unsigned)
        edits.append((va, old, new, "keep the hover strip over the centered surface"))

    # Two tab descriptors, with an independent localized End Turn region.
    for va, x in ((0x512348, 30), (0x51234C, 121), (0x512354, 126), (0x512358, 218)):
        edits.append((va, struct.pack("<H", x), struct.pack("<H", x + SHIFT), "translate top tab hit edge"))
    for va, opcode, x in ((0x40EB48, "bb", 470), (0x40ECD6, "bb", 430), (0x40EB72, "81fa", 590)):
        edits.append((va, startup._literal(opcode, x), startup._literal(opcode, x + SHIFT), "End Turn hit edge"))
    # Each nested dropdown's row tests derive from the same local X and
    # minimum text inset. Its draw surface still needs the unshifted value.
    row = adapter("668b02 01f8 05 " + delta)
    edits.append((0x40DEF4, bytes.fromhex("668b0201f8"), startup._branch(0xE8, 0x40DEF4, row),
                  "move dropdown row hit tests with the visible labels"))
    if CODE + len(code) > LIMIT:
        raise ValueError("menu adapters exceed the tactical code gap")
    edits.append((CODE, bytes(len(code)), bytes(code), "map menu coordinate adapters in unused tactical RX space"))
    return tuple(edits)
