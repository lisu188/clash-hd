"""Enter the main menu directly, preserving the game's other movie calls."""

import struct

# Normally the game starts at 16 bpp and the final intro sets up the
# 8-bit primary surface. It must exist before the first menu blit.
DEPTH, CALL = 0x4013E7, 0x4479F0
STARTUP = (
    (DEPTH, struct.pack("<BI", 0xBB, 16), struct.pack("<BI", 0xBB, 8),
     "Create the indexed menu surface instead of the 16-bit movie surface."),
    (CALL, b"\xe8" + struct.pack("<i", 0x447840 - (CALL + 5)), b"\x90" * 5,
     "Skip only the logo, intro films and their delay. Keep later movies enabled."),
)
