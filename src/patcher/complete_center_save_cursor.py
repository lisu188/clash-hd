"""Keep the map pointer hidden across both menu slot return repaints."""

import struct

from .complete_center_cursor_restore import CURSOR, HIDE, REPAINT, SHOW
from .partial_tile_clip import _Assembler

SAVE, CANCEL_LOAD = 0x409CEA, 0x409D1C
REFRESH_SELECTION = 0x423B90
CODE, LIMIT = 0x631D00, 0x632000


def _jump(site, target, opcode=0xE9):
    return struct.pack("<Bi", opcode, target - site - 5)


def _pair(site, save):
    # REFRESH_SELECTION itself tail-jumps into REPAINT. Save refreshes the
    # selection first, while canceled Load does so after the explicit draw.
    draw = bytes.fromhex("b801000000")
    if save:
        return _jump(site, REFRESH_SELECTION, 0xE8) + draw + _jump(site + 10, REPAINT)
    return draw + _jump(site + 5, REPAINT, 0xE8) + _jump(site + 10, REFRESH_SELECTION)


def coordinate_edits():
    a = _Assembler(CODE)

    def save_and_locate_cursor():
        a.emit("9c 60 e800000000")  # PUSHFD / PUSHAD / call next
        pc = CODE + len(a.code)
        a.emit("58 8d80")
        a.u32(CURSOR - pc)

    # Under the menu hook both native repaints can show the pointer before
    # the bottom strip is complete. Reacquire its backing after both draws.
    # A successful Load returns before CANCEL_LOAD and skips this path.
    edits = []
    for site, name in ((SAVE, "Save"), (CANCEL_LOAD, "canceled Load")):
        old = _pair(site, site == SAVE)
        new = _jump(site, CODE + len(a.code)) + b"\x90" * (len(old) - 5)
        edits.append((site, old, new, f"Protect the map pointer across both {name} return draws."))
        save_and_locate_cursor()
        a.emit("83783800")  # visible flag at cursor + 0x38
        a.branch("0f84", name + "_hidden")
        a.code.extend(_jump(CODE + len(a.code), HIDE, 0xE8))
        a.emit("61 9d")
        a.branch("e8", name + "_draw")
        a.branch("e9", "show")
        a.label(name + "_hidden")
        a.emit("61 9d")
        a.label(name + "_draw")
        a.code.extend(_pair(CODE + len(a.code), site == SAVE))
    a.label("show")
    save_and_locate_cursor()
    a.code.extend(_jump(CODE + len(a.code), SHOW, 0xE8))
    a.emit("61 9d c3")
    code = a.finish()
    if CODE + len(code) > LIMIT:
        raise ValueError("Slot return cursor adapter exceeds reserved padding")
    return (*edits, (CODE, bytes(len(code)), code, "Restore a visible cursor from the completed map."))
