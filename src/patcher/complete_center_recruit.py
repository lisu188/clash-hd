"""Center the 1080p Recruit overlays, input and button redraws."""

import struct

from . import battle_hd_complete_startup_slots as startup
from .complete_center_barracks import local_buttons
from .partial_tile_clip import _Assembler

CODE, LIMIT = 0x630A00, 0x630E00
BUTTONS = ((311, 24), (311, 78), (41, 425), (156, 425), (390, 425), (509, 425), (450, 372), (98, 372))
HELP = (
    (32, 23, 337, 125), (132, 204, 174, 250), (177, 204, 217, 250), (220, 204, 263, 250),
    (132, 253, 174, 295), (178, 253, 217, 295), (220, 253, 263, 295), (114, 188, 129, 295),
    (71, 259, 112, 295), (27, 340, 124, 365), (126, 340, 219, 365), (223, 340, 318, 365),
)


def coordinate_edits():
    dx, dy = startup.ORIGIN
    edits = []
    a = _Assembler(CODE)

    def here():
        return CODE + len(a.code)

    def branch(target, opcode=0xE8):
        a.code.extend(startup._branch(opcode, here(), target))

    def hook(va, old, target, reason, opcode=0xE8):
        if isinstance(old, int):
            old = startup._branch(0xE8, va, old)
        new = startup._branch(opcode, va, target).ljust(len(old), b"\x90")
        edits.append((va, old, new, reason))

    def adapter(target, offsets):
        entry = here()
        a.emit("9c")
        for op, delta in offsets:
            a.code.extend(startup._literal(op, delta))
        a.emit("9d")
        branch(target, 0xE9)
        return entry

    def load_address(op, va):
        # Recover an image address relative to EIP without new loader fixups.
        a.emit("e800000000")
        pc = here()
        a.emit(op)
        a.u32(va - pc)

    # Draw once to the local canvas on entry and after the unit information
    # page. Hit testing and press/release drawing use the physical records.
    buttons = here()
    a.code.extend(local_buttons(buttons, len(BUTTONS)))
    for va in (0x435D5D, 0x435958):
        hook(va, 0x419D80, buttons, "Draw Recruit controls on the local background.")
    for i, (x, y) in enumerate(BUTTONS):
        edits.append((0x515130 + i * 53, struct.pack("<II", x, y), struct.pack("<II", x + dx, y + dy),
                      "Keep Recruit button input, cursor protection and animation together."))
    hook(0x435DF5, startup._branch(0xE9, 0x435DF5, 0x5131C5), 0x419DC0,
         "Poll physical Recruit buttons without translating the mouse again.")
    for i, (x, y, right, bottom) in enumerate(HELP):
        edits.append((0x515310 + i * 20, struct.pack("<4h", x, y, right, bottom),
                      struct.pack("<4h", x + dx, y + dy, right + dx, bottom + dy),
                      "Align the Recruit right-click help rectangle to the displayed control."))

    # Offscreen list and statistics painting stays local. Only move each
    # blit's last two arguments (destination X/Y) and primary text calls.
    # PUSHFD places the first argument at ESP+8.
    copy = adapter(startup.RESTORE, (("81442410", dx), ("81442414", dy)))
    for va in (0x434BD2, 0x434C96, 0x434CE7, 0x43553A):
        hook(va, startup.RESTORE, copy, "Publish the local Recruit panel or gold strip at its visible position.")
    text = adapter(0x40C150, (("81442408", dx), ("8144240c", dx), ("81442410", dy)))
    for va in (0x434C03, 0x434C24, 0x434C45, 0x435373, 0x4353A5, 0x4353F2, 0x43544E, 0x435473,
               0x4354AD, 0x4354E9, 0x435561):
        hook(va, 0x40C150, text, "Center Recruit cost, production status and gold text.")

    # The inherited bottom-strip hooks at 4352B3 and 435DA5 could copy
    # outside the 640x480 backing. Their operands overlap loader fields.
    # Branch from the preceding calls and resume after the obsolete jumps.
    hook(0x4352AE, startup.RESTORE, here(), "Restore status inside the centered Recruit artwork.", 0xE9)
    branch(copy)
    load_address("5a 8d92", 0x51D4C0)  # EDX = primary
    branch(0x4352B8, 0xE9)
    hook(0x435DA0, 0x405020, here(), "Keep the gold balance on the centered Recruit screen.", 0xE9)
    branch(0x405020)
    load_address("58 8d80", 0x544CD8)  # EAX = cursor
    branch(0x435DAA, 0xE9)

    # Keep the active-canvas callback and both native animation timers.
    # Skip its old temporary mouse translation. A short branch skips the
    # inherited loader field at 435B92..95 without changing those bytes.
    edits.append((0x435B90, bytes.fromhex("e98b"), bytes.fromhex("eb04"),
                  "Keep physical mouse coordinates during the Recruit animation poll."))
    hook(0x435B96, bytes.fromhex("31d2") + startup._branch(0xE8, 0x435B98, 0x404A40), here(),
         "Replay the poll prologue and native resource swap.", 0xE9)
    a.emit("52")
    load_address("58 8d80", 0x51D4C0)
    a.emit("31d2")
    branch(0x404A40)
    branch(0x435B9D, 0xE9)
    edits.append((0x435BB3, startup._branch(0xE9, 0x435BB3, 0x513260), bytes.fromhex("5ac3909090"),
                  "Return with the original EDX without adding a second mouse offset."))

    cursor = adapter(startup.CURSOR, (("81c2", dx), ("81c1", dx), ("81c3", dy), ("81442408", dy)))
    hook(0x434164, startup.CURSOR, cursor, "Protect the animated Recruit portrait under the cursor.")
    for va, op, coord, shift in ((0x43419F, "b9", 193, dy), (0x4341A4, "bb", 78, dx)):
        edits.append((va, startup._literal(op, coord), startup._literal(op, coord + shift),
                      "Move the live Recruit portrait into its card."))

    # All twelve slots, selection markers, construction effects and cursor
    # guards share EAX (row top) and EDI (column left) at this point.
    hook(0x434E75, bytes.fromhex("83c02081c7aa010000"), here(), "Center the Recruit grid and all its overlays.")
    a.code.extend(startup._literal("05", 32 + dy))
    a.code.extend(startup._literal("81c7", 426 + dx))
    a.emit("c3")

    # The native fixed-point mouse shift precedes each local conversion.
    # Keep column/row pitch and padding checks without mutating mouse globals.
    hook(0x435A17, 0x51328A, 0x435580, "Use the Recruit grid's own physical hit test.")
    for va, sar, compare, sub, delta in (
        (0x435590, "d3f8", "3daa010000", "2d", dx),
        (0x43559F, "d3fb", "83fb20", "81eb", dy),
    ):
        hook(va, bytes.fromhex(sar + compare), here(), "Map a physical click to the native Recruit grid.")
        a.emit(sar + sub)
        a.u32(delta)
        if va == 0x435590:
            # At 434E87 the draw loop decrements X for columns 3 and 4.
            # Undo that one-pixel shift before dividing by the 48px pitch.
            a.emit("3d09020000 7c01 40")  # if (x >= 521) ++x
        a.emit(compare + "c3")
    # Match the inclusive limits of the 32x64 portrait and its cursor guard.
    edits.append((0x4355CD, bytes.fromhex("83fe21"), bytes.fromhex("83fe1f"),
                  "Stop Recruit grid input at the portrait's rightmost pixel."))
    edits.append((0x4355D2, bytes.fromhex("83fa40"), bytes.fromhex("83fa3f"),
                  "Stop Recruit grid input at the portrait's bottom pixel."))

    # The five text rows start at y=35 and use a 17-pixel pitch. Unsigned
    # division prevents the preceding 16 pixels from selecting row zero.
    hook(0x435ACF, bytes.fromhex("d3fa83ea23"), here(), "Align Recruit list input with the first text row.")
    a.emit("d3fa 81ea")
    a.u32(dy + 35)
    a.emit("c3")
    edits.append((0x435ADB, bytes.fromhex("c1fa1ff7fb"), bytes.fromhex("31d2f7f390"),
                  "Exclude clicks above the first Recruit row."))
    hook(0x435AFD, bytes.fromhex("d3fa83fa28"), here(), "Check the centered Recruit list's left edge.")
    a.emit("d3fa 81fa")
    a.u32(dx + 40)
    a.emit("c3")
    hook(0x435B28, bytes.fromhex("83c028d3fa"), here(), "Check the centered Recruit list's sprite-derived right edge.")
    a.emit("05")
    a.u32(dx + 40)
    a.emit("d3fa c3")

    code = a.finish()
    if CODE + len(code) > LIMIT:
        raise ValueError("Recruit adapters exceed the tactical code gap")
    edits.append((CODE, bytes(len(code)), code, "Recruit adapters in unused tactical RX space."))
    return tuple(edits)
