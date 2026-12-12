"""Rebase the verified 1080p tactical code onto a separate Complete HD allocation."""

import struct
from . import pe_extension as pe

OLD_BASE = 0x562000
DONOR_SECTION_SHA256 = "f36cd1825e83ff6255843ef0772ab47441b5422570f67aea098f228ae68454cd"
CODE_BYTES = 0x453F
SCRATCH = 0x566800
FRAME = 0x586101
STATS = 0x5864D0

# These are instruction operand offsets in the original-backed 1080p .btlhd
# section. The independent Capstone check walks every named core and HUD block.
# Short and near transfers internal to that block retain their displacement.
EXTERNAL_REL32 = (
    0x422,
    0x427,
    0x49E,
    0x4A3,
    0x50C,
    0x546,
    0x591,
    0x609,
    0x652,
    0x6C7,
    0x6CC,
    0x857,
    0x8F6,
    0x911,
    0x931,
    0x94C,
    0x97A,
    0x9A3,
    0x9B1,
    0x9D9,
    0x9E7,
    0xA14,
    0xA40,
    0xA68,
    0xA99,
    0x1313,
    0x131D,
    0x1324,
    0x142C,
    0x1431,
    0x1548,
    0x154D,
    0x400B,
    0x4022,
    0x4031,
    0x4040,
    0x4074,
    0x40A8,
    0x40DC,
    0x4111,
    0x4127,
    0x4148,
    0x416F,
    0x4190,
    0x41B7,
    0x41DB,
    0x4205,
    0x4229,
    0x4253,
    0x4279,
    0x42A0,
    0x42C0,
    0x42D1,
    0x42FE,
    0x432B,
    0x4337,
    0x433C,
    0x4347,
    0x434C,
    0x4357,
    0x435C,
    0x436B,
    0x437B,
    0x438B,
    0x439B,
    0x43AB,
    0x43BB,
    0x43CB,
    0x441B,
    0x4461,
    0x448A,
    0x44A9,
    0x44CC,
    0x452F,
    0x453B,
)
ABSOLUTE32 = (
    0x3,
    0x10A,
    0x137,
    0x13D,
    0x143,
    0x208,
    0x237,
    0x253,
    0x304,
    0x40F,
    0x48D,
    0x80F,
    0x815,
    0x81A,
    0x82A,
    0x841,
    0x862,
    0x868,
    0x87B,
    0x88E,
    0x894,
    0x89A,
    0x8A0,
    0x8D0,
    0x8F1,
    0x90C,
    0x92C,
    0x947,
    0x975,
    0x99E,
    0x9AC,
    0x9D4,
    0x9E2,
    0xA0F,
    0xA3B,
    0xA61,
    0xA92,
    0x1213,
    0x1303,
    0x130C,
    0x1318,
    0x1402,
    0x1406,
    0x140E,
    0x1412,
    0x141A,
    0x1502,
    0x1506,
    0x150E,
    0x1512,
    0x151A,
    0x1522,
    0x1531,
    0x4036,
    0x406A,
    0x409E,
    0x40D2,
    0x4122,
    0x412E,
    0x414F,
    0x4176,
    0x4197,
    0x41BE,
    0x41E2,
    0x420C,
    0x4230,
    0x4259,
    0x4262,
    0x4292,
    0x4296,
    0x42B2,
    0x42E1,
    0x4321,
    0x4404,
    0x440A,
    0x4410,
    0x4446,
    0x4503,
    0x450C,
    0x4511,
    0x4517,
    0x4520,
    0x4536,
)


def relocate(donor, *, base, state, frame, stats):
    """Return only the tactical instructions and their PE operand declarations.

    The owner allocates a read/execute range for the code and a disjoint
    read/write range for the two native tactical scratch words. It supplies
    freshly emitted frame and stats entries after the relocated code.
    """
    pe._identity(donor, DONOR_SECTION_SHA256, "verified 1080p tactical donor section")
    pe._require(len(donor) == 0x10000 and not any(donor[CODE_BYTES:]), "unexpected trailing tactical data")
    for value in (base, state, frame, stats):
        pe._u32(value, "tactical destination")
    pe._require(base >= OLD_BASE and base % 0x1000 == 0, "aligned extension code required")
    pe._require(
        base + CODE_BYTES <= frame < stats < state and state % 4 == 0, "overlapping tactical destinations"
    )
    pe._u32(state + 7, "tactical scratch extent")
    output = bytearray(donor[:CODE_BYTES])
    fields = []
    routes = {FRAME: frame, STATS: stats}
    for offset in EXTERNAL_REL32:
        old = OLD_BASE + offset + 4 + struct.unpack_from("<i", donor, offset)[0]
        pe._require(0x400000 <= old < OLD_BASE or old in routes, "unrecognized external tactical transfer")
        target = routes.get(old, old)
        struct.pack_into("<i", output, offset, target - base - offset - 4)
        fields.append(pe.CodeRelocation(offset, "rel32", target, "native battle transfer"))
    for offset in ABSOLUTE32:
        old = struct.unpack_from("<I", donor, offset)[0]
        if old in (SCRATCH, SCRATCH + 4):
            target = state + old - SCRATCH
            purpose = "isolated writable tactical word"
        else:
            pe._require(0x400000 <= old < OLD_BASE, "unrecognized absolute tactical operand")
            target = old
            purpose = "original code or game object"
        struct.pack_into("<I", output, offset, target)
        fields.append(pe.CodeRelocation(offset, "abs32", target, purpose))
    return bytes(output), tuple(sorted(fields, key=lambda field: field.offset))
