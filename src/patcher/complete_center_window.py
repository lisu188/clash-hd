"""Compose a centered tactical window over the captured adventure map at 1080p.

The combat engine still draws and picks native 64-pixel cells in physical
coordinates. Construct the frame after the engine knows the width, immediately
before the first command draw. A renderer reentry uses the same clean map.
"""

from . import complete_center_rail as rail
from . import complete_center_trim as trim

bg = trim.bg
CODE, LIMIT = bg.LIMIT, 0x5AE000
LEFT = rail.SIDE + 4
BOARD, PALETTE = rail.field.BOARD, 0x5202F4
FRAME, COMMANDS, TOOLTIP = 0x632000, 0x419D80, 0x422880
SWITCH, RELEASE = 0x404A40, 0x62F300
OWNER = 3


def _surface(a, fail):
    # The physical backing is a contiguous 8-bit memory surface. Never use
    # a native-sized borrowed canvas, a DirectDraw header or a null buffer.
    a.check(bg.PHASE, 0, fail)
    a.ref("8b85", bg.MAP)
    a.emit("85c0")
    a.branch("0f84", fail)
    a.emit("8138 80073804")
    a.branch("0f85", fail)
    a.emit("83780400")
    a.branch("0f84", fail)
    a.ref("8d95", bg.MEMORY_VTABLE)
    a.emit("3990 b8000000")
    a.branch("0f85", fail)
    a.ref("81bd", bg.PRIMARY)
    a.u32(0x04380780)
    a.branch("0f85", fail)
    a.check(bg.PRIMARY + 0xD4, 8, fail)


def _ownership(a):
    a.label("enter")
    a.save()
    a.check(bg.ACTIVE, 0, "enter.done")
    a.check(BOARD, 0, "enter.done")
    a.ref("8d95", bg.MAP_OWNER)
    a.ref("3995", bg.RENDERER)
    a.branch("0f85", "enter.done")
    _surface(a, "enter.done")
    # The fade-out has already set all 256 display colors to black. The
    # terrain still uses the world palette that the game keeps for combat.
    a.ref("8bb5", PALETTE)
    a.emit("85f6")
    a.branch("0f84", "enter.done")
    a.ref("8985", bg.HEADER)
    a.emit("8b5004")
    a.ref("8995", bg.BUFFER)
    a.ref("8dbd", bg.SOURCE)
    a.copy(1024)
    a.emit("89d6")
    a.ref("8dbd", bg.SNAPSHOT)
    a.copy(bg.PIXELS)
    a.store(bg.READY, 0)
    a.store(bg.ACTIVE, OWNER)
    a.label("enter.done")
    a.emit("619d")
    a.native(SWITCH, 0xE9)

    a.label("leave")
    a.save()
    a.check(BOARD, 0, "leave.done")
    rail.write_tables(a, restore=True)
    a.store(rail.SIDE, 0)
    a.store(LEFT, 0)
    a.check(bg.ACTIVE, OWNER, "leave.done")
    a.store(bg.READY, 0)
    a.store(bg.ACTIVE, 0)
    a.label("leave.done")
    a.emit("619d")
    # The existing return path clears the battle and redraws the updated
    # world. Restoring the pre-combat snapshot here would undo map changes.
    a.native(RELEASE, 0xE9)


def _shadow(a):
    # Darken six, three and one pixel rings outside the rail. Rebuild them
    # from the cached shade on every draw, so the shadow never accumulates.
    trim._lookup(a, "dim", bg.TARGET, trim.DIM, darken=True)
    a.ref("8d9d", trim.DIM)
    for depth in (6, 3, 1):
        for part, y, height in (("top", 300 - depth, depth), ("bottom", 780, depth),
                                ("left", 300, 480), ("right", 300, 480)):
            tag = f"edge.{part}.{depth}"
            a.ref("8bbd", bg.BUFFER)
            a.ref("8b85", LEFT)
            if part == "right":
                a.emit("f7d8")  # right = pitch - left
            a.emit("8dbc07")
            a.u32(1920 * y + (1920 if part == "right" else -depth))
            if part in ("top", "bottom"):
                a.emit("be")
                a.u32(1920 + 2 * depth)
                a.emit("29c6 29c6")
            else:
                a.emit("be")
                a.u32(depth)
            a.emit("ba")
            a.u32(height)
            a.label(tag)
            a.emit("57 89f1")
            a.label(tag + ".pixel")
            a.emit("8a07 d7 aa 49")
            a.branch("0f85", tag + ".pixel")
            a.emit("5f 81c780070000 4a")
            a.branch("0f85", tag)


