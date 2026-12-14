"""Coalesce only the primary copies during one 1080p AI pathfinding poll."""

import struct

from .partial_tile_clip import _Assembler

CODE, LIMIT = 0x631400, 0x631C00
STATE, STATE_SIZE = 0x596F00, 64  # checked zero padding in the inherited RW .hdstate
AI_CALL, ANIMATE = 0x40AEA6, 0x40ADF0
TILE_CALL, PRESENT = 0x563B83, 0x5638D0
MAP_GUARD, COPY_RECT = 0x5633C5, 0x56386A
PRIMARY, SET_RESOURCE = 0x51D4C0, 0x404A40
CURSOR, SHOW = 0x544CD8, 0x460EA0


def _transfer(site, target, opcode=0xE8):
    return struct.pack("<Bi", opcode, target - site - 5)


def coordinate_edits():
    a = _Assembler(CODE)

    def transfer(target, opcode=0xE8):
        a.code.extend(_transfer(CODE + len(a.code), target, opcode))

    def relative(op, target):
        a.emit(op)
        a.u32(target - STATE)

    def save():
        a.emit("9c 60 e800000000")  # PUSHFD / PUSHAD / call next
        pc = CODE + len(a.code)
        a.emit("5f 8dbf")  # EDI = relocated scratch base
        a.u32(STATE - pc)

    # The original 40AE80 checks the controller and animation suppression.
    # Require the pathfinder's return PC above its saved EDX as well. Keep
    # both native DD_Pump calls and every animation callback intact.
    save()
    a.emit("833f00")
    a.branch("0f85", "nested")
    relative("8d87", 0x414B49)
    a.emit("3944242c")
    a.branch("0f85", "passthrough")
    a.branch("e8", "scene")
    a.branch("0f82", "passthrough")
    # +00 depth, +04..18 game/surface/pixels/player/view x/y.
    # +1c..28 inclusive union. Right == 0 denotes no pending copy.
    a.emit("897704 895708 89470c 894f10 895f14 896f18 ff07")
    a.emit("61 9d")
    transfer(ANIMATE)

    save()
    a.emit("ff07 837f2400")  # disable collection while publishing
    a.branch("0f84", "clear")
    a.branch("e8", "same_scene")
    a.branch("0f82", "clear")  # never paint the old map onto a new scene
    # ANIMATE restored the old primary resource. Match its in-loop value
    # during this last publish and keep the original return state intact.
    relative("8d87", PRIMARY)
    a.emit("31d2")
    transfer(SET_RESOURCE)
    a.emit("50")
    a.branch("e8", "rectangle")
    transfer(PRESENT)
    a.emit("85c0")
    a.branch("0f85", "restore")
    # Retry via the existing cursor-safe copy primitive only for a still
    # valid AI scene. MAP_GUARD admits a tooltip only at y >= 1066, below
    # the union's maximum y of 1063. Respect a previously hidden cursor.
    a.branch("e8", "same_scene")
    a.branch("0f82", "restore")
    relative("ffb7", CURSOR + 0x38)
    a.branch("e8", "rectangle")
    transfer(COPY_RECT)
    a.emit("58 85c0")
    a.branch("0f84", "restore")
    relative("8d87", CURSOR)
    transfer(SHOW)
    a.label("restore")
    a.emit("5a")
    relative("8d87", PRIMARY)
    transfer(SET_RESOURCE)
    a.label("clear")
    a.emit("31c0 b9")
    a.u32(STATE_SIZE // 4)
    a.emit("fc f3ab 61 9d c3")

    a.label("nested")
    a.emit("ff07 61 9d")  # nested callbacks retain immediate presentation
    transfer(ANIMATE)
    save()
    a.emit("ff0f 61 9d c3")
    a.label("passthrough")
    a.emit("61 9d")
    transfer(ANIMATE, 0xE9)

    tile = CODE + len(a.code)
    save()
    a.emit("833f01")
    a.branch("0f85", "immediate")
    a.branch("e8", "same_scene")
    a.branch("0f82", "immediate")
    # EAX, EBX, ECX, EDX are left, top, right, bottom at this call only.
    a.emit("8b44241c 8b5c2410 8b4c2418 8b542414")
    for test, reject in (("83f820", "0f8c"), ("83fb10", "0f8c"),
                         ("81f95f070000", "0f8f"), ("81fa27040000", "0f8f"),
                         ("39c1", "0f8c"), ("39da", "0f8c")):
        a.emit(test)
        a.branch(reject, "immediate")
    a.emit("837f2400")
    a.branch("0f84", "store")
    # min left/top and max right/bottom, using i386 instructions.
    a.emit("3b471c 7e03 8b471c 3b5f20 7e03 8b5f20")
    a.emit("3b4f24 7d03 8b4f24 3b5728 7d03 8b5728")
    a.label("store")
    a.emit("89471c 895f20 894f24 895728")
    a.emit("c744241c01000000 61 9d c3")  # acknowledge the queued tile
    a.label("immediate")
    a.emit("61 9d")
    transfer(PRESENT, 0xE9)
    a.label("rectangle")
    a.emit("8b471c 8b5f20 8b4f24 8b5728 c3")

    a.label("same_scene")
    a.branch("e8", "scene")
    a.branch("0f82", "reject")
    for compare in ("3b7704", "3b5708", "3b470c", "3b4f10", "3b5f14", "3b6f18"):
        a.emit(compare)
        a.branch("0f85", "reject")
    a.emit("f8 c3")

    a.label("scene")
    # Reuse the installed map, surface shape, vtable, player and tooltip
    # checks. Also exclude unit panels and custom tile callbacks.
    transfer(MAP_GUARD)
    a.emit("83f801")
    a.branch("0f85", "reject")
    for address, expected in ((0x51A210, 1), (0x520310, 0), (0x526994, 0), (0x52698C, 0)):
        relative("83bf", address)
        a.emit(f"{expected:02x}")
        a.branch("0f85", "reject")
    relative("8b8f", 0x5202EC)
    relative("8bb7", 0x5202E4)
    relative("8b97", 0x5202E0)
    a.emit("69d98f050000 83bc1e1323020000")  # controller == AI
    a.branch("0f85", "reject")
    a.emit("8b4204 8b9ee8220200 8baeec220200 f8 c3")
    a.label("reject")
    a.emit("f9 c3")

    code = a.finish()
    if CODE + len(code) > LIMIT:
        raise ValueError("AI presentation adapter exceeds reserved padding")
    return (
        (AI_CALL, _transfer(AI_CALL, ANIMATE), _transfer(AI_CALL, CODE),
         "Flush AI pathfinding tile updates together before returning to the search."),
        (TILE_CALL, _transfer(TILE_CALL, PRESENT), _transfer(TILE_CALL, tile),
         "Combine final primary copies only within a matching ordinary AI map callback."),
        (CODE, bytes(len(code)), code, "Keep native tile drawing, timers, message polls and AI logic."),
    )
