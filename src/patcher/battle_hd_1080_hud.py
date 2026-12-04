"""Native-size 1080p battle frame, commands, statistics, tooltip and result geometry."""

import struct
from . import battle_hd_1080_core as core
from . import battle_hd_edge_controls as edge
from . import battle_hd_hud as hud
from . import partial_tile_clip as clip, pe_extension as pe

VIEW = core.VIEW
NATIVE_COMMANDS = edge.NATIVE_DESCRIPTORS
NATIVE_WIDTH, NATIVE_HEIGHT = 640, 480
HUD_LEFT = VIEW.hud.left
BOTTOM_PANEL_TOP = VIEW.hud_slices[1].destination.top
BOTTOM_BAND_TOP = VIEW.frame_bands[1].top
HUD_X_SHIFT = VIEW.width - NATIVE_WIDTH
BOTTOM_Y_SHIFT = VIEW.height - NATIVE_HEIGHT
TOP_SIDEBAR = (480, 0, 160, 368, HUD_LEFT, 0)
BOTTOM_SIDEBAR = (480, 368, 160, 112, HUD_LEFT, BOTTOM_PANEL_TOP)
COMMANDS = tuple(
    (x + HUD_X_SHIFT, y + (BOTTOM_Y_SHIFT if i < 5 else 0)) for i, (x, y) in enumerate(NATIVE_COMMANDS)
)


def frame_blits():
    plan = []
    for y in range(16, BOTTOM_BAND_TOP, 448):
        plan.append((0, 16, 32, min(448, BOTTOM_BAND_TOP - y), 0, y))
    for source_y, destination_y in ((0, 0), (464, BOTTOM_BAND_TOP)):
        plan.append((0, source_y, 32, 16, 0, destination_y))
        for x in range(32, HUD_LEFT, 448):
            plan.append((32, source_y, min(448, HUD_LEFT - x), 16, x, destination_y))
    for y in range(368, BOTTOM_PANEL_TOP, 240):
        for sx, dx in ((480, HUD_LEFT), (624, VIEW.width - 16)):
            plan.append((sx, 16, 16, min(240, BOTTOM_PANEL_TOP - y), dx, y))
    plan.extend((TOP_SIDEBAR, BOTTOM_SIDEBAR))
    pe._require(
        all(
            0 <= sx < sx + w <= 640
            and 0 <= sy < sy + h <= 480
            and 0 <= dx < dx + w <= 1920
            and 0 <= dy < dy + h <= 1080
            for sx, sy, w, h, dx, dy in plan
        ),
        "battle frame copy escapes resource",
    )
    return tuple(plan)


def emit_frame(base):
    a = clip._Assembler(base)

    def call(target, purpose):
        a.emit("e8")
        pos = len(a.code)
        a.relocations.append(clip.Relocation(pos, "rel32", target, purpose))
        a.u32(target - (base + pos + 4))

    def primary(op):
        a.emit(op)
        a.absolute(0x51D4C0, "native primary")

    for label, plan in (("frame", frame_blits()), ("stats", (TOP_SIDEBAR,))):
        a.label(label)
        a.emit("9c60")
        call(0x566000, "construct native 640x480 battle frame")
        a.emit("89c685f6")
        a.branch("0f84", label + "_done")
        if label == "frame":
            primary("b8")
            call(0x401E60, "clear full battle primary")
        for sx, sy, w, h, dx, dy in plan:
            a.emit("89f0")
            if label == "frame":
                primary("ba")
            else:
                a.emit("8b15")
                a.absolute(clip.MAP_SURFACE_GLOBAL, "battle software backing")
            a.emit("bb")
            a.u32(sx)
            a.emit("b9")
            a.u32(sy)
            for value in (dy, dx, sy + h - 1, sx + w - 1):
                a.emit("68")
                a.u32(value)
            call(0x4024E0, "copy native-size battle art")
        if label == "frame":
            a.emit("8b15")
            a.absolute(clip.MAP_SURFACE_GLOBAL, "battle software backing")
            a.emit("85d2")
            a.branch("0f84", label + "_free")
            primary("b8")
            a.emit("31db31c9")
            for value in (0, 0, VIEW.height - 1, VIEW.width - 1):
                a.emit("68")
                a.u32(value)
            call(0x4024E0, "mirror entire primary frame to software")
        a.label(label + "_free")
        a.emit("89f08b8eb8000000ba02000000ff11")
        a.label(label + "_done")
        a.emit("619dc3")
    return clip.AdapterBundle(
        base, a.finish(), {k: base + p for k, p in a.labels.items()}, tuple(a.relocations), 1920, 1080
    )


