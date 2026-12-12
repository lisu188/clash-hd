"""Center the 1080p Barracks overlays, slot input and five command buttons."""

import struct

from . import battle_hd_complete_startup_slots as startup
from .partial_tile_clip import _Assembler

CODE = 0x630600
LIMIT = 0x630A00
DRAW_BUTTONS = 0x419D80
BUTTONS = 0x514FC0
STRIDE = 53
BUTTON_X = (39, 155, 272, 385, 503)
CURSOR_RECTS = (0x432BE7, 0x432F5C, 0x4331D5)


def local_buttons(va, count):
    """Draw physical button records on the local canvas, using a private stack copy."""
    dx, dy = startup.ORIGIN
    size = STRIDE * count + 4  # only the sentinel's first DWORD is read
    frame = (size + 3) & ~3
    a = _Assembler(va)
    a.emit("9c 60 81ec")
    a.u32(frame)
    a.emit("89c6 89e7 b9")  # EAX is the table, ESP the private copy
    a.u32(size)
    a.emit("fc f3a4 89e0 b9")
    a.u32(count)
    a.label("button")
    a.emit("8128")
    a.u32(dx)
    a.emit("816804")
    a.u32(dy)
    a.emit("83c035 49")
    a.branch("0f85", "button")
    a.emit("89e0")
    a.code.extend(startup._branch(0xE8, va + len(a.code), DRAW_BUTTONS))
    a.emit("81c4")
    a.u32(frame)
    a.emit("61 9d c3")
    return a.finish()


def coordinate_edits():
    dx, dy = startup.ORIGIN
    edits = []
    a = _Assembler(CODE)

    def transfer(opcode, target):
        a.code.extend(startup._branch(opcode, CODE + len(a.code), target))

    def hook(va, old, target, purpose):
        if isinstance(old, int):
            old = startup._branch(0xE8, va, old)
        edits.append((va, old, startup._branch(0xE8, va, target), purpose))

    def address():
        return CODE + len(a.code)

    def translate(offsets, target):
        entry = address()
        a.emit("9c")  # PUSHFD moves the first stacked argument to ESP + 8
        for opcode, delta in offsets:
            a.code.extend(startup._literal(opcode, delta))
        a.emit("9d")
        transfer(0xE9, target)
        return entry

    # Keep polling, pressed-button animation and cursor rectangles physical.
    # Initial draw and the nested Recruit return both compose onto the local
    # 640x480 surface, so give just these draws a translated descriptor copy.
    buttons = address()
    a.code.extend(local_buttons(buttons, len(BUTTON_X)))
    for va in (0x4339B1, 0x433E27):
        hook(va, DRAW_BUTTONS, buttons, "draw the Barracks controls on the local canvas")
    for i, x in enumerate(BUTTON_X):
        edits.append((BUTTONS + i * STRIDE, struct.pack("<II", x, 426), struct.pack("<II", x + dx, 426 + dy),
                      "move Barracks command input and animation to the visible button"))
    # The castle's building flags rebuild the middle three X positions.
    # Hidden X must remain off-screen after the local draw subtracts dx.
    for va, x in zip((0x433CF5, 0x433D11, 0x433D2D), BUTTON_X[1:4]):
        edits.append((va, startup._literal("b8", x), startup._literal("b8", x + dx),
                      "place an enabled Barracks command at its physical position"))
    for va in (0x433FA7, 0x433FB1, 0x433FBB):
        edits.append((va, startup._literal("b8", 1000), startup._literal("b8", 1920 + dx),
                      "keep an unavailable Barracks command outside both coordinate spaces"))

    # Recruit rebuilds the local surface before returning to the button poll.
    # Restore the primary for the final pressed/released redraw. Resolve both
    # globals relative to the runtime PC without new absolute relocations.
    hook(0x433A1F, 0x460EA0, address(), "resume primary button drawing after leaving Recruit")
    transfer(0xE8, 0x460EA0)
    a.emit("50 52 e800000000")
    pc = address()
    a.emit("5a 8d82")
    a.u32(0x51D4C0 - pc)
    a.emit("8982")
    a.u32(0x511230 - pc)
    a.emit("5a 58 c3")

    # Retain the native six-column and two-row tests, including their gaps.
    # Translate after the fixed-point shift, without changing global input.
    for va, shift, sub, compare, offset in (
        (0x433830, "d3f8", "2d", "83f87e", dx),
        (0x43383D, "d3fb", "81eb", "83fb4b", dy),
    ):
        hook(va, bytes.fromhex(shift + compare), address(), "match the Barracks unit grid to the centered slots")
        a.emit(shift + sub)
        a.u32(offset)
        a.emit(compare + " c3")

    # 432C0B already publishes centered slot pixels. Its cursor rectangle
    # and both lower-panel rectangles still use the original coordinates.
    cursor = translate((("81c2", dx), ("81c1", dx), ("81c3", dy), ("81442408", dy)), startup.CURSOR)
    for va in CURSOR_RECTS:
        hook(va, startup.CURSOR, cursor, "protect the physical cursor during a Barracks redraw")
    amount = translate((("81442408", dx), ("8144240c", dx), ("81442410", dy)), 0x40C150)
    hook(0x432C66, 0x40C150, amount, "place the Barracks gold total in its frame")
    edits.append((0x515100, struct.pack("<4h", 533, 20, 625, 99),
                  struct.pack("<4h", 533 + dx, 20 + dy, 625 + dx, 99 + dy),
                  "align the gold help region with the Barracks gold total"))
    for va, opcode, base, offset in ((0x432F94, "b9", 289, dy), (0x432F99, "bb", 220, dx)):
        edits.append((va, startup._literal(opcode, base), startup._literal(opcode, base + offset),
                      "draw the empty Barracks panel in its frame"))
    panel = translate((("81442410", dx), ("81442414", dy)), startup.RESTORE)
    hook(0x433273, startup.RESTORE, panel, "publish selected unit details from the local canvas")

    code = a.finish()
    if CODE + len(code) > LIMIT:
        raise ValueError("Barracks adapters exceed the tactical code gap")
    edits.append((CODE, bytes(len(code)), code, "Barracks adapters in unused tactical RX space"))
    return tuple(edits)
