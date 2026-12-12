"""Center the 1080p Complete HD Lead troops / Auto dialog as one group."""

import struct


def coordinate_edits():
    # The native routine shared by army and building attacks subtracts the
    # sprite size, then halves each remainder. Both rosters, the prompt,
    # button hit tests and the dismissal rectangle reuse the resulting origin.
    def span(va, original, target, axis):
        return (va, struct.pack("<BI", 0xB8, original), struct.pack("<BI", 0xB8, target),
                f"Center Lead troops / Auto artwork and mouse bounds using the display {axis}.")

    return (span(0x41C969, 640, 1920, "width"), span(0x41C993, 480, 1080, "height"))
