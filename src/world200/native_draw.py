"""Drawing and input edits for the dedicated World200 Complete HD image.

The renderer keeps its X-major calling convention. The fixed player, army
and building records stay in gameData. Only the four map planes move. All
addresses below belong to the authenticated parent of PatchPlan, including
the installed copies of the HD input and camera checks.
"""

from __future__ import annotations

import struct

from .native_start import _Body, _hook
from .patch_plan import FOG, OCCUPANCY, TERRAIN, TRAPS, PatchPlan


def _dword(value: int) -> bytes:
    return struct.pack("<I", value & 0xFFFFFFFF)


def _branch(opcode: int, site: int, target: int) -> bytes:
    return bytes((0x0F, opcode)) + struct.pack("<i", target - site - 6)


def _replace(plan, va, old, new, reason, *, fixups=None):
    before = bytes.fromhex(old)
    if len(new) > len(before):
        raise ValueError(f"World200 draw replacement exceeds site {va:08X}")
    plan.edit(va, before, new.ljust(len(before), b"\x90"), reason, fixups=fixups)


# Each entry identifies both live 18-byte range tests and their shared deny
# target. The two pixel tests are separate installed copies. Initial and
# ordinary redraw both call the single bounded-paint helper at 005B7000.
_DIMENSIONS = (
    ("clipped tile", 0x5625A7, 0x5625C2, 0x562788),
    ("map input", 0x564BF8, 0x564C4C, 0x564CA5),
    ("minimap outline", 0x564E51, 0x564E6C, 0x5650CA),
    ("selected army input", 0x597274, 0x5972C8, 0x597321),
    ("selected army owner", 0x59742F, 0x59745B, 0x5974C3),
    ("selected army draw", 0x5977AD, 0x5977D9, 0x5979AA),
    ("bounded camera", 0x5B7012, 0x5B702A, 0x5B70A9),
)


def _admission(plan):
    for owner, width, height, deny in _DIMENSIONS:
        # CMP r32,imm8 sign extends. 200 requires the full immediate.
        register = 0xF9 if owner == "minimap outline" else 0xF8
        for axis, va in (("width", width), ("height", height)):
            before = (bytes((0x83, register, 1)) + _branch(0x8C, va + 3, deny)
                      + bytes((0x83, register, 100)) + _branch(0x8F, va + 12, deny))
            after = bytes((0x81, register)) + _dword(200) + _branch(0x85, va + 6, deny)
            plan.edit(va, before, after.ljust(18, b"\x90"),
                      f"Require World200 {axis} for {owner}, retaining its denial path")


