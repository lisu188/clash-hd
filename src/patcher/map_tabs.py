"""Keep the native System and Map tabs on the left and End Turn on the right."""

import struct

from . import complete_center_backdrop as bg, pe_extension as pe
from .complete_center_battle_info import _branch

SOURCE = "src/patcher/map_tabs.py"
GROUP = "adventure-map-tabs"
GAME, MENU, WORK, ART = 0x5202E4, 0x523F60, 0x511230, 0x523F5C
FONT, INDEX, COLOR = 0x520724, 0x520728, 0x51F28C
MOUSE, VISIBLE, HIDE, SHOW = 0x544CD8, 0x544D10, 0x460F90, 0x460EA0
COMPOSE, SPRITE = 0x40E957, 0x402850
# Private, zero-filled bytes between the map flags and the palette data.
CACHE, DAY = 0xB80, 0xB84


def _picture(a, state):
    # The game's compositor already selects the localized art and formats
    # the turn counter for this mission. Reuse it once per turn, then keep
    # the independent off-screen picture until the map resources go away.
    a.label("picture")
    a.ref("8bb5", GAME)
    a.emit("0fb786 f6220200")                    # movzx eax, day
    a.ref("3985", state + DAY)
    a.branch("0f85", "build")
    a.ref("8b85", state + CACHE)
    a.emit("85c0")
    a.branch("0f85", "ready")
    a.label("build")
    a.branch("e8", "drop")
    a.ref("8bb5", GAME)
    a.emit("0fb786 f6220200")
    a.ref("8985", state + DAY)
    for field in (WORK, MENU, FONT, INDEX, COLOR):
        a.ref("ffb5", field)
    a.store(state + CACHE, -1)
    a.native(COMPOSE)
    a.ref("8b85", MENU)
    a.ref("8985", state + CACHE)
    for field in (COLOR, INDEX, FONT, MENU, WORK):
        a.ref("8f85", field)
    a.label("ready")
    a.emit("c3")

    # The regular menu continues to hide the mouse and run its own input
    # loop. The extra call above stops immediately after writing the day.
    a.label("composed")
    a.save()
    a.ref("83bd", state + CACHE)
    a.emit("ff")
    a.branch("0f85", "interactive")
    a.emit("619d 83c404 c3")
    a.label("interactive")
    a.emit("619d")
    a.native(HIDE, 0xE9)

    a.label("release")
    a.save()
    a.branch("e8", "drop")
    a.emit("619d")
    a.native(0x40ED20, 0xE9)
    a.label("drop")
    a.emit("31c0")
    a.ref("8785", state + CACHE)
    a.emit("85c0")
    a.branch("0f84", "empty")
    a.emit("8b88b8000000 ba02000000 ff11")       # native picture destructor
    a.label("empty")
    a.emit("c3")


def _paint(a, width, state):
    a.label("tick")
    a.save()
    a.ref("8b85", GAME)
    a.emit("85c0")
    a.branch("0f84", "leave")
    a.ref("83bd", ART)
    a.emit("00")
    a.branch("0f84", "leave")

    a.branch("e8", "picture")
    a.ref("ffb5", VISIBLE)
    a.emit("833c2400")
    a.branch("0f84", "hidden")
    a.ref("8d85", MOUSE)
    a.native(HIDE)
    a.label("hidden")
    a.ref("8b85", state + CACHE)
    a.branch("e8", "split")
    a.emit("59 85c9")
    a.branch("0f84", "leave")
    a.ref("8d85", MOUSE)
    a.native(SHOW)
    a.label("leave")
    a.emit("619d")
    a.branch("e9", "hit")

    # Reuse the same two transparent blits for the open and idle menus.
    # Source coordinates remain local to the 640-wide work surface.
    a.label("open")
    a.save()
    a.branch("e8", "split")
    a.emit("619d c21000")
    a.label("split")
    a.emit("50 6a00 6a00 6a23 68ff000000 31c9 31db 31d2")
    a.native(SPRITE)
    a.emit("58 bb90010000")                      # right slice begins at x=400
    a.emit("6a00 68")
    a.u32(width - 240)
    a.emit("6a23 687f020000 31c9 31d2")
    a.native(SPRITE)
    a.emit("c3")


def _input(a, right):
    # The two original unsigned JA branches reject misses. Keep the map
    # interactive between the controls, including scrolling at the top.
    a.label("hit")
    a.emit("83fa1e")
    a.branch("0f82", "miss")
    a.emit("81fada000000")
    a.branch("0f86", "yes")
    a.emit("81fa")
    a.u32(right + 430)
    a.branch("0f82", "miss")
    a.emit("81fa")
    a.u32(right + 590)
    a.branch("0f86", "yes")
    a.label("miss")
    a.emit("85e4 c3")                            # TEST ESP,ESP gives CF=0 ZF=0
    a.label("yes")
    a.emit("39d2 c3")                            # CMP EDX,EDX gives ZF=1


def emit(start, state, width, centered):
    """Emit relative code and exact old/new rows for a centered parent."""
    pe._require(800 <= width <= 3840 and width % 2 == 0, "unsupported map width")
    shift = (width - 567) // 2 - 32
    right = width - 640
    a = bg._Code(start)
    _picture(a, state)
    _paint(a, width, state)
    _input(a, right)
    code = a.finish()
    pe._require(len(code) <= 512 and not a.relocations, "unbounded map tab helpers")
    rows = []

    def hook(va, original, label, tail=b""):
        old = _branch(va, original) if isinstance(original, int) else original
        new = _branch(va, a.address(label)) + tail
        pe._require(len(new) <= len(old), "map tab hook does not fit")
        rows.append((va, old, new.ljust(len(old), b"\x90"), "map tabs " + label))

    hook(0x40B095, 0x40ED20, "release")
    hook(0x40EA38, HIDE, "composed")
    hook(0x40EA53, centered + 0x24, "open")
    for va, tail, label in ((0x40E8D6, "907705", "tick"), (0x40EA91, "900f87ff000000", "hit")):
        branch = bytes.fromhex(tail)
        hook(va, _branch(va, centered + 0x33) + branch, label, branch)
    rows.append((0x40E8DE, bytes.fromhex("83f805"), bytes.fromhex("83f819"), "use the whole tab height"))
    # A dropdown saves and restores the primary's upper 400 rows.
    # Preserve the far corner too when a submenu opens a shaded window.
    for va in (0x40E93B, 0x40EBCC):
        rows.append((va, bytes.fromhex("687f020000"), b"\x68" + struct.pack("<I", width - 1),
                     "keep both corners in the map backing"))
    # Keep the castle's separate adapters. For map tabs only, draw,
    # highlight, restore and test the original left-hand coordinates.
    for delta in (0x1A, 0x29, 0x46, 0x53, 0x5B, 0x63):
        rows.append((centered + delta, struct.pack("<I", shift), bytes(4), "anchor map dropdown at left"))
    for va, x in ((0x512348, 30), (0x51234C, 121), (0x512354, 126), (0x512358, 218)):
        rows.append((va, struct.pack("<H", x + shift), struct.pack("<H", x), "anchor map tab hit test"))
    # Move both language-specific left limits and the common right limit.
    for va, op, x in ((0x40EB48, b"\xbb", 470), (0x40ECD6, b"\xbb", 430), (0x40EB72, b"\x81\xfa", 590)):
        rows.append((va, op + struct.pack("<I", x + shift), op + struct.pack("<I", x + right),
                     "keep the native End Turn bounds at the right edge"))
    return code, rows
