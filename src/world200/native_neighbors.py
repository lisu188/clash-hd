"""Keep native neighbor probes inside the dedicated World200 planes.

A valid center does not imply a valid offset. In the native X-major layout,
an out-of-bounds Y can alias a different column even when a linear address
looks valid. Reject individual neighbors before indexing either plane and
continue the game's own loop. Keep the 500 army and 100 building slots.
"""

from __future__ import annotations

import struct

from src.patcher.partial_tile_clip import _Assembler
from .patch_plan import PatchPlan


def _entry(plan, site, prologue, checks):
    """Check unsigned register arguments before changing the stack."""
    before = bytes.fromhex(prologue)

    def body(va):
        a = _Assembler(va)
        for reg, limit in checks:
            a.emit("81" + reg)  # CMP r32,limit
            a.u32(limit)
            a.branch("0f83", "invalid")
        a.branch("e9", "ok")
        a.label("invalid")
        a.emit("31c0 c3")
        a.label("ok")
        a.code.extend(before)
        return a.finish()

    plan.hook(site, before, body, "Reject an invalid map or record index before native lookup")


def _after(plan, site, preimage, checks, *, fixups=()):
    """Replay the indicated instructions and branch to native skip labels."""
    before = bytes.fromhex(preimage)

    def body(va):
        out = bytearray(before)
        for comparison, condition, reject in checks:
            out.extend(bytes.fromhex(comparison + condition))
            out.extend(struct.pack("<i", reject - (va + len(out) + 4)))
        return bytes(out)

    plan.hook(site, before, body, "Skip an outside neighbor before indexing the World200 plane",
              fixups=fixups)


def _visibility(plan):
    # The low-level reveal loop checks twelve table offsets. Return to the
    # native actor validity test for an outside tile, never to attack logic.
    for site in (0x443EB0, 0x444150):
        _entry(plan, site, "535152565755", (("f8", 500),))
    for site, old, target, fixups in (
        (0x4441C3, "0fbf03 038134335100", 0x444258, (5,)),
        (0x4441E1, "0fbf4302 01f8", 0x444258, ()),
        (0x443FA7, "0fbf06 01d0", 0x44409E, ()),
        (0x443FBF, "0fbf4602 01f8", 0x44409E, ()),
    ):
        _after(plan, site, old, (("81f8c8000000", "0f83", target),), fixups=fixups)
    # The second reveal loop keeps X in [ESP+14h] and Y in EDX. Its
    # existing 4443A9 continuation advances both the index and byte offset.
    _after(plan, 0x444320, "89d1 29c1 0fafc9", (
        ("817c2414c8000000", "0f83", 0x4443A9),
        ("81fac8000000", "0f83", 0x4443A9),
    ))


def _roads(plan):
    # EAX=X, EDX=Y. Validate both the center and each requested neighbor.
    for site, op, reject in (
        (0x423BB0, "5351 89d1 8d50ff", 0x423C42),  # X - 1
        (0x423C50, "5351 89d1 8d5001", 0x423CE2),  # X + 1
    ):
        _after(plan, site, op, (
            ("81f8c8000000", "0f83", reject),  # center X
            ("81f9c8000000", "0f83", reject),  # center Y
            ("81fac8000000", "0f83", reject),  # neighbor X
        ))
    # A two-row building can connect at Y-2. At Y=1, skip that probe
    # but still allow a road on Y=0. At Y=0, neither probe is legal.
    _after(plan, 0x423CF0, "535156 89c3 89d1", (
        ("81f8c8000000", "0f83", 0x423E06),
        ("81fac8000000", "0f83", 0x423E06),
        ("85d2", "0f84", 0x423E06),
        ("83fa01", "0f84", 0x423D6B),
    ))
    plan.edit(0x423D2C, bytes.fromhex("3dfeff0000"), bytes.fromhex("3d63800000"),
              "Limit the two-row road probe to occupied building slots 0 through 99")
    _entry(plan, 0x423E10, "5351 89d1 89c2", (("f8", 200), ("fa", 199)))  # Y + 1
    for site, prologue in ((0x423E90, "535156 89c3"), (0x423F30, "53515657 89d1"),
                           (0x424120, "53515655 83ec08")):
        _entry(plan, site, prologue, (("f8", 200), ("fa", 200)))
    _entry(plan, 0x424020, "5657 83ec08", (("fb", 200), ("f9", 200)))  # EBX, ECX
    # All directional construction cases converge here with source X in
    # ECX, source Y on the stack and their chosen destination in ESI, EBP.
    # Stop before either the temporary overlay write or movement probe.
    _after(plan, 0x424502, "8b4c2408 8d048d00000000", (
        ("81f9c8000000", "0f83", 0x424B90),
        ("817c2428c8000000", "0f83", 0x424B90),
        ("81fec8000000", "0f83", 0x424B90),
        ("81fdc8000000", "0f83", 0x424B90),
    ))


