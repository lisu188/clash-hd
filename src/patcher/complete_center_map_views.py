"""Finish the 1920x1080 view of the map: moving water in its last row, and events in its middle.

The view shows 29 columns, 16 full rows and the upper part of a seventeenth. The game moves
its water, fires and flags only in the rows that it counts, so the last row stood still.

"Next castle" and the view of an event put their target three cells from the upper left
corner: near the middle of the 9x7 cells of a 640x480 map, but in the corner of this one.
"""

import struct

from . import complete_center_pages as pages
from .complete_center_battle_info import _branch

ROWS, SCROLL = 0x222E4, 0x222EC                         # In the game's data: rows of the map, first row in view.
VISIBLE = 17                                            # Sixteen full rows and the partial one.
CODE = max(at + len(code) for _name, at, code, _purpose in pages.steps())
LOOPS = 0x406FE1, 0x4072EF                              # Two loops ask for the row behind the last one.
CENTRE = 14, 8                                          # Cells left of and above the target, like for an army.


def last_row():
    """Answer the row behind the last visible one. EAX is the game's data; no other register changes."""
    code = b"\x52\x8b\x90" + struct.pack("<I", ROWS) + b"\x8b\x80" + struct.pack("<I", SCROLL)
    code += bytes([0x83, 0xC0, VISIBLE])                                  # add eax, 17
    return code + bytes.fromhex("39d0 7e02 89d0 5a c3")                   # but not behind the map's end


def view_edits():
    code = last_row()
    if CODE + len(code) > pages.LIMIT:
        raise ValueError("the row step leaves its room")
    old = b"\x8b\x80" + struct.pack("<I", SCROLL) + b"\x83\xc0\x10"
    yield "last-row-water", (
        (CODE, bytes(len(code)), code, "Count the partial last row, up to the end of the map."),
        *((site, old, _branch(site, CODE) + b"\x90" * 4, "Move the water in the last row too.") for site in LOOPS),
    )
    cells = lambda site, head, new: (site, bytes.fromhex(head) + b"\x03", bytes.fromhex(head) + bytes([new]))
    yield "event-view", (
        (*cells(0x418CE8, "83e8", CENTRE[0]), "Show the next castle in the middle column."),
        (*cells(0x418CF6, "83ea", CENTRE[1]), "Show the next castle in the middle row."),
        (*cells(0x418C2F, "83e8", CENTRE[0]), "Show an event in the middle column."),
        (*cells(0x418C4A, "83e8", CENTRE[1]), "Show an event in the middle row."),
    )
