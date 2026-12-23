"""Keep the map's frame, caption box and action bar right while the player uses its menus.

Three things went wrong at 1920x1080:

* All, Buildings, Units and None in the "map" menu repaint the map from inside the
  menu, while the default renderer 0x4617A0 is active. The HD painter serves only the
  map renderer, so its native fallback drew the frame with the wrong pattern.
* Save, Load and Options shade the whole screen, the caption box included. The repair
  behind them leaves the box out, because a caption may stand there. So it stayed grey
  until the pointer rested on something else, and a selected army lost its line.
* "Building" replaces the six action buttons with road, trap, treasure, Keep, fortress
  and castle. These kept their 640x480 places, and the HD painter draws the ordinary
  six after every repaint. So the build menu was invisible and nothing could be built.
"""

import struct

from . import complete_center_keep_return as keep
from .complete_center_battle_info import _branch
from .framed_viewport import FramedViewport

controls = keep.controls
bg = keep.click.bg
FILTERS = {"all": 0x40DE12, "units": 0x40DE52, "buildings": 0x40DE92, "none": 0x40DEC1}
CODE, LIMIT = 0x5AA000, keep.click.LIMIT
RETURN = bg.emit()[1]["return"]                 # Repairs the frame, the buttons and the last map rows.
CAPTION = 0x526EF4                              # The saved background of the caption box, or zero.

NATIVE_BAR = 416, 400
BAR = FramedViewport(1920, 1080).action_bar
CELL, RECORD = (64, 32), 0x35
# The build menu, and its two copies: one while a road gets its direction, one while a trap gets
# its place. Each entry names the bar cell, 0..5, that the record covers.
BUILD, ROAD, TRAP = 0x511BC0, 0x51438C, 0x5146C0
GROUPS = {BUILD: (0, 1, 2, 3, 4, 5), ROAD: (0, 1, 2, 3, 4, 5), TRAP: (0, 2, 3, 4, 5, 1)}
OVERLAY = 0x52698C                              # Draws the arrows or the place over the map, or zero.
MODES = {ROAD: 0x425120, TRAP: 0x429EC0}        # The value of OVERLAY that belongs to each copy.
DRAW_GROUP = 0x419D80
OPENED, CLOSED = 0x40A112, 0x40A202             # The menu draws its group, and at its end the ordinary one.
PAINTER = 0x563831                              # The HD painter draws the action bar.
STATE = 0x596F48                                # Zero padding of the writable .hdstate: is the menu open?


def filter_repaint():
    """Repaint as the map. The menu keeps the previous renderer in ECX meanwhile."""
    return b"\x51" + _branch(CODE + 1, keep.CLAIM) + b"\x59\xc3"


AFTER = CODE + len(filter_repaint())


def window_return():
    """Repair the map as before, then let the game write its caption box again.

    The caller restores every register and the flags. The game's own routine shows the
    selected army, or an empty box. The repair answers 1 only on a complete map.
    """
    code = bytearray(_branch(AFTER, RETURN))
    code += bytes.fromhex("83f801 7514")                                 # cmp eax, 1; jne done
    code += b"\xe8" + bytes(4)                                           # call next
    anchor = AFTER + len(code)
    code += b"\x5f\x83\xbf" + struct.pack("<i", CAPTION - anchor) + b"\x00"
    code += bytes.fromhex("7405")                                        # je done
    code += _branch(AFTER + len(code), controls.CONTINUE)
    code += b"\xc3"                                                      # done
    return bytes(code)


def _remember(address, is_open):
    """Note whether the build menu is open, then draw the group in EAX. ECX is free at both calls."""
    code = b"\xe8" + bytes(4) + b"\x59\xc7\x81" + struct.pack("<iI", STATE - (address + 5), is_open)
    return code + _branch(address + len(code), DRAW_GROUP, 0xE9)


OPEN = AFTER + len(window_return())
CLOSE = OPEN + len(_remember(OPEN, 1))
PANEL = CLOSE + len(_remember(CLOSE, 0))


def current_group():
    """Draw the group in use instead of the ordinary one in EAX while the build menu is open.

    ECX and EDX are free at the only caller. Every address is relative to the pushed one.
    """
    anchor = PANEL + 5
    near = lambda va: struct.pack("<i", va - anchor)
    chosen = b"\x8b\x91" + near(OVERLAY) + bytes.fromhex("29ca")          # mov edx, [OVERLAY]; sub edx, ecx
    chosen += b"\x8d\x81" + near(BUILD)                                  # lea eax, [BUILD]
    for group, overlay in MODES.items():
        chosen += b"\x81\xfa" + near(overlay) + bytes.fromhex("7506")     # cmp edx, overlay; jne next
        chosen += b"\x8d\x81" + near(group)                              # lea eax, [group]
    code = b"\xe8" + bytes(4) + b"\x59\x83\xb9" + near(STATE) + b"\x00"   # cmp [STATE], 0
    code += b"\x74" + bytes([len(chosen)]) + chosen                      # je draw
    return code + _branch(PANEL + len(code), DRAW_GROUP, 0xE9)


def place(cell, origin):
    return origin[0] + CELL[0] * (cell % 3), origin[1] + CELL[1] * (cell // 3)


def menu_edits():
    codes = ((CODE, filter_repaint()), (AFTER, window_return()), (OPEN, _remember(OPEN, 1)),
             (CLOSE, _remember(CLOSE, 0)), (PANEL, current_group()))
    if PANEL + len(current_group()) > LIMIT:
        raise ValueError("the map menu adapters leave their section")
    first, second, opened, closed, panel = ((va, bytes(len(new)), new) for va, new in codes)
    yield "map-menu", (
        (*first, "Repaint the map as its own renderer and keep the menu's register."),
        *((site, _branch(site, controls.REPAINT), _branch(site, CODE),
           f"Show the minimap choice '{name}' with a full map repaint.") for name, site in FILTERS.items()),
    )
    yield "menu-caption", (
        (*second, "Write the caption box again behind the frame repair."),
        (bg.MENU_RETURN, _branch(bg.MENU_RETURN, RETURN), _branch(bg.MENU_RETURN, AFTER),
         "Leave Save, Load and Options through that step."),
    )
    yield "build-menu", (
        (*opened, "Note that the build menu is open, then draw it."),
        (*closed, "Note that it is closed, then draw the ordinary buttons."),
        (*panel, "Draw the group that belongs on the action bar now."),
        *((site, _branch(site, DRAW_GROUP), _branch(site, target), purpose) for site, target, purpose in (
            (OPENED, OPEN, "Open the build menu through the note."),
            (CLOSED, CLOSE, "Close the build menu through the note."),
            (PAINTER, PANEL, "Let every map repaint keep the open build menu."))),
        *((group + RECORD * i, struct.pack("<2i", *place(cell, NATIVE_BAR)),
           struct.pack("<2i", *place(cell, (BAR.left, BAR.top))), "Put a build menu button on the action bar.")
          for group, cells in GROUPS.items() for i, cell in enumerate(cells)),
    )
