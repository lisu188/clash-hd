"""Show the original first-day briefing over the completed initial HD map."""

from .complete_center_battle_info import _branch
from .partial_tile_clip import _Assembler

# Checked gaps between the Options and map animation hooks, and immediately
# after the AI/player collector's 64-byte state in the writable .hdstate.
CODE, LIMIT = 0x631100, 0x631400
STATE, SIZE = 0x596F40, 8
REQUEST, PROMPT = 0x40B817, 0x447610
READY, RESUME = 0x563F63, 0x40B894
GAME, MISSION, DAY = 0x5202E4, 0x222F1, 0x222F6


def verify_scratch(pe, view, image, relocations):
    rva = STATE - view.image_base
    offset = view.file_offset(rva, SIZE)
    sections = [s for s in view.sections if s.name.rstrip(b"\0") == b".hdstate"]
    pe._require(len(sections) == 1 and sections[0].characteristics == 0xC0000040
                and sections[0].rva <= rva and rva + SIZE <= sections[0].rva + sections[0].virtual_size
                and image[offset:offset+SIZE] == bytes(SIZE)
                and all(rva + SIZE <= loc or loc + 4 <= rva for loc in relocations),
                "mission request requires zeroed writable storage")
    return offset


def coordinate_edits():
    a = _Assembler(CODE)

    def transfer(target, opcode=0xE9):
        a.code.extend(_branch(CODE + len(a.code), target, opcode))

    def enter():
        a.emit("9c 60 e800000000")
        pc = CODE + len(a.code)
        a.emit("5f 8dbf")
        a.u32(STATE - pc)  # EDI points at the two relocated request words

    def load_game():
        a.emit("8bb7")
        a.u32(GAME - STATE)
        a.emit("85f6")

    def first_day(reject):
        a.emit("8b96")
        a.u32(MISSION)
        a.emit("83faff")
        a.branch("0f84", reject)
        a.emit("6683be")
        a.u32(DAY)
        a.emit("01")
        a.branch("0f85", reject)

    # At REQUEST the native mission and day tests already passed. Keep the
    # original direct path for other callers or a nested request. The game has
    # yet to install its map render hook or load the current player's sprites.
    enter()
    a.emit("8d87")
    a.u32(REQUEST + 5 - STATE)
    a.emit("39442424")
    a.branch("0f85", "direct")
    a.emit("833f00")
    a.branch("0f85", "direct")
    load_game()
    a.branch("0f84", "return")
    first_day("return")
    a.emit("8937 895704")
    a.label("return")
    a.emit("61 9d c3")
    a.label("direct")
    a.emit("61 9d")
    transfer(PROMPT)

    # Both outcomes of the first-paint admission join here. Later player
    # turns never do. Consume before the modal call, even on a scene change.
    ready = CODE + len(a.code)
    enter()
    a.emit("8b07 8b5f04 31c9 890f 894f04 85c0")
    a.branch("0f84", "resume")
    load_game()
    a.branch("0f84", "resume")
    a.emit("39c6")
    a.branch("0f85", "resume")
    first_day("resume")
    a.emit("39da")
    a.branch("0f85", "resume")
    transfer(PROMPT, 0xE8)
    a.label("resume")
    a.emit("61 9d")
    transfer(RESUME)

    code = a.finish()
    if CODE + len(code) > LIMIT:
        raise ValueError("mission adapter overlaps map animation")
    return (
        (REQUEST, _branch(REQUEST, PROMPT), _branch(REQUEST, CODE),
         "Remember the game's day-one request until the map owns the display."),
        (READY, _branch(READY, RESUME, 0xE9), _branch(READY, ready, 0xE9),
         "Consume the matching briefing before entering the first turn."),
        (CODE, bytes(len(code)), code, "Keep the native mission text, language and dismissal."),
    )
