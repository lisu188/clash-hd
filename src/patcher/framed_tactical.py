"""Fit the live tactical board and native controls over a shaded map.

The tactical camera still scrolls across the original board. Terrain and stats
use local coordinates on the offscreen surface. Translate only their published
rectangles. The frame, controls and animated icons draw directly to the primary.
"""
import struct

from . import battle_hd_core as core, battle_hd_hud as hud, battle_hd_layout as layout
from . import complete_center_backdrop as bg, framed_custom as maps, pe_extension as pe

SOURCE = "src/patcher/framed_tactical.py"
BOARD, PALETTE, MOUSE = 0x532048, 0x5202F4, 0x544CD8
OWNER = 3
NATIVE = 640
TARGET = 0x511230
FRAME_RESOURCE = 0x405EC0
BUTTONS, HELP = 0x419D80, 0x422880
SWITCH, RELEASE, SHOW = 0x404A40, 0x422960, 0x460EA0
FULL = 0x430C39
RESULT = 0x4454A7
JUMPS = {FULL, 0x426E20, 0x42C0F0, 0x42CAA5, 0x42FFB0, 0x430B20, RESULT, 0x4454E7, 0x445542, 0x445579}
PICKS = ((0x42CB64, 0x42CB7C, 0x42CBB8), (0x42C87C, 0x42C894, 0x42C8DF),
         (0x4323EC, 0x432404, 0x43243B))
DIALOGS = ((0x42D7E8, 0x42D80F, 0x42DA32, 0x42DA37),
           (0x42DB54, 0x42DB81, 0x42DE5A, 0x42DE5F))
COMMANDS = ((498, 370), (561, 370), (498, 401), (498, 432), (561, 401), (505, 0))


PINS = (
    (core, "b1022821912213596bb88bd8833f17bcc73105f799113746e4089b0fd9c85d6a"),
    (hud, "e77dd58d5348824abe626c450aae1f9277d8649eadf98115b84b6b83be12aa98"),
    (layout, "bbeb0d55a9b8a45da76914faf857b7ec1f6294b5a247c9129d8e04a562029c99"),
)


