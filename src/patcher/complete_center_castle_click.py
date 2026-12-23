"""Keep the window and the last map row when the player opens a castle from the map.

A click on a castle reaches the overview while the default renderer 0x4617A0 is
active. Two earlier layers only handled an overview under the map renderer:

* The backdrop wraps the canvas entry in one more call. The caller check of the
  castle-entry layer measures fixed distances up the stack, so it refused the
  click and the 640x480 artwork went straight onto the 1920x1080 map.
* The way back paints the map before the caller makes it the active renderer
  again. The HD painter then skips the 24 rows of the last, partial tile row.
"""

import struct

from . import battle_hd_complete_castle_entry as entry
from . import complete_center_backdrop as bg
from . import complete_center_controls as controls
from .complete_center_battle_info import _branch

CODE, LIMIT = 0x5A9FD0, bg.LIMIT
CALLER, WITNESS = entry.GATE + 0x36, entry.GATE + 0x40


def map_return():
    """Claim the map for one repaint, then hand back the renderer that was active.

    EAX and ECX are free here: the native code reloads EAX and has saved ECX.
    """
    anchor = CODE + 5
    code = bytearray(b"\xe8" + bytes(4))                                             # call next
    code += b"\x58\x8d\x80" + struct.pack("<i", bg.RENDERER - anchor)                # eax = &renderer
    code += b"\x50\xff\x30"                                                          # keep address and value
    code += b"\x8d\x88" + struct.pack("<i", bg.MAP_OWNER - bg.RENDERER) + b"\x89\x08"
    code += b"\xb8" + struct.pack("<I", 1)
    code += _branch(CODE + len(code), controls.REPAINT)
    code += b"\x59\x58\x89\x08"
    code += _branch(CODE + len(code), controls.CONTINUE, 0xE9)
    return bytes(code)


def click_edits():
    painter = map_return()
    if CODE + len(painter) > LIMIT:
        raise ValueError("the map return adapter leaves its section")
    yield "castle-click", (
        (CALLER, bytes.fromhex("394c2448"), bytes.fromhex("394c244c"),
         "Look for the overview's call above the snapshot wrapper's return address."),
        (WITNESS, bytes.fromhex("8d4c2470"), bytes.fromhex("8d4c2474"),
         "Measure the original castle caller from inside the snapshot wrapper."),
    )
    yield "map-return-row", (
        (CODE, bytes(len(painter)), painter,
         "Repaint the map as its own renderer and restore the previous one."),
        (controls.RESTORE, _branch(controls.RESTORE, controls.MAP_CODE), _branch(controls.RESTORE, CODE),
         "Include the last partial tile row before the map fades in."),
    )
