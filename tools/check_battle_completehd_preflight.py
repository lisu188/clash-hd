"""Verify tactical relocation and native hook compatibility on local 1080p parents."""

import argparse
from collections import Counter
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_1080 as framed
from src.patcher import battle_hd_complete_rebase as rebased
from src.patcher import battle_hd_core as core
from src.patcher import battle_hd_hud as hud
from src.patcher import pe_extension as pe

COMPLETE_SHA256 = "48e2aa4635896b87f3b66101213cc67c0e971a46dbb8136a7411d04104b64216"


def decode(data, base):
    from capstone import Cs, CS_ARCH_X86, CS_MODE_32, CS_GRP_JUMP, CS_GRP_CALL
    from capstone.x86_const import X86_OP_MEM, X86_OP_IMM

    cs = Cs(CS_ARCH_X86, CS_MODE_32)
    cs.detail = True
    covered = bytearray(len(data))
    instructions = {}
    operands = {}
    for label, old_va, _, encoded in (*core.ASSEMBLY_BLOCKS, *hud.HUD_CODE_FRAGMENTS):
        if label == "battle results private scope state":
            pe._require(
                old_va == rebased.SCRATCH and bytes.fromhex(encoded) == bytes(8),
                "unexpected native tactical state extent",
            )
            continue
        begin = old_va - rebased.OLD_BASE
        end = begin + len(bytes.fromhex(encoded))
        code = data[begin:end]
        covered[begin:end] = code
        used = 0
        for i in cs.disasm(code, base + begin):
            position = i.address - base
            instructions[position] = (i.id, i.size)
            used += i.size
            branch = i.group(CS_GRP_JUMP) or i.group(CS_GRP_CALL)
            for op in i.operands:
                if op.type == X86_OP_IMM:
                    value = op.imm & 0xFFFFFFFF
                    if branch:
                        if base <= value < base + rebased.CODE_BYTES:
                            operands[position + i.imm_offset] = ("internal", value - base)
                        else:
                            operands[position + i.imm_offset] = ("rel32", value)
                    elif 0x400000 <= value < 0x1000000:
                        operands[position + i.imm_offset] = ("abs32", value)
                if op.type == X86_OP_MEM and 0x400000 <= op.mem.disp < 0x1000000:
                    operands[position + i.disp_offset] = ("abs32", op.mem.disp)
        pe._require(used == len(code), "incomplete named tactical disassembly")
    pe._require(covered == data, "nonzero bytes outside all named tactical blocks")
    return instructions, operands


def check(original, donor, complete):
    pe._identity(original, pe.ORIGINAL_SHA256, "retail executable")
    pe._identity(donor, framed.CANDIDATE_SHA256, "Framed 1080p battle")
    pe._identity(complete, COMPLETE_SHA256, "Complete HD 1080p facilities")
    parent = pe.inspect_pe(complete)
    section = next(s for s in pe.inspect_pe(donor).sections if s.name.rstrip(b"\0") == b".btlhd")
    data = donor[section.raw_offset : section.raw_offset + section.raw_size]
    base = parent.image_base + parent.image_size
    slot = parent.sections[-1].header_offset + 40
    pe._require(slot == 0x348 and complete[slot : slot + 80] == bytes(80), "new section headers unavailable")

    # Pure layout exercise. The actual producer must allocate the private RW
    # interval, emit both call destinations and prove the resulting PE.
    state = base + 0x20000
    frame = base + 0x5000
    stats = frame + 0x1000
    limited, fields = rebased.relocate(data, base=base, state=state, frame=frame, stats=stats)
    old_ins, old = decode(data, rebased.OLD_BASE)
    new_ins, new = decode(limited, base)
    pe._require(new_ins == old_ins and new.keys() == old.keys(), "instruction or operand inventory differs")
    redirected = {
        rebased.SCRATCH: state,
        rebased.SCRATCH + 4: state + 4,
        rebased.FRAME: frame,
        rebased.STATS: stats,
    }
    for offset, (kind, src) in old.items():
        expected = src if kind == "internal" else redirected.get(src, src)
        pe._require(new[offset] == (kind, expected), "rebased tactical destination differs")
    declared = {field.offset: (field.kind, field.target) for field in fields}
    pe._require(declared == {p: v for p, v in new.items() if v[0] != "internal"}, "PE operands incomplete")
    copies = bytearray(limited)
    for field in fields:
        copies[field.offset : field.offset + 4] = data[field.offset : field.offset + 4]
    pe._require(copies == data[: len(copies)], "nonoperand tactical byte differs")
    overlaps = []
    same = 0
    original_rows = 0
    for group, offset, old_hex, _, _ in (*core.PATCH_SPECS, *hud.HUD_PATCH_RECORDS):
        if offset >= len(original):
            continue
        size = len(bytes.fromhex(old_hex))
        span = slice(offset, offset + size)
        if complete[span] == original[span]:
            original_rows += 1
        elif complete[span] == donor[span]:
            same += 1
        else:
            overlaps.append((group, offset + 0x400C00, size))
    pe._require(
        overlaps == [("battle-hd-input", 0x460A61, 38), ("battle-hd-input", 0x460E11, 38)],
        "unexpected native battle and Complete HD conflict",
    )
    fallbacks = {}
    for site, old_helper in ((0x460A61, 0x563500), (0x460E11, 0x563400)):
        file_offset = parent.file_offset(site - parent.image_base, 5)
        pe._require(complete[file_offset] == 0xE9, "native shared mouse owner differs")
        target = site + 5 + struct.unpack_from("<i", complete, file_offset + 1)[0]
        outgoing = [
            t for pos, (kind, t) in old.items()
            if old_helper <= rebased.OLD_BASE + pos < old_helper + 0x100 and kind == "rel32"
        ]
        pe._require(outgoing.count(target) == 1, "battle fallback bypasses Complete HD mouse owner")
        for tail in outgoing:
            at = parent.file_offset(tail - parent.image_base, 16)
            pe._require(complete[at : at + 16] == donor[at : at + 16], "native mouse tail differs")
        fallbacks[hex(site)] = hex(target)
    return dict(
        candidate_sha256=framed.CANDIDATE_SHA256,
        completehd_sha256=COMPLETE_SHA256,
        completehd_section_count=len(parent.sections),
        first_free_va=hex(base),
        first_free_header_offset=hex(slot),
        instructions=len(old_ins),
        semantic_operands=dict(Counter(kind for kind, _ in old.values())),
        relocated_code_bytes=len(limited),
        redirected_scratch_operands=sum(t in (state, state + 4) for _, t in new.values()),
        original_native_spans=original_rows,
        identical_native_spans=same,
        shared_mouse_conflicts=overlaps,
        completehd_mouse_fallbacks=fallbacks,
        installation_executed=False,
        runtime_executed=False,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("original", "battle", "completehd"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    print(
        json.dumps(
            check(*(path.read_bytes() for path in (args.original, args.battle, args.completehd))), indent=2
        )
    )