def _placement(plan):
    for site, prologue in (
        (0x408140, "5351 89d3 89c2"), (0x408200, "535156 89d1"),
        (0x4082F0, "5351 89d3 89c2"), (0x408390, "5351 89d3 89c2"),
        (0x42B3F0, "535156 89c1"),
    ):
        _entry(plan, site, prologue, (("f8", 200), ("fa", 200)))
    # EDI, ESI denote the upper-left tile. The native switch sets the
    # footprint size at ESP+4. EDX is reloaded at 41DBCD. The invalid
    # return at 41DCEB is safe only before the active side changes.
    _after(plan, 0x41DBC8, "a1ec025200", (
        ("81fbf4010000", "0f83", 0x41DCEB),  # builder
        ("83f904", "0f83", 0x41DCEB),  # kind
        ("81ffc8000000", "0f83", 0x41DCEB),
        ("81fec8000000", "0f83", 0x41DCEB),
        ("89fa 03542404 81fac8000000", "0f87", 0x41DCEB),  # X+size > 200
        ("89f2 03542404 81fac8000000", "0f87", 0x41DCEB),
    ), fixups=(1,))
    # The placement exclusion ring and port collection scan use byte
    # offsets for X and Y. Check X*400 and Y*2 separately to prevent an
    # outside Y from aliasing the first or last cell of another column.
    _after(plan, 0x41DE0B, "8b0de4025200", (
        ("81fa80380100", "0f83", 0x41DE37),
        ("81f890010000", "0f83", 0x41DE37),
    ), fixups=(2,))
    # Use the same candidate tile as the preceding occupancy check. A
    # blocked footprint must restore the saved side at the normal epilogue.
    def trap(va):
        a = _Assembler(va)
        a.emit("89ca 8b44242c e8")  # EDX = current Y, EAX = current X
        a.u32(0x42B730 - (va + len(a.code) + 4))
        a.emit("85c0 0f84")
        a.u32(0x41DE9A - (va + len(a.code) + 4))
        a.emit("c744243000000000 e9")
        a.u32(0x41DE4D - (va + len(a.code) + 4))
        return a.finish()

    plan.hook(0x41DCDA, bytes.fromhex("89f2 89f8 e84dda0000 85c0 0f84af010000"), trap,
              "Probe each footprint tile for traps and restore the active side", resume=False)


def _approaches(plan):
    # Near-tile, temple and port wrappers inspect records or temporarily
    # clear terrain before entering the common path search.
    for site in (0x415210, 0x43FBA0):
        _entry(plan, site, "51565755 83ec08", (("f8", 500), ("fa", 200), ("fb", 200)))
    _entry(plan, 0x443240, "515255 83ec24", (("f8", 500),))
    # A port spans two tiles on each axis. Valid Y < 199 keeps ZF clear
    # for the original JNE at 443267.
    _after(plan, 0x44325B, "8b828af20800", (
        ("81f9c7000000", "0f83", 0x443274),
        ("81f8c7000000", "0f83", 0x443274),
    ))
    _after(plan, 0x443582, "8b808af20800", (
        ("81fac7000000", "0f83", 0x443576),
        ("81f8c7000000", "0f83", 0x443576),
    ))
    _after(plan, 0x443825, "8b15e4025200", (
        ("81ff80380100", "0f83", 0x4437E1),
        ("81f890010000", "0f83", 0x4437E1),
    ), fixups=(2,))
    for site, before, check in (
        (0x443615, "039e487b5100", "81fbc8000000"),
        (0x44362D, "038e4c7b5100", "81f9c8000000"),
    ):
        _after(plan, site, before, ((check, "0f83", 0x44364B),), fixups=(2,))
    # An empty pool can leave the attempted landing cell unoccupied.
    _after(plan, 0x4436CB, "81e2ffff0000", (("81faf4010000", "0f83", 0x443576),))
    _after(plan, 0x44377A, "25ffff0000", (("81f8f4010000", "0f83", 0x443784),))


# Each site follows a native comparison against the number of records.
# Keep the original continuation and reject equality as well as overflow.
# Ignore redundant comparisons in bounded enumeration loops.
ARMY_LIMITS = (
    (0x408182, "7f68"), (0x408243, "7f67"),  # own and enemy tile predicates
    (0x40FC78, "7f30"), (0x40FCCB, "7fdd"),  # selection and reveal
    (0x410B15, "0f8f2a010000"), (0x410B54, "0f8feb000000"),
    (0x411082, "0f8fc1f4ffff"), (0x422F65, "7f2a"),
    (0x443845, "7f9a"), (0x443FEA, "0f8fba000000"),
    (0x4441FD, "7f59"), (0x444265, "7f28"), (0x444366, "7f41"),
    (0x451899, "7f40"), (0x45428C, "7f16"),
    (0x4544EB, "0f8f8f000000"), (0x45475B, "0f8f7b000000"),
    (0x457CDC, "0f8f78000000"), (0x459360, "0f8fe6000000"),
)
BUILDING_LIMITS = (
    (0x408330, "7f58"), (0x4083D0, "7f58"), (0x409F3D, "7f4a"),
    (0x4106FE, "0f8fc6010000"), (0x4107FD, "0f8f69010000"),
    (0x411A02, "7f30"), (0x4440BB, "7fe1"), (0x459486, "7f5d"),
)


def install(plan: PatchPlan) -> None:
    _visibility(plan)
    _roads(plan)
    _placement(plan)
    _approaches(plan)
    _entry(plan, 0x457C00, "535152565755", (("f8", 100),))
    for site, opcode in ARMY_LIMITS + BUILDING_LIMITS:
        old = bytes.fromhex(opcode)
        new = b"\x73" + old[1:] if len(old) == 2 else b"\x0f\x83" + old[2:]
        plan.edit(site, old, new, "Reject an out-of-range slot before reading adjacent records")
