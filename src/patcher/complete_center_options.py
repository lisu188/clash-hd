"""Center both Complete HD Options screens and restore the map after Options."""

import struct

from . import battle_hd_complete_save_return as save_return


def _return_edits():
    # The top menu calls the Options action (descriptor field 0x5120CA) under
    # Render_DefaultRH. Its own repaint at 0x451640 precedes restoration of
    # the map owner. Extend the existing post-restore dispatch only on the
    # non-Save, non-Load path. EDI holds relocated EIP and EDX the callback.
    branch, repaint, done = 0x62DDA7, 0x62DDBA, 0x62DDBF
    code = 0x62DDC2
    anchor = save_return.DISPATCH + 12
    check = b"\x8d\x87" + struct.pack("<i", 0x451340 - anchor)  # lea eax, [edi+offset]
    check += b"\x39\xc2"  # cmp edx, eax
    check += struct.pack("<BbBb", 0x74, repaint - (code + 10), 0xEB, done - (code + 12))

    def jne(target):
        return b"\x0f\x85" + struct.pack("<i", target - branch - 6)

    return (
        (branch, jne(done), jne(code), "Check for Options after excluding Save and Load."),
        (code, bytes(len(check)), check, "Recompose the ordinary map frame and commands on Options return."),
    )


def coordinate_edits():
    # The in-game Options sprite is 377 x 303. Its original origin is
    # seven pixels above the center of the 640 x 480 canvas.
    dx, dy = 772 - 132, 389 - 82
    edits = []
    for va, opcode, value, delta, axis in (
        (0x4514D9, 0xBB, 132, dx, "left"),
        (0x4514DE, 0xB9, 82, dy, "top"),
    ):
        edits.append((va, struct.pack("<BI", opcode, value), struct.pack("<BI", opcode, value + delta),
                      f"Center the in-game Options background {axis}."))

    # Drawing and hit testing use the same local copy of each 53-byte
    # descriptor. Leave the state, sprite, hover and action bindings alone.
    buttons = ((181, 233), (181, 265), (181, 297), (181, 329), (412, 243), (412, 217))
    for index, (x, y) in enumerate(buttons):
        edits.append((0x519410 + 53 * index, struct.pack("<2I", x, y), struct.pack("<2I", x + dx, y + dy),
                      f"Move in-game Options button {index + 1} and its hit rectangle together."))

    # The startup background and buttons already follow the menu canvas.
    # Both screens use the first three dwords of a 36-byte slider record
    # for capture, restore and draw (0x44A510), seek and drag (0x44A6D0).
    for screen, base, left, top, sx, sy in (
        ("startup", 0x518600, 323, 140, 640, 300),
        ("in-game", 0x519380, 325, 127, dx, dy),
    ):
        for index in range(3):
            y = top + index * 26
            before = struct.pack("<3I", left, left + 150, y)
            after = struct.pack("<3I", left + sx, left + sx + 150, y + sy)
            edits.append((base + 36 * index, before, after,
                          f"Align {screen} Options slider {index + 1} drawing, backing and input."))
    return tuple(edits) + _return_edits()
