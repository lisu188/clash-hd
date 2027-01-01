"""Repair the English Campaign button in the menu's private sprite buffer."""

from . import complete_center_backdrop as bg

SITE, LOAD, LANGUAGE = 0x447A6A, 0x405A90, 0x511130
GROUP = "english-campaign-label"
PURPOSE = "Spell and center Campaign in both English button states after loading the main menu."

# MAIN.S32 has a 4096-byte directory followed by one allocation. The English
# records are bases 6 and 9 plus language 1. Their text is in literal runs of
# 127 pixels. A shared suffix on the normal button makes its row pitch shorter.
SIZE, DIRECTORY = 89_450, 4096
PAYLOAD_FNV32 = 0xC662DA69
# Index, record start, first literal of row 13, encoded row pitch.
FRAMES = ((7, 0x5A21, 0x5C1F, 133), (10, 0x76DA, 0x7D51, 156))

# A small lowercase g drawn for this patch. The depressed lettering loses
# one row of x-height. Only ink is painted, leaving the metal visible inside.
_G = (
    "..##..#",
    ".##.##.",
    "##..##.",
    "##..##.",
    "##..##.",
    "##..##.",
    ".##.##.",
    "..#.##.",
    "....##.",
    "#..##..",
    ".###...",
)


def emit(start):
    """Call the original loader once. Preserve its return value, registers and flags."""
    a = bg._Code(start)
    a.native(LOAD)
    a.save()
    a.ref("80bd", LANGUAGE)
    a.emit("01")                            # other language columns share some literals
    a.branch("0f85", "leave")
    a.emit("85c0")
    a.branch("0f84", "leave")
    a.emit("83b8 04100000 24")              # 36 entries
    a.branch("0f85", "leave")
    a.emit("81b8 08100000")
    a.u32(SIZE)
    a.branch("0f85", "leave")
    a.emit("8b98 00100000 85db")            # EBX = allocation following the directory
    a.branch("0f84", "leave")
    a.emit("89de 81c6")
    a.u32(SIZE - DIRECTORY)
    a.branch("0f82", "leave")
    for index, record, _, _ in FRAMES:
        a.emit(f"8b50{4 * index:02x} 85d2")
        a.branch("0f84", "leave")
        a.emit("8b720a 29de 81fe")          # sprite data must follow its 10-byte header
        a.u32(record + 10 - DIRECTORY)
        a.branch("0f85", "leave")

    # Guard the entire encoded payload before either write, including the
    # run headers, back-references and ink. A second visit with the same
    # buffer, a translation or an independently corrected edition is a no-op.
    a.emit("89de ba")
    a.u32(0x811C9DC5)
    a.emit("b9")
    a.u32(SIZE - DIRECTORY)
    a.label("check")
    a.emit("3216 69d2")
    a.u32(0x01000193)
    a.emit("46 49")
    a.branch("0f85", "check")
    a.emit("81fa")
    a.u32(PAYLOAD_FNV32)
    a.branch("0f85", "leave")

    a.branch("e8", "masks")
    for rows in (_G, _G[:5] + _G[6:]):
        a.code.extend(int(row.replace(".", "0").replace("#", "1"), 2) for row in rows)
        a.emit("00")
    a.label("masks")
    a.emit("5e")                            # ESI advances through both masks
    for pressed, (_, _, row, pitch) in enumerate(FRAMES):
        # EDI points at row 10 (the dot on i), EBP at its new origin.
        # The narrower pressed label needs one more pixel of left shift.
        a.emit("8dbb")
        a.u32(row - DIRECTORY - 3 * pitch)
        a.emit(f"8d6f{0xff - pressed:02x}")
        a.emit("8d87")
        a.u32(3 * pitch + 97 - pressed)     # EAX = top left of the g
        a.emit("ba")
        a.u32(pitch)
        a.branch("e8", "insert")
    a.label("leave")
    a.emit("61 9d c3")

    # On a 154-pixel button the black lettering spans 39..114 or 41..112.
    # Tighten the gaps before m and p to balance the new descender. Swap
    # each ink pixel (115 and up, including edge shades) with the metal
    # underneath its destination. Move left runs forward and n backwards.
    a.label("insert")
    a.emit("50 53 6a0e 58")                 # preserve glyph and allocation, 14 rows
    a.label("row")
    for name, first, stop, dx in (("ca", 40, 58, 0), ("m", 58, 72, -1),
                                  ("pai", 72, 98, -2), ("n", 108, 98, 8)):
        a.emit(f"6a{first:02x} 59")
        a.label(name)
        a.emit("8a1c0f 80fb73")
        a.branch("0f82", name + "_next")
        a.emit(f"865c0d{dx & 255:02x} 881c0f")
        a.label(name + "_next")
        a.emit("41" if first < stop else "49")
        a.emit(f"80f9{stop:02x}")
        a.branch("0f85", name)
    a.emit("01d7 01d5 48")
    a.branch("0f85", "row")
    a.emit("5b 5f")
    a.label("glyph")
    a.emit("ac 84c0")
    a.branch("0f84", "done")
    a.emit("6a07 59")
    a.label("bit")
    a.emit("d0e8")
    a.branch("0f83", "blank")
    a.emit("c6440fff73")
    a.label("blank")
    a.emit("49")
    a.branch("0f85", "bit")
    a.emit("01d7")
    a.branch("e9", "glyph")
    a.label("done")
    a.emit("c3")
    return a.finish()


def hook(start):
    return SITE, bg._branch(SITE, LOAD), start, PURPOSE
