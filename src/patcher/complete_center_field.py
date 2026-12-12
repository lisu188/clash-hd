"""Center each native tactical board in the 1080p play area without scaling tiles."""

import struct

from .partial_tile_clip import _Assembler

# Unused .hdbtl padding after full_redraw and before the neighbor checks.
CODE = 0x62EB00
END = 0x62F000
CENTER = ((32 + 1760) // 2, 1080 // 2)
BOARD = 0x532048
CURSOR = 0x544CD8
SURFACE = 0x5202E0
FULL_RETURN = 0x62EA9D


def _transfer(site, target, opcode=0xE8):
    return bytes([opcode]) + struct.pack("<i", target - site - 5)


def emit():
    a = _Assembler(CODE)

    def transfer(target, opcode=0xE8):
        a.code.extend(_transfer(CODE + len(a.code), target, opcode))

    def anchor():
        a.emit("e800000000")
        return CODE + len(a.code)

    # EBX and ECX return the shift from the original (32,16) tile origin.
    # All callers operate on a live battle. The 1080p core already clamps
    # camera offsets and bounds the real grid to at most 20 by 7 tiles.
    a.label("shift")
    pc = anchor()
    a.emit("59 8b89")  # pop ecx / mov ecx,[ecx+disp]
    a.u32(BOARD - pc)
    a.emit("6b9924030000e0 81c3")  # -32 * columns
    a.u32(CENTER[0] - 32)
    a.emit("6b8920030000e0 81c1")  # -32 * rows
    a.u32(CENTER[1] - 16)
    a.emit("c3")

    # Native mouse_cell saved EBX/ECX and already shifted both fixed-point
    # axes. Preserve the unsigned width test and the subsequent y/row guards.
    a.label("mouse")
    a.branch("e8", "shift")
    a.emit("29d8 29ca 83e820 3d00050000 c3")

    # ESI and EAX supply the terrain, unit, grid and selection positions.
    a.label("tile")
    a.emit("53 51")
    a.branch("e8", "shift")
    a.emit("01de 01c8 83c010 59 5b c3")

    # Translate the saved top left in the dirty caller's two stack locals
    # and its exclusive lower-right cursor guard before calling the tile.
    a.label("dirty")
    a.emit("53 51")
    a.branch("e8", "shift")
    a.emit("015c2414 014c2418 01de 01cf 83c750 59 5b c3")

    # The six bounded blits already limited the rectangle to real cells.
    # Shift all four inclusive clip coordinates at the shared tail.
    a.label("clip")
    a.branch("e8", "shift")
    a.emit("015c2408 014c240c 015c2410 014c2414 89f3 8b4df4 c3")

    # Ranged animation projects its endpoints separately. Translate both
    # before the engine computes distances, preserving timing and direction.
    a.label("flight")
    a.emit("53")
    a.branch("e8", "shift")
    a.emit("015d3e 015d56 014d42 01c8 8b4d56 894532 8b453e 5b c3")

    # The flight background restore uses top and bottom-exclusive limits.
    a.label("flight_clip")
    a.emit("53 51")
    a.branch("e8", "shift")
    a.emit("83c110 bb")  # top = 16 + dy
    a.u32(2 * CENTER[1])
    a.emit("29cb 39d8 7e02 89d8 39ce 7d02 89ce 59 5b c3")

    # Keep the existing guarded tile loop. Present the actual field in one
    # copy using the same cursor intersection protocol as each dirty cell.
    # Do not show a cursor that was hidden on entry.
    a.label("present")
    a.branch("e8", "shift")
    a.emit("83c320 83c110")  # EBX = left, ECX = top
    for reg, center, cells in (("fb", CENTER[0], 20), ("f9", CENTER[1], 7)):
        # Reject empty, inverted and oversized copies, including wraparound.
        a.emit("81" + reg)
        a.u32(center - cells * 32)
        a.branch("0f82", "done")
        a.emit("81" + reg)
        a.u32(center)
        a.branch("0f83", "done")
    a.emit("be")
    a.u32(2 * CENTER[0])
    a.emit("29de bf")
    a.u32(2 * CENTER[1])
    a.emit("29cf")  # ESI = right, EDI = bottom (exclusive)
    pc = anchor()
    a.emit("5d 8d85")
    a.u32(CURSOR - pc)
    a.emit("83783800 9c")  # cursor visible?
    a.branch("0f84", "copy")
    a.emit("53 51 57 89da 89cb 89f1")
    transfer(0x460BB0)
    a.emit("59 5b")
    a.label("copy")
    a.emit("51 53 4f 57 4e 56 31d2 8b85")
    a.u32(SURFACE - pc)
    transfer(0x4024E0)
    a.emit("9d")
    a.branch("0f84", "done")
    a.emit("8d85")
    a.u32(CURSOR - pc)
    transfer(0x460EA0)
    a.label("done")
    transfer(FULL_RETURN, 0xE9)

    code = a.finish()
    if CODE + len(code) > END:
        raise ValueError("centered field adapters exceed tactical padding")
    return code, {name: CODE + offset for name, offset in a.labels.items()}


def coordinate_edits():
    code, entries = emit()

    def hook(va, preimage, name, note, opcode=0xE8):
        old = bytes.fromhex(preimage)
        return va, old, _transfer(va, entries[name], opcode).ljust(len(old), b"\x90"), note

    return (
        hook(0x62E14B, "83e8203d00050000", "mouse", "Invert the field shift for grid and pan input."),
        hook(0x62E600, "0510000000", "tile", "Project the native terrain, sprites and grid together."),
        hook(0x62E6C0, "81c750000000", "dirty", "Move the dirty copy and cursor bounds with each cell."),
        hook(0x62F256, "89f38b4df4", "clip", "Clip tile overlays to the centered real board."),
        hook(0x428C88, "8b4d568945328b453e", "flight", "Project both ranged animation endpoints."),
        hook(0x428E86, "3dd00100007e05b8d001000083fe107d05be10000000",
             "flight_clip", "Bound the moving sprite restore to the displayed rows."),
        hook(0x62E86C, "d3f83dd0010000", "present", "Present only the real board after full redraw.", 0xE9),
        (CODE, bytes(len(code)), code, "Share the live board offset between drawing and input."),
    )
