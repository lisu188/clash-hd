"""Show every 640x480 page in the middle of the 1920x1080 screen, also after a game.

The main menu, its pages and the title pages of the missions are pictures of 640x480.
Five things went wrong with them:

* A game replaces the 640x480 main picture by one of the size of the screen, for the map.
  Nobody put the small one back. So behind a finished game the rows of every page lay side
  by side: the main menu, its pages, and the title page of each later mission.
* The second and the third title page of a mission are pictures of their own. The HD code
  centred the main picture only, so these two opened in the upper left corner.
* The page for several players wrote the names and the maps at their 640x480 place and
  waited for the clicks there. So nobody could choose a player, a name or a map.
* The picture of the team, which a hidden word opens on the map, kept and restored only a
  part of the screen.
* The map behind the save, load and options windows is shaded. But the pointer still held
  the bright piece of map that it had covered, and left it behind as a square.
"""

import struct

from . import battle_hd_complete_startup_slots as slots
from . import complete_center_backdrop as backdrop
from . import complete_center_lightning as lightning
from . import complete_center_window_places as places
from .complete_center_battle_info import _branch

W, H, DX, DY = places.W, places.H, places.DX, places.DY
CODE, LIMIT = 0x5AA150, places.LIMIT                    # Behind the lightning step.
PICTURE, WORK, SCREEN = 0x5202E0, 0x511230, 0x51D4C0    # Two pointers to pictures, and the screen itself.
SMALL = places.menu.STATE + 4                           # .hdstate: the main picture of the menus during a game.
FADE, CLEAR = 0x404F20, 0x404640
POINTER, COPY = slots.PADDING, slots._code()[1]         # The load page's own steps to the middle of the screen.
MOUSE, VISIBLE, HIDE, SHOW = 0x544CD8, 0x544D10, 0x460F90, 0x460EA0
SHADED = 0x5A943E                                       # The shading step shows the darker map here.
TEXT = 0x40BE50
STORE = 0x4E98B4                                        # mov [PICTURE], eax: the map's picture is ready.
CENTRE = 0x4E9950                                       # Skips the centring of all but the main picture.


def _near(anchor):
    return lambda va: struct.pack("<i", va - anchor)


def remember(at):
    """Keep the picture that the map's picture replaces.

    Stands in for "pop ebx; test eax, eax; je behind the store" and returns to the store or
    behind it. The caller restores every register. The store's operand names the pointer.
    """
    code = bytes.fromhex("59 5b 85c0 7505 83c105 ffe1")                # no picture: skip the store
    code += bytes.fromhex("8b5101 8b12 e800000000")                    # mov edx, [ecx + 1]; mov edx, [edx]
    near = _near(at + len(code))
    return code + b"\x5e\x89\x96" + near(SMALL) + b"\xff\xe1"           # mov [SMALL], edx; jmp ecx


def put_back(at):
    """Give the menus their picture back when a game ends, and clear the screen around it.

    Stands in for "mov ebx, [eax + 0x222F1]", the number of the finished mission.
    """
    head = bytes.fromhex("8b98f1220200 60 e800000000")
    near = _near(at + len(head))
    code = head + b"\x5f\x31\xd2\x87\x97" + near(SMALL)                 # xor edx, edx; xchg edx, [SMALL]
    work = b"\x8b\xb7" + near(PICTURE) + b"\x89\x97" + near(PICTURE)    # mov esi, [PICTURE]; mov [PICTURE], edx
    work += b"\x39\xb7" + near(WORK) + b"\x75\x06\x89\x97" + near(WORK)  # the work pointer, if it is the same
    work += bytes.fromhex("66813e") + struct.pack("<H", W)              # Is it the map's picture?
    delete = bytes.fromhex("89f0 8b8eb8000000 ba02000000 ff11")
    work += b"\x75" + bytes([len(delete)]) + delete
    work += b"\x8d\x87" + near(SCREEN)                                   # lea eax, [SCREEN]
    start = at + len(code) + 4
    work += _branch(start + len(work), CLEAR)
    return code + bytes.fromhex("85d2 74") + bytes([len(work)]) + work + b"\x61\xc3"


def fade_and_clear(at):
    """Fade the map out as before, then clear the screen around the smaller picture."""
    code = b"\x50" + _branch(at + 1, FADE) + b"\x58"
    return code + _branch(at + len(code), CLEAR, 0xE9)


def draw_head(at):
    """Draw a player's head. Its place is on the page, so move it when the target is the screen.

    Stands in for "inc esi; add edi, 53; call [ebp + 0x34]".
    """
    move = b"\x81\xc3" + struct.pack("<I", DX) + b"\x81\xc1" + struct.pack("<I", DY)
    code = bytes.fromhex("46 83c735 668138") + struct.pack("<H", 640)     # Is the target the main picture?
    return code + b"\x74" + bytes([len(move)]) + move + b"\xff\x65\x34"


