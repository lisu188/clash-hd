"""Center minimap navigation and anchor right-button details beside the click."""

import struct

from . import complete_center_battle_info as battle_info
from .complete_center_battle_info import UNIT, WALL, WALL_CALL, _branch
from .complete_center_camera import EXPANDED
from .framed_camera import MAP_DIMENSIONS, MAP_SCROLL
from .framed_input import MOUSE_X, MOUSE_Y, MOUSE_SHIFT
from .partial_tile_clip import _Assembler

# Unused executable padding after the AI presentation adapter and before turn return.
CODE, LIMIT = 0x631800, 0x631C00
MINIMAP, REDRAW, DONE = 0x40DC94, 0x40DCE7, 0x40DCF1
UNIT_CALLS = 0x408D40, 0x42391E, 0x441066, 0x44133E
BUILDING = 0x41FE39
CANVAS = 1920, 1080


def _focus():
    # The native routine already checked the minimap and translated the mouse
    # to world tiles (EBX, EAX) using its current scale. ESI is the game data.
    # Do both axes before writing either one. Invalid or unchanged tiles return
    # through the original epilogue without an unnecessary map redraw.
    a = _Assembler(CODE)
    a.emit("9c 60")
    for axis, tiles in enumerate(EXPANDED):
        suffix = str(axis)
        a.emit("8b96")
        a.u32(MAP_DIMENSIONS[axis])
        a.emit("4a 83fa63")                       # unsigned (dimension - 1) <= 99
        a.branch("0f87", "ignore")
        a.emit("39d3" if axis == 0 else "39d0")
        a.branch("0f87", "ignore")               # unsigned tile > last index
        a.emit(f"83ea{tiles - 1:02x}")
        a.branch("0f89", "max" + suffix)
        a.emit("31d2")                            # shorter than one full viewport
        a.label("max" + suffix)
        a.emit(("83eb" if axis == 0 else "83e8") + f"{tiles // 2:02x}")
        a.branch("0f89", "low" + suffix)
        a.emit("31db" if axis == 0 else "31c0")
        a.label("low" + suffix)
        a.emit("39d3" if axis == 0 else "39d0")
        a.branch("0f86", "high" + suffix)
        a.emit("89d3" if axis == 0 else "89d0")
        a.label("high" + suffix)
    a.emit("3b9e")
    a.u32(MAP_SCROLL[0])
    a.branch("0f85", "move")
    a.emit("3b86")
    a.u32(MAP_SCROLL[1])
    a.branch("0f84", "ignore")
    a.label("move")
    a.emit("899e")
    a.u32(MAP_SCROLL[0])
    a.emit("8986")
    a.u32(MAP_SCROLL[1])
    a.emit("61 9d")
    a.code.extend(_branch(CODE + len(a.code), REDRAW, 0xE9))
    a.label("ignore")
    a.emit("61 9d")
    a.code.extend(_branch(CODE + len(a.code), DONE, 0xE9))
    return a.finish()


