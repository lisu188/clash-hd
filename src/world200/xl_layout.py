"""Select the original or expanded map at immutable, instruction-aligned sites.

Plan the existing 1080p World200 edits first. Keep its extra allocation and
code, but never install its direct startup or permanently change a map
operand. Each affected block restores the live registers and flags before
executing one of the two translations. No code pages are writable at runtime.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import struct

from . import native_costs, native_draw, native_memory, native_neighbors, native_planes, native_routes
from .native_start import _Body, _body, _hook, _timers
from .patch_plan import Edit, PatchPlan, _check, _jump

STAGE = "complete-hd-map-keys-1920x1080-xl-layout-validation"
LAYOUT_SHA256 = "8c954190b4408e76679b74bbe7a0bf4eac4c027cce73a554eef6de5a290b5a96"
SHARED = (0x4011A1, 0x4011BE)  # allocation and initial fill, before any map
# Extend these shorter edits through the adjacent whole instruction(s).
_LENGTHS = {
    5: (0x44C313, 0x44C36A),
    6: (0x40EE2E,),
    7: (0x4142C7, 0x4157AD, 0x415939, 0x444265, 0x45428C),
    8: (0x408330, 0x4083D0, 0x409F3D, 0x40D334, 0x411A02, 0x443845,
        0x4440BB, 0x4441FD, 0x444366, 0x459486),
    9: (0x408182, 0x408243, 0x40FC78, 0x40FCCB, 0x418C85, 0x418CC0, 0x418D2F,
        0x418D61, 0x422F65, 0x451899, 0x564EA2),
    10: (0x44C2E1, 0x44C338),
}
_EXTEND = {address: n for n, sites in _LENGTHS.items() for address in sites}
# The reveal-all loop branches back into the first edit at a different
# offset for each layout. Keep both loops intact. Reveal X and Y share a
# common invalid return, so neither branch can borrow that return's bytes.
_JOIN = {0x40ED76: 0x40EDB2, 0x40EE00: 0x40EE08}

# Relative instruction offsets inside each compound block (Standard, XL).
# One-branch hooks, the slot bounds and repeated size tests are listed by
# their owning installers below. These tables are checked against both
# instruction streams in the opt-in parent test. No disassembler is shipped.
_TRANSFERS = {
    0x40D6F0: ((14, 33), (7, 13, 21, 29)),
    0x40D98F: ((0,), (0,)),
    0x40DA4E: ((5,), (5,)),
    0x40DB88: ((), (5, 13, 27, 29)),
    0x40DC60: ((), (7,)),
    0x40DC87: ((7, 11), (6,)),
    0x40ED76: ((80, 91), (3, 75, 86)),
    0x40EDED: ((2, 6), (3,)),
    0x40EE00: ((0, 8), (0, 8)),
    0x40F081: ((), (3,)),
    0x411E22: ((), (5,)),
    0x415F3D: ((5,), (5,)),
    0x41686B: ((), (14, 28)),
    0x417CD7: ((3,), (4,)),
    0x417DB9: ((3,), (4,)),
    0x41DCDA: ((4, 11), (0,)),
    0x44B20A: ((79, 104), ()),
    0x45796F: ((0,), ()),
    0x5626A5: ((0,), (0,)),
    0x564E36: ((3, 12), (3,)),
    0x564EA2: ((3,), (3,)),
    0x631802: ((10, 18, 27), (10, 22)),
    0x63183A: ((10, 18, 27), (10, 21)),
    **{va: ((3, 12), (6,)) for _, x, y, _ in native_draw._DIMENSIONS for va in (x, y)},
    **{va: ((0,), (0,)) for va, _ in native_neighbors.ARMY_LIMITS + native_neighbors.BUILDING_LIMITS},
    **{va: ((4,), (0,)) for va in (0x415347, 0x415661, 0x415A91, 0x4433A8)},
}


@dataclass(frozen=True)
class Block:
    va: int
    original: bytes
    expanded: bytes
    pointers: tuple[tuple[int, ...], tuple[int, ...]]
    transfers: tuple[tuple[int, ...], tuple[int, ...]]
    reason: str


class LayoutPlan(PatchPlan):
    """Verified map foundation. Neither a menu selection nor a launch recipe."""

    stage = STAGE

    def records(self, result: bytes) -> list[dict]:
        return [row | {"stage": self.stage} for row in super().records(result)]


def _operand(plan: PatchPlan, edit: Edit) -> tuple[int, int]:
    """Recover the instruction owning an explicit four-byte operand."""
    va = edit.va
    if va in (0x4144D0, 0x41450A, 0x41467D, 0x414705):
        return va - 2, va + 4  # IMUL r32,r32,1400
    if va in native_planes.TRAP_FIELDS:
        if va in (0x42B68F, 0x42B981):
            return va - 3, va + 5  # MOV byte ptr [base+index+disp32],0
        return va - (3 if va in (0x42B5BB, 0x42B763, 0x42B905) else 2), va + 4
    _check(struct.unpack("<I", edit.before)[0] in (556370, 556374, 556376),
           f"unreviewed map field at {va:08X}")
    # MOV word, MOVZX or immediate store. An r/m field of 4 adds a SIB.
    matches = []
    for width in (3, 4):
        prefix = plan.read(va - width, width)
        if (prefix[:2] in (b"\x66\x8b", b"\x66\x89", b"\x66\xc7", b"\x0f\xb7")
                and prefix[2] >> 6 == 2 and (prefix[2] & 7 == 4) == (width == 4)):
            matches.append((va - width, va + (6 if prefix[1] == 0xC7 else 4)))
    _check(len(matches) == 1, f"ambiguous map instruction at {va:08X}")
    return matches[0]


def reference(parent: PatchPlan) -> PatchPlan:
    """Emit the map-only World200 reference at its final code addresses."""
    ref = PatchPlan(parent.parent, world=parent.world)
    for module in (native_memory, native_costs, native_planes, native_neighbors, native_draw, native_routes):
        module.install(ref)
    for va, before, after in ((0x44C2E1, "83e804", "83e80e"), (0x44C313, "83e809", "83e81d"),
                              (0x44C338, "83ea03", "83ea08"), (0x44C36A, "83e807", "83e810")):
        ref.edit(va, bytes.fromhex(before), bytes.fromhex(after),
                 "Center each new XL player's view on the 29 by 16 tile viewport")
    _hook(ref, 0x4445AF, "a1e4025200", _timers, "Reset both terrain timers on XL reload")
    return ref


def blocks(ref: PatchPlan) -> tuple[Block, ...]:
    """Lift only explicitly reviewed edits. Reject overlap or recipe drift."""
    edits = {e.va: e for e in ref.edits}
    result = []
    used = set(SHARED)
    for site, edit in sorted(edits.items()):
        if site in used:
            continue
        group = [edit]
        if site in _JOIN:
            group.append(edits[_JOIN[site]])
        used.update(e.va for e in group)
        start, end = site, group[-1].va + len(group[-1].before)
        if len(edit.before) == 4:
            start, end = _operand(ref, edit)
        elif end - start < 5:
            _check(site in _EXTEND, f"short XL edit at {site:08X}")
            end = site + _EXTEND[site]
        _check(not result or result[-1].va + len(result[-1].original) <= start,
               f"overlapping map blocks at {site:08X}")
        old = ref.read(start, end - start)
        new = bytearray(old)
        pointers = tuple(i for i in range(len(old)) if start + i in ref._old)
        moved = set(pointers)
        for e in group:
            i = e.va - start
            _check(old[i:i + len(e.before)] == e.before, "map block preimage mismatch")
            new[i:i + len(e.before)] = e.after
            moved.difference_update(range(i, i + len(e.before)))
            moved.update(i + n for n in e.fixups)
        transfers = _TRANSFERS.get(start)
        if transfers is None:
            transfers = ((), ())
            if f"hook_{site:08x}" in ref.symbols:
                # The only simple displaced calls end their block.
                calls = (len(old) - 5,) if len(old) in (5, 7) and old[-5] == 0xE8 else ()
                transfers = (calls, (0,))
        result.append(Block(start, old, bytes(new), (pointers, tuple(sorted(moved))),
                            transfers, " / ".join(e.reason for e in group)))
    _check(used == set(edits), "incomplete map edit coverage")
    return tuple(result)


def _translated(block: Block, xl: int, address: int) -> tuple[bytes, tuple[int, ...]]:
    """Move a complete block, widening short branches and rebasing internal loops."""
    data = block.expanded if xl else block.original
    transfers = []
    for off in block.transfers[xl]:
        op = data[off]
        if 0x70 <= op <= 0x7F or op == 0xEB:
            prefix = b"\xe9" if op == 0xEB else bytes((0x0F, op + 0x10))
            length, delta = 2, struct.unpack_from("<b", data, off + 1)[0]
        else:
            _check(op in (0xE8, 0xE9) or op == 0x0F and 0x80 <= data[off + 1] <= 0x8F,
                   f"unknown relative transfer at {block.va + off:08X}")
            length = 6 if op == 0x0F else 5
            prefix = data[off:off + length - 4]
            delta = struct.unpack_from("<i", data, off + length - 4)[0]
        transfers.append((off, length, prefix, off + length + delta))

    def moved(i: int) -> int:
        return i + sum(len(prefix) + 4 - length for off, length, prefix, _ in transfers if off < i)

    out = bytearray()
    last = 0
    for off, length, prefix, target in transfers:
        _check(last <= off, "overlapping map transfers")
        out.extend(data[last:off])
        out.extend(prefix)
        destination = address + moved(target) if 0 <= target < len(data) else block.va + target
        out.extend(struct.pack("<i", destination - (address + len(out) + 4)))
        last = off + length
    out.extend(data[last:])
    out.extend(_jump(address + len(out), block.va + len(data)))
    return bytes(out), tuple(moved(i) for i in block.pointers[xl])


def _dispatch(block: Block, mode: int, va: int, fields: list[int]) -> bytes:
    # PUSH/MOV/JECXZ/POP preserves even live carry, overflow and direction
    # flags. The scratch register is back before any original stack access.
    large, lp = _translated(block, 1, va + 10)
    _check(len(large) + 1 <= 127, "XL branch exceeds short dispatch")
    small, sp = _translated(block, 0, va + 11 + len(large))
    fields[:] = [3, *(10 + i for i in lp), *(11 + len(large) + i for i in sp)]
    return (b"\x51\x8b\x0d" + struct.pack("<I", mode) + bytes((0xE3, len(large) + 1, 0x59))
            + large + b"\x59" + small)


def _switch(a: _Body, mode: int) -> None:
    # The flow owner selects a mode only between worlds, before initialization.
    a.emit("83f801")
    a.branch("0f87", "invalid")
    a.ptr("a3", mode)
    a.emit("b801000000 c3")
    a.label("invalid")
    a.emit("31c0 c3")


def install(plan: PatchPlan) -> None:
    """First installer in an integrated plan. Leave the game in Standard mode."""
    _check(not plan.edits and not plan.symbols, "the XL layout must be installed first")
    ref = reference(plan)
    lifted = blocks(ref)
    _check(not ref._data, "map helpers acquired unreviewed static data")
    plan.code("xl_map_helpers", lambda va: bytes(ref._code) if va == ref.code_va else b"",
              fixups=(n - ref.code_va for n in ref._code_fields))
    plan.symbols.update({name: va for name, va in ref.symbols.items() if not name.startswith("hook_")})
    mode = plan.data("xl_mode", bytes(4))
    body, fields = _body(lambda a: _switch(a, mode))
    plan.code("xl_switch_layout", body, fixups=fields)
    for e in ref.edits:
        if e.va in SHARED:
            plan.edit(e.va, e.before, e.after, e.reason, fixups=e.fixups)
    for block in lifted:
        fields = []
        plan.hook(block.va, block.original,
                  lambda va, b=block: _dispatch(b, mode, va, fields),
                  "Select Standard or XL. " + block.reason, fixups=fields, resume=False)


def prepare(original: bytes, parent: bytes) -> LayoutPlan:
    """Bind all translated instructions, relocations and destinations before use."""
    from .native_audit import authenticate_original
    authenticate_original(original)
    plan = LayoutPlan(parent)
    install(plan)
    _check(hashlib.sha256(plan.build()).hexdigest() == LAYOUT_SHA256,
           "the reviewed Standard/XL layout image changed")
    return plan
