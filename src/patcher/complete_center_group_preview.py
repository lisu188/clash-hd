"""Show a held army inspection next to the map click without selecting it."""

from .complete_center_battle_info import _branch
from .partial_tile_clip import _Assembler

# Checked executable padding after the focus adapters. PLACE is shared with
# the single-unit, building and wall tips in the pinned map-focus predecessor.
CODE, LIMIT, PLACE = 0x631A10, 0x631C00, 0x63193A
PORTRAITS, SELECTED, NATIVE = 0x42355A, 0x597BD9, 0x597BF1
INSPECT_RETURN, PRESENT, WAIT = 0x4237D2, 0x4237D9, 0x423847
MAP, GAME, PRIMARY, CURSOR = 0x5202E0, 0x5202E4, 0x51D4C0, 0x544CD8
COUNT, COPY = 0x422B80, 0x4024E0


def coordinate_edits():
    a = _Assembler(CODE)

    def transfer(target, opcode=0xE8):
        a.code.extend(_branch(CODE + len(a.code), target, opcode))

    def relative(op, va):
        a.emit(op)
        a.u32(va - pc)

    # The original temporary group owner, portraits and strength visibility
    # are already prepared. Use the original area on the backing surface only
    # for the inspection caller. The ordinary selection still owns the HD row.
    # Return PC is under 0x34 bytes of locals, six saved registers and PUSHFD/AD.
    a.emit("9c 60 e800000000")
    pc = CODE + len(a.code)
    a.emit("5f")
    relative("8d87", INSPECT_RETURN)
    a.emit("39442470")
    a.branch("0f85", "selected")
    a.emit("61 9d")
    transfer(NATIVE, 0xE9)
    a.label("selected")
    a.emit("61 9d")
    transfer(SELECTED, 0xE9)

    present = CODE + len(a.code)
    a.emit("9c 60 e800000000")
    pc = CODE + len(a.code)
    a.emit("5d")
    relative("8d85", 0x40AD40)
    relative("3b85", 0x5199D8)
    a.branch("0f85", "done")
    relative("83bd", 0x526994)
    a.emit("01")
    a.branch("0f85", "done")
    relative("8b85", MAP)
    a.emit("3d00000100")
    a.branch("0f82", "done")
    a.emit("3d0000ff7f")
    a.branch("0f87", "done")
    a.emit("a903000000")
    a.branch("0f85", "done")
    a.emit("813880073804")                         # packed 1920 x 1080
    a.branch("0f85", "done")
    relative("81bd", PRIMARY)
    a.emit("80073804")
    a.branch("0f85", "done")
    relative("8b95", GAME)
    a.emit("81fa00000100")
    a.branch("0f82", "done")
    a.emit("81fa0000f07f")
    a.branch("0f87", "done")
    relative("8b85", 0x514194)
    a.emit("3df3010000")
    a.branch("0f87", "done")
    a.emit("69c0d5020000 8d8402e63e0200")
    relative("3b85", 0x526FA0)
    a.branch("0f85", "done")
    transfer(COUNT)
    a.emit("8d48fe 83f908")                       # two through ten portraits
    a.branch("0f87", "done")

    # The native strip at (29,400) is 387 x 66. Copy the occupied cells
    # and its last three columns of trim, leaving no empty command slots.
    # PLACE uses the shifted mouse coordinates and flips each axis inwards.
    a.emit("6bd826 83c307 bf42000000 55")
    transfer(PLACE)
    a.emit("5d 83eb03 53 52 50")                   # locals = x, y, body width
    relative("8b8d", CURSOR + 0x38)
    a.emit("51 85c9")
    a.branch("0f84", "body")
    relative("8d85", CURSOR)
    transfer(0x460F90)
    a.label("body")
    for cap in (False, True):
        # The engine takes inclusive source bounds and pops four arguments.
        a.emit("8b442404 8b542408 8b4c240c")
        if cap:
            a.emit("01c8 b99f010000 bb9d010000")   # x += body, source 413..415
        else:
            a.emit("83c11c bb1d000000")             # source 29..28+body
        a.emit("52 50 68d1010000 51 b990010000 31d2")
        relative("8b85", MAP)
        transfer(COPY)
    a.emit("59 83c40c 85c9")
    a.branch("0f84", "done")
    relative("8d85", CURSOR)
    transfer(0x460EA0)
    a.label("done")
    a.emit("61 9d c3")
    code = a.finish()
    if CODE + len(code) > LIMIT:
        raise ValueError("Army preview adapter exceeds reserved padding")
    return (
        (PORTRAITS, _branch(PORTRAITS, SELECTED, 0xE9), _branch(PORTRAITS, CODE, 0xE9),
         "Prepare inspected portraits separately from the selected army row."),
        (PRESENT, _branch(PRESENT, 0x418700), _branch(PRESENT, present),
         "Present only the temporary portrait strip beside the right click."),
        (WAIT, _branch(WAIT, 0x407D20) + _branch(WAIT + 5, 0x40ADF0), b"\x90" * 10,
         "Keep native mouse polling during inspection and defer map redraw until release."),
        (CODE, bytes(len(code)), code, "Anchor the native group artwork without changing selection."),
    )
