#!/usr/bin/env python3
"""Read-only original-backed x86 CPU allocation/constructor fixture.

Executes the original Game_Init, array-constructor loop and army constructor
in Unicorn. Only Mem_Alloc is modeled: its return value is selected and its
other registers are preserved by the fixture. No Windows/game process starts,
no executable is patched or written, and no expanded-world bank is installed.
The result is JSON on stdout; the supported original must be supplied locally.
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

SCHEMA = "clash95_world200_native_init_cpu_v1"
CAPSTONE_VERSION = "5.0.6"
UNICORN_VERSION = "2.1.4"
NATIVE_BYTES = 586398
ARMY_OFFSET, ARMY_COUNT, ARMY_STRIDE, PATH_COUNT_OFFSET = 147174, 500, 725, 316
ENTRY, ALLOCATOR, ARRAY_CONSTRUCTOR, RECORD_CONSTRUCTOR = 0x4011A0, 0x461C00, 0x472480, 0x401940
DESCRIPTOR, GAME_DATA_GLOBAL, BACKGROUND_GLOBAL = 0x50ED30, 0x5202E4, 0x5202C0
IMAGE_BASES = (0x400000, 0x2400000)
HEAP_BASE, STACK_BASE, RETURN_STOP = 0x20001000, 0x70000000, 0x7F000000
INITIAL_SP = STACK_BASE + 0x800
PAGE = 4096

# Complete native functions and one type descriptor, without copied code bytes.
# End addresses are exclusive. All are additionally bound by the whole image SHA.
SPANS = (
    ("game_init", ENTRY, 0x4011E8,
     "485f1e530ababc745c805698944848922ce1dd48868cc25292715b078e3a53e9",
     (0x11B2, 0x11B8, 0x11C0, 0x11DC, 0x11E2)),
    ("array_constructor", ARRAY_CONSTRUCTOR, 0x4724B6,
     "7840ef8b1a06acf08d50df6555fe4a91d4bb847ce8542a920cd9d338530efc69", ()),
    ("record_constructor", RECORD_CONSTRUCTOR, 0x401951,
     "9c904ef37a02608365330fb0c8d787938c11f159da362a7a14723dbb37a04f40", ()),
    ("descriptor", DESCRIPTOR, 0x50ED44,
     "3c54f0af7ee36b2f334e33f85d4c7148be4306ed767c51ddd1283b55949242dd",
     (0x10ED34, 0x10ED38, 0x10ED3C)),
)


class FixtureError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise FixtureError(message)


def _align(value):
    return (value + PAGE - 1) & -PAGE


def _tools():
    try:
        import capstone
        import unicorn
        from unicorn import x86_const
    except ImportError as error:
        raise FixtureError(
            "Requires task-local capstone==5.0.6 and unicorn==2.1.4; "
            "provide their isolated environment through the interpreter or PYTHONPATH."
        ) from error
    require(capstone.__version__ == CAPSTONE_VERSION, "Capstone version differs from 5.0.6")
    require(unicorn.__version__ == UNICORN_VERSION, "Unicorn version differs from 2.1.4")
    return capstone, unicorn, x86_const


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
        owned = tuple(sorted(rva for rva in relocations if first <= pe.image_base + rva < end))
        require(owned == expected_relocations, "native relocation ownership differs: " + name)
        rows.append(dict(name=name, va=first, rva=first - pe.image_base,
                         file_offset=offset, size=end - first, sha256=digest))
    descriptor_offset = pe.file_offset(DESCRIPTOR - pe.image_base, 20)
    require(struct.unpack_from("<5I", raw, descriptor_offset) ==
            (0x00020100, RECORD_CONSTRUCTOR, 0x412D20, 0x401960, ARMY_STRIDE),
            "native constructor descriptor differs")
    return pe, relocations, rows


def _load_image(raw, pe, relocations, base):
    """Construct an in-memory PE load image, including BSS and normal HIGHLOWs."""
    image = bytearray(pe.image_size)
    image[:pe.headers_size] = raw[:pe.headers_size]
    for section in pe.sections:
        if section.raw_offset:
            image[section.rva:section.rva + section.raw_size] = raw[
                section.raw_offset:section.raw_offset + section.raw_size]
    delta = base - pe.image_base
    for rva in relocations:
        pointer, = struct.unpack_from("<I", image, rva)
        require(0 <= pointer + delta < 2**32, "relocated native pointer overflows")
        struct.pack_into("<I", image, rva, pointer + delta)
    return image


def _case(raw, pe, relocations, tools, base, allocation_succeeds):
    capstone, unicorn, registers = tools
    delta = base - pe.image_base
    image = _load_image(raw, pe, relocations, base)
    struct.pack_into("<I", image, GAME_DATA_GLOBAL - pe.image_base, 0xA1B2C3D4)
    struct.pack_into("<I", image, BACKGROUND_GLOBAL - pe.image_base, 0xB6C7D8E9)
    decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    allowed_code = {}
    for name, first, end, _, _ in SPANS:
        if name == "descriptor":
            continue
        data = bytes(image[first - pe.image_base:end - pe.image_base])
        cursor = first + delta
        for instruction in decoder.disasm(data, cursor):
            require(instruction.address == cursor, "native decoder left a gap")
            allowed_code[cursor] = bytes(instruction.bytes)
            cursor += instruction.size
        require(cursor == end + delta, "native decoder did not cover a complete function")

    cpu = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
    cpu.mem_map(base, pe.image_size)
    cpu.mem_write(base, bytes(image))
    cpu.mem_protect(base, pe.image_size, unicorn.UC_PROT_READ)
    for section in pe.sections:
        protection = ((unicorn.UC_PROT_READ if section.characteristics & 0x40000000 else 0)
                      | (unicorn.UC_PROT_WRITE if section.characteristics & 0x80000000 else 0)
                      | (unicorn.UC_PROT_EXEC if section.characteristics & 0x20000000 else 0))
        cpu.mem_protect(base + section.rva, _align(section.memory_size), protection)
    heap_start, heap_size = HEAP_BASE - PAGE, _align(NATIVE_BYTES) + 2 * PAGE
    heap_before = b"\xA5" * heap_size
    cpu.mem_map(heap_start, heap_size, unicorn.UC_PROT_READ | unicorn.UC_PROT_WRITE)
    cpu.mem_write(heap_start, heap_before)
    cpu.mem_map(STACK_BASE, PAGE, unicorn.UC_PROT_READ | unicorn.UC_PROT_WRITE)
    cpu.mem_write(STACK_BASE, b"\x5A" * PAGE)
    cpu.mem_write(INITIAL_SP, struct.pack("<I", RETURN_STOP))
    cpu.mem_map(RETURN_STOP, PAGE, unicorn.UC_PROT_READ | unicorn.UC_PROT_EXEC)
    ids = {name: getattr(registers, "UC_X86_REG_" + name)
           for name in ("EAX", "EBX", "ECX", "EDX", "ESI", "EDI", "EBP", "ESP", "EIP", "EFLAGS")}
    incoming = dict(EAX=0x13572468, EBX=0x24681357, ECX=0x31415926, EDX=0x1BADC0DE,
                    ESI=0x27182818, EDI=0x10203040, EBP=0x50607080,
                    ESP=INITIAL_SP, EFLAGS=0x202 if base == pe.image_base else 0x602)
    for name, value in incoming.items():
        cpu.reg_write(ids[name], value)

    allocation_calls, constructor_entries, constructor_writes, global_writes = [], [], [], []
    instruction_counts = Counter()
    expected_cells = tuple(HEAP_BASE + ARMY_OFFSET + n * ARMY_STRIDE + PATH_COUNT_OFFSET
                           for n in range(ARMY_COUNT))
    allowed_cells = set(expected_cells)
    stopped = False
    stack_low = INITIAL_SP

    def reg(name):
        return cpu.reg_read(ids[name])

    def on_code(machine, address, size, _):
        nonlocal stopped, stack_low
        stack_low = min(stack_low, reg("ESP"))
        require(INITIAL_SP - 128 <= reg("ESP") <= INITIAL_SP + 4, "native stack escaped its frame")
        if address == RETURN_STOP:
            stopped = True
            machine.emu_stop()
            return
        if address == ALLOCATOR + delta:
            require(not allocation_calls, "unexpected repeated allocation")
            require(reg("EAX") == NATIVE_BYTES, "native allocation request differs")
            require(reg("ESP") == INITIAL_SP - 8, "native allocator entry stack differs")
            require(all(reg(name) == incoming[name] for name in ("EBX", "ECX", "EDX", "ESI", "EDI", "EBP")),
                    "native allocator argument/preserved registers differ before the model")
            return_address, = struct.unpack("<I", machine.mem_read(reg("ESP"), 4))
            require(return_address == 0x4011AB + delta, "allocator caller differs")
            allocation_calls.append(dict(requested_bytes=reg("EAX"),
                                         returned_pointer=HEAP_BASE if allocation_succeeds else 0,
                                         return_va=return_address))
            # This is the only modeled call. No instruction in Mem_Alloc runs.
            machine.reg_write(ids["EAX"], HEAP_BASE if allocation_succeeds else 0)
            machine.reg_write(ids["ESP"], reg("ESP") + 4)
            machine.reg_write(ids["EIP"], return_address)
            return
        require(address in allowed_code, "execution escaped authenticated constructor closure: " + hex(address))
        expected = allowed_code[address]
        require(size == len(expected) and bytes(machine.mem_read(address, size)) == expected,
                "executed native instruction differs")
        instruction_counts[address] += 1
        if address == ARRAY_CONSTRUCTOR + delta:
            require(reg("EAX") == HEAP_BASE + ARMY_OFFSET and reg("EDX") == ARMY_COUNT
                    and reg("EBX") == DESCRIPTOR + delta and reg("ESP") == INITIAL_SP - 12,
                    "native array-constructor arguments or stack differ")
        if address == RECORD_CONSTRUCTOR + delta:
            expected_record = HEAP_BASE + ARMY_OFFSET + len(constructor_entries) * ARMY_STRIDE
            require(allocation_succeeds and len(constructor_entries) < ARMY_COUNT
                    and reg("EAX") == expected_record, "native constructor order or receiver differs")
            constructor_entries.append(reg("EAX"))

    def on_read(machine, access, address, size, value, _):
        allowed = (INITIAL_SP - 128 <= address and address + size <= INITIAL_SP + 4
                   or DESCRIPTOR + delta <= address and address + size <= DESCRIPTOR + delta + 20)
        require(allowed, "native data read escaped stack/descriptor: " + hex(address))

    def on_write(machine, access, address, size, value, _):
        if INITIAL_SP - 128 <= address and address + size <= INITIAL_SP:
            return
        if address in (GAME_DATA_GLOBAL + delta, BACKGROUND_GLOBAL + delta):
            require(size == 4, "native global write width differs")
            global_writes.append((address, value))
            return
        require(allocation_succeeds and address in allowed_cells and size == 4 and value == 0,
                "native constructor write escaped its path-count field: " + hex(address))
        require(reg("EIP") == 0x401945 + delta, "record write came from another instruction")
        constructor_writes.append(address)

    cpu.hook_add(unicorn.UC_HOOK_CODE, on_code)
    cpu.hook_add(unicorn.UC_HOOK_MEM_READ, on_read)
    cpu.hook_add(unicorn.UC_HOOK_MEM_WRITE, on_write)
    try:
        cpu.emu_start(ENTRY + delta, 0, count=20000)
    except unicorn.UcError as error:
        raise FixtureError("Unicorn execution failed: " + str(error)) from error
    require(stopped and reg("EIP") == RETURN_STOP, "native entry did not return within the instruction bound")
    require(len(allocation_calls) == 1, "native allocator call missing")
    result = HEAP_BASE if allocation_succeeds else 0
    require(global_writes == [(GAME_DATA_GLOBAL + delta, result), (BACKGROUND_GLOBAL + delta, 0)],
            "native published globals differ")
    expected_writes = expected_cells if allocation_succeeds else ()
    require(tuple(constructor_writes) == expected_writes, "native constructor did not write each record exactly once")
    require(len(constructor_entries) == (ARMY_COUNT if allocation_succeeds else 0), "native constructor count differs")
    require(instruction_counts[ARRAY_CONSTRUCTOR + delta] == int(allocation_succeeds),
            "native array-constructor count differs")
    for name in ("EBX", "ECX", "EDX", "ESI", "EDI", "EBP"):
        require(reg(name) == incoming[name], "native register preservation differs: " + name)
    require(reg("EAX") == result and reg("ESP") == INITIAL_SP + 4, "native result or RET stack differs")
    require(reg("EFLAGS") & 0x8C5 == 0x44, "native final XOR status flags differ")
    require(reg("EFLAGS") & 0x400 == incoming["EFLAGS"] & 0x400, "native direction flag changed")
    expected_heap = bytearray(heap_before)
    for address in expected_writes:
        struct.pack_into("<I", expected_heap, address - heap_start, 0)
    require(bytes(cpu.mem_read(heap_start, heap_size)) == expected_heap,
            "allocation payload or guard bytes changed outside constructor fields")
    struct.pack_into("<I", image, GAME_DATA_GLOBAL - pe.image_base, result)
    struct.pack_into("<I", image, BACKGROUND_GLOBAL - pe.image_base, 0)
    require(bytes(cpu.mem_read(base, pe.image_size)) == image, "loaded image changed beyond the two native globals")
    require(bytes(cpu.mem_read(INITIAL_SP, 4)) == struct.pack("<I", RETURN_STOP), "caller return slot changed")
    return dict(status="pass", image_base=base, relocated=base != pe.image_base,
                allocator_result="success" if allocation_succeeds else "failure",
                modeled_allocator_calls=allocation_calls, native_constructor_calls=len(constructor_entries),
                native_path_count_writes=len(constructor_writes), native_instruction_count=sum(instruction_counts.values()),
                first_record=constructor_entries[0] if constructor_entries else None,
                last_record=constructor_entries[-1] if constructor_entries else None,
                stack_bytes_below_entry=INITIAL_SP - stack_low,
                final_registers={name: reg(name) for name in ids},
                guard_and_unrelated_payload_bytes_preserved=True,
                image_changes_limited_to_native_globals=True)


def run_original(raw):
    """Verify native construction in RAM; rejects unknown bytes before tooling."""
    pe, relocations, spans = _authenticated_image(raw)
    tools = _tools()
    cases = [_case(raw, pe, relocations, tools, base, success)
             for base in IMAGE_BASES for success in (True, False)]
    return dict(schema=SCHEMA, status="pass", original_sha256=ORIGINAL_SHA256,
                tools=dict(capstone=CAPSTONE_VERSION, unicorn=UNICORN_VERSION),
                source_sha256={relative: hashlib.sha256((ROOT / relative).read_bytes()).hexdigest()
                               for relative in ("tools/world200_native_init_cpu.py", "src/patcher/pe_extension.py")},
                native_spans=spans, constructor_descriptor=dict(va=DESCRIPTOR, flags=0x00020100,
                    constructor=RECORD_CONSTRUCTOR, copy_constructor=0x412D20, destructor=0x401960,
                    record_bytes=ARMY_STRIDE),
                original_highlow_count=len(relocations), cases=cases,
                original_opcode_cpu_verified=True, native_allocator_executed=False,
                allocator_model="Returns the selected pointer or zero; preserves other registers and skips to the native return address.",
                constructor_loop_modeled=False, record_constructor_modeled=False,
                candidate_built=False, installed=False, expanded_world_storage_initialized=False,
                complete_allocation_lifetime_verified=False, game_runtime_executed=False,
                windows_runtime_verified=False, input_verified=False, promotion_ready=False,
                limitations=[
                    "Only the constructor closure executes; the allocator implementation and allocation failure side effects are modeled.",
                    "This proves 500 native path-count initializations, not complete army or game-state initialization.",
                    "The copied/destructed record paths, deallocation, reset, save/load, and partial-failure lifecycle are not executed.",
                    "A separate expanded-world bank, native consumers, launcher integration and runtime remain unverified.",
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
