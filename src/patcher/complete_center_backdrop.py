"""Shade the visible adventure map behind owned windows in Complete HD.

All addresses are preferred VAs. The emitted code uses only relative branches
and image-base-relative memory. A successful native canvas entry owns one
snapshot until the matching leave. The four exterior blits never paint over
controls or animations in the native 640 by 480 rectangle.
"""

import struct

from .complete_center_battle_info import _branch
from .partial_tile_clip import _Assembler

BASE, CODE, LIMIT = 0x400000, 0x5A9000, 0x5AB000
SIZE_HEADER, STATE_HEADER, STATE = 0x4000C0, 0x400378, 0x64E000
ENTRY, MIRROR, EXIT = 0x5767A4, 0x5763A6, 0x576865
ENTER_NATIVE, LEAVE_NATIVE, VALID_ACTIVE = 0x576000, 0x576411, 0x576628
FADE, MENU, BLIT, PUBLISH = 0x405020, 0x40EC33, 0x4024E0, 0x4E9920
FADE_HEAD = bytes.fromhex("5156575583ec18")
COMPARE = bytes.fromhex("837c240800")
CLEAR = bytes.fromhex("31c0b900e90700fcf3abb900000000f3aa")
PHASE, PHYSICAL, PHYSICAL_PIXELS = 0x596000, 0x596004, 0x596040
MAP, PRIMARY, MEMORY_VTABLE = 0x5202E0, 0x51D4C0, 0x50EE24
MAP_OWNER, RENDERER = 0x40AD40, 0x5199D8
MENU_RETURN, RECOMPOSE, PRESENT = 0x62DDBA, 0x6329A1, 0x5638D0
MENU_TERRAIN = (32, 1040, 1695, 1063)
ACTIONS = (0x409CE0, 0x409D00, 0x451340)  # Save, Load, Options
PIXELS = 1920 * 1080
EXTERIOR = ((0, 0, 1919, 299), (0, 300, 639, 779),
            (1280, 300, 1919, 779), (0, 780, 1919, 1079))

# Unbacked RW tail of the last section. The resource bytes end at +0x17e.
SOURCE, TARGET, TABLE = STATE + 0x200, STATE + 0x600, STATE + 0xA00
ACTIVE, READY, HEADER, BUFFER = (STATE + x for x in (0xB00, 0xB04, 0xB08, 0xB0C))
SNAPSHOT = STATE + 0x1000
SHADED = SNAPSHOT + PIXELS
END = SHADED + PIXELS


