"""A menu-palette notice using the native wait and backing-surface lifetime.

Only the two integrated menu callers select this style. Ordinary map notices
keep their parchment. No artwork or palette is copied into the executable.
"""
from __future__ import annotations

from .native_start import _Body, _body

PRIMARY, DEVICE, PALETTE = 0x51D4C0, 0x511230, 0x543D80
FONT, REMAP, ACTIVE_FONT, TEXT = 0x40BAE0, 0x40C1F0, 0x520728, 0x40BEE0
TEXT_CURSOR = 0x511EC0
MESSAGE, ALLOCATE, SURFACE = 0x445360, 0x461C00, 0x403D70
CONSTRUCT, MEMORY_VTABLE, COPY = 0x401E00, 0x50EE24, 0x4024E0
LEFT, TOP, WIDTH, HEIGHT = 760, 480, 400, 120
SITES = {0x4453EC: "83fb010f8324040000", 0x4457BA: "b8c0d45100"}


def _nearest(a: _Body):
    """EAX=gray level; return the nearest index in the menu's RGB palette."""
    a.emit("60 89c5 31c9 31d2 bfffffffff")
    a.ptr("be", PALETTE)
    a.label("color")
    a.emit("0fb606 29e8 0fafc0")
    for offset in (1, 2):
        a.emit(f"0fb65e{offset:02x} 29eb 0fafdb 01d8")
    a.emit("39f8")
    a.branch("0f83", "next")
    a.emit("89c7 89ca")
    a.label("next")
    a.emit("83c603 41 81f900010000")
    a.branch("0f82", "color")
    a.emit("8954241c 61 c3")


def _draw(a: _Body, s):
    a.emit("60 fc")
    # The primary is a DirectDraw device, not a linear pixel allocation.
    # Construct an independent, bounded memory view and blit it natively.
    a.ptr("b8", s["xl_notice_surface"])
    a.imm("ba", WIDTH)
    a.imm("bb", HEIGHT)
    a.transfer(CONSTRUCT)
    a.emit("c74004")
    a.absolute(s["xl_notice_pixels"], "menu notice owned pixels")
    a.emit("c780b8000000")
    a.absolute(MEMORY_VTABLE, "menu notice memory surface methods")
    for inset, gray in ((0, 32), (1, 240), (3, 205)):
        a.imm("b8", gray)
        a.transfer(s["xl_notice_gray"])
        a.ptr("bf", s["xl_notice_pixels"] + inset * WIDTH + inset)
        a.imm("ba", HEIGHT - 2 * inset)
        a.label(f"row{inset}")
        a.imm("b9", WIDTH - 2 * inset)
        a.emit("f3aa")
        a.imm("81c7", 2 * inset)
        a.emit("4a")
        a.branch("0f85", f"row{inset}")
    for value in (TOP, LEFT, HEIGHT - 1, WIDTH - 1):
        a.imm("68", value)
    a.emit("31db 31c9 31d2")
    a.ptr("b8", s["xl_notice_surface"])
    a.transfer(COPY)
    a.ptr("c705", DEVICE)
    a.absolute(PRIMARY, "menu notice drawing surface")
    a.imm("b8", 18)
    a.transfer(FONT)
    # PUSHAD adds 32 bytes to the native message's local text pointer.
    a.emit("ff742428")
    a.imm("b8", LEFT + 20)
    a.imm("ba", LEFT + WIDTH - 21)
    a.imm("bb", TOP + 30)
    a.imm("b9", 6)  # centered multiline text, including explicit newlines
    a.transfer(TEXT)
    a.emit("61")
    a.transfer(0x4453F9, "e9")


def _open(a: _Body, s):
    # EAX is one bounded literal message, selected by the caller's language.
    a.emit("9c 60")
    a.ptr("813d", PRIMARY)
    a.u32(1080 << 16 | 1920)
    a.branch("0f85", "done")
    a.ptr("833d", PRIMARY + 0xD4)
    a.emit("08")
    a.branch("0f85", "done")
    for address in (ACTIVE_FONT, DEVICE, TEXT_CURSOR, s["xl_notice_active"]):
        a.ptr("ff35", address)
    a.imm("b8", 18)
    a.ptr("ba", PALETTE)
    a.transfer(REMAP)
    a.ptr("c705", s["xl_notice_active"])
    a.u32(1)
    a.ptr("c705", TEXT_CURSOR)
    a.u32(-1)
    a.emit("8b44242c")  # saved EAX under the four saved globals
    a.imm("ba", 2)
    a.transfer(MESSAGE)
    for address in (s["xl_notice_active"], TEXT_CURSOR, DEVICE):
        a.ptr("8f05", address)
    a.emit("58")
    a.transfer(FONT)
    a.label("done")
    a.emit("61 9d c3")


def install(plan) -> int:
    for va, before in SITES.items():
        if plan.read(va, len(bytes.fromhex(before))) != bytes.fromhex(before):
            raise ValueError(f"wrong XL notice old bytes at {va:08X}")
    s = plan.symbols
    plan.data("xl_notice_active", bytes(4))
    plan.data("xl_notice_surface", bytes(188))
    plan.data("xl_notice_pixels", bytes(WIDTH * HEIGHT))
    for name, emit in (("notice_gray", _nearest), ("menu_message", lambda a: _open(a, s))):
        body, fields = _body(emit)
        plan.code("xl_" + name, body, fixups=fields)

    def layout(a):
        a.ptr("833d", s["xl_notice_active"])
        a.emit("01")
        a.branch("0f85", "native")
        a.imm("be", TOP)
        a.imm("bf", LEFT)
        a.emit("c7442414")
        a.u32(WIDTH)
        a.emit("c744241c")
        a.u32(HEIGHT)
        a.imm("b8", 188)
        a.transfer(ALLOCATE)
        a.emit("85c0")
        a.transfer(0x445783, "0f84")
        a.imm("ba", WIDTH)
        a.imm("bb", HEIGHT)
        a.transfer(SURFACE)
        a.transfer(0x445783, "e9")
        a.label("native")
        a.emit("83fb01")
        a.transfer(0x445819, "0f83")
        a.transfer(0x4453F5, "e9")

    def paint(a):
        a.emit("9c")
        a.ptr("833d", s["xl_notice_active"])
        a.emit("01")
        a.branch("0f84", "menu")
        a.emit("9d")
        a.ptr("b8", PRIMARY)
        a.transfer(0x4457BF, "e9")
        a.label("menu")
        a.emit("9d")
        _draw(a, s)

    for va, emit in ((0x4453EC, layout), (0x4457BA, paint)):
        body, fields = _body(emit)
        plan.hook(va, bytes.fromhex(SITES[va]), body,
                  "Use a menu-palette panel only for integrated menu failures",
                  fixups=fields, resume=False)
    return s["xl_menu_message"]
