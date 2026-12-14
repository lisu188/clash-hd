"""Refresh the software pointer's saved pixels on 1080p in-game Options exit."""

import struct

from .partial_tile_clip import _Assembler

CODE, LIMIT = 0x631000, 0x631400
OPTIONS_RETURN = 0x451640
REPAINT = 0x418700
CURSOR, HIDE, SHOW = 0x544CD8, 0x460F90, 0x460EA0


def _branch(site, target, opcode=0xE8):
    return struct.pack("<Bi", opcode, target - site - 5)


def coordinate_edits():
    # The menu still owns the render hook at this call, so the map takes
    # its fallback path. That path clamps the cursor band to row 463 and
    # can show the cursor before the final lower strip has been replaced.
    # An OK click below that band leaves Options pixels in the cursor cache.
    a = _Assembler(CODE)

    def transfer(target, opcode=0xE8):
        a.code.extend(_branch(CODE + len(a.code), target, opcode))

    def save_and_locate_cursor():
        a.emit("9c 60 e800000000")  # PUSHFD, PUSHAD, call next
        pc = CODE + len(a.code)
        a.emit("58 8d80")  # EAX = relocated cursor object
        a.u32(CURSOR - pc)

    save_and_locate_cursor()
    a.emit("83783800")  # visible flag at cursor + 0x38
    a.branch("0f84", "hidden")
    transfer(HIDE)
    a.emit("61 9d")
    transfer(REPAINT)
    # Reacquire the backing from the finished primary. Preserve the native
    # repaint result, registers and flags across pointer drawing.
    save_and_locate_cursor()
    transfer(SHOW)
    a.emit("61 9d c3")
    a.label("hidden")
    a.emit("61 9d")
    transfer(REPAINT, 0xE9)
    code = a.finish()
    if CODE + len(code) > LIMIT:
        raise ValueError("Options cursor adapter exceeds reserved padding")
    return (
        (OPTIONS_RETURN, _branch(OPTIONS_RETURN, REPAINT), _branch(OPTIONS_RETURN, CODE),
         "Keep the pointer hidden until the entire Options return repaint finishes."),
        (CODE, bytes(len(code)), code, "Refresh the map under a previously visible cursor only."),
    )
