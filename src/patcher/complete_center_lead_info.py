"""Right-button unit names in the centered Lead troops / Auto prompt."""

from .complete_center_battle_info import _branch
from .partial_tile_clip import _Assembler

# Unused tail after the pinned Barracks adapter, before Recruit.
CODE, LIMIT = 0x6306D0, 0x630A00
ALLOCATE, TEXT, DRAW_TEXT = 0x44E4D2, 0x44E5DC, 0x40BE50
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
    caller = CODE + len(a.code)
    a.emit("83c418")
    a.label("return")
    a.emit("61 9d c3")

    def only_roster(arguments, skip):
        # The shared help function saved six registers and reserved 0x48
        # bytes of locals. Only adjust our own call. All other callers keep
        # the original bounds, surface contents, draw arguments and flags.
        a.emit("9c 60 e800000000")
        return_pc = CODE + len(a.code)
        a.emit("58 05")
        a.u32(caller - return_pc)
        a.emit("398424")
        a.u32(frame + arguments + 0x60)
        a.branch("0f85", skip)

    # Move the native save/restore rectangle before either surface is
    # allocated. Keep the hit test at the real pointer. Start the label
    # below the inspected portrait's last strength pixel, with a small inset.
    place = CODE + len(a.code)
    only_roster(0, "allocate")
    a.emit("8b442454 8b742440 8b542464 8b5c2460")  # entry, left, right, bottom
    a.emit("29f2 2b5c245c 81fa00020000")           # text span <= 512 x 64
    a.branch("0f87", "allocate")
    a.emit("83fb40")
    a.branch("0f87", "allocate")
    a.emit("0fb77806 83c709 83c610")               # y = slot bottom + 9, x = pointer + 16
    a.emit("8d541610 8d5c1f0c 81fa7f070000")       # 8px side, 6px vertical insets
    a.branch("0f87", "allocate")
    a.emit("81fb37040000")
    a.branch("0f87", "allocate")
    a.emit("89742440 897c245c 89542464 895c2460")
    # Use the unused high word of our stack-local end sentinel as a flag.
    # The low word stays -1, as required by the original help iterator.
    a.emit("66c740160000")
    a.label("allocate")
    a.emit("61 9d b8bc000000 c3")

    # EDI points at the temporary 8-bit text surface (403D70), EBP at
    # our help entry. The separate saved copy remains completely untouched.
    paint = CODE + len(a.code)
    only_roster(12, "text")
    a.emit("66837d1600")
    a.branch("0f85", "text")
    a.emit("0fb71f 0fb75702 8b7f04 85ff")
    a.branch("0f84", "text")
    a.emit("8d43ef 3d00020000")                    # inclusive 17..529
    a.branch("0f87", "text")
    a.emit("8d42f3 83f840")                        # inclusive 13..77
    a.branch("0f87", "text")
    a.emit("89d9 0fafca 89fe 01ce")
    a.branch("0f82", "text")
    a.emit("89fe fc 31c0 f3aa")                    # outer shadow
    for inset, color in ((1, 48), (2, 31)):         # bronze keyline and dark field
        a.emit("8d7c" + ("1e01" if inset == 1 else "5e02"))
        a.emit(f"89d5 83ed{2*inset:02x} b0{color:02x}")
        a.label(f"row{inset}")
        a.emit(f"89d9 83e9{2*inset:02x} f3aa 83c7{2*inset:02x} 4d")
        a.branch("0f85", f"row{inset}")
    a.emit("c744242808000000 c744242c06000000")
    a.label("text")
    a.emit("61 9d")
    a.code.extend(_branch(CODE + len(a.code), DRAW_TEXT, 0xE9))
    code = a.finish()
    if CODE + len(code) > LIMIT:
        raise ValueError("Battle roster inspection exceeds checked padding")
    return (
        (SITE, _branch(SITE, POLL), _branch(SITE, CODE),
         "Inspect the occupied roster cell after polling the Lead troops prompt."),
        (ALLOCATE, bytes.fromhex("b8bc000000"), _branch(ALLOCATE, place),
         "Keep roster names below the clicked slot and size the backing copy for the label."),
        (TEXT, _branch(TEXT, DRAW_TEXT), _branch(TEXT, paint),
         "Frame only the roster name on its temporary text surface."),
        (CODE, bytes(len(code)), code,
         "Use the native right-click help for the unit name without exposing strength."),
    )
