"""Reviewed plane consumers used by the generated adventure.

The supported parent has separate code paths for terrain, occupancy, and
traps. Many of the native X strides are products of several LEAs with
unrelated operations interleaved. The tables identify exact instruction
sites (or explicitly marked displacement fields) on this parent. Nothing
is inferred by searching the candidate for constants to substitute.

The dedicated start path skips the campaign scripts, authored maps and
multiplayer seeding routines. The renderer, cost callbacks, route search,
file operations and fresh-world reset have their own installers.
"""

from __future__ import annotations

import struct

from .patch_plan import OCCUPANCY, TERRAIN, TRAPS, PatchPlan


# At these instructions the input register already contains X * 25.
# 400 * X is used directly for occupancy or multiplied by seven below.
# Exclude the unrelated garrison price multipliers at 43F280/43F2DE.
COLUMN_PRODUCTS = (
    0x40732A, 0x407FC0, 0x4080C8, 0x40815E, 0x40821F, 0x40830E, 0x4083AE, 0x4085EB,
    0x40864F, 0x40875E, 0x408893, 0x408BE7, 0x409462, 0x40952D, 0x409723, 0x4097AE,
    0x409814, 0x40F5CB, 0x40F64C, 0x40F6FF, 0x40F76C, 0x40F854, 0x40FC1A, 0x40FC4B,
    0x411385, 0x411764, 0x412614, 0x41D34E, 0x41D396, 0x41D3CA, 0x41D56E, 0x41D5F7,
    0x41D63C, 0x41D67D, 0x41D722, 0x41D77D, 0x41D7C3, 0x41D817, 0x41D855, 0x41D950,
    0x41D9E0, 0x41DAB0, 0x41DC5B, 0x41DDDB, 0x41DDE2, 0x41DF11, 0x41E21E, 0x41E269,
    0x41E2B1, 0x41E536, 0x41E695, 0x41E85F, 0x41F26A, 0x41F2A7, 0x41F2E1, 0x41F315,
    0x41F37B, 0x41F48E, 0x41F58C, 0x41F5BB, 0x41F613, 0x41F657, 0x41F68F, 0x41F6C7,
    0x41F733, 0x41F7B1, 0x41F7DD, 0x422F41, 0x42311B, 0x423175, 0x423256, 0x423BC9,
    0x423C69, 0x423D0F, 0x423D7D, 0x423E28, 0x423EF5, 0x423F4A, 0x424042, 0x4240B8,
    0x424179, 0x4241B7, 0x4241E6, 0x4242D9, 0x424518, 0x424592, 0x4245F0, 0x424685,
    0x4246F8, 0x424793, 0x424BC1, 0x424C04, 0x424C90, 0x424F88, 0x42B467, 0x43E29C,
    0x43E367, 0x43E3AB, 0x43E3ED, 0x43E454, 0x43ECD7, 0x43FA9B, 0x43FBC0, 0x43FDAF,
    0x43FEC0, 0x4402CB, 0x44031A, 0x440379, 0x4403DC, 0x440428, 0x440476, 0x4404C3,
    0x44056E, 0x4405CE, 0x44087C, 0x4408F5, 0x44139A, 0x4430CD, 0x44317B, 0x443295,
    0x4432E5, 0x443410, 0x443458, 0x4435E1, 0x4435E8, 0x4436B6, 0x443766, 0x443BC8,
    0x443D2F, 0x4442C3, 0x451874, 0x4519A7, 0x4519D9, 0x452299, 0x4534A0, 0x4537D0,
    0x453ADE, 0x454F20, 0x4553D4, 0x457C57, 0x45933A, 0x4593B2, 0x459464, 0x4594C4,
    0x4597AB, 0x45989E,
)

# LEA reg,[column*8+0] followed by subtraction of the column. This is
# the last step of the X * 1400 computation in the original executable.
TERRAIN_PRODUCTS = (
    0x407331, 0x41D72B, 0x41D786, 0x41D7CA, 0x41D81E, 0x41D85E, 0x41D9E9, 0x41DAB9,
    0x423BD2, 0x423C72, 0x423D86, 0x423E31, 0x423EFE, 0x423F51, 0x42404B, 0x4240C1,
    0x424182, 0x4241C0, 0x4241EF, 0x4242E8, 0x42451F, 0x42459B, 0x4245F9, 0x42468E,
    0x424701, 0x42479C, 0x424BCA, 0x424C0D, 0x424C97, 0x424F91, 0x43FAA4, 0x43FBCC,
    0x440885, 0x4408FE, 0x4413A3, 0x4430D6, 0x443184, 0x4432A3, 0x4432EE, 0x443417,
    0x443461, 0x443BD1, 0x443D38,
)

