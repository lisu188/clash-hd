"""Place tactical commands, hover regions, stats and help on one native sidebar.

The field projection already keeps its center at (896, 540). Adding 32 pixels
on its left and 160 on its right centers the whole window at (960, 540).
Only the field width changes. All coordinates here are physical pixels.
"""

import struct

from . import battle_hd_1080_hud as hud
from . import complete_center_backdrop as bg
from . import complete_center_field as field
from . import pe_extension as pe

SIDE = bg.STATE + 0xB10
TOP = field.CENTER[1] - 240
LEFT_RAIL, SIDEBAR = 32, 160
DESCRIPTORS, ICONS = 0x514B78, 0x514DA4
TILE = 64
ROWS, MAX_COLS = 7, 20
# Keep the help plate clear of the sidebar even on a synthetic short row.
MIN_FRAME_COLS = 6
PLATE = (154, 464, 324, 16)
HELP = (field.CENTER[0] - 157, TOP + 465, field.CENTER[0] + 156)
# CompleteHD relocates the battle donor into its own executable section.
DONOR_DELTA = 0x62E000 - 0x562000
SHORT_TESTS = {0x42E183: 0x632330, 0x42E190: 0x632340, 0x42E212: 0x632350}


def bounds(columns):
    """Half-open window rectangle, including all controls."""
    pe._require(type(columns) is int and 1 <= columns <= MAX_COLS, "unsupported tactical width")
    half = max(MIN_FRAME_COLS, columns) * TILE // 2
    return (field.CENTER[0] - half - LEFT_RAIL, TOP,
            field.CENTER[0] + half + SIDEBAR, TOP + 480)


def positions(columns):
    x = bounds(columns)[2] - SIDEBAR
    return tuple((x + dx - 480, TOP + dy) for dx, dy in hud.NATIVE_COMMANDS)


def tables():
    for index, ((x, y), (sx, sy)) in enumerate(zip(hud.COMMANDS, hud.NATIVE_COMMANDS)):
        yield DESCRIPTORS + 53 * index, 4, (x, y), (sx - 480, sy)
    for index in range(6):
        raw = next(row[2] for row in hud.hud.HUD_PATCH_RECORDS if row[1] == 0x112FA4 + 4 * index)
        x, y = struct.unpack("<HH", bytes.fromhex(raw))
        yield ICONS + 4 * index, 2, (x + hud.HUD_X_SHIFT, y), (x - 480, y)


def write_tables(a, *, restore=False):
    """Only update the shared draw/hit positions. Preserve all callback state."""
    if not restore:
        a.ref("8b85", SIDE)
    for address, size, (x, y), (dx, dy) in tables():
        if restore:
            if size == 4:
                a.store(address, x)
                a.store(address + 4, y)
            else:
                a.store(address, x | (y << 16))
        else:
            pe._require(0 <= dx < 128, "command displacement outside first 128 sidebar pixels")
            a.emit(f"8d50{dx:02x}")  # LEA EDX,[EAX + dx]
            if size == 4:
                a.ref("8995", address)
                a.store(address + 4, TOP + dy)
            else:
                a.emit("81ca")
                a.u32((TOP + dy) << 16)
                a.ref("8995", address)


def _imm(op, value):
    return op + struct.pack("<I", value)


def x_fields():
    # Keep one authority for all 39 stat and hover operands. The other six
    # were originally pairs of short instructions widened by the 720p stage.
    direct = []
    for group, offset, old, _, _ in hud.hud.HUD_PATCH_RECORDS:
        if group not in ("battle-hd-hud", "battle-hd-tooltip") or offset >= 0xE0000:
            continue
        data = bytes.fromhex(old)
        x = int.from_bytes(data[-4:], "little")
        if len(data) in (5, 6) and 480 <= x < 640:
            direct.append((0x400C00 + offset, data[:-4], x - 480))
    pe._require(len(direct) == 39, "unexpected direct sidebar inventory")
    yield from direct
    for site, dx in ((0x632365, 54), (0x632375, 20), (0x632395, 20),
                     (0x6323A5, 138), (0x6323B5, 18), (0x6323C5, 54)):
        yield site, b"\xbb" if site == 0x632375 else b"\x68", dx


def _operand(a, op, dx):
    """Reproduce MOV, PUSH or CMP EDX without a loader relocation."""
    save = op in (b"\x68", b"\x81\xfa")
    if save:
        a.emit("50")
    reg = 0 if save else op[0] - 0xB8
    pe._require(reg in (0, 1, 2, 3, 7) and (save or len(op) == 1) and 0 <= dx < SIDEBAR,
                "unexpected sidebar operand")
    # Call/pop into the destination register. Neither MOV nor LEA changes
    # EFLAGS. The two exchanges put a pushed value below the return address.
    a.emit("e800000000")
    pc = a.base + len(a.code)
    a.emit(f"{0x58 + reg:02x} 8b{0x80 + reg * 9:02x}")
    a.u32(SIDE - pc)
    a.emit(f"8d{0x80 + reg * 9:02x}")
    a.u32(dx)
    if op == b"\x68":
        a.emit("87442404 870424")
    elif op == b"\x81\xfa":
        a.emit("39c2 58")
    a.emit("c3")


def operands(a):
    edits, stubs = [], {}
    for site, op, dx in x_fields():
        if (op, dx) not in stubs:
            stubs[op, dx] = a.base + len(a.code)
            _operand(a, op, dx)
        before = _imm(op, hud.HUD_LEFT + dx)
        after = bg._branch(site, stubs[op, dx]) + b"\x90" * (len(before) - 5)
        edits.append((site, before, after, "Follow the current board edge in both drawing and hover tests."))

    # The donor already has three checked near branches for the short Y
    # comparisons. Reconnect them and shift only the immediate operands.
    records = {offset + 0x400C00: bytes.fromhex(old) for group, offset, old, _, _
               in hud.hud.HUD_PATCH_RECORDS if group in ("battle-hd-hud", "battle-hd-tooltip")}
    reason = "Align the original stat bar and its hover rectangles with the window."
    for site in hud.edge.RESTORE_Y:
        old = records[site]
        if site in SHORT_TESTS:
            target = SHORT_TESTS[site]
            edits.append((site, old, bg._branch(site, target, 0xE9), reason))
            y = old[2]
            edits.append((target, _imm(b"\x3d", y + 120), _imm(b"\x3d", y + TOP), reason))
        else:
            pe._require(len(old) == 5, "unexpected stat Y width")
            edits.append((site, old, _imm(old[:1], int.from_bytes(old[1:], "little") + TOP), reason))
    for site, _, y in hud.edge.HELPER_Y:
        edits.append((site + DONOR_DELTA, struct.pack("<I", y), struct.pack("<I", TOP + y), reason))
    return edits