def _terrain(plan):
    h = bytes.fromhex
    # All four tile call sites supply gameData+TERRAIN+2800*X+14*Y.
    # The main and final-row loops use dword screen coordinates calculated
    # from bounded viewport indices. Their original 29 by 16 counts remain.
    _replace(plan, 0x418744,
             "69d2780500008b98ec22020001fb6bdb0e01c201d331c031d26689f0668b54240c41",
             h("69d2") + _dword(2800) + h("8b98ec22020001fb6bdb0e01c28d9c13")
             + _dword(TERRAIN) + h("89f08b54240c41"),
             "Full painter reads the expanded terrain column")
    _replace(plan, 0x4189D2,
             "69d27805000001c28b80ec22020001f86bc00e8d1c1031d231c0668b5424146689f041",
             h("69d2") + _dword(2800) + h("01c28b80ec22020001f86bc00e8d9c10")
             + _dword(TERRAIN) + h("8b54241489f041"),
             "Final full row reads the expanded terrain column")
    # Native incremental fallback arrives with EAX = 25*X.
    _replace(plan, 0x418B45,
             "8d04c50000000083c31089c68d04c500000000895c240429f0",
             h("6bc07005") + _dword(TERRAIN) + h("83c310895c2404"),
             "Incremental fallback forms the expanded X offset before adding gameData and Y")
    # Shorten the existing Y rejection jump to fit the indexed LEA in
    # place. Its original clear continuation at 005626D6 is unchanged.
    _replace(plan, 0x5626A5, "0f8d2b000000695ddc78050000035de08b55d86bd20e01d3",
             h("7d2f695ddc") + _dword(2800) + h("035de06b55d80e8d9c13") + _dword(TERRAIN),
             "Clipped cell uses the same World200 tile pointer after both bounds checks")

    # Reverse the address inside DrawMapTile. Guard against both an invalid
    # byte range and a partial record before exposing coordinates to callbacks.
    # ECX starts at 14 and its low byte then supplies the unsigned divisor 200.
    _replace(plan, 0x41686B,
             "89da29cab90e00000089d0c1fa1ff7f989c2bb64000000c1fa1f89c1f7fb89c789ca89c8c1fa1ff7fb8b442478",
             h("89d829c82d") + _dword(TERRAIN) + h("3d") + _dword(560000)
             + _branch(0x83, 0x416879, 0x4169A1)
             + h("996a0e59f7f185d2") + _branch(0x85, 0x416887, 0x4169A1)
             + h("b1c8f7f189c78b442478"),
             "Recover X in EDI and Y in ESI from a complete expanded terrain record")

    # Road end pieces consult the overlay WORD at +4 in adjacent records.
    # Increasing X advances one 2800-byte column, increasing Y one 14-byte cell.
    # X and Y were proven to fit in an unsigned byte at entry. Compare
    # AL so the sentinel paths still rejoin at 00417CE9 and 00417DCE.
    _replace(plan, 0x417CD7, "83fe630f8d540200008b142431c0668b4212",
             h("89f03cc7") + _branch(0x83, 0x417CDB, 0x417F34) + h("8b14240fb74212"),
             "Admit the next Y overlay up to the final World200 row")
    _replace(plan, 0x417D54, "668b828cfaffff", h("668b82") + _dword(4 - 2800),
             "Read the preceding X overlay at expanded stride")
    _replace(plan, 0x417DB9, "83ff630f8dd10100008b142431c0668b827c050000",
             h("89f83cc7") + _branch(0x83, 0x417DBD, 0x417F93)
             + h("8b14240fb782") + _dword(4 + 2800),
             "Read the following X overlay only before the final World200 column")

    # Neighboring units can extend into the current tile. Their draw calls
    # reconstruct the neighbor's terrain pointer independently of occupancy.
    # EAX holds 25 times the neighbor X. Preserve the native Y calculations.
    for va in (0x416D91, 0x4170DC, 0x4171B0, 0x41728A, 0x417372):
        # A following SUB EAX,EDX originally finished the product X*1400.
        _replace(plan, va, "8d04c50000000089c28d04c500000000",
                 h("6bc07005") + _dword(TERRAIN) + h("31d2"),
                 "Draw the neighboring stack using its expanded terrain column")
    for va in (0x416E58, 0x416F2C):
        _replace(plan, va, "8d04c5000000008d0cc50000000029c1",
                 h("6bc87081c1") + _dword(TERRAIN),
                 "Pass the diagonal stack terrain column through ECX")
    _replace(plan, 0x417008, "8d04c5000000008d2cc50000000029c5",
             h("6be87081c5") + _dword(TERRAIN),
             "Pass the west stack terrain column through EBP")


# Each pair first scales a register containing 25*X (or a neighboring X),
# then reads one WORD. Offsets in the last column are relative to the
# center cell. These include diagonal unit spillover and a building two
# cells away. The three minimap queries keep their fixed-record lookups.
_OCCUPANTS = (
    # scale VA, read VA, opcode with addressing mode, delta in bytes
    (0x40D969, 0x40D973, "668b944a", 0),
    (0x40D9D1, 0x40D9DA, "668b9448", 0),
    (0x40DA31, 0x40DA3A, "668b8448", 0),
    (0x416B76, 0x416B80, "668b8472", 0),
    (0x416D3C, 0x416D45, "668b8475", -2),
    (0x416E1D, 0x416E26, "668b8472", -2),
    (0x416EF7, 0x416F00, "668b8471", 2),
    (0x416FA7, 0x416FB0, "668b8472", 0),
    (0x417081, 0x41708A, "668b8471", 2),
    (0x417178, 0x417181, "668b8471", 2),
    (0x41724B, 0x417254, "668b8473", -2),
    (0x417312, 0x41731B, "668b8471", 0),
    (0x4173F8, 0x417401, "668b8471", -2),
    (0x417467, 0x417470, "668b8471", 2),
    (0x4174B1, 0x4174BA, "668b8472", 0),
    (0x41752A, 0x417533, "668b8471", 0),
    (0x41757F, 0x417588, "668b8472", -2),
    (0x417600, 0x417609, "668b8471", 2),
    (0x417652, 0x41765B, "668b8471", -2),
    (0x4176B0, 0x4176B9, "668b8471", 2),
    (0x4176F3, 0x417707, "668b82", 0),
    (0x417E4B, 0x417E60, "668b82", -4),
)


