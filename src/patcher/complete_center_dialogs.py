"""Translate localized dialogs and keep cursor help inside the physical display."""

import struct


CODE = 0x630400
LIMIT = 0x630600
ALLOC_SIZE = bytes.fromhex("b8 bc000000")


def coordinate_edits():
    edits, code = [], bytearray()

    def literal(va, opcode, old, new, purpose):
        def arg(value):
            return bytes.fromhex(opcode) + struct.pack("<i", value)

        edits.append((va, arg(old), arg(new), purpose))

    # Each routine derives its left edge from the localized sprite width.
    # Keep the native formulas, including explicit caller-supplied origins.
    for caption, x, y in (("Information", 0x4455DB, 0x4455B7), ("Message", 0x445724, 0x445700),
                          ("Notification", 0x446D65, 0x446D89)):
        literal(x, "b8", 640, 1920, caption + " horizontal centering")
        literal(y, "b8", 480, 1080, caption + " vertical centering")

    # Mode zero has a fixed 640-wide backing. Use the existing dynamic
    # height adapter outside tactical combat as well, without touching
    # tactical ownership, the surface size, or the restore path.
    edits.append((0x63244B, bytes.fromhex("740e"), bytes.fromhex("9090"),
                  "Center the wide message panel in non-battle scenes too."))

    # At these three allocation sites EAX still contains the zero-extended
    # sprite height. Overwrite the saved fixed Y before the first capture.
    # CALL and PUSHFD add eight bytes to the caller's stack offsets.
    for caption, x, site, y in (("Confirmation", 0x4469F6, 0x446A53, 0xA8),
                                ("New queen", 0x446FFD, 0x447054, 0xB0),
                                ("Queen message", 0x4473E2, 0x44741F, None)):
        literal(x, "b8", 640, 1920, caption + " left edge")
        target = CODE + len(code)
        code.extend(bytes.fromhex("9c f7d8 0538040000 d1f8"))  # (1080-height) >> 1
        if y is None:
            code.extend(bytes.fromhex("89c7"))  # This routine keeps Y in EDI.
        else:
            code.extend(bytes.fromhex("898424") + struct.pack("<I", y + 8))
        code.extend(b"\x9d" + ALLOC_SIZE + b"\xc3")
        edits.append((site, ALLOC_SIZE, struct.pack("<Bi", 0xE8, target - site - 5),
                      caption + " capture, render and restore at the vertical midpoint"))
    if CODE + len(code) > LIMIT:
        raise ValueError("dialog adapters exceed reserved RX space")
    edits.append((CODE, bytes(len(code)), bytes(code), "Preserve flags and replay the surface allocation size."))

    # Both help routines position the box by the physical pointer. Keep
    # inclusive bounds and move the origin by the *same* overflow amount.
    for axis, edge, maximum, sites in (
        ("right", 639, 1919, ((0x419866, "81ff"), (0x419872, "8d87"), (0x41987A, "b8"),
                              (0x44E48E, "3d"), (0x44E499, "2d"), (0x44E49E, "b9"))),
        ("bottom", 479, 1079, ((0x41988B, "81fa"), (0x419897, "8d82"), (0x41989D, "bb"),
                               (0x44E4B1, "81fb"), (0x44E4BD, "8d83"), (0x44E4C3, "bf"))),
    ):
        for va, opcode in sites:
            sign = -1 if opcode.startswith("8d") else 1
            literal(va, opcode, sign * edge, sign * maximum, "Keep cursor help inside the " + axis + " edge.")
    return tuple(edits)
