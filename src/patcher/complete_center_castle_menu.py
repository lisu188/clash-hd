"""Center the castle menu without moving the map's shared dropdown a second time."""

from . import battle_hd_complete_startup_slots as startup
from .partial_tile_clip import _Assembler

CODE = 0x62F700
LIMIT = 0x62FB00
MAP_COPY = 0x62F615
MAP_SPRITE = 0x62F624
MAP_ROW = 0x62F640
MENU_SURFACE = 0x523F60
MAP_SURFACE = 0x5202E0


def coordinate_edits():
    dx, dy = startup.ORIGIN
    edits = []
    a = _Assembler(CODE)

    def jump(target):
        a.code.extend(startup._branch(0xE9, CODE + len(a.code), target))

    def hook(va, old, name, purpose, opcode=0xE8, tail=b""):
        new = startup._branch(opcode, va, CODE + a.labels[name]) + tail
        edits.append((va, old, new.ljust(len(old), b"\x90"), purpose))

    def literal(opcode, value):
        a.code.extend(startup._literal(opcode, value))

    # Bound both axes: the original upper-right hot corner had no margins.
    a.label("x")
    literal("2d", dx + 510)
    literal("3d", 639 - 510)
    a.emit("c3")
    hook(0x42093D, bytes.fromhex("3dfd010000 7e0c"), "x", "bound the castle menu X trigger", tail=b"\x77\x0c")
    a.label("y")
    literal("2d", dy)
    a.emit("83f842")
    a.branch("0f82", "open")
    jump(0x420950)
    a.label("open")
    jump(0x420963)
    hook(0x42094B, bytes.fromhex("83f842 7c13"), "y", "bound the castle menu Y trigger", 0xE9)

    edits.append((0x4209D4, startup._literal("bb", 509), startup._literal("bb", dx + 509),
                  "move the animated castle banner to the right edge of the castle"))
    a.label("banner")
    literal("b9", dy)
    a.emit("83c702 c3")  # replay the original animation counter increment
    hook(0x4209F1, bytes.fromhex("31c9 83c702"), "banner", "animate the menu at the castle top")

    # Read the primary at the castle origin. Keep the saved region in local
    # coordinates so nested submenus can restore from the same backing.
    a.label("capture")
    a.emit("9c")
    for opcode, offset in (("81c3", dx), ("81c1", dy), ("81442408", dx), ("8144240c", dy)):
        literal(opcode, offset)
    a.emit("9d")
    jump(startup.RESTORE)
    hook(0x420A37, startup._branch(0xE8, 0x420A37, startup.RESTORE), "capture", "save the visible castle menu area")

    # The original reuses 455 for both Y and right X. Split the two axes.
    a.label("tooltip")
    literal("bb", 455 + dy)
    literal("b8", 190 + dx)
    literal("ba", 455 + dx)
    a.emit("c3")
    hook(0x42237F, bytes.fromhex("bbc7010000 b8be000000 89da"), "tooltip", "capture and paint the castle caption")

    # Mirror the native distinction at 40E385. Only 420A4B gives the shared
    # dropdown the map surface as its backing. CALL/POP keeps both reads
    # position-independent. Return ZF set for equal, non-null surfaces.
    a.label("castle")
    a.emit("50 52 e800000000")
    pc = CODE + len(a.code)
    a.emit("5a 8b82")
    a.u32(MENU_SURFACE - pc)
    a.emit("85c0")
    a.branch("0f84", "missing")
    a.emit("3b82")
    a.u32(MAP_SURFACE - pc)
    a.emit("5a 58 c3")
    a.label("missing")
    a.emit("40 5a 58 c3")  # clear ZF on a null menu surface

    # Leave all local drawing and source coordinates alone. PUSHFD shifts
    # the stacked destination by four bytes. Map paths keep their +644 X.
    for name, sites, original, target in (
        ("dropdown", (0x40E288, 0x40E434), MAP_SPRITE, 0x402850),
        ("highlight", (0x40E725, 0x40E7EA), MAP_COPY, startup.RESTORE),
    ):
        a.label(name)
        a.emit("9c")
        a.branch("e8", "castle")
        a.branch("0f85", "map_" + name)
        literal("81442410", dx)
        literal("81442414", dy)
        a.emit("9d")
        jump(target)
        a.label("map_" + name)
        a.emit("9d")
        jump(original)
        for va in sites:
            hook(va, startup._branch(0xE8, va, original), name, "translate castle " + name + " and restore")

    a.label("row_x")
    a.branch("e8", "castle")
    a.branch("0f85", "map_x")
    a.emit("668b02 01f8")  # native descriptor X plus minimum text inset
    literal("05", dx)
    a.emit("c3")
    a.label("map_x")
    jump(MAP_ROW)
    hook(0x40DEF4, startup._branch(0xE8, 0x40DEF4, MAP_ROW), "row_x", "match row X to the active dropdown")

    a.label("row_y")
    a.branch("e8", "castle")
    a.branch("0f85", "map_y")
    literal("05", 25 + dy)
    a.emit("c3")
    a.label("map_y")
    literal("05", 25)
    a.emit("c3")
    hook(0x40DF05, startup._literal("05", 25), "row_y", "match row Y to the active dropdown")

    code = a.finish()
    if CODE + len(code) > LIMIT:
        raise ValueError("castle menu adapters exceed the tactical code gap")
    edits.append((CODE, bytes(len(code)), code, "castle menu adapters in unused tactical RX space"))
    return tuple(edits)
