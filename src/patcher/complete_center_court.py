"""CompleteHD 1920x1080 Court overlays, aligned to the centered 640x480 art."""

import struct

CODE, END = 0x62FC00, 0x630400
DX, DY = (1920 - 640) // 2, (1080 - 480) // 2
TEXT, COPY = 0x40C150, 0x4024E0


def _branch(site, target, opcode=0xE8):
    return struct.pack("<Bi", opcode, target - site - 5)


def _translate(entry, target, arguments):
    # The original call owns the return address. Adjust selected stack slots
    # after saving EFLAGS, then tail-jump with original registers and cleanup.
    code = bytearray(b"\x9c")
    for index, shift in arguments:
        code.extend(struct.pack("<BBBBI", 0x81, 0x44, 0x24, 8 + 4 * index, shift))
    code.append(0x9D)
    return bytes(code) + _branch(entry + len(code), target, 0xE9)


def coordinate_edits():
    edits = []

    # The name and rumor calls push left, right, y as their first arguments.
    # The three bar sprites are built on the local surface at y=107. Translate
    # only copy destinations so all five rows keep their native source bounds.
    text = _translate(CODE, TEXT, ((0, DX), (1, DX), (2, DY)))
    copy_entry = CODE + len(text)
    code = text + _translate(copy_entry, COPY, ((2, DX), (3, DY)))
    if CODE + len(code) > END:
        raise ValueError("Court adapters exceed reserved padding")
    edits.append((CODE, bytes(len(code)), code, "Adapt only Court text and bar copies to the primary surface."))
    for site in (0x44FE5C, 0x44FFFF, 0x450075, 0x4500E8, 0x45015B, 0x4505C0):
        edits.append((site, _branch(site, TEXT), _branch(site, CODE), "Center Court names and rumor text."))
    for site in (0x45037C, 0x4503C3, 0x45040D):
        edits.append((site, _branch(site, COPY), _branch(site, copy_entry), "Center the Court statistic bar destination."))

    def immediate(site, opcode, value, shift, reason):
        edits.append((site, struct.pack("<BI", opcode, value), struct.pack("<BI", opcode, value + shift), reason))

    for x_site, y_site, x, y in (
        (0x44FDF7, 0x44FDF2, 39, 199),  # rumor portrait
        (0x44FFE1, 0x44FFDC, 133, 8),
        (0x450048, 0x45003B, 299, 8),
        (0x4500C2, 0x4500C7, 465, 8),
        (0x45013A, 0x450135, 217, 52),
        (0x450593, 0x450586, 336, 52),
    ):
        immediate(x_site, 0xBB, x, DX, "Move the Court portrait or crest X with the background.")
        immediate(y_site, 0xB9, y, DY, "Move the Court portrait or crest Y with the background.")

    # Only the prisoner helper reads these three words. The portraits, frames
    # and both ransom text endpoints derive their X from the same column.
    columns = (11, 242, 466)
    edits.append((0x518DBC, struct.pack("<3H", *columns), struct.pack("<3H", *(x + DX for x in columns)),
                  "Center Court prisoner columns, retaining the native portrait and text insets."))
    immediate(0x44FCF7, 0xB9, 368, DY, "Move prisoner frames with the Court background.")
    immediate(0x44FD3B, 0xB9, 378, DY, "Move prisoner portraits with the Court background.")
    immediate(0x44FD69, 0x68, 461, DY, "Move prisoner ransom values with the Court background.")

    # Keep each descriptor at its original address. The prisoner selection
    # callback derives the slot from that address. Drawing, hit testing, cursor
    # exclusion and pressed-state redraws all use these same X/Y pairs.
    buttons = (
        (92, 362), (92, 402), (84, 440),
        (323, 362), (323, 402), (315, 440),
        (547, 362), (547, 402), (539, 440),
        (5, 58),  # Back
    )
    for row, (x, y) in enumerate(buttons):
        edits.append((0x518DC8 + 53 * row, struct.pack("<II", x, y), struct.pack("<II", x + DX, y + DY),
                      "Center the Court control and its native cursor target without changing its state."))
    return tuple(edits)
