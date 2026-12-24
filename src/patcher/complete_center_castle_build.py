"""Upgrade the castle walls without a crash, and show a new building inside the castle window.

Two lines of the castle menu went wrong in every Complete HD build so far:

* "Walls upgrade" ended the game as soon as the pointer reached the line, in every castle
  that can have better walls. The menu's table ends at 0x513E8A. Its last three words say
  that this line has no hint, in any language. An early HD build took the zeros from 0x513E80
  on for free room and put code for the map's status panel there. So the game read code as
  the address of a hint and crashed. The Complete HD builds never run that code: 0x435DA0
  jumps over the only way in. Both places get their original bytes back.
* A new building fades into the castle's picture, then the bar writes the money that is left.
  Both went straight to the screen, at their 640x480 place in its upper left corner. The
  castle's own picture is 640x480 during the visit. So only the way to the screen moves.
"""

import struct

from . import complete_center_map_views as views
from . import complete_center_pages as pages
from .complete_center_battle_info import _branch

DX, DY, LIMIT = pages.DX, pages.DY, pages.LIMIT
CODE = 0x5AA250                                         # Behind the step for the last map row.
BLEND, COPY, BAR = 0x402BB0, 0x4024E0, 0x421010
BAR_AREA = 5, 5, 280, 64                                # The bar is 276x60 pixels large for every player.

TABLE, TABLE_END = 0x513E08, 0x513E8A                   # The castle menu: 10 bytes, then three lines of 40.
PANEL = 0x513E80, bytes.fromhex(
    "60 b8c0d45100 68ec030000 681d010000 68a9010000 8b15e0025200 68c2010000 bb1d010000"
    "b95e010000 e831e6eeff 61 b8d84c5400 e9f01ef2ff")
PANEL_JUMP = 0x435DA5, _branch(0x435DA5, PANEL[0], 0xE9), bytes.fromhex("b8d84c5400")     # mov eax, 0x544CD8
RESTORED = "menu-table"                                 # These edits only bring original bytes back.


def fade_in(at):
    """Blend old and new castle at the same place as before, but put the result into the window."""
    move = b"\x81\x44\x24\x10" + struct.pack("<I", DX) + b"\x81\x44\x24\x14" + struct.pack("<I", DY)
    return move + _branch(at + len(move), BLEND, 0xE9)


def money_bar(at):
    """Draw the bar into the castle's picture, then copy it from there into the window.

    Stands in for the call that drew it on the screen. The screen stays the target afterwards.
    """
    head = bytes.fromhex("60 e800000000")
    near = lambda va: struct.pack("<i", va - (at + len(head)))
    left, top, right, bottom = BAR_AREA
    code = head + b"\x5f\x8b\x87" + near(pages.PICTURE) + b"\x89\x87" + near(pages.WORK) + b"\x50"  # target = picture
    code += _branch(at + len(code), BAR) + b"\x58"
    for value in (DY + top, DX + left, bottom, right):
        code += b"\x68" + struct.pack("<I", value)
    code += b"\xb9" + struct.pack("<I", top) + b"\xbb" + struct.pack("<I", left) + b"\x31\xd2"  # xor edx, edx: the screen
    code += _branch(at + len(code), COPY)
    return code + b"\x8d\x87" + near(pages.SCREEN) + b"\x89\x87" + near(pages.WORK) + b"\x61\xc3"


PARTS = (("fade-in", fade_in, "Fade a new building in inside the castle window."),
         ("money-bar", money_bar, "Write the money that is left into the bar of the window."))


def steps():
    at = CODE
    if views.CODE + max(len(new) for _group, rows in views.view_edits() for va, _old, new, _ in rows if va == views.CODE) > CODE:
        raise ValueError("the castle steps begin inside the step for the last map row")
    for name, make, purpose in PARTS:
        code = make(at)
        yield name, at, code, purpose
        at += len(code)
    if at > LIMIT:
        raise ValueError("the castle steps leave their room")


STEP = {name: at for name, at, _code, _purpose in steps()}


def castle_edits():
    yield "castle-steps", tuple((at, bytes(len(code)), code, purpose) for _name, at, code, purpose in steps())
    yield RESTORED, (
        (PANEL[0], PANEL[1], bytes(len(PANEL[1])), "Give the castle menu's last line its empty hints back."),
        (*PANEL_JUMP, "Take back the unused jump to the code that stood there."),
    )
    yield "new-building", (
        pages._call(0x420CC1, BLEND, STEP["fade-in"], "Fade the new building in inside the window."),
        pages._call(0x420C29, COPY, pages.COPY, "Show the finished building inside the window."),
        pages._call(0x420C4F, BAR, STEP["money-bar"], "Write the money into the bar of the window."),
    )