# These lists give the addresses of the displacement fields themselves.
# The backward neighbor is the y - 2 placement probe, the forward neighbor
# is the lower row of a two-by-two building footprint.
OCCUPANCY_FIELDS = (
    0x407FCF, 0x4080D9, 0x40816D, 0x40822E, 0x40831B, 0x4083BB, 0x4085FD, 0x408660,
    0x40877C, 0x4087BA, 0x4088A4, 0x408BFF, 0x408C69, 0x408D0D, 0x408D66, 0x40949B,
    0x409557, 0x4095A2, 0x4096D8, 0x40973A, 0x40977F, 0x4097C0, 0x409831, 0x409846,
    0x409915, 0x409B59, 0x40F3FB, 0x40F5DC, 0x40F65D, 0x40F710, 0x40F77D, 0x40F865,
    0x40FC2D, 0x40FC58, 0x4106E5, 0x4107E4, 0x41087A, 0x410939, 0x410AC9, 0x410AE3,
    0x411393, 0x411775, 0x4119EB, 0x412634, 0x41D366, 0x41D3AE, 0x41D57F, 0x41D608,
    0x41D967, 0x41DCB8, 0x41DE17, 0x41DF1F, 0x41E238, 0x41E280, 0x41E2C8, 0x41E548,
    0x41E6AB, 0x41E871, 0x41F123, 0x41F282, 0x41F2BC, 0x41F396, 0x41F4A3, 0x41F5D5,
    0x41F5E2, 0x41F632, 0x41F66C, 0x41F747, 0x41F7F0, 0x41F7F7, 0x422F51, 0x422FE3,
    0x423130, 0x423187, 0x42326B, 0x423284, 0x425088, 0x42B474, 0x43E11D, 0x43E211,
    0x43E2AB, 0x43E379, 0x43E3C0, 0x43E402, 0x43E465, 0x43ECEC, 0x43FDC0, 0x43FED1,
    0x4402DC, 0x44032B, 0x44038A, 0x4403ED, 0x440439, 0x440487, 0x4404D4, 0x44057F,
    0x4405DF, 0x443637, 0x4436C7, 0x443776, 0x443832, 0x443FC9, 0x4441EB, 0x444354,
    0x451883, 0x4519BB, 0x4519ED, 0x4522AA, 0x4534AF, 0x4537DF, 0x453AED, 0x454F36,
    0x4553E6, 0x457CC4, 0x457D06, 0x459348, 0x4593C4, 0x459471, 0x4594D1, 0x4597CB,
    0x459823, 0x4598D8, 0x459924, 0x45996C, 0x459994, 0x4599C1, 0x4599F0, 0x459A1E,
)

LOWER_ROW_FIELDS = (
    0x41D3D7, 0x41D3EA, 0x41D64D, 0x41D68E, 0x41F2F3, 0x41F327, 0x41F6A4, 0x41F6DC,
)

TRAP_FIELDS = (
    0x42B5BB, 0x42B68F, 0x42B749, 0x42B763, 0x42B7F3, 0x42B821, 0x42B905, 0x42B923,
    0x42B981,
)

# Individually reviewed IMULs and loop advances, including the coupled
# per-turn terrain and occupancy scan at 00424FD0.
STRIDES = (
    ("69c0", 200, (0x4106C9, 0x410AA8, 0x443FAC, 0x4441CC,)),
    ("69db", 200, (0x4107C7,)),
    ("69542470", 200, (0x410ABE,)),
    ("69c8", 200, (0x4119D2,)),
    ("69cb", 200, (0x41F0F9,)),
    ("69d3", 200, (0x43E109, 0x43E1FD,)),
    ("69c3", 200, (0x44361B,)),
    ("81c1", 1400, (0x4071EF, 0x407888,)),
    ("81c3", 1400, (0x4073B3, 0x4074AF, 0x407577, 0x407646, 0x407767, 0x4431C7,)),
    ("81c5", 1400, (0x41DB4A,)),
    ("05", 1400, (0x42502B,)),
    ("81c7", 1400, (0x442DDC, 0x442EEB,)),
    ("81c6", 1400, (0x443116,)),
    ("81c7", 200, (0x40F413,)),
    ("05", 200, (0x41DD7B, 0x444310,)),
    ("81c6", 200, (0x41DE42, 0x4437F4,)),
    ("81c2", 200, (0x425030,)),
    ("81c3", 200, (0x457D72,)),
)

# An explicit column IMUL needs a base as well as a stride. The indexed
# port reads at +8F286 still use the fixed-prefix port X coordinate.
TERRAIN_IMULS = (
    ("69cb", (0x407010,)),
    ("69d9", (0x407427, 0x4074F4, 0x4075BC, 0x4076AE,)),
    ("69ce", (0x4077DC,)),
    ("699086f20800", (0x442E72,)),
    ("69d2", (0x442EA4, 0x442F1B,)),
    ("69c9", (0x442EC9,)),
    ("698886f20800", (0x442F30,)),
)

def _word(value: int) -> bytes:
    return struct.pack("<I", value)