def apply(old720, output, view):
    edits = []

    def write(va, before, after, reason):
        rva = va - view.image_base
        offset = view.file_offset(rva, len(before))
        pe._require(
            len(before) == len(after)
            and old720[offset : offset + len(before)] == before
            and output[offset : offset + len(before)] == before,
            "HUD preimage differs at " + hex(va),
        )
        output[offset : offset + len(before)] = after
        edits.append(pe.ByteEdit(offset, rva, va, before, after, reason))

    def num(va, before, after, reason, size=4):
        write(va, before.to_bytes(size, "little"), after.to_bytes(size, "little"), reason)

    for i, ((x, y), (nx, ny)) in enumerate(zip(edge.DESCRIPTORS, COMMANDS)):
        write(
            0x514B78 + 53 * i,
            struct.pack("<ii", x, y),
            struct.pack("<ii", nx, ny),
            "right-anchored native command",
        )
    for i in range(6):
        _, _, native, _, _ = next(r for r in hud.HUD_PATCH_RECORDS if r[1] == 0x112FA4 + 4 * i)
        x, _ = struct.unpack("<HH", bytes.fromhex(native))
        num(0x514DA4 + 4 * i, x + 640, x + 1280, "top HUD icon", 2)
    layout_operands = {
        0x419D65: (1280, 1920),
        0x419D8E: (1280, 1920),
        0x42D7E9: (1088, 1280),
        0x42D810: (720, 1080),
        0x42DA33: (360, 240),
        0x42DA38: (576, 672),
        0x42DB55: (1088, 1280),
        0x42DB82: (720, 1080),
        0x42DE5B: (360, 240),
        0x42DE60: (576, 672),
        0x42EC55: (587, 467),
        0x42EC5A: (793, 889),
        0x42EC5F: (480, 576),
        0x56644E: (720, 1080),
        0x566457: (256, 352),
        0x566525: (576, 672),
        0x56652A: (360, 240),
    }
    for va, (before, after) in layout_operands.items():
        num(va, before, after, "native display, dialog or tooltip geometry")
    for va, old in (
        (0x566366, 1174),
        (0x566376, 1140),
        (0x566396, 1140),
        (0x5663A6, 1258),
        (0x5663B6, 1138),
        (0x5663C6, 1174),
    ):
        num(va, old, old + 640, "restore or publish upper battle sidebar")
    # Only live, direct single-instruction X fields from the authenticated
    # stat and hover manifest. The inherited top Y operands stay native.
    scoped = []
    for group, offset, old, _, _ in hud.HUD_PATCH_RECORDS:
        if group not in ("battle-hd-hud", "battle-hd-tooltip") or offset >= 0xE0000:
            continue
        data = bytes.fromhex(old)
        current = old720[offset : offset + len(data)]
        if len(data) not in (5, 6) or data[:-4] != current[:-4]:
            continue
        before = int.from_bytes(data[-4:], "little")
        if 480 <= before < 640 and int.from_bytes(current[-4:], "little") == before + 640:
            va = 0x400C00 + offset + len(data) - 4
            num(va, before + 640, before + 1280, "native stat/hover sidebar X")
            scoped.append(va)
    pe._require(len(scoped) == 39, "native stat and hover field inventory differs")
    return edits
