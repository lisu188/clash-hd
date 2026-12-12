"""Center the 1080p map footer and its primary-surface tooltip together."""

import struct


def coordinate_edits():
    # The 324-pixel FRAME 5 sprite surrounds a 314-pixel text box with
    # five pixels of trim on each side. All bounds here are inclusive.
    shift = (1920 - 324) // 2 - 795
    edits = []

    def translate(va, opcode, value, purpose):
        old = opcode + struct.pack("<I", value)
        new = opcode + struct.pack("<I", value + shift)
        edits.append((va, old, new, purpose))

    for context, left, right in (
        ("map render hook", 0x40ADA8, 0x40ADA3),
        ("game entry", 0x40B7A4, 0x40B79F),
        ("army attack return", 0x41B1C1, 0x41B1B7),
        ("building attack return", 0x41BC30, 0x41BC26),
    ):
        translate(left, b"\xb8", 800, context + " tooltip left")
        translate(right, b"\xba", 1113, context + " tooltip right")

    # Change just the comparison literals. The adjacent absolute addresses
    # are loader relocations. The presenter reads the live bounds directly.
    translate(0x56363A, b"", 800, "require the centered tooltip left edge on map return")
    translate(0x56365A, b"", 1113, "require the centered tooltip right edge on map return")

    # Both frame painters clip the native sprite to its own destination.
    for block in (0x563382, 0x5646C9):
        translate(block, b"\x68", 1118, "map footer clip right")
        translate(block + 10, b"\x68", 795, "map footer clip left")
        translate(block + 18, b"\xbb", 795, "map footer sprite origin")
    return tuple(edits)