def _column(plan: PatchPlan, va: int) -> None:
    # IMUL would alter live flags, e.g. before the selected-unit Jcc.
    # Preserve them across the shift. No stack operands are displaced.
    reg = (plan.read(va, 2)[1] >> 3) & 7
    if reg == 4:
        raise ValueError("ESP cannot hold a World200 column")
    old = bytes((0x8D, 4 + 8 * reg, 0xC5 + 8 * reg)) + bytes(4)
    new = bytes((0x9C, 0xC1, 0xE0 + reg, 4, 0x9D, 0x90, 0x90))
    plan.edit(va, old, new, "Scale the native X*25 intermediate by 16 with flags preserved")


def _terrain(plan: PatchPlan) -> None:
    for va in TERRAIN_PRODUCTS:
        opcode = plan.read(va, 3)
        if opcode[0] != 0x8D or opcode[1] & 0xC7 != 4 or opcode[2] & 0xC7 != 0xC5:
            raise ValueError(f"unexpected World200 terrain product at {va:08X}")
        plan.edit(va, opcode + bytes(4), opcode + _word(TERRAIN),
                  "Bias the X*400*8 term before subtracting X*400 for the terrain row")
    for prefix, sites in TERRAIN_IMULS:
        opcode = bytes.fromhex(prefix)
        reg = (opcode[1] >> 3) & 7
        # The indexed IMUL still reads its original fixed source, then
        # LEA applies the terrain bias without disturbing outgoing flags.
        adjust = bytes((0x8D, 0x80 + reg * 9)) + _word(TERRAIN)
        code = opcode + _word(2800) + adjust
        for va in sites:
            plan.hook(va, opcode + _word(1400), lambda _, blob=code: blob,
                      "Initialize terrain X stride and bias for visible tiles or port records")

    # Three whole-map scanners start at column zero, with independent
    # counters for X, Y, and (where needed) occupancy.
    plan.hook(0x41DB25, bytes.fromhex("55 31f6 31ed"),
              lambda _: bytes.fromhex("55 31f6 bd") + _word(TERRAIN),
              "Start the native treasure scan at the expanded terrain plane")
    plan.hook(0x442DA9, bytes.fromhex("31f6 31ff c78092f2080000000000"),
              lambda _: bytes.fromhex("31f6 bf") + _word(TERRAIN)
              + bytes.fromhex("c78092f2080000000000"),
              "Start the port scan at expanded terrain and preserve the port status reset")
    plan.hook(0x424FDF, bytes.fromhex("8954240c 89542408"),
              lambda _: bytes.fromhex("c744240c") + _word(TERRAIN) + bytes.fromhex("89542408"),
              "Start village upgrades with the terrain bias and a separate occupancy column")


def _traps(plan: PatchPlan) -> None:
    # The original signed immediate fits 100 but not 200. Widen it, keeping
    # the next complete instruction and any global relocation in the body.
    for va, modrm, following, fields in (
        (0x42B581, 0xED, "a1e4025200", (7,)),
        (0x42B681, 0xC0, "8b0de4025200", (8,)),
        (0x42B733, 0xC0, "83fbff", ()),
        (0x42B7E1, 0xC9, "0fbf98e83e0200", ()),
        (0x42B868, 0xC6, "89442404", ()),
        (0x42B972, 0xDB, "0fbf80e83e0200", ()),
    ):
        tail = bytes.fromhex(following)
        old = bytes((0x6B, modrm, 100)) + tail
        new = bytes((0x69, modrm)) + _word(200) + tail
        plan.hook(va, old, lambda _, blob=new: blob, "Set trap mask column stride to 200",
                  fixups=fields)
    plan.hook(0x42B8A4, bytes.fromhex("83c764 46 897c2404"),
              lambda _: bytes.fromhex("81c7 c8000000 46 897c2404"),
              "Advance the trap search by a full expanded column")


def install(plan: PatchPlan) -> None:
    """Install non-rendering world consumers outside the specialized adapters."""
    for va in COLUMN_PRODUCTS:
        _column(plan, va)
    for prefix, old, sites in STRIDES:
        opcode = bytes.fromhex(prefix)
        for va in sites:
            plan.edit(va, opcode + _word(old), opcode + _word(old * 2),
                      "Advance the native terrain or occupancy scan by 200 cells")
    for fields, old, new, reason in (
        (OCCUPANCY_FIELDS, 556374, OCCUPANCY, "Address the World200 occupant"),
        (LOWER_ROW_FIELDS, 556376, OCCUPANCY + 2, "Address the lower building footprint row"),
        ((0x423D1C,), 556370, OCCUPANCY - 4, "Inspect placement two tiles above"),
        (TRAP_FIELDS, 576374, TRAPS, "Address the World200 trap mask"),
    ):
        for va in fields:
            plan.edit(va, _word(old), _word(new), reason)
    _terrain(plan)
    _traps(plan)