def _background(a):
    a.check(bg.ACTIVE, OWNER, "blank")
    a.ref("8b85", bg.MAP)
    a.ref("3b85", bg.HEADER)
    a.branch("0f85", "blank")
    a.emit("8b7804")
    a.ref("3bbd", bg.BUFFER)
    a.branch("0f85", "blank")
    a.ref("8bb5", PALETTE)
    a.emit("85f6")
    a.branch("0f84", "blank")
    a.native(bg.emit()[1]["translate"])
    a.ref("8db5", bg.SHADED)
    a.ref("8bbd", bg.BUFFER)
    a.copy(bg.PIXELS)
    _shadow(a)
    a.branch("e9", "art")

    # A non-map entry must never reuse the last player's snapshot.
    a.label("blank")
    a.ref("8b85", bg.MAP)
    a.native(0x401E60)
    a.label("art")


def _copy(a, source, dest_y, dest_x=None, *, fixed=False):
    """Blit a native fragment from the 640x480 scratch in ESI to the backing."""
    sx, sy, width, height = source
    a.emit("68")
    a.u32(dest_y)
    if dest_x is None:
        # EDI points at the current rail segment. Limit the last copy to
        # exactly the gap before the live sidebar, even for an odd width.
        tag = f"rail.{sy}.end"
        a.emit("57")
        a.ref("8b85", rail.SIDE)
        a.emit("29f8 3d")
        a.u32(width)
        a.branch("0f86", tag)
        a.emit("b8")
        a.u32(width)
        a.label(tag)
        a.emit("83c01f 68")
        a.u32(sy + height - 1)
        a.emit("50")
    else:
        if fixed:
            a.emit("68")
            a.u32(dest_x)
        else:
            a.ref("ffb5", dest_x)
        for value in (sy + height - 1, sx + width - 1):
            a.emit("68")
            a.u32(value)
    a.emit("89f0")
    a.ref("8b95", bg.MAP)
    a.emit("bb")
    a.u32(sx)
    a.emit("b9")
    a.u32(sy)
    a.native(bg.BLIT)