def _details(entry):
    """Place right-button help by the mouse while preserving native argument registers."""
    a = _Assembler(entry)
    targets = {}
    # Unit and wall handlers take the save and draw origin in EAX, EDX.
    # Their native caller still owns the return address and stack arguments.
    for target, width, height in ((UNIT, 201, 116), (WALL, 188, 75)):
        targets[target] = entry + len(a.code)
        a.emit("9c 60 bb")
        a.u32(width)
        a.emit("bf")
        a.u32(height)
        a.branch("e8", "place")
        a.emit("8944241c 89542414 61 9d")
        a.code.extend(_branch(entry + len(a.code), target, 0xE9))

    # The building handler shares two stack locals between background save,
    # draw and restore. Use the same sprite zero dimensions as its save.
    # The return PC, pushfd and pushad add 40 to each original local offset.
    building = entry + len(a.code)
    a.emit("9c 60 8b7c2434 85ff")
    a.branch("0f84", "fallback")
    a.emit("8b3f 85ff")
    a.branch("0f84", "fallback")
    a.emit("0fb71f 0fb77f02")                      # EBX = width, EDI = height
    for op, size in zip(("8d43ff", "8d47ff"), CANVAS):
        a.emit(op + " 3d")                         # reject zero and oversized sprites
        a.u32(size - 1)
        a.branch("0f87", "fallback")
    a.branch("e8", "place")
    a.emit("89442438 89542448 61 9d c3")
    a.label("fallback")
    a.emit("894c2438 894c2448 61 9d c3")           # replay native ECX

    a.label("place")
    a.emit("e800000000")
    pc = entry + len(a.code)
    a.emit("5d 0fb68d")
    a.u32(MOUSE_SHIFT - pc)
    a.emit("83f91f")
    a.branch("0f87", "center")
    a.emit("8b85")
    a.u32(MOUSE_X - pc)
    a.emit("d3f8 8b95")
    a.u32(MOUSE_Y - pc)
    a.emit("d3fa")                                 # same shift as native map input
    for op, cap in (("3d", 1919), ("81fa", 1079), ("81fb", 1856), ("81ff", 984)):
        a.emit(op)
        a.u32(cap)
        a.branch("0f87", "center")

    # Leave room for the cursor. Flip each axis independently, then keep
    # the complete panel inside the map inset and above the command bar.
    for axis, end, gap, low in (("x", 1888, 32, 32), ("y", 1000, 16, 16)):
        x = axis == "x"
        a.emit("be")
        a.u32(end)
        a.emit("29de" if x else "29fe")           # ESI = last safe origin
        a.emit(("83c0" if x else "83c2") + f"{gap:02x}")
        a.emit("39f0" if x else "39f2")
        a.branch("0f8e", axis + "_done")
        a.emit(("83e8" if x else "83ea") + f"{2 * gap:02x}")
        a.emit("29d8" if x else "29fa")
        a.emit(("83f8" if x else "83fa") + f"{low:02x}")
        a.branch("0f8d", axis + "_positive")
        a.emit("b8" if x else "ba")
        a.u32(low)
        a.label(axis + "_positive")
        a.emit("39f0" if x else "39f2")
        a.branch("0f8e", axis + "_done")
        a.emit("89f0" if x else "89f2")
        a.label(axis + "_done")
    a.emit("c3")
    # Only for invalid pointer state or art larger than the normal safe inset.
    a.label("center")
    a.emit("b8")
    a.u32(CANVAS[0])
    a.emit("29d8 d1e8 ba")
    a.u32(CANVAS[1])
    a.emit("29fa d1ea c3")
    return targets, building, a.finish()


def coordinate_edits():
    code = _focus()
    targets, building, details = _details(CODE + len(code))
    code += details
    if CODE + len(code) > LIMIT:
        raise ValueError("Map focus adapters exceed the available padding")

    def extent(site, old, size):
        return (site, struct.pack("<BI", 0xB8, old), struct.pack("<BI", 0xB8, size),
                "Use the full primary dimensions in the interactive construction dialog centering calculation.")

    # The tactical predecessor already redirects these calls to centered
    # handlers. Repoint just these three verified sites to the new placement.
    combat = tuple((site, old, _branch(site, targets[WALL if site == WALL_CALL else UNIT]),
                    "Show tactical right-button unit or wall details beside the click.")
                   for site, _, old, _ in battle_info.coordinate_edits() if site in (*battle_info.UNIT_CALLS, WALL_CALL))
    if len(combat) != 3:
        raise ValueError("Tactical information callers changed")
    return (
        (MINIMAP, bytes.fromhex("3b9ee8220200"), _branch(MINIMAP, CODE, 0xE9) + b"\x90",
         "Center the requested minimap tile within legal world bounds and retain the original redraw."),
        *((site, _branch(site, UNIT), _branch(site, targets[UNIT]),
           "Show right-button unit details beside the clicked squad or portrait.")
          for site in UNIT_CALLS),
        *combat,
        (BUILDING, bytes.fromhex("894c2410894c2420"), _branch(BUILDING, building) + b"\x90" * 3,
         "Save, paint and restore map building details beside the pointer using the live sprite size."),
        extent(0x420316, 640, CANVAS[0]),
        extent(0x42033D, 480, CANVAS[1]),
        (CODE, bytes(len(code)), code, "Separate minimap navigation from pointer-relative inspection."),
    )
