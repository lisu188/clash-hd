"""Right-button unit names in the centered Lead troops / Auto prompt."""

from .complete_center_battle_info import _branch
from .partial_tile_clip import _Assembler

# Unused tail after the pinned Barracks adapter, before Recruit.
CODE, LIMIT = 0x630700, 0x630A00
SITE, POLL, HELP = 0x41CE6B, 0x4605D0, 0x44E350
OWNER, PROMPT = 0x5199D8, 0x4617A0
PRIMARY, DRAW = 0x51D4C0, 0x511230
CURSOR, SHIFT, LANGUAGE = 0x544CD8, 0x54512C, 0x511130
TYPES = 0x512568
NAME_TABLE = (0x5123CC, 0x512558)
NAME_TEXT = (0x4ED56D, 0x4ED910)


def coordinate_edits():
    a = _Assembler(CODE)

    def call(target):
        a.code.extend(_branch(CODE + len(a.code), target))

    def relative(op, va):
        a.emit(op)
        a.u32(va - pc)

    def reject(op):
        a.branch(op, "return")

    # Poll exactly once, then preserve its result for the original left click
    # test at 41CE75. The native dialog stack is below our return PC and
    # PUSHFD/PUSHAD. No state persists across polls or unit changes.
    call(POLL)
    a.emit("9c 60 e800000000")
    pc = CODE + len(a.code)
    a.emit("5d")
    frame = 4 + 36
    relative("8a85", CURSOR + 0x2C)
    a.emit("2403 3c02")
    reject("0f85")
    relative("8d85", PROMPT)
    relative("3985", OWNER)
    reject("0f85")
    relative("8d85", PRIMARY)
    relative("3985", DRAW)
    reject("0f85")
    a.emit("8138 80073804")
    reject("0f85")
    relative("0fb68d", SHIFT)
    a.emit("83f91f")
    reject("0f87")
    relative("8bb5", CURSOR + 0x24)
    relative("8bbd", CURSOR + 0x28)
    a.emit("d3fe d3ff 81fe80070000")  # signed shifts, unsigned bounds
    reject("0f83")
    a.emit("81ff38040000")
    reject("0f83")

    # Both rosters start 110 pixels below the dialog origin. There are
    # three rows of four portraits. Skip the gutters between the 33x64
    # artwork/strength rectangles on their 48x76 pitch.
    a.emit("89f8 2b8424")
    a.u32(frame + 0xEC)
    a.emit("83e86e 3de4000000")
    reject("0f83")
    a.emit("31d2 bb4c000000 f7f3 83fa40")
    reject("0f83")
    a.emit("29d7 c1e710 8d0c8500000000")  # packed top, row * 4
    a.emit("89f0 2b8424")
    a.u32(frame + 0xF0)
    # Right and left counts live at +104/+108. Each base pointer is
    # twelve bytes after its count. The right roster can include a garrison.
    a.emit("8d9c24")
    a.u32(frame + 0x104)
    a.emit("3d73010000")
    a.branch("0f83", "right")
    a.emit("83e812 83c304 833b0a")
    reject("0f87")
    a.branch("e9", "column")
    a.label("right")
    a.emit("2d73010000 833b0c")
    reject("0f87")
    a.label("column")
    a.emit("3dc0000000")
    reject("0f83")
    a.emit("53 31d2 bb30000000 f7f3 5b 83fa21")
    reject("0f83")
    a.emit("29d6 09f7 01c1 3b0b")
    reject("0f83")
    a.emit("8b5b0c 81fb00000100")
    reject("0f82")
    a.emit("81fb0000fe7f")
    reject("0f83")

    # Match the drawing loop's 31-byte slots, including absent (-1)
    # entries. Only the name is shared. Never call the player-relative
    # statistics panel during an opponent's turn.
    a.emit("6bc91f 0fb7040b 83f823")
    reject("0f83")
    a.emit("6bc058")
    relative("8b9c05", TYPES)
    relative("8d85", NAME_TABLE[0])
    a.emit("89da 29c2 81fa")
    a.u32(NAME_TABLE[1] - NAME_TABLE[0])
    reject("0f87")
    a.emit("f6c303")
    reject("0f85")
    relative("0fb685", LANGUAGE)
    a.emit("83f802")
    reject("0f87")
    a.emit("8b1483")
    relative("8d85", NAME_TEXT[0])
    a.emit("29c2 81fa")
    a.u32(NAME_TEXT[1] - NAME_TEXT[0])
    reject("0f87")

    # One native help entry, with inclusive corners, all three original
    # language pointers and an end sentinel. HELP follows the cursor,
    # waits for release and restores the primary surface.
    a.emit("6aff ff7308 ff7304 ff33 8d8720003f00 50 57 89e0")
    call(HELP)
    a.emit("83c418")
    a.label("return")
    a.emit("61 9d c3")
    code = a.finish()
    if CODE + len(code) > LIMIT:
        raise ValueError("Battle roster inspection exceeds checked padding")
    return (
        (SITE, _branch(SITE, POLL), _branch(SITE, CODE),
         "Inspect the occupied roster cell after polling the Lead troops prompt."),
        (CODE, bytes(len(code)), code,
         "Use the native right-click help for the unit name without exposing strength."),
    )