def capacity(width):
    # The rails take 32 + 160 pixels. Keep six pixels of shadow on each side.
    return min(20, (width - 204) // 64)


def window(g, columns):
    pe._require(type(columns) is int and 1 <= columns <= 20, "invalid board width")
    w = 192 + 64 * max(7, min(capacity(g.width), columns))
    x, y = (g.width - w) // 2, g.window[1]
    return x, y, x + w, y + 480


def _load(a, reg, address):
    # Load a relocated dword without overwriting another register or flags.
    a.emit("e800000000")
    anchor = a.base + len(a.code)
    a.emit(f"{0x58+reg:02x}8b{0x80+9*reg:02x}")
    a.u32(address - anchor)


def shadow(a, g):
    """Apply the same three shadow bands as the Complete HD battle."""
    a.ref("8d9d", g.dim)
    y = g.window[1]
    for depth in (6, 3, 1):
        for i, (row, height) in enumerate(((y-depth, depth), (y+480, depth), (y, 480), (y, 480))):
            tag = f"battle.shade.{depth}.{i}"
            a.ref("8b85", g.left)
            if i == 3:
                a.emit("f7d8")
            a.ref("8dbc05", g.shaded + row*g.width + (g.width if i == 3 else -depth))
            a.emit("be")
            a.u32(depth if i >= 2 else g.width + 2*depth)
            if i < 2:
                a.emit("29c6 29c6")
            a.emit("ba")
            a.u32(height)
            a.label(tag)
            a.emit("57 89f1")
            a.label(tag + ".pixel")
            a.emit("8a07 d7 aa 49")
            a.branch("0f85", tag + ".pixel")
            a.emit("5f 81c7")
            a.u32(g.width)
            a.emit("4a")
            a.branch("0f85", tag)


def _art(a, g):
    # Copy from a clean frame rendered by the game into the upper left of
    # its own back buffer. Only native pixels from this run enter the frame.
    y = g.window[1]
    for i, (sx, sy, width, rows) in enumerate(((0, 0, 32, 480), (480, 0, 160, 480),
                                               (32, 0, 448, 16), (32, 464, 84, 16),
                                               (154, 464, 324, 16))):
        tag = f"battle.art.{i}"
        a.ref("8dbd", g.shaded + (y + sy)*g.width)
        if i == 4:
            a.emit("81c7")
            a.u32(g.width//2 - 64 - width//2)
        else:
            a.ref("03bd", g.side if i == 1 else g.left)
        if i in (2, 3):
            a.emit("83c720")
        a.ref("8b9d", bg.MAP)
        a.emit("8b5b04 81c3")
        a.u32(sy*g.width + sx)
        a.emit("ba")
        a.u32(rows)
        a.label(tag)
        a.emit("57")
        if i == 4 or i < 2:
            a.emit("89de")
            a.copy(width)
        else:
            # Match the Complete HD carved pattern. Trim the last repeat
            # to the inner width so it never overwrites the sidebar.
            a.ref("8b85", g.side)
            a.ref("2b85", g.left)
            a.emit("83e820 c1e802")
            a.label(tag + ".repeat")
            a.emit("89de b9")
            a.u32(width // 4)
            a.emit("39c8 7302 89c1 29c8 f3a5 85c0")
            a.branch("0f85", tag + ".repeat")
        a.emit("5f 81c7")
        a.u32(g.width)
        a.emit("81c3")
        a.u32(g.width)
        a.emit("4a")
        a.branch("0f85", tag)


def shade(a, g):
    """Own only a physical map. A renderer reentry reuses the clean snapshot."""
    a.label("tactical_enter")
    a.save()
    a.ref("8d95", bg.MAP_OWNER)
    a.ref("3995", bg.RENDERER)
    a.branch("0f85", "tactical_skip")
    a.branch("e8", "valid_map")
    a.emit("85c0")
    a.branch("0f84", "tactical_skip")
    # The display palette has already faded to black. The game retains
    # the world palette separately for the battle.
    a.ref("8bb5", PALETTE)
    a.emit("85f6")
    a.branch("0f84", "tactical_skip")
    a.ref("8985", g.header)
    a.emit("8b5004")
    a.ref("8995", g.buffer)
    a.ref("8dbd", g.source)
    a.copy(1024)
    a.emit("89d6")
    a.ref("8dbd", g.snapshot)
    a.copy(g.pixels)
    a.store(g.ready, 0)
    a.store(g.active, OWNER)
    a.label("tactical_skip")
    a.emit("619d")
    a.native(SWITCH, 0xE9)

    # Both the initial load and renderer reentry construct the four stock
    # pieces before the command draw. Redirect only that interval offscreen.
    a.label("tactical_setup")
    a.save()
    a.branch("e8", "tactical_surface")
    a.emit("85c0")
    a.branch("0f84", "setup_done")
    a.branch("e8", "tactical_clear")
    a.ref("8985", TARGET)
    a.label("setup_done")
    a.emit("619d")
    a.native(FRAME_RESOURCE, 0xE9)

    a.label("tactical_frame")
    a.save()
    a.ref("8d85", bg.PRIMARY)
    a.ref("8985", TARGET)
    a.branch("e8", "tactical_surface")
    a.emit("85c0")
    a.branch("0f84", "frame_done")
    a.ref("8b85", BOARD)
    a.emit("85c0")
    a.branch("0f84", "frame_done")
    a.emit("83b82003000007")
    a.branch("0f85", "frame_done")
    a.emit("8b8024030000 48 83f813")
    a.branch("0f87", "frame_done")
    a.emit(f"40 83f8{capacity(g.width):02x}")
    a.branch("0f86", "narrow")
    a.emit("b8")
    a.u32(capacity(g.width))
    a.label("narrow")
    a.emit("c1e006")
    a.ref("8985", g.field)
    a.emit("3dc0010000")
    a.branch("0f83", "fit")
    a.emit("b8c0010000")
    a.label("fit")
    # Left rail and sidebar move by equal, opposite amounts.
    a.emit("d1e8 8d90")
    a.u32(g.width//2 - 64)
    a.ref("8995", g.side)
    a.emit("f7d8 05")
    a.u32(g.width//2 - 96)
    a.ref("8985", g.left)
    for i, (sx, _) in enumerate(COMMANDS):
        a.emit(f"8d42{sx-480:02x}")
        a.ref("8985", 0x514B78 + i*53)

    a.check(g.active, OWNER, "no_map")
    a.ref("8b85", bg.MAP)
    a.ref("3b85", g.header)
    a.branch("0f85", "no_map")
    a.emit("8b7804")
    a.ref("3bbd", g.buffer)
    a.branch("0f85", "no_map")
    a.ref("8bb5", PALETTE)
    a.emit("85f6")
    a.branch("0f84", "no_map")
    a.branch("e8", "translate")
    a.branch("e9", "frame_art")
    a.label("no_map")
    a.ref("8dbd", g.shaded)
    a.emit("31c0 b9")
    a.u32(g.pixels // 4)
    a.emit("f3ab")
    a.label("frame_art")
    y = g.window[1]
    a.ref("8dbd", g.shaded + (y+16)*g.width + 32)
    a.ref("03bd", g.left)
    a.ref("8b9d", g.side)
    a.ref("2b9d", g.left)
    a.emit("83eb20 c1eb02 bac0010000 31c0")
    a.label("battle.clear")
    a.emit("57 89d9 f3ab 5f 81c7")
    a.u32(g.width)
    a.emit("4a")
    a.branch("0f85", "battle.clear")
    _art(a, g)
    a.ref("8db5", g.shaded)
    a.ref("8b85", bg.MAP)
    a.emit("8b7804")
    a.copy(g.pixels)
    a.native(bg.PUBLISH)
    a.branch("e8", "tactical_clear")
    # The help renderer saves its backing. Only initialize it after the
    # completed caption plate has reached the primary.
    a.emit("6a4c b907000000")
    center = g.width//2 - 64
    for op, value in (("b8", center-157), ("bb", y+465), ("ba", center+156)):
        a.emit(op)
        a.u32(value)
    a.native(HELP)
    a.label("frame_done")
    a.emit("619d")
    a.native(BUTTONS, 0xE9)

    a.label("tactical_surface")
    a.check(g.phase, 0, "invalid_map")
    a.check(g.active, 0, "tactical_owned")
    a.branch("e9", "valid_surface")
    a.label("tactical_owned")
    a.check(g.active, OWNER, "invalid_map")
    a.branch("e9", "valid_surface")
    a.label("tactical_clear")
    a.ref("8b85", bg.MAP)
    a.emit("8b7804 50 31c0 b9")
    a.u32(g.pixels // 4)
    a.emit("fc f3ab 58 c3")

    a.label("tactical_leave")
    a.save()
    a.check(BOARD, 0, "tactical_left")
    a.branch("e8", "tactical_surface")
    a.emit("85c0")
    a.branch("0f84", "tactical_release")
    a.branch("e8", "tactical_clear")
    a.native(bg.PUBLISH)
    a.label("tactical_release")
    a.check(g.active, OWNER, "tactical_left")
    a.store(g.ready, 0)
    a.store(g.active, 0)
    a.label("tactical_left")
    a.emit("619d")
    a.native(RELEASE, 0xE9)


def _controls(g):
    """Draw and hit the same button positions. Set live X once the board exists."""
    delta = g.width - 640
    x, y = g.window[:2]
    for i, (left, top) in enumerate(COMMANDS):
        yield (0x514B78 + i * 53, struct.pack("<ii", left, top), struct.pack("<ii", x+left, y+top),
               "move the battle command and its hit target together")
    # Retire the partial full-screen copy and the global mouse transforms.
    # Grid reads below use physical samples without moving the live cursor.
    for va, op, old, target in ((0x42F2F5, 0xE8, 0x51BA00, SHOW),
                               (0x42E4ED, 0xE8, 0x51BAA0, 0x42CB50),
                               (0x42E501, 0xE9, 0x51BAF0, 0x419DC0)):
        yield (va, maps._branch(op, va, old), maps._branch(0xE8, va, target),
               "use physical battle coordinates and one presentation pass")

    def move(va, op, value, shift):
        return va, maps._literal(op, value), maps._literal(op, value + shift), "center battle text and dialogs"

    for horizontal, vertical, mouse_y, mouse_x in DIALOGS:
        # Both dialogs add a 32-pixel inset after halving the free span.
        yield move(horizontal, "b8", 448, g.width - 2*32 - 448)
        yield move(vertical, "b8", 480, 2*y)
        yield move(mouse_y, "bb", 240, y)
        yield move(mouse_x, "ba", 320, x)
    yield 0x42EC68, maps._branch(0xE8, 0x42EC68, HELP), bytes.fromhex("83c4049090"), "defer caption capture"
    yield 0x445529, b"\x31\xdb", b"\x89\xfb", "use the result scroll's capture origin"
    # Share the authenticated sidebar operands, never the older positions.
    for group, offset, old, _, _ in hud.HUD_PATCH_RECORDS:
        if group != "battle-hd-hud":
            continue
        data = bytes.fromhex(old)
        if 0x112FA4 <= offset < 0x112FBC:
            left, top = struct.unpack("<HH", data)
            yield offset + 0x401E00, data, struct.pack("<HH", left+delta, top), "place animated stat anchors"
        elif 0x03033F <= offset <= 0x030C0D:
            value = int.from_bytes(data[-4:], "little")
            if 480 <= value < 640:
                yield (offset+0x400C00, data, data[:-4] + struct.pack("<I", value+delta),
                       "keep sidebar scratch and field scratch disjoint")

    yield 0x42FCCA, bytes.fromhex("8b8224030000"), bytes.fromhex("8b8220030000"), "use rows for row neighbors"
    columns = capacity(g.width)
    yield 0x429163, bytes.fromhex("83e803"), bytes((0x83, 0xE8, columns//2)), "center shots across the field"
    for va, op in ((0x42C942, "83c2"), (0x42CBAA, "83fd"), (0x432432, "83fb"), (0x430B33, "83c6")):
        yield va, bytes.fromhex(op+"07"), bytes.fromhex(op)+bytes([columns]), "use the visible column limit"


def _hover(a, hook, g):
    # The sidebar's screen X is its scratch X minus the live left margin.
    # Keep short Y comparisons in range and leave global pointer samples alone.
    for i, start in enumerate((0x42E16E, 0x42E201, 0x42E23C, 0x42E279, 0x42E2B6, 0x42E2F3, 0x42E330, 0x42E36D)):
        low = 535 if i == 0 else 499
        if i == 1:
            a.label("hover_column")
        hook(start, "d3fa" + maps._literal("81fa", low).hex(), "match the displayed stat column",
             a.address("hover_column") if i > 1 else None)
        if i <= 1:
            a.emit("d3fa 50")
            _load(a, 0, g.left)
            a.emit("01c2 58 81fa")
            a.u32(low + g.width - 640)
            # Restore the local X for the subsequent upper bound comparison.
            a.emit("8d92")
            a.u32(640 - g.width)
            a.emit("c3")
        y_site = 0x42E181 if i == 0 else 0x42E210 if i == 1 else start + 15
        value = 30 if i == 0 else 91 if i == 1 else 145+(i-2)*34
        cmp = f"83f8{value:02x}" if i < 2 else maps._literal("3d", value).hex()
        hook(y_site, "d3f8"+cmp, "match stat hover Y")
        a.emit("d3f8 2d")
        a.u32(g.window[1])
        a.emit(cmp+"c3")


def _results(a, hook, x, y):
    # Only the battle caller uses this placement. The same renderer handles
    # messages from other screens. Its saved return address is 52 bytes up.
    hook(RESULT, "8944241c b8bc000000", "center only the native battle result")
    a.emit("8944241c 52 e800000000")
    anchor = a.base + len(a.code)
    a.emit("5a81c2")
    a.u32(0x42F4E1 - anchor)
    a.emit("39542438 5a")
    a.branch("0f85", "ordinary")
    a.emit("be")
    a.u32(480 + 2*y)
    a.emit("29c6 d1fe bf")
    a.u32(x)
    a.label("ordinary")
    a.emit("b8bc000000")
    a.native(0x4454B0, 0xE9)
    for va, old, body in (
            (0x4454E7, "687f020000", "8d9f7f020000 53 89fb"),
            (0x445542, "6689c38b0424", "6689c3 01fb 8b0424"),
            (0x445579, "68390200006a46", "8d8739020000 50 8d4746 50")):
        hook(va, old, "align the result backing, artwork and text")
        a.emit(body)
        a.native(va + len(bytes.fromhex(old)), 0xE9)


def _grid(a, g, hook):
    cols = capacity(g.width)
    # Share one clamp between unit focus, drag and restored player cameras.
    a.label("clamp")
    a.save()
    a.ref("8b85", BOARD)
    a.emit("85c0")
    a.branch("0f84", "clamped")
    a.emit(f"8b9024030000 83ea{cols:02x} 31c9 85d2")
    a.branch("0f8e", "store_x")
    a.emit("8b8828030000 85c9")
    a.branch("0f89", "left_ok")
    a.emit("31c9")
    a.label("left_ok")
    a.emit("39d1")
    a.branch("0f8e", "store_x")
    a.emit("89d1")
    a.label("store_x")
    a.emit("898828030000 c7802c03000000000000")
    a.label("clamped")
    a.emit("619dc3")
    hook(0x42CAA5, "83c20739f27e09", "clamp the dragged view before repaint")
    a.branch("e8", "clamp")
    a.native(0x42CAE0, 0xE9)
    hook(0x42C0F0, "53515689c1", "require a visible cell on the real board")
    a.label("visible")
    a.emit("5153")
    _load(a, 1, BOARD)
    a.emit("85c9")
    a.branch("0f84", "outside")
    for op in ("3b8124030000", "3b9120030000", f"89c3 2b9928030000 83fb{cols:02x}", "83fa07"):
        a.emit(op)
        a.branch("0f83", "outside")
    a.emit("b8010000005b59c3")
    a.label("outside")
    a.emit("31c05b59c3")

    hook(0x426E20, "51525689c2", "focus an offscreen unit and retain a visible selection")
    a.branch("e8", "clamp")
    a.emit("60")
    _load(a, 1, BOARD)
    a.emit("85c9")
    a.branch("0f84", "focused")
    a.emit("83f816")
    a.branch("0f83", "focused")
    a.emit("6bc01f 0fb7b40158030000 0fb794015a030000 89f0")
    a.branch("e8", "visible")
    a.emit("85c0")
    a.branch("0f85", "focused")
    a.emit(f"83ee{cols//2:02x} 89b128030000")
    a.branch("e8", "clamp")
    a.label("focused")
    a.emit("894c241c 61 c3")

    for va, prologue in ((0x42FFB0, "5351565755"), (0x430B20, "51565583ec08")):
        hook(va, prologue, "reject a dirty tile outside the board")
        a.emit("50")
        a.branch("e8", "visible")
        a.emit("85c0 58")
        a.branch("0f84", "skip_tile")
        a.emit(prologue)
        a.native(va + len(bytes.fromhex(prologue)), 0xE9)
    a.label("skip_tile")
    a.emit("c3")

    # Retain the checked edge comparisons from the wide combat core.
    helpers = {va: code for name, va, _, code in core.ASSEMBLY_BLOCKS if name.startswith("neighbor_")}
    used = {}
    for _, offset, old, new, _ in core.PATCH_SPECS:
        va = 0x400C00 + offset
        if not (0x42FE06 <= va <= 0x430687 and old.startswith("3b")):
            continue
        target = va + 5 + struct.unpack_from("<i", bytes.fromhex(new), 1)[0]
        if target not in used:
            used[target] = a.base + len(a.code)
            a.emit(helpers[target])
        hook(va, old, "reject a neighbor at or beyond the real arena edge", used[target])
    pe._require(used.keys() == helpers.keys(), "incomplete battle neighbor guards")
    for va in (0x430030, 0x430249, 0x430807, 0x4300EE, 0x430344, 0x43098C):
        head = "89f38b4df4" if va in (0x430030, 0x430249, 0x430807) else "8b4df489f3"
        hook(va, head + "ff5734", "clip tactical overlays to the active field")
    a.emit("50 c744240820000000 c744240c10000000")
    _load(a, 0, g.field)
    a.emit("83c01f 89442410 c7442414cf010000 58 89f38b4df4 ff6734")

    # All three consumers use physical fixed-point coordinates. Reject
    # negative pixels before signed division can round them into cell zero.
    for ix, iy, reject in PICKS:
        hook(ix, "d3fa83ea20", "invert the centered tactical field X")
        a.emit("d3fa 50")
        _load(a, 0, g.left)
        a.emit("29c2 83ea20")
        _load(a, 0, g.field)
        a.emit("39c2 58")
        a.branch("0f83", f"outside.{ix}")
        a.emit("c3")
        hook(iy, "d3fa83ea10", "invert the centered tactical field Y")
        a.emit("d3fa 81ea")
        a.u32(g.window[1]+16)
        a.emit("81fac0010000")
        a.branch("0f83", f"outside.{ix}")
        a.emit("c3")
        a.label(f"outside.{ix}")
        a.emit("83c404")
        a.native(reject, 0xE9)

    # Replace the square seven-column loop. The original tile procedure
    # preserves the loop indices. Full and single-cell copies agree.
    hook(FULL, "bf07000000", "draw only the live columns and all seven rows")
    a.branch("e8", "clamp")
    _load(a, 6, BOARD)
    a.emit("8b9e28030000")
    _load(a, 7, g.field)
    a.emit("c1ef06 01df")
    a.label("column")
    a.emit("31c9")
    a.label("row")
    a.emit("89ca 89d8")
    a.native(0x42FFB0)
    a.emit("41 83f907")
    a.branch("0f82", "row")
    a.emit("43 39fb")
    a.branch("0f82", "column")
    a.save()
    a.ref("8bb5", MOUSE + 0x38)
    a.ref("8d85", MOUSE)
    a.native(0x460F90)
    a.emit("68")
    a.u32(g.window[1]+16)
    a.ref("8b85", g.left)
    a.emit("83c020 50 68cf010000")
    a.ref("8b85", g.field)
    a.emit("83c01f 50 bb20000000 b910000000 31d2")
    a.ref("8b85", bg.MAP)
    a.native(bg.BLIT)
    a.emit("85f6")
    a.branch("0f84", "field_done")
    a.ref("8d85", MOUSE)
    a.native(SHOW)
    a.label("field_done")
    a.emit("619d")
    a.native(0x430E82, 0xE9)


def emit(start, g, labels):
    a = bg._Code(start)
    x, y = g.window[:2]
    calls = []

    def hook(va, original, why, target=None):
        old = maps._branch(0xE8, va, original) if isinstance(original, int) else bytes.fromhex(original)
        calls.append((va, old, target or a.base + len(a.code), why))

    for va, old, target in ((0x42EA3D, SWITCH, "tactical_enter"), (0x42F53D, RELEASE, "tactical_leave"),
                            (0x42EB74, FRAME_RESOURCE, "tactical_setup"), (0x42E8D1, FRAME_RESOURCE, "tactical_setup"),
                            (0x42EF77, BUTTONS, "tactical_frame"), (0x42E9AA, BUTTONS, "tactical_frame")):
        hook(va, old, target.replace("_", " "), labels[target])

    def shift(sidebar):
        a.emit("50")
        _load(a, 0, g.left)
        a.emit("29c3" if sidebar else "01c3")
        a.emit("58 81c1")
        a.u32(y)

    hook(0x42C35A, "89f0 ff5734", "center turn artwork on the field")
    a.emit("89f0")
    shift(False)
    a.emit("ff6734")
    hook(0x42E022, "89f8 8b7c2418", "align animated stat icons")
    a.emit("89f8 8b7c241c")
    shift(True)
    a.emit("c3")
    hook(0x431C0E, "89f9 ff5534", "place combat effects over their backing")
    a.emit("89f9")
    shift(False)
    a.emit("ff6534")
    hook(0x429444, "8b5d7e ff5734", "move the projectile with the field")
    a.emit("8b5d7e")
    shift(False)
    a.emit("ff6734")

    # A stat refresh draws two 305-wide frame pieces. Limit both to the
    # sidebar's 160 columns before they can overwrite the rightmost units.
    for va, old, target in ((0x431015, "89f8ff5534", "89f8"), (0x431049, "bb4f010000ff5734", "")):
        hook(va, old, "clip both stat backgrounds to the sidebar")
        a.emit(target + " bb")
        a.u32(g.width - 305)
        a.emit("c7442404")
        a.u32(g.width - 160)
        a.emit("c744240800000000 c744240c")
        a.u32(g.width - 1)
        a.emit("c74424106f010000")
        a.emit("ff6534" if target else "ff6734")

    # The field scratch starts at the left. The status panel scratch ends
    # at the right. Only the destination changes, by opposite X offsets.
    for sidebar, cursor, copies in (
            (False, (0x430BCD, 0x428E6B), (0x430BF9, 0x42C3D9, 0x431B63, 0x431C6E, 0x428ECD)),
            (True, (0x4317EE,), (0x431819, 0x42E139))):
        for va in cursor:
            hook(va, maps.CURSOR, "protect the physical cursor during combat")
        a.emit("9c50")
        _load(a, 0, g.left)
        a.emit("29c2 29c1" if sidebar else "01c2 01c1")
        a.emit("81c3")
        a.u32(y)
        a.emit("8144240c")
        a.u32(y)
        a.emit("589d")
        a.native(maps.CURSOR, 0xE9)
        for va in copies:
            hook(va, bg.BLIT, "publish the dirty battle rectangle in the centered frame")
        a.emit("9c50")
        _load(a, 0, g.left)
        a.emit("29442414" if sidebar else "01442414")
        a.emit("81442418")
        a.u32(y)
        a.emit("589d")
        a.native(bg.BLIT, 0xE9)

    _grid(a, g, hook)
    edits = list(_controls(g))
    _hover(a, hook, g)
    _results(a, hook, x, y)
    pe._require(not a.relocations, "unexpected absolute tactical address")
    return a.finish(), calls, edits