def list_text(at):
    code = b"\x81\x44\x24\x04" + struct.pack("<I", DX) + b"\x81\x44\x24\x08" + struct.pack("<I", DY)
    return code + _branch(at + len(code), TEXT, 0xE9)


def show_shaded(at):
    """Show the shaded map with the pointer lifted, so that it keeps a shaded piece of it.

    Stands in for the call that shows the picture EAX. EBP is the base of the program.
    """
    field = lambda va: struct.pack("<I", va - backdrop.BASE)
    mouse = b"\x8d\x85" + field(MOUSE)                                    # lea eax, [MOUSE]
    code = b"\x50\x8b\x85" + field(VISIBLE) + b"\x87\x04\x24\x50" + mouse   # keep whether it is visible
    code += _branch(at + len(code), HIDE) + b"\x58"
    code += _branch(at + len(code), backdrop.PUBLISH) + b"\x59\xe3\x0b" + mouse
    return code + _branch(at + len(code), SHOW, 0xE9) + b"\xc3"


PARTS = (("remember", remember, "Keep the picture of the menus while a game runs."),
         ("put-back", put_back, "Put it back when the game ends, and clear the screen."),
         ("fade", fade_and_clear, "Fade out, then clear the screen."),
         ("head", draw_head, "Draw a head on the page or on the screen."),
         ("list", list_text, "Write a map's name on the centred page."),
         ("shaded", show_shaded, "Lift the pointer while the map gets darker."))


def steps():
    at = CODE
    if lightning.CODE + len(lightning.step()) > CODE:
        raise ValueError("the page steps begin inside the lightning step")
    for name, make, purpose in PARTS:
        code = make(at)
        yield name, at, code, purpose
        at += len(code)
    if at > LIMIT:
        raise ValueError("the page steps leave their room")


STEP = {name: at for name, at, _code, _purpose in steps()}


def _call(site, old, target, purpose):
    old = _branch(site, old) if isinstance(old, int) else bytes.fromhex(old)
    return site, old, _branch(site, target) + b"\x90" * (len(old) - 5), purpose


def _rows(purpose, *rows):
    return tuple((*row, purpose) for row in rows)


def page_edits():
    move = places._number
    yield "page-steps", tuple((at, bytes(len(code)), code, purpose) for _name, at, code, purpose in steps())
    yield "menu-after-game", (
        _call(STORE - 5, "5b85c07405", STEP["remember"], "Keep the 640x480 picture before the map's one."),
        _call(0x40BA83, "8b98f1220200", STEP["put-back"], "Leave a finished game through that step."),
    )
    yield "title-page", ((CENTRE, b"\x75\x13", b"\x90\x90", "Centre every picture that is 640 pixels wide."),)
    yield "players-page", (
        _call(0x448ED2, slots.CURSOR, POINTER, "Hide the pointer where a head is drawn."),
        _call(0x448F19, "46 83c735 ff5534", STEP["head"], "Draw a head at its place on the page."),
        _call(0x448D5F, slots.CURSOR, POINTER, "Hide the pointer where a name is written."),
        _call(0x448D7E, slots.RESTORE, COPY, "Clear a name's field."),
        *_rows("Write a name into its field.", move(0x448DBB, "05", 0x90, 0x90 + DY),
               move(0x448DC1, "68", 0x153, 0x153 + DX), move(0x448DC6, "68", 0xEF, 0xEF + DX)),
        _call(0x4493F8, slots.CURSOR, POINTER, "Hide the pointer where the maps are listed."),
        _call(0x449389, slots.RESTORE, COPY, "Clear a line of the list."),
        _call(0x4493C3, TEXT, STEP["list"], "Write a map's name."),
        *_rows("Click on a head.", move(0x448019, "3d", 0xB0, 0xB0 + DX), move(0x448226, "3d", 0xEC, 0xEC + DX),
               move(0x448239, "81ea", 0x81, 0x81 + DY)),
        *_rows("Click on a name.", move(0x448043, "3d", 0xEF, 0xEF + DX), move(0x44804A, "3d", 0x153, 0x153 + DX),
               move(0x448059, "81ea", 0x90, 0x90 + DY)),
        *_rows("Click on a map.", move(0x4480CF, "3d", 0x164, 0x164 + DX), move(0x4480D6, "3d", 0x1DD, 0x1DD + DX),
               move(0x4480E5, "81ea", 0x86, 0x86 + DY)),
    )
    yield "window-pointer", (_call(SHADED, backdrop.PUBLISH, STEP["shaded"], "Leave no bright square behind the pointer."),)
    yield "team-picture", (
        *_rows("Keep the whole screen.", move(0x451AED, "68", 479, H - 1), move(0x451AFA, "68", 639, W - 1)),
        _call(0x451B12, FADE, STEP["fade"], "Clear the screen around the picture."),
        *_rows("Put the whole screen back.", move(0x451BD9, "68", 479, H - 1), move(0x451BE2, "68", 639, W - 1)),
    )