def _occupancy(plan):
    h = bytes.fromhex
    for scale, read, opcode, delta in _OCCUPANTS:
        edx = scale in (0x416FA7, 0x41757F)
        _replace(plan, scale, "8d14d500000000" if edx else "8d04c500000000",
                 h("6bd210" if edx else "6bc010"),
                 "Expand the occupancy column from 25*8 to 25*16 bytes")
        plan.edit(read, h(opcode) + _dword(556374 + delta),
                  h(opcode) + _dword(OCCUPANCY + delta),
                  "Read the matching World200 occupant with the native neighbor offset")

    # A larger map keeps the same 500 armies and 100 buildings. The
    # occupancy WORD reserves 8000h for buildings and FFFFh for empty.
    # Neither the unused IDs nor the empty sentinel can index the tables.
    _replace(plan, 0x40D98F, "0f8f7b000000", h("0f8d7b000000"),
             "Reject army slot 500 as well as higher values on the minimap")
    # Neighboring sprites pass a signed WORD to the movement predicate.
    # Its two pushes precede this site. Return false for either an invalid
    # positive slot or a sign-extended building/empty ID. For valid inputs,
    # restore EDX = 145 * slot and EAX = 4 * EDX before the native addition.
    _replace(plan, 0x411E22, "89c28d04c50000000001d0c1e00401d089c28d048500000000",
             h("3df4010000720531c05a59c369d0910000008d049500000000"),
             "Validate the army before looking up its neighboring sprite")
    _replace(plan, 0x415F3D, "3d008000000f8d9a030000", h("3df40100000f839a030000"),
             "Reject both signed and unsigned invalid army IDs in the shared painter")
    _replace(plan, 0x416BC6, "81fdff7f0000", h("81fdf3010000"),
             "Restrict the center tile's army lookup to slots 0 through 499")
    _replace(plan, 0x40DA4E, "3dffff00007421", h("3d638000007721"),
             "Keep minimap building IDs in 8000h through 8063h")
    for va in (0x417719, 0x417E72):
        _replace(plan, va, "3dfeff0000", h("3d63800000"),
                 "Check the building slot before computing its fixed record address")

    # Several native diagonal probes compared the current coordinate to
    # the dimension even though the next instruction added one.
    for va in (0x416EC7, 0x417635):
        _replace(plan, va, "3bb9e0220200", h("81ff") + _dword(199),
                 "Exclude X+1 at the last column before a diagonal occupancy read")
    _replace(plan, 0x4175E3, "3bb1e4220200", h("81fe") + _dword(199),
             "Exclude Y+1 at the last row before a diagonal occupancy read")
    _replace(plan, 0x41768D, "8b81e0220200", h("b8") + _dword(199),
             "Exclude either last coordinate before reading X+1 and Y+1")

    # EAX already holds X*100. Double it before adding gameData and
    # zero-extend the trap byte. The current-player pointer moves one byte.
    _replace(plan, 0x416AEE, "01d031d28b0dec0252008a940676cb0800",
             h("8d04428b0dec0252000fb69406") + _dword(TRAPS),
             "Draw owner-specific traps from the X-major World200 plane", fixups=(5,))


def _fog(plan):
    h = bytes.fromhex
    # The native neighbor classifier, recursive reveal and minimap all
    # share the same getter. X/Y are already checked at 0040F063..0040F07F.
    _replace(plan, 0x40F081,
             "69db8f0500006bc00d01d389ca01c389c8c1fa1fc1e2031bc2c1f80331d283e1078a940331230200",
             h("83fb04773569db") + _dword(5000) + h("6bc01901d301c389c8c1e80331d283e1078a9403")
             + _dword(FOG),
             "Read one of five fog planes at player*5000 + X*25 + Y/8, bit Y%8")

    # Reveal rejects invalid players before consulting the getter. Unsigned
    # dimension comparisons include both lower and upper coordinate bounds.
    _replace(plan, 0x40EDED, "85c07c1985d27c15", h("83fb047718"),
             "Reject an invalid fog owner before any recursive reveal")
    _replace(plan, 0x40EE00, "7d08", h("7308"), "Reject negative or past-end reveal X")
    _replace(plan, 0x40EE08, "7c09", h("7209"), "Reject negative or past-end reveal Y")
    _replace(plan, 0x40EE21, "69d68f050000", h("69d6") + _dword(5000),
             "Reveal into the selected expanded player plane")
    _replace(plan, 0x40EE2E, "6bc70d", h("6bc719"), "Reveal with 25 bytes per X column")
    _replace(plan, 0x40EE52, "089031230200", h("0890") + _dword(FOG),
             "Set the expanded fog bit before repainting the minimap")

    # The reveal-all entry has its own loop. Keep the original minimap
    # call and register epilogue. Its two backward branches now target
    # 0040ED90 (Y) and 0040ED84 (X).
    _replace(plan, 0x40ED76, "31ed69f88f0500008bc089ee31db8d8000000000",
             h("83f804775d31ed69f8") + _dword(5000) + h("9089ee31db"),
             "Start reveal-all at the selected expanded plane or reject an invalid owner")
    _replace(plan, 0x40EDB2, "8a9031230200d2e508ea4388903123020083fb647cc883c50d81fd1405000075ad",
             h("d2e508a8") + _dword(FOG) + h("4381fb") + _dword(200)
             + h("7ccd83c51981fd") + _dword(5000) + h("75b6"),
             "Reveal all 200 bits in each of 200 columns then refresh the minimap")