class _Code(_Assembler):
    def address(self, name):
        return self.base + self.labels[name]

    def native(self, dest, op=0xE8):
        self.code.extend(_branch(self.base + len(self.code), dest, op))

    def ref(self, opcode, va):
        self.emit(opcode)
        self.u32(va - BASE)

    def store(self, va, value):
        self.ref("c785", va)
        self.u32(value)

    def check(self, va, value, reject):
        self.ref("83bd", va)
        self.emit(f"{value:02x}")
        self.branch("0f85", reject)

    def save(self):
        # Push flags and all registers, put the relocated module base in EBP.
        self.emit("9c60 fc e800000000")
        anchor = self.base + len(self.code)
        self.emit("5d81ed")
        self.u32(anchor - BASE)

    def copy(self, size):
        self.emit("b9")
        self.u32(size // 4)
        self.emit("f3a5")

    def snapshot(self):
        # EAX is the validated physical header. Never capture the live cursor.
        self.ref("8985", HEADER)
        self.emit("8b7004")
        self.ref("89b5", BUFFER)
        self.ref("8dbd", SNAPSHOT)
        self.copy(PIXELS)
        self.ref("8db5", PRIMARY + 0xDC)
        self.ref("8dbd", SOURCE)
        self.copy(1024)
        self.store(READY, 0)

    def restore(self):
        self.ref("8db5", SNAPSHOT)
        self.ref("8bbd", BUFFER)
        self.copy(PIXELS)


def _castle(a):
    a.label("enter")
    # Pass through the original EAX stack witness. Rejected nested entries
    # leave the original owner's snapshot alone.
    a.native(ENTER_NATIVE)
    a.save()
    a.emit("83f801")
    a.branch("0f85", "enter.done")
    a.ref("8b85", PHYSICAL)
    a.snapshot()
    a.store(ACTIVE, 1)
    a.label("enter.done")
    a.emit("619dc3")

    a.label("margin")
    # The native mirror already checked the thread, sizes and disjointness.
    # This first clear need not use the target palette. The primary is still
    # dark, and the actual fade supplies the palette before presentation.
    a.save()
    a.check(ACTIVE, 1, "clear")
    a.ref("3bbd", BUFFER)
    a.branch("0f85", "clear")
    a.check(READY, 1, "clear")
    a.ref("8db5", SHADED)
    a.copy(PIXELS)
    a.emit("619d fc c3")
    a.label("clear")
    a.emit("619d")
    a.code.extend(CLEAR)
    a.emit("c3")

    a.label("leave")
    a.native(LEAVE_NATIVE)
    a.save()
    a.emit("83f801")
    a.branch("0f85", "leave.done")
    a.check(ACTIVE, 1, "leave.done")
    a.store(ACTIVE, 0)
    a.store(READY, 0)
    a.ref("8b85", MAP)
    a.ref("3b85", HEADER)
    a.branch("0f85", "leave.done")
    a.emit("8b7804")
    a.ref("3bbd", BUFFER)
    a.branch("0f85", "leave.done")
    a.restore()
    a.label("leave.done")
    a.emit("619dc3")


def _fade(a):
    a.label("fade")
    a.save()
    a.check(ACTIVE, 1, "resume")
    a.ref("8db5", PRIMARY)
    a.emit("39f0")  # CMP EAX, ESI
    a.branch("0f85", "resume")
    a.emit("85d2")
    a.branch("0f84", "resume")
    a.emit("85db")
    a.branch("0f8e", "resume")
    a.native(VALID_ACTIVE)
    a.emit("83f801")
    a.branch("0f85", "resume")
    for field, saved in ((PHYSICAL, HEADER), (PHYSICAL_PIXELS, BUFFER)):
        a.ref("8b85", field)
        a.ref("3b85", saved)
        a.branch("0f85", "resume")
    # EDX is the destination palette of THIS screen. During a cross-fade the
    # current display palette can be all black. Facilities can change it again.
    a.emit("89d6")
    a.branch("e8", "translate")
    for index, (left, top, right, bottom) in enumerate(EXTERIOR):
        offset = top * 1920 + left
        width, rows = right - left + 1, bottom - top + 1
        a.ref("8db5", SHADED + offset)
        a.ref("8bbd", BUFFER)
        a.emit("81c7")
        a.u32(offset)
        if width == 1920:
            a.copy(width * rows)
        else:
            a.emit("ba")
            a.u32(rows)
            a.label(f"side.{index}")
            a.copy(width)
            for op in ("81c6", "81c7"):
                a.emit(op)
                a.u32(1920 - width)
            a.emit("4a")
            a.branch("0f85", f"side.{index}")
        # Same inclusive coordinates and stack order as the native full blit.
        a.ref("8b85", HEADER)
        a.ref("8d95", PRIMARY)
        for opcode, value in (("bb", left), ("b9", top), ("68", top),
                              ("68", left), ("68", bottom), ("68", right)):
            a.emit(opcode)
            a.u32(value)
        a.native(BLIT)
        a.emit("fc")
    a.label("resume")
    a.emit("619d")
    a.code.extend(FADE_HEAD)
    a.native(FADE + len(FADE_HEAD), 0xE9)


def _menu(a):
    a.label("menu")
    a.save()
    # ECX holds the previous renderer. Pushing a return address, flags and
    # registers moves the caller's [esp + 8] menu callback to [esp + 48].
    a.ref("8d85", MAP_OWNER)
    a.emit("39c1")
    a.branch("0f85", "menu.done")
    a.emit("8b542430")
    for callback in ACTIONS:
        a.ref("8d85", callback)
        a.emit("39c2")
        a.branch("0f84", "menu.valid")
    a.branch("e9", "menu.done")
    a.label("menu.valid")
    a.check(ACTIVE, 0, "menu.done")
    a.check(PHASE, 0, "menu.done")
    a.check(0x532048, 0, "menu.done")
    a.ref("8b85", MAP)
    a.emit("85c0")
    a.branch("0f84", "menu.done")
    a.emit("8138 80073804")
    a.branch("0f85", "menu.done")
    a.emit("83780400")
    a.branch("0f84", "menu.done")
    a.ref("8d95", MEMORY_VTABLE)
    a.emit("3990 b8000000")
    a.branch("0f85", "menu.done")
    a.ref("81bd", PRIMARY)
    a.u32(0x04380780)
    a.branch("0f85", "menu.done")
    a.check(PRIMARY + 0xD4, 8, "menu.done")
    a.store(ACTIVE, 2)
    a.snapshot()
    a.ref("8db5", SOURCE)
    a.branch("e8", "translate")
    a.ref("8db5", SHADED)
    a.ref("8bbd", BUFFER)
    a.copy(PIXELS)
    a.ref("8b85", HEADER)
    a.native(PUBLISH)
    a.emit("fc")
    # Keep the map owner's terrain pristine for a cancelled menu or new load.
    a.restore()
    a.store(READY, 0)
    a.store(ACTIVE, 0)
    a.label("menu.done")
    a.emit("619d 837c240c00 c3")  # replay CMP [caller ESP+8],0

    a.label("return")
    a.native(RECOMPOSE)
    # The ordinary redraw stops at row 1039. Its frame pass starts at 1064.
    # After the caller restores the map renderer and repaints the commands,
    # publish only the gap, from current terrain rather than a saved image.
    a.save()
    a.emit("83f801")
    a.branch("0f85", "return.done")
    a.check(PHASE, 0, "return.done")
    a.check(ACTIVE, 0, "return.done")
    a.ref("8d85", MAP_OWNER)
    a.ref("3985", RENDERER)
    a.branch("0f85", "return.done")
    for opcode, value in zip(("b8", "bb", "b9", "ba"), MENU_TERRAIN):
        a.emit(opcode)
        a.u32(value)
    a.native(PRESENT)
    a.label("return.done")
    a.emit("619dc3")


def _translate(a):
    # ESI points to 256 four-byte colors. Use the same result for every
    # repeat of a palette, even when the previous frame is already dimmed.
    a.label("translate")
    a.check(READY, 1, "palette")
    a.emit("56")
    a.ref("8dbd", TARGET)
    a.emit("b900010000 f3a7 5e")
    a.branch("0f84", "translated")
    a.label("palette")
    a.ref("8dbd", TARGET)
    a.copy(1024)
    a.ref("8db5", SOURCE)
    a.emit("83ec10 31db")  # three RGB components and the best squared distance
    a.label("color")
    # Half light, reduced saturation and a small cool lift in the shadows.
    # Work in the game's own RGB space, with no imported palette or image.
    for channel, weights in enumerate(((4, 3, 1), (2, 5, 1), (2, 3, 3))):
        a.emit("31c0")
        for i, weight in enumerate(weights):
            a.emit(f"0fb656{i:02x} 6bd2{weight:02x} 01d0")
        a.emit(f"c1e804 83c0{8 + channel * 4:02x} 894424{channel * 4:02x}")
    a.emit("c744240c ffffff7f 31c9")
    a.ref("8dbd", TARGET)
    a.label("nearest")
    a.emit("31c0")
    for channel in range(3):
        a.emit(f"0fb657{channel:02x} 2b5424{channel * 4:02x} 0fafd2 01d0")
    a.emit("3b44240c")
    a.branch("0f83", "next")
    a.emit("8944240c")
    a.ref("888c1d", TABLE)  # [EBP + EBX + TABLE_RVA] = CL
    a.label("next")
    a.emit("83c704 41 81f900010000")
    a.branch("0f82", "nearest")
    a.emit("83c604 43 81fb00010000")
    a.branch("0f82", "color")
    a.emit("83c410")
    a.ref("8d9d", TABLE)
    a.ref("8db5", SNAPSHOT)
    a.ref("8dbd", SHADED)
    a.emit("b9")
    a.u32(PIXELS)
    a.label("pixel")
    a.emit("ac d7 aa 49")  # LODSB, XLATB, STOSB, DEC ECX
    a.branch("0f85", "pixel")
    a.store(READY, 1)
    a.label("translated")
    a.emit("c3")


def emit():
    a = _Code(CODE)
    _castle(a)
    _fade(a)
    _menu(a)
    _translate(a)
    code = a.finish()
    if CODE + len(code) > LIMIT or a.relocations:
        raise ValueError("backdrop requires a bounded position-independent adapter")
    return code, {name: a.address(name) for name in a.labels}


def backdrop_edits():
    code, labels = emit()

    def redirect(site, size, target, opcode=0xE8):
        return _branch(site, labels[target], opcode) + b"\x90" * (size - 5)

    def word(value):
        return struct.pack("<I", value)

    yield "map-backdrop-storage", (
        (SIZE_HEADER, word(0x24F000), word(((END + 4095) & ~4095) - BASE),
         "Map the new zero-filled tail at the end of the image."),
        (STATE_HEADER, word(0x17E), word(END - STATE),
         "Reserve two private map surfaces and the dynamic palette table in writable memory."),
        (CODE, bytes(len(code)), code, "Shade only the already rendered map in the active display palette."),
    )
    yield "castle-backdrop", (
        (ENTRY, _branch(ENTRY, ENTER_NATIVE), redirect(ENTRY, 5, "enter"),
         "Take a clean snapshot only after the castle owns its native canvas."),
        (MIRROR, CLEAR, redirect(MIRROR, len(CLEAR), "margin"),
         "Keep the shaded margins on repeat mirror draws."),
        (FADE, FADE_HEAD, redirect(FADE, len(FADE_HEAD), "fade", 0xE9),
         "Publish only the four margins before fading in the active facility palette."),
        (EXIT, _branch(EXIT, LEAVE_NATIVE), redirect(EXIT, 5, "leave"),
         "Restore the undimmed pixels on the matching map handoff."),
    )
    yield "menu-backdrop", (
        (MENU, COMPARE, redirect(MENU, len(COMPARE), "menu"),
         "Shade Save, Load and Options only when entered from the ordinary map."),
        (MENU_RETURN, _branch(MENU_RETURN, RECOMPOSE), redirect(MENU_RETURN, 5, "return"),
         "Publish the last 24 terrain rows above the footer when the top menu closes."),
    )
