"""Publish the ordinary player map once per animation pass at 1920x1080."""

from . import complete_center_ai_present as batch
from .complete_center_battle_info import _branch
from .partial_tile_clip import _Assembler

# Space after the AI adapter. The following minimap adapter starts at LIMIT.
CALL, CODE, LIMIT = 0x40B0DB, 0x631680, 0x631800
BEGIN, NESTED, PASS = 0x631432, 0x6314DA, 0x6314F6
SCENE, VIEW = 0x631601, 0x631669
TURN, GAME, MAP = 0x5202EC, 0x5202E4, 0x5202E0
ARMY, SELECTED = 0x526994, 0x514194


def coordinate_edits():
    a = _Assembler(CODE)

    def transfer(target, opcode=0xE9):
        a.code.extend(_branch(CODE + len(a.code), target, opcode))

    def relative(op, va):
        a.emit(op)
        a.u32(va - batch.STATE)

    def reject(op="0f85"):
        a.branch(op, "reject")

    # Same PUSHFD/PUSHAD frame and relocated EDI as the inherited collector.
    # Its nested handler suppresses collection only until the inner call returns.
    a.emit("9c 60 e800000000")
    pc = CODE + len(a.code)
    a.emit("5f 8dbf")
    a.u32(batch.STATE - pc)
    a.emit("833f00")
    a.branch("0f85", "nested")
    relative("8d87", CALL + 5)
    a.emit("39442424")
    a.branch("0f85", "pass")
    a.emit("837f2c00")
    a.branch("0f85", "pass")
    a.branch("e8", "human")
    a.branch("0f82", "pass")
    # The inherited flush clears all 64 bytes, including these four slots.
    # +2c marks the player loop. Also bind the selection and minimap state.
    a.emit("c7472c01000000")
    relative("8baf", ARMY)
    a.emit("896f30")
    relative("8baf", SELECTED)
    a.emit("896f34 69e98f050000 8bac2e0f230200 896f38 8baeec220200")
    transfer(BEGIN)
    a.label("nested")
    transfer(NESTED)
    a.label("pass")
    transfer(PASS)

    # Revalidate before accepting a tile, flushing its union or retrying.
    # With no player scope, replay the displaced AI guard and its continuation.
    scene = CODE + len(a.code)
    a.emit("837f2c00")
    a.branch("0f85", "again")
    transfer(batch.MAP_GUARD, 0xE8)
    transfer(SCENE + 5)
    a.label("again")
    a.emit("837f2c01")
    reject()
    a.branch("e8", "human")
    reject("0f82")
    for address, offset in ((ARMY, 0x30), (SELECTED, 0x34)):
        relative("8baf", address)
        a.emit(f"3b6f{offset:02x}")
        reject()
    a.emit("69e98f050000 8bac2e0f230200 3b6f38")
    reject()
    a.emit("8baeec220200 f8 c3")

    a.label("human")
    transfer(batch.MAP_GUARD, 0xE8)
    a.emit("83f801")
    reject()
    for address in (0x51A210, 0x520310, 0x52698C):  # AI, suppressed, custom tile handler
        relative("83bf", address)
        a.emit("00")
        reject()
    relative("83bf", ARMY)
    a.emit("01")
    reject("0f87")   # the inherited map guard validates the selected army row
    relative("8b8f", TURN)
    relative("8bb7", GAME)
    relative("8b97", MAP)
    a.emit("398ec73e0200")
    reject()         # current player must own the visible map
    a.emit("69d98f050000 83bc1e1323020001")
    reject()         # human controller
    transfer(VIEW)   # original pixels and camera tuple, CF clear
    a.label("reject")
    a.emit("f9 c3")

    code = a.finish()
    if CODE + len(code) > LIMIT:
        raise ValueError("player animation adapter overlaps minimap focus")
    return (
        (CALL, _branch(CALL, batch.ANIMATE), _branch(CALL, CODE),
         "Combine tile copies only during the player loop's ordinary map animation."),
        (SCENE, _branch(SCENE, batch.MAP_GUARD), _branch(SCENE, scene, 0xE9),
         "Recheck the player map and retain the original AI scene guard for AI calls."),
        (CODE, bytes(len(code)), code,
         "Use the inherited cursor-safe flush while retaining native polls, timers and draw calls."),
    )
