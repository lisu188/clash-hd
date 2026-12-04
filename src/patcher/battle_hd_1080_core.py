"""1920x1080 native-size tactical core, isolated from the installed 720p encodings."""

from . import battle_hd_core as frozen
from . import pe_extension as pe
from .framed_battle_viewport import TacticalViewport

RESOLUTION = "1920x1080"
VIEW = TacticalViewport(1920, 1080, 20)
ARENA = VIEW.arena

# These are instruction operand offsets within each published function, obtained
# from instruction-boundary disassembly.  In particular dirty_guard's immediate
# 8 is stack storage and the arena checks for 20 and 7 are native storage bounds.
FIELDS = {
    "clamp_camera": ((17, VIEW.visible_columns, 1, (0x2F,)),),
    "mouse_cell": ((1088, ARENA.width, 4, (0x4F,)), (136, ARENA.top, 4, (0x57,))),
    "recenter": ((8, VIEW.visible_columns // 2, 1, (0x3D,)),),
    "world_visible": ((17, VIEW.visible_columns, 1, (0x4A,)),),
    "tile_y": ((136, ARENA.top, 4, (1,)),),
    "dirty_y": ((200, ARENA.top + 64, 4, (2,)),),
    "full_redraw": (
        (17, VIEW.visible_columns, 4, (0x1F,)),
        (584, ARENA.bottom + 1, 4, (0x6F,)),
        (136, ARENA.top, 4, (0x83, 0x119, 0x123, 0x151, 0x15F, 0x277, 0x283)),
        (1120, ARENA.right + 1, 4, (0xBB,)),
        (1119, ARENA.right, 4, (0xFC, 0x103, 0x16C, 0x1ED, 0x208, 0x25C, 0x28D)),
        (583, ARENA.bottom, 4, (0x137, 0x13E, 0x21A, 0x252, 0x27E)),
    ),
    "bounded_tile_blit": (
        (136, ARENA.top, 4, (0x0E,)),
        (17, VIEW.visible_columns, 1, (0x25,)),
        (17, VIEW.visible_columns, 4, (0x29,)),
        (135, ARENA.top - 1, 4, (0x4C,)),
    ),
    "battle_cursor_viewport": ((720, VIEW.height, 4, (0x22,)), (1280, VIEW.width, 4, (0x27,))),
}


def build_core():
    """Return original-backed hook rows and a complete noninstallable core payload."""
    code = bytearray(frozen.CORE_CODE)
    pe._identity(
        bytes(code),
        "05e97d48bded2f9c516fb49b80677d4bf3787dcba9b079eda82da1d63c948e7f",
        "canonical 720p battle core",
    )
    touched = set()
    for name, va, _, encoding in frozen.ASSEMBLY_BLOCKS:
        start = va - frozen.CORE_CODE_VA
        image = bytes.fromhex(encoding)
        pe._require(code[start : start + len(image)] == image, "frozen core function differs")
        for old, new, size, positions in FIELDS.get(name, ()):
            for position in positions:
                loc = start + position
                span = set(range(loc, loc + size))
                pe._require(
                    0 <= position <= len(image) - size
                    and not span & touched
                    and code[loc : loc + size] == old.to_bytes(size, "little"),
                    "core operand preimage differs",
                )
                code[loc : loc + size] = new.to_bytes(size, "little")
                touched.update(span)
    substitutions = {
        0x02BD42: ("83c211", "83c214", "right-scroll limit of twenty native columns"),
        0x02FF33: ("83c611", "83c614", "dirty visibility limit of twenty native columns"),
        0x02FF8B: ("0588000000", "0510000000", "retain native dirty tile projection at y=16"),
    }
    patches = []
    for group, offset, old, new, note in frozen.PATCH_SPECS:
        if offset in substitutions:
            expected, replacement, note = substitutions[offset]
            pe._require(new == expected, "frozen native hook replacement differs")
            new = replacement
        else:
            for old_text, new_text in (
                ("1280x720", "1920x1080"),
                ("17-column", "20-column"),
                ("17x7", "20x7"),
                ("17 columns", "20 columns"),
                ("top16 to136", "at the native y=16"),
                ("y136 projection (bottom-exclusive cell offset200)", "native y=16 projection"),
            ):
                note = note.replace(old_text, new_text)
        patches.append((group, offset, old, new, note))
    pe._require(
        len(patches) == 34 and len(FIELDS) == 9 and ARENA.as_tuple() == (32, 16, 1311, 463),
        "unsupported 1080p core geometry or hook inventory",
    )
    pe._identity(
        bytes(code), "b68a51c4f34bdaaf845bdf910ff582519980abcbefd65995acd9066e66551e36", "1080p battle core"
    )
    return bytes(code), tuple(patches)