def _paint(a):
    a.label("frame")
    a.save()
    _surface(a, "frame.done")
    a.ref("8b85", BOARD)
    a.emit("85c0")
    a.branch("0f84", "frame.done")
    a.emit("83b82003000007")
    a.branch("0f85", "frame.done")
    a.emit("8b8024030000 48 83f813")
    a.branch("0f87", "frame.done")
    a.emit(f"40 83f8{rail.MIN_FRAME_COLS:02x}")
    a.branch("0f83", "width")
    a.emit("b8")
    a.u32(rail.MIN_FRAME_COLS)
    a.label("width")
    a.emit("c1e005 8d9080030000")  # half the inner width, then 896 + half
    a.ref("8995", rail.SIDE)
    a.emit("f7d8 0560030000")          # 864 - half
    a.ref("8985", LEFT)
    rail.write_tables(a)
    _background(a)
    # Clear the inner play area before terrain or transparent sprites
    # are drawn. A missing tile must never expose an adventure map pixel.
    a.ref("8b85", bg.MAP)
    a.emit("8b7804")
    a.ref("8bb5", LEFT)
    a.emit("8dbc37")
    a.u32((rail.TOP + 16) * 1920 + 32)
    a.ref("8b8d", rail.SIDE)
    a.emit("29f1 83e920 c1e902 89ce ba c0010000 31c0")
    a.label("clear.row")
    a.emit("57 89f1 f3ab 5f 81c780070000 4a")
    a.branch("0f85", "clear.row")
    a.native(FRAME)
    a.emit("89c6 85c0")
    a.branch("0f84", "frame.done")
    _copy(a, (0, 0, 32, 480), rail.TOP, LEFT)
    _copy(a, (480, 0, 160, 480), rail.TOP, rail.SIDE)
    # The lower strip has a built-in plaque. Repeat only the carved
    # portion, then draw that plaque once beneath the field center.
    for sy, width in ((0, 448), (464, 84)):
        a.ref("8bbd", LEFT)
        a.emit("83c720")
        a.label(f"rail.{sy}")
        _copy(a, (32, sy, width, 16), rail.TOP + sy)
        a.emit("81c7")
        a.u32(width)
        a.ref("3bbd", rail.SIDE)
        a.branch("0f82", f"rail.{sy}")
    _copy(a, rail.PLATE, rail.TOP + 464, rail.field.CENTER[0] - rail.PLATE[2] // 2, fixed=True)
    a.ref("8b85", bg.MAP)
    a.ref("8d95", bg.PRIMARY)
    a.emit("31db31c9 6a00 6a00 6837040000 687f070000")
    a.native(bg.BLIT)
    a.label("free")
    a.emit("89f0 8b8eb8000000 ba02000000 ff11")
    a.label("frame.done")
    a.emit("619dc3")

    a.label("stats")
    a.save()
    _surface(a, "frame.done")
    a.ref("8b85", rail.SIDE)
    a.emit("2d a0030000 3d60020000")  # 928..1536
    a.branch("0f87", "frame.done")
    a.native(FRAME)
    a.emit("89c6 85c0")
    a.branch("0f84", "frame.done")
    _copy(a, (480, 0, 160, 368), rail.TOP, rail.SIDE)
    a.branch("e9", "free")


def _initial(a):
    a.label("initial")
    a.branch("e8", "frame")
    # The native help routine saves what is already visible at the text
    # coordinates. Capture the finished rail, never the map from setup.
    a.save()
    a.emit("6a4c b907000000")
    for op, value in zip(("b8", "bb", "ba"), rail.HELP):
        a.emit(op)
        a.u32(value)
    a.native(TOOLTIP)
    a.emit("619d")
    a.native(COMMANDS, 0xE9)


def emit():
    a = bg._Code(CODE)
    _ownership(a)
    _paint(a)
    _initial(a)
    operands = rail.operands(a)
    code = a.finish()
    if CODE + len(code) > LIMIT or a.relocations or not bg.BUFFER + 4 <= rail.SIDE < LEFT < trim.PAINT:
        raise ValueError("unexpected tactical code or state extent")
    return code, {name: a.address(name) for name in a.labels}, operands


def edits():
    code, entries, operands = emit()
    branch = bg._branch
    return (
        (CODE, bytes(len(code)), code, "Build one native-size window around the live field and controls."),
        (0x42EA3D, branch(0x42EA3D, SWITCH), branch(0x42EA3D, entries["enter"]),
         "Capture the pristine map before the battle takes over presentation."),
        (0x6322BA, branch(0x6322BA, 0x632110), branch(0x6322BA, 0x42EC63, 0xE9),
         "Defer the frame and tooltip until the terrain has supplied its column count."),
        (0x42EC68, branch(0x42EC68, TOOLTIP), b"\x90" * 5,
         "Skip the old tooltip save and preserve the board allocation setup."),
        (0x42EF77, branch(0x42EF77, COMMANDS), branch(0x42EF77, entries["initial"]),
         "Paint the window and initialize native help immediately before drawing commands."),
        (0x632110, branch(0x632110, 0x632540, 0xE9), branch(0x632110, entries["frame"], 0xE9),
         "Repaint the same compact frame on battle renderer reentry."),
        (0x6322D0, branch(0x6322D0, 0x63290F, 0xE9), branch(0x6322D0, entries["stats"], 0xE9),
         "Restore the unit card without disturbing the command buttons."),
        (0x42F53D, branch(0x42F53D, RELEASE), branch(0x42F53D, entries["leave"]),
         "Release only the tactical owner before the existing adventure redraw."),
        *operands,
    )
