#!/usr/bin/env python3
"""Verify the twelve canonical expanded-battle Line V2 constructions in RAM.

Requires the user-supplied original and Capstone. Emits only a compact JSON
receipt on stdout. No hooks are installed and no game process is started.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.patcher import battle_profile_continuation_v2 as continuation
from src.patcher import battle_profile_line_replay_v2 as line
from src.patcher import partial_tile_clip


def require(condition, message):
    if not condition:
        raise ValueError(message)


def audit_operands(emission):
    """Resolve decoder operands against the complete relocation inventory."""
    import capstone

    decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    decoder.detail = True
    fields = {r.offset: r for r in emission.relocations}
    require(len(fields) == len(emission.relocations), "duplicate relocation offset")
    consumed = set()
    starts = set()
    internal_targets = set()
    native_returns = []
    byte_count = 0

    def consume(offset, kind, value):
        require(offset not in consumed, f"overlapping decoded operand at {offset:#x}")
        row = fields.get(offset)
        require(row and (row.kind, row.target) == (kind, value & 0xffffffff),
                f"incorrect {kind} operand at {offset:#x}")
        consumed.add(offset)

    for instruction in decoder.disasm(emission.code, emission.base_va):
        starts.add(instruction.address)
        start = instruction.address - emission.base_va
        require(start == byte_count, "instruction stream has a gap")
        byte_count += instruction.size
        control = instruction.group(capstone.CS_GRP_JUMP) or instruction.group(capstone.CS_GRP_CALL)
        for operand in instruction.operands:
            if operand.type == capstone.x86.X86_OP_MEM and operand.mem.base == operand.mem.index == 0:
                require(instruction.disp_size == 4, "unexpected absolute memory field width")
                consume(start + instruction.disp_offset, "abs32", operand.mem.disp)
            elif operand.type == capstone.x86.X86_OP_IMM:
                offset = start + instruction.imm_offset
                if control:
                    require(instruction.imm_size == 4, "unexpected direct transfer width")
                    consume(offset, "rel32", operand.imm)
                    if emission.base_va <= operand.imm < emission.base_va + len(emission.code):
                        internal_targets.add(operand.imm)
                    if operand.imm == line.LINE_TARGET:
                        require(instruction.mnemonic == "call", "Line target requires CALL")
                        native_returns.append(instruction.address + instruction.size)
                elif offset in fields:
                    require(instruction.imm_size == 4, "unexpected relocated immediate width")
                    consume(offset, "abs32", operand.imm)

    require(byte_count == len(emission.code) and consumed == fields.keys(),
            "incomplete instruction or relocation coverage")
    require(internal_targets <= starts, "internal transfer enters an instruction")
    require(all(pc in starts for _, pc in emission.entries + emission.private_entries),
            "entry is not an instruction boundary")
    require(tuple(native_returns) == emission.line_native_returns and len(native_returns) == 2,
            "decoded native Line CALL returns differ")
    return len(starts), len(consumed)


def check_cell(original, profile, resolution):
    bundle = line.emit_line_replay_v2(original, profile, resolution)
    emission = bundle.emission
    parent = bundle.primitive_request_bundle
    metadata = bundle.metadata()
    inherited = parent.metadata()
    instructions, operands = audit_operands(emission)
    require((emission.width, emission.height) == tuple(map(int, resolution.split("x"))),
            "canonical canvas size differs")
    expected_hooks = {pc: raw for pc, raw, *_ in parent.emission.planned_hooks
                      if pc not in line.REMOVED_OVERLAPS}
    expected_hooks.update({pc: bytes.fromhex(raw) for pc, raw, _ in line.LINE_WINDOWS})
    actual_hooks = {pc: raw for pc, raw, *_ in emission.planned_hooks}
    require(len(actual_hooks) == len(emission.planned_hooks) == 43 and actual_hooks == expected_hooks,
            "replaced windows differ from the parent plus the two Line calls")
    for pc, raw in actual_hooks.items():
        offset = partial_tile_clip.file_offset(original, pc, len(raw))
        require(original[offset:offset + len(raw)] == raw, f"old bytes differ at {pc:#x}")
    entries = dict(emission.entries)
    for index, (pc, _, _) in enumerate(line.LINE_WINDOWS, 11):
        targets = [target for site, _, target, *_ in emission.planned_hooks if site == pc]
        require(targets == [entries[f"request_{index}"]], "Line window targets the wrong adapter")
    require(emission.base_va == parent.emission.base_va, "parent emission base moved")
    free = inherited["prefix_rx_remaining_bytes"] + len(parent.emission.code) - len(emission.code)
    require(free == metadata["prefix_rx_remaining_bytes"] and free >= 0, "RX reservation exceeded")
    require(not bundle.hook_sites and not metadata["installed_hooks"] and not metadata["candidate_written"],
            "this verifier requires a preparation-only emission")
    return dict(profile=profile, resolution=resolution, code_va=emission.base_va,
                code_sha256=hashlib.sha256(emission.code).hexdigest(),
                joined_field_sha256=hashlib.sha256(bundle.joined_field_emission.code).hexdigest(),
                relayout_parent_sha256=inherited["relayout_parent_sha256"],
                code_bytes=len(emission.code), instructions=instructions, relocation_operands=operands,
                rx_remaining_bytes=free)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-backed", type=Path, required=True, metavar="ORIGINAL_PATH")
    args = parser.parse_args()
    original = args.original_backed.read_bytes()
    require(hashlib.sha256(original).hexdigest() == line.BASE_SHA, "unknown original SHA-256")
    rows = []
    for profile in continuation.PROFILES:
        for resolution in continuation.RESOLUTIONS:
            rows.append(check_cell(original, profile, resolution))
            print(f"Checked {profile} {resolution}", file=sys.stderr, flush=True)
    require(hashlib.sha256(args.original_backed.read_bytes()).hexdigest() == line.BASE_SHA,
            "original changed during verification")
    print(json.dumps(dict(schema="clash95_battle_line_v2_construction_v1", original_sha256=line.BASE_SHA,
                          source_sha256=hashlib.sha256((ROOT / line.SOURCE).read_bytes()).hexdigest(),
                          verifier_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                          cells=rows, complete_line_ports_per_cell=2, prospective_windows_per_cell=43,
                          native_line_executed=False, battle_installed=False, release_accepted=False),
                     indent=2))


if __name__ == "__main__":
    main()