def _minimap(plan):
    h = bytes.fromhex
    _replace(plan, 0x40D334, "b402", h("b401"),
             "Create a 214-square minimap with a 200-square scale-one interior")
    _replace(plan, 0x564E36, "83fa020f840900000083fa040f8582020000",
             h("83fa01") + _branch(0x85, 0x564E39, 0x5650CA),
             "Require a scale-one minimap before checking the HD backing surface")
    _replace(plan, 0x564EA2, "83fa02", h("83fa01"),
             "Match the World200 scale to the HD outline area check")
    # The cell painter already has X*25. The overlay query can also receive
    # an off-world neighbor, so reject it to its native fog-color return
    # before calculating the column. Both paths compute Y separately.
    _replace(plan, 0x40D8FD, "8d04c50000000089c28d04c50000000029d0",
             h("6bc07005") + _dword(TERRAIN),
             "Paint minimap ground and roads from the expanded terrain")
    _replace(plan, 0x40DB88, "8d04850000000029c88d04c50000000001c88d04c5000000008d1cc50000000029c3",
             h("3d") + _dword(200) + h("731681fa") + _dword(200) + h("730e69d8")
             + _dword(2800) + h("81c3") + _dword(TERRAIN) + h("eb05e952000000"),
             "Query the same expanded terrain color for overlay callbacks")

    # The native dirty path has already clipped the low corner at zero.
    # Clip the high corner inclusively, skipping empty/off-world blits.
    _replace(plan, 0x40D6F0,
             "8b0de40252008b99e022020039dd7c038d6bff8b0de40252008b81e422020039c67c038d70ff",
             h("b9") + _dword(199) + h("39cd7e0289cd39ce7e0289ce3b6c2408")
             + _branch(0x8C, 0x40D705, 0x40D7E6) + h("39fe")
             + _branch(0x8C, 0x40D70D, 0x40D7E6),
             "Bound minimap dirty rectangles before cell iteration and presentation", fixups=())

    # Only content pixels [origin+7, origin+206] may pan. Both checks after
    # the column test moved to the parent's focus adapter, see _focus.
    _replace(plan, 0x40DC60, "89c20fb63d543f5200c1fa1ff7ff",
             h("803d543f520001") + _branch(0x85, 0x40DC67, 0x40DCF1),
             "Require one pixel per tile before interpreting minimap coordinates", fixups=(2,))
    _replace(plan, 0x40DC87, "c1fa1ff7ff85db7c6185c07c5d",
             h("81fb") + _dword(200) + h("7362"),
             "Exclude both left and right minimap frame pixels from navigation")


def _focus(plan):
    # A minimap click centers the HD view on its tile. The parent's adapter
    # accepts worlds of 1 through 100 tiles and otherwise ignores the click.
    # Require exactly 200 on each axis, compare the whole tile number, and
    # load the last legal origin that the shared centering code clamps to.
    ignore = 0x63189D
    for axis, va, before, dimension, compare, last in (
        ("column", 0x631802, "8b96e02202004a83fa630f878b00000039d30f878300000083ea1c0f890200000031d2",
         0x222E0, "81fb", 200 - 29),
        ("row", 0x63183A, "8b96e42202004a83fa630f875300000039d00f874b00000083ea0f0f890200000031d2",
         0x222E4, "3d", 200 - 16),
    ):
        code = b"\x81\xbe" + _dword(dimension) + _dword(200)
        code += _branch(0x85, va + len(code), ignore)
        code += bytes.fromhex(compare) + _dword(200)
        code += _branch(0x83, va + len(code), ignore)
        code += b"\xba" + _dword(last)
        _replace(plan, va, before, code,
                 f"Center a World200 minimap click on its {axis} and keep the shared ignore path")


