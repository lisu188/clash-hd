#!/usr/bin/env python3
"""Read-only original-backed x86 checks for native map coordinate consumers.

Executes two authenticated native spans in Unicorn, with a modeled native
game-data allocation, dimensions, visibility bytes and caller frame. The
renderer span is a mid-function slice, not a complete draw. The fog getter
returns normally. No Windows/game process starts, no executable is patched
or written, and no expanded-world storage or hooks are installed.
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.patcher.pe_extension import ORIGINAL_SHA256, inspect_pe, _old_relocations
from tools.world200_native_init_cpu import (
    CAPSTONE_VERSION, UNICORN_VERSION, FixtureError, _align, _load_image, _tools,
    require,
)

SCHEMA = "clash95_world200_native_consumers_cpu_v1"
IMAGE_BASES = (0x400000, 0x2400000)
GAME_DATA_GLOBAL = 0x5202E4
NATIVE_BYTES = 586398
NATIVE_SIZE = 100
TERRAIN_STRIDE = 14
WIDTH_OFFSET, HEIGHT_OFFSET = 0x222E0, 0x222E4
VISIBILITY_OFFSET, PLAYER_STRIDE, FOG_COLUMN_BYTES = 0x22331, 1423, 13
HEAP_BASE, STACK_BASE, RETURN_STOP = 0x20001000, 0x70000000, 0x7F000000
PAGE, INITIAL_SP, FRAME_VALUE = 4096, STACK_BASE + 0x800, 0x13579BDF
COORDINATES = ((0, 0), (0, 99), (99, 0), (99, 99), (3, 17), (17, 3),
               (7, 8), (8, 7), (48, 91), (91, 48))
OUTSIDE_COORDINATES = ((-1, 17), (3, -1), (100, 17), (3, 100),
                       (200, 99), (99, 200))
SPANS = (
    ("renderer_pointer_inverse", 0x416865, 0x41689A,
     "a33c29bf3c64c78d05b196d0cf86341d32c24616a068ca38ff5a92117f50b966", (0x16867,)),
    ("visibility_getter", 0x40F060, 0x40F0BF,
     "b12fcb058365c575558b97f0c0bdd941e85b1cdc8d53ba5028307954fd8279dd", (0xF06D,)),
)


def _authenticated_image(raw):
    require(type(raw) is bytes and hashlib.sha256(raw).hexdigest() == ORIGINAL_SHA256,
            "exact supported original SHA-256 required")
    pe = inspect_pe(raw)
    require(pe.image_base == IMAGE_BASES[0], "original image base differs")
    _, relocations = _old_relocations(raw, pe)
    rows = []
    for name, first, end, digest, expected_relocations in SPANS:
        offset = pe.file_offset(first - pe.image_base, end - first)
        data = raw[offset:offset + end - first]
        require(hashlib.sha256(data).hexdigest() == digest, "native span differs: " + name)
        owned = tuple(sorted(rva for rva in relocations
                             if first <= pe.image_base + rva < end))
        require(owned == expected_relocations, "native relocation ownership differs: " + name)
        require(all(pe.image_base + rva + 4 <= end for rva in owned),
                "relocation extends beyond authenticated span: " + name)
        rows.append(dict(name=name, va=first, rva=first - pe.image_base,
                         file_offset=offset, size=end - first, sha256=digest,
                         owned_highlow_rvas=list(owned)))
    return pe, relocations, rows


def _case(raw, pe, relocations, tools, base, consumer, x, y, player=0, visible=False):
    capstone, unicorn, registers = tools
    name, first, end, _, _ = SPANS[consumer]
    delta = base - pe.image_base
    image = _load_image(raw, pe, relocations, base)
    struct.pack_into("<I", image, GAME_DATA_GLOBAL - pe.image_base, HEAP_BASE)
    decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    allowed_code = {}
    cursor = first + delta
    for instruction in decoder.disasm(bytes(image[first - pe.image_base:end - pe.image_base]), cursor):
        require(instruction.address == cursor, "native decoder left a gap")
        allowed_code[cursor] = bytes(instruction.bytes)
        cursor += instruction.size
    require(cursor == end + delta, "native decoder did not cover the authenticated span")

    heap_start, heap_size = HEAP_BASE - PAGE, _align(NATIVE_BYTES) + 2 * PAGE
    heap = bytearray(b"\xA5" * heap_size)
    struct.pack_into("<II", heap, PAGE + WIDTH_OFFSET, NATIVE_SIZE, NATIVE_SIZE)
    in_bounds = 0 <= x < NATIVE_SIZE and 0 <= y < NATIVE_SIZE
    fog_address = transposed_address = None
    fog_byte = None
    if consumer == 1 and in_bounds:
        fog_address = HEAP_BASE + VISIBILITY_OFFSET + player * PLAYER_STRIDE + x * FOG_COLUMN_BYTES + y // 8
        transposed_address = HEAP_BASE + VISIBILITY_OFFSET + player * PLAYER_STRIDE + y * FOG_COLUMN_BYTES + x // 8
        mask = 1 << (y % 8)
        fog_byte = mask if visible else 0xFF ^ mask
        if transposed_address != fog_address:
            heap[transposed_address - heap_start] = 0 if visible else 0xFF
        heap[fog_address - heap_start] = fog_byte
    stack = bytearray(b"\x5A" * PAGE)
    struct.pack_into("<I", stack, INITIAL_SP - STACK_BASE, RETURN_STOP)
    struct.pack_into("<I", stack, INITIAL_SP - STACK_BASE + 0x78, FRAME_VALUE)

    cpu = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
    cpu.mem_map(base, pe.image_size)
    cpu.mem_write(base, bytes(image))
    cpu.mem_protect(base, pe.image_size, unicorn.UC_PROT_READ)
    for section in pe.sections:
        if section.characteristics & 0x20000000:
            cpu.mem_protect(base + section.rva, _align(section.memory_size),
                            unicorn.UC_PROT_READ | unicorn.UC_PROT_EXEC)
    cpu.mem_map(heap_start, heap_size, unicorn.UC_PROT_READ)
    cpu.mem_write(heap_start, bytes(heap))
    cpu.mem_map(STACK_BASE, PAGE, unicorn.UC_PROT_READ | unicorn.UC_PROT_WRITE)
    cpu.mem_write(STACK_BASE, bytes(stack))
    cpu.mem_map(RETURN_STOP, PAGE, unicorn.UC_PROT_READ | unicorn.UC_PROT_EXEC)
    ids = {key: getattr(registers, "UC_X86_REG_" + key)
           for key in ("EAX", "EBX", "ECX", "EDX", "ESI", "EDI", "EBP", "ESP", "EIP", "EFLAGS")}
    incoming = dict(EAX=0x13572468, EBX=0x24681357, ECX=0x31415926, EDX=0x1BADC0DE,
                    ESI=0x27182818, EDI=0x10203040, EBP=0x50607080,
                    ESP=INITIAL_SP, EFLAGS=0x202 if base == pe.image_base else 0x602)
    if consumer == 0:
        incoming["EBX"] = HEAP_BASE + TERRAIN_STRIDE * (x * NATIVE_SIZE + y)
    else:
        incoming.update(EAX=x & 0xFFFFFFFF, EDX=y & 0xFFFFFFFF, EBX=player)
    for key, value in incoming.items():
        cpu.reg_write(ids[key], value)

    expected_reads = []
    if consumer == 0:
        expected_reads = [(GAME_DATA_GLOBAL + delta, 4), (INITIAL_SP + 0x78, 4)]
    else:
        if x >= 0 and y >= 0:
            expected_reads.extend(((GAME_DATA_GLOBAL + delta, 4), (HEAP_BASE + WIDTH_OFFSET, 4)))
            if x < NATIVE_SIZE:
                expected_reads.append((HEAP_BASE + HEIGHT_OFFSET, 4))
                if y < NATIVE_SIZE:
                    expected_reads.append((fog_address, 1))
        expected_reads.extend(((INITIAL_SP - 4, 4), (INITIAL_SP, 4)))
    expected_writes = [] if consumer == 0 else [(INITIAL_SP - 4, 4, incoming["ECX"])]
    reads, writes = [], []
    counts = Counter()
    stopped = False
    stop = end + delta if consumer == 0 else RETURN_STOP
    stack_low = INITIAL_SP

    def reg(key):
        return cpu.reg_read(ids[key])

    def on_code(machine, address, size, _):
        nonlocal stopped, stack_low
        stack_low = min(stack_low, reg("ESP"))
        require(INITIAL_SP - 4 <= reg("ESP") <= INITIAL_SP + 4, "native stack escaped its frame")
        if address == stop:
            stopped = True
            machine.emu_stop()
            return
        require(address in allowed_code, "execution escaped authenticated consumer: " + hex(address))
        expected = allowed_code[address]
        require(size == len(expected) and bytes(machine.mem_read(address, size)) == expected,
                "executed native instruction differs")
        counts[address] += 1

    def on_read(machine, access, address, size, value, _):
        require(len(reads) < len(expected_reads) and (address, size) == expected_reads[len(reads)],
                "native data read differs from consumer contract: " + hex(address))
        reads.append((address, size))

    def on_write(machine, access, address, size, value, _):
        require(len(writes) < len(expected_writes)
                and (address, size, value) == expected_writes[len(writes)],
                "native write differs from the saved caller register: " + hex(address))
        writes.append((address, size, value))

    cpu.hook_add(unicorn.UC_HOOK_CODE, on_code)
    cpu.hook_add(unicorn.UC_HOOK_MEM_READ, on_read)
    cpu.hook_add(unicorn.UC_HOOK_MEM_WRITE, on_write)
    try:
        cpu.emu_start(first + delta, 0, count=200)
    except unicorn.UcError as error:
        raise FixtureError("Unicorn execution failed: " + str(error)) from error
    require(stopped and reg("EIP") == stop, "native consumer did not stop within the instruction bound")
    require(reads == expected_reads and writes == expected_writes, "native memory trace is incomplete")
    require(reg("EBP") == incoming["EBP"], "native frame register changed")
    require(reg("EFLAGS") & 0x600 == incoming["EFLAGS"] & 0x600,
            "native interrupt or direction flag changed")
    if consumer == 0:
        expected_registers = dict(EAX=FRAME_VALUE, EBX=NATIVE_SIZE, ECX=x * NATIVE_SIZE + y,
                                  EDX=y, ESI=y, EDI=x, ESP=INITIAL_SP)
    else:
        expected_registers = dict(EAX=int(in_bounds and visible), ECX=incoming["ECX"],
                                  ESI=incoming["ESI"], EDI=incoming["EDI"], ESP=INITIAL_SP + 4)
        expected_registers["EBX"] = HEAP_BASE + player * PLAYER_STRIDE + x * FOG_COLUMN_BYTES if in_bounds else player
        expected_registers["EDX"] = fog_byte if in_bounds else (HEAP_BASE if x >= 0 and y >= 0 else y & 0xFFFFFFFF)
        struct.pack_into("<I", stack, INITIAL_SP - STACK_BASE - 4, incoming["ECX"])
    for key, value in expected_registers.items():
        require(reg(key) == value, "native output or preserved register differs: " + key)
    require(bytes(cpu.mem_read(base, pe.image_size)) == image, "loaded image changed during consumer execution")
    require(bytes(cpu.mem_read(heap_start, heap_size)) == heap, "native allocation or surrounding canaries changed")
    require(bytes(cpu.mem_read(STACK_BASE, PAGE)) == stack, "caller frame or stack canaries changed")
    return dict(status="pass", consumer=name, image_base=base, relocated=base != pe.image_base,
                x=x, y=y, in_bounds=in_bounds, player=player if consumer == 1 else None,
                expected_visible=visible if consumer == 1 and in_bounds else None,
                native_fog_read_address=fog_address, transposed_fog_decoy_address=transposed_address,
                asymmetric_transposition_decoy=fog_address != transposed_address if in_bounds and consumer == 1 else False,
                native_instruction_count=sum(counts.values()), data_read_count=len(reads),
                stack_bytes_below_entry=INITIAL_SP - stack_low,
                final_registers={key: reg(key) for key in ids},
                exact_data_reads_verified=True, exact_stack_writes_verified=True,
                image_unchanged=True, native_payload_and_guard_bytes_unchanged=True,
                caller_frame_and_stack_canaries_preserved=True)


def run_original(raw):
    """Authenticate before loading optional tooling or executing native opcodes."""
    pe, relocations, spans = _authenticated_image(raw)
    tools = _tools()
    cases = []
    for base in IMAGE_BASES:
        cases.extend(_case(raw, pe, relocations, tools, base, 0, x, y) for x, y in COORDINATES)
        cases.extend(_case(raw, pe, relocations, tools, base, 1, x, y, player, visible)
                     for x, y in COORDINATES for player in range(5) for visible in (False, True))
        cases.extend(_case(raw, pe, relocations, tools, base, 1, x, y, player)
                     for x, y in OUTSIDE_COORDINATES for player in (0, 4))
    return dict(schema=SCHEMA, status="pass", original_sha256=ORIGINAL_SHA256,
                tools=dict(capstone=CAPSTONE_VERSION, unicorn=UNICORN_VERSION),
                source_sha256={relative: hashlib.sha256((ROOT / relative).read_bytes()).hexdigest()
                               for relative in ("tools/world200_native_consumers_cpu.py",
                                                "tools/world200_native_init_cpu.py", "src/patcher/pe_extension.py")},
                native_spans=spans, original_highlow_count=len(relocations), case_count=len(cases),
                consumer_case_counts=dict(Counter(case["consumer"] for case in cases)), cases=cases,
                modeled_setup=["Native game-data allocation, 100 by 100 dimensions and global pointer.",
                               "Visibility bytes including opposing transposed-coordinate decoys.",
                               "Caller registers, stack frame, return sentinel and renderer frame value."],
                native_function_calls_modeled=False, original_opcode_cpu_verified=True,
                native_renderer_slice_only=True, native_visibility_getter_return_verified=True,
                candidate_built=False, installed=False, expanded_world_storage_initialized=False,
                native_consumer_coverage_complete=False, game_runtime_executed=False,
                windows_runtime_verified=False, input_verified=False, promotion_ready=False,
                limitations=[
                    "Only two original consumer spans execute; no generated HD adapter or full renderer is verified.",
                    "The renderer slice reconstructs native X and Y from an X-major 100 by 100 terrain pointer.",
                    "The fog getter reads player-strided X-major columns and tests the Y bit; players are fixture inputs zero through four.",
                    "The native negative and out-of-bounds coordinate rejection paths do not admit coordinates beyond 99.",
                    "No row-major World200 adapter, allocation lifecycle, game initialization, save/load, movement or runtime is installed or proved.",
                    "Arithmetic status flags left undefined by native division are not claimed; interrupt and direction flags are checked.",
                ])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path, required=True, help="local supported original clash95.exe")
    args = parser.parse_args(argv)
    try:
        report = run_original(args.original.read_bytes())
    except (OSError, ValueError, RuntimeError) as error:
        print(json.dumps(dict(schema=SCHEMA, status="failed", original_opcode_cpu_verified=False,
                              error=type(error).__name__ + ": " + str(error)), indent=2))
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