def _center(plan):
    # Native rectangle and point centering use a different camera path from
    # minimap panning. The parent centers both. Only its clamp stops one cell
    # before the last origin, because a standard map ends in a partial row.
    for va, before, after in (
        (0x418C85, "8d43ef", "8d43f0"), (0x418CC0, "8d41e2", "8d41e3"),
        (0x418D2F, "8d53ef", "8d53f0"), (0x418D61, "8d51e2", "8d51e3"),
    ):
        _replace(plan, va, before, bytes.fromhex(after),
                 "Allow the last World200 camera origin in a centered view")


def _picture(a: _Body, sheet: int, transparent: int) -> None:
    # EDX=picture number. Same arguments as 00417AE2 and 004179D2. The
    # inherited HD vtable intersects them with the map interior before
    # calling the native blit, which removes its own arguments.
    a.ptr("a1", sheet)
    a.emit("85c0")
    a.branch("0f84", "done")
    a.transfer(0x405EC0)
    a.emit("85c0")
    a.branch("0f84", "done")
    a.emit("51 89c2 8b45fc 8bb0b8000000 8b5df0 8b4dec")
    a.emit(f"6a00 6a00 6a{transparent:02x} 6aff 6aff 6aff 6aff ff5634 59")


def _south_edge(a: _Body) -> None:
    # At origin Y=184 all 16 complete rows are on the map. The clipped
    # dispatcher has cleared the remaining 24 pixels and installed its
    # sprite clip. Extend ground only, never terrain overlays or actors.
    # The strip repeats the fog of the last row. Unseen ground stays black,
    # except beside seen ground: there the game covers it with a border
    # picture, just as its classifier at 0040F0C0 does on every other cell.
    # An invalid or unavailable source keeps the native clear.
    a.emit("9c60 817dd8")  # PUSHFD/PUSHAD, CMP world Y,200
    a.u32(200)
    a.branch("0f85", "done")
    a.emit("8b7ddc 81ff")  # World X in EDI
    a.u32(200)
    a.branch("0f83", "done")
    a.emit("8b75e0 31c9")  # gameData
    for step in (-1, 0, 1):
        a.emit(f"8d47{step & 0xFF:02x} 8b9ec73e0200")  # X+step, viewed player
        a.imm("ba", 199)
        a.transfer(0x40F060)  # Ground off the map counts as unseen.
        a.emit("8d0c48")  # ECX=west seen*4 + seen itself*2 + east seen
    a.emit("85c9")
    a.branch("0f84", "done")
    a.imm("69c7", 2800)
    a.imm("0fb78406", TERRAIN + 199 * 14)
    # The generated map's two land tiles have native IDs 0 and 4.
    a.emit("85c0")
    a.branch("0f84", "land")
    a.emit("83f804")
    a.branch("0f85", "done")
    a.label("land")
    a.ptr("0fb71445", 0x522B38)
    _picture(a, 0x5202C0, 0)
    a.imm("ba", 4)  # Only the ground to the west was seen.
    a.emit("39d1")
    a.branch("0f84", "border")
    a.emit("42 83f901")  # Only the ground to the east, picture 5
    a.branch("0f85", "done")
    a.label("border")
    _picture(a, 0x5202C4, 1)
    a.label("done")
    a.emit("619d 8b45f0 8b55ec")


def _entry_footer(a: _Body) -> None:
    # Complete HD captures the map caption into a separate 314x14 memory
    # surface. Its presenter preserves this region for live tooltips. On
    # direct entry the primary is still blank, so restore the saved caption
    # once before the ordinary command UI and selection callbacks run.
    a.emit("9c60")
    a.ptr("a1", 0x526EF4)
    a.emit("85c0")
    a.branch("0f84", "done")
    a.imm("8138", 314 | (14 << 16))
    a.branch("0f85", "done")
    a.emit("83780400")
    a.branch("0f84", "done")
    for bound, value in enumerate((803, 1066, 1116, 1079)):
        a.ptr("813d", 0x526EF8 + 4 * bound)
        a.u32(value)
        a.branch("0f85", "done")
    a.transfer(0x422AC0)
    a.label("done")
    a.emit("619d")
    a.transfer(0x40A400)


def install(plan: PatchPlan) -> None:
    """Install only on the dedicated candidate with extended gameData."""
    _admission(plan)
    _terrain(plan)
    _occupancy(plan)
    _fog(plan)
    _minimap(plan)
    _focus(plan)
    _center(plan)
    _hook(plan, 0x5626EE, "8b45f08b55ec", _south_edge,
          "Continue revealed southern ground beneath the last complete row", resume=True)
    _hook(plan, 0x40B7AE, "e84decffff", _entry_footer,
          "Initialize the primary caption from the map's saved tooltip backdrop", resume=True)
