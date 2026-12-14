#!/usr/bin/env python3
"""Original-backed storage calls around the actual native reset closure.

Windows allocation, release and thread-ID APIs are explicitly modeled through
the authenticated original import slots. The authored storage manager, its
embedded lifecycle/bank routines and the selected original reset instructions
execute in Unicorn. No game or Windows process starts and no hook is installed.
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
from src.patcher.pe_extension import ORIGINAL_SHA256
from tools.world200_native_init_cpu import (
    CAPSTONE_VERSION, UNICORN_VERSION, FixtureError, _align, _load_image, _tools,
    require,
)
from tools.world200_native_lifecycle_cpu import (
    NATIVE_BYTES, SPANS, _authenticated_image as _authenticated_reset_image,
)

SCHEMA = "clash95_world200_native_storage_cpu_v1"
IMAGE_CODE_BASES = ((0x400000, 0x10000000), (0x2400000, 0x12000000))
GAME_DATA_RVA = 0x1202E4
IMPORTS = (("GetCurrentThreadId", 0xEA4E8), ("VirtualAlloc", 0xEA5DC),
           ("VirtualFree", 0xEA5E0))
SOURCES = ("tools/world200_native_storage_cpu.py", "tools/test_world200_native_storage.py",
           "tools/world200_native_lifecycle_cpu.py", "tools/world200_native_init_cpu.py",
           "src/world200/native_storage.py", "src/world200/bank_lifecycle.py",
           "src/world200/native_bank.py", "src/world200/model.py",
           "src/patcher/pe_extension.py", "src/patcher/partial_tile_clip.py")


def _imports(raw, pe):
    def word(rva):
        return struct.unpack_from("<I", raw, pe.file_offset(rva, 4))[0]

    def name(rva):
        offset = pe.file_offset(rva, 1)
        end = raw.find(b"\0", offset, offset + 512)
        require(end >= offset, "unterminated original import name")
        pe.file_offset(rva, end - offset + 1)
        return raw[offset:end].decode("ascii")

    directory, size = struct.unpack_from("<II", raw, pe.optional_offset + 104)
    require(directory and size >= 20, "original import directory is absent")
    found, terminated = [], False
    wanted = dict(IMPORTS)
    for rva in range(directory, directory + size - 19, 20):
        offset = pe.file_offset(rva, 20)
        descriptor = struct.unpack_from("<5I", raw, offset)
        if not any(descriptor):
            terminated = True
            break
        lookup, _, _, dll_name, first_thunk = descriptor
        require(lookup and first_thunk, "original import lookup table is absent")
        dll = name(dll_name)
        for index in range(4096):
            item = word(lookup + index * 4)
            if not item:
                break
            symbol = None if item & 0x80000000 else name(item + 2)
            if dll == "KERNEL32.dll" and symbol in wanted:
                slot = first_thunk + index * 4
                require(slot == wanted[symbol] and word(slot) == item,
                        "original DLL/symbol/IAT binding differs: " + symbol)
                found.append(dict(dll=dll, symbol=symbol, descriptor_rva=rva,
                                  iat_rva=slot, iat_va=pe.image_base + slot,
                                  file_offset=pe.file_offset(slot, 4), lookup_value=item))
        else:
            raise FixtureError("unterminated original import lookup table")
    require(terminated, "unterminated original import directory")
    require(Counter((row["symbol"], row["iat_rva"]) for row in found) == Counter(IMPORTS),
            "required original Kernel32 import bindings differ")
    return sorted(found, key=lambda row: row["iat_rva"])


def _authenticated_image(raw):
    pe, relocations, spans = _authenticated_reset_image(raw)
    require(pe.image_size == 0x162000, "original image extent differs")
    return pe, relocations, spans, _imports(raw, pe)


def _unmapped(machine, address, length):
    require(all(end < address or start >= address + length
                for start, end, _ in machine.cpu.mem_regions()),
            "released bank still has mapped storage")


def _decode(capstone, data, base):
    decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    decoded, cursor = {}, base
    for instruction in decoder.disasm(data, base):
        require(instruction.address == cursor, "instruction decoder left a gap")
        decoded[cursor] = bytes(instruction.bytes)
        cursor += instruction.size
    require(cursor == base + len(data), "instruction decoder left an incomplete span")
    return decoded


def _native_reset(machine, pe, image, tools, bank_bytes):
    capstone, unicorn, _ = tools
    cpu, ids = machine.cpu, machine.ids
    base, owner, sp = machine.image_base, machine.owner, machine.sp
    delta = base - pe.image_base
    allowed = {}
    for name, first, end, _, _ in SPANS:
        data = image[first - pe.image_base:end - pe.image_base]
        allowed.update((address, (name, instruction))
                       for address, instruction in _decode(capstone, data, first + delta).items())
    _unmapped(machine, machine.bank, bank_bytes)
    state_before = bytes(cpu.mem_read(machine.state, 64))
    owner_before = bytes(cpu.mem_read(machine.owner_map, machine.owner_size))
    stack_region = next((start, end + 1) for start, end, _ in cpu.mem_regions()
                        if start <= sp < end + 1)
    stack_before = bytes(cpu.mem_read(stack_region[0], stack_region[1] - stack_region[0]))
    incoming = dict(EAX=machine.state, EBX=0x24681357, ECX=0x31415926, EDX=0x1BADC0DE,
                    ESI=0x27182818, EDI=0x10203040, EBP=0x50607080, ESP=sp,
                    EFLAGS=machine.flags)
    for name, value in incoming.items():
        cpu.reg_write(ids[name], value)
    coverage, counts, entries = bytearray(NATIVE_BYTES), Counter(), Counter()
    low_sp, writes, reads = sp, 0, 0

    def inside(address, size, first, length):
        return first <= address and address + size <= first + length

    def on_code(current, address, size, _):
        nonlocal low_sp
        low_sp = min(low_sp, current.reg_read(ids["ESP"]))
        require(sp - 128 <= current.reg_read(ids["ESP"]) <= sp,
                "native reset stack escaped its frame")
        require(address in allowed, "native reset escaped authenticated closure")
        name, instruction = allowed[address]
        require(size == len(instruction) and bytes(current.mem_read(address, size)) == instruction,
                "native reset instruction changed")
        counts[name] += 1
        for entry_name, first, _, _, _ in SPANS:
            if address == first + delta:
                entries[entry_name] += 1

    def on_read(current, access, address, size, value, _):
        nonlocal reads
        if inside(address, size, sp - 128, 132):
            return
        require((address == base + GAME_DATA_RVA and size == 4)
                or inside(address, size, owner, NATIVE_BYTES),
                "native reset read outside owner/global/frame")
        reads += 1

    def on_write(current, access, address, size, value, _):
        nonlocal writes
        if inside(address, size, sp - 128, 128):
            return
        require(inside(address, size, owner, NATIVE_BYTES) and size in (1, 4) and value == 0,
                "native reset write outside zeroed native payload")
        offset = address - owner
        require(not any(coverage[offset:offset + size]), "native reset wrote a byte more than once")
        coverage[offset:offset + size] = b"\x01" * size
        writes += 1

    hooks = [cpu.hook_add(unicorn.UC_HOOK_CODE, on_code),
             cpu.hook_add(unicorn.UC_HOOK_MEM_READ, on_read),
             cpu.hook_add(unicorn.UC_HOOK_MEM_WRITE, on_write)]
    try:
        cpu.emu_start(SPANS[0][1] + delta, SPANS[0][2] + delta, count=1000000)
    except unicorn.UcError as error:
        raise FixtureError("original reset CPU failed: " + str(error)) from error
    finally:
        for hook in hooks:
            cpu.hook_del(hook)
    require(cpu.reg_read(ids["EIP"]) == SPANS[0][2] + delta, "native reset did not reach its continuation")
    expected = dict(EAX=owner, EBX=NATIVE_BYTES, ECX=25, EDX=0,
                    ESI=0x5188D0 + delta, EDI=sp, EBP=incoming["EBP"], ESP=sp)
    require(all(cpu.reg_read(ids[name]) == value for name, value in expected.items()),
            "native reset register contract differs")
    require(cpu.reg_read(ids["EFLAGS"]) & 0x600 == incoming["EFLAGS"] & 0x600,
            "native reset changed interrupt/direction flags")
    require(all(coverage) and writes == NATIVE_BYTES // 4 + NATIVE_BYTES % 4,
            "native reset did not clear every native byte exactly once")
    expected_owner = bytearray(owner_before)
    offset = owner - machine.owner_map
    expected_owner[offset:offset + NATIVE_BYTES] = bytes(NATIVE_BYTES)
    require(bytes(cpu.mem_read(machine.owner_map, machine.owner_size)) == expected_owner,
            "native payload or owner redzones differ")
    require(bytes(cpu.mem_read(machine.state, 64)) == state_before,
            "native reset changed the storage manager")
    require(bytes(cpu.mem_read(base, pe.image_size)) == image, "native reset changed the original image")
    low_size = sp - 128 - stack_region[0]
    require(bytes(cpu.mem_read(stack_region[0], low_size)) == stack_before[:low_size]
            and bytes(cpu.mem_read(sp, stack_region[1] - sp)) == stack_before[sp - stack_region[0]:],
            "native reset changed caller frame or stack canaries")
    require(entries == Counter({name: 1 for name, _, _, _, _ in SPANS}),
            "native reset closure entry counts differ")
    _unmapped(machine, machine.bank, bank_bytes)
    return dict(instruction_count=sum(counts.values()), instruction_counts=dict(counts),
                native_entry_counts=dict(entries), native_payload_write_operations=writes,
                native_payload_bytes_written_once=sum(coverage), native_data_reads=reads,
                stack_bytes_below_entry=sp - low_sp, bank_or_controller_accesses=0,
                released_bank_unmapped=True, native_reset_executed=True, native_reset_modeled=False,
                payload_redzones_image_and_caller_frame_verified=True)


def _case(raw, pe, relocations, tools, Machine, storage, lifecycle, bank, image_base, code_base, flag):
    capstone, unicorn, _ = tools
    machine = Machine(image_base=image_base, code_base=code_base, flags=0x202 | flag, map_image=False)
    image = _load_image(raw, pe, relocations, image_base)
    machine.cpu.mem_map(image_base, pe.image_size)
    machine.cpu.mem_write(image_base, bytes(image))
    machine.install_iat()
    machine.set_owner(machine.owner)
    fixture_image = bytes(machine.cpu.mem_read(image_base, pe.image_size))
    fixture_fields = {GAME_DATA_RVA, *(rva for _, rva in IMPORTS)}
    permitted = {rva + byte for rva in fixture_fields for byte in range(4)}
    require(all(a == b or index in permitted for index, (a, b) in enumerate(zip(image, fixture_image))),
            "fixture changed original image outside declared global/import slots")
    image = fixture_image
    machine.cpu.mem_protect(image_base, pe.image_size, unicorn.UC_PROT_READ)
    for section in pe.sections:
        if section.characteristics & 0x20000000:
            machine.cpu.mem_protect(image_base + section.rva, _align(section.memory_size),
                                    unicorn.UC_PROT_READ | unicorn.UC_PROT_EXEC)
    operations, authored_counts = [], Counter()
    authored = _decode(capstone, machine.payload.code, code_base)

    def authored_instruction(cpu, address, size, _):
        if address in machine.gateways:
            return
        require(address in authored, "storage execution escaped emitted code and modeled APIs")
        expected = authored[address]
        require(size == len(expected) and bytes(cpu.mem_read(address, size)) == expected,
                "executed storage instruction differs")
        offset = address - code_base
        part = ("wrapper" if offset < machine.payload.lifecycle_offset else
                "lifecycle" if offset < machine.payload.bank_offset else "bank")
        authored_counts[part] += 1

    def call(name, expected, generation=1):
        start = len(machine.api_events)
        hook = machine.cpu.hook_add(unicorn.UC_HOOK_CODE, authored_instruction)
        try:
            result = machine.call(name, owner=machine.owner, generation=generation)
        finally:
            machine.cpu.hook_del(hook)
        require(result == expected, "storage result differs: " + name)
        require(bytes(machine.cpu.mem_read(image_base, pe.image_size)) == image,
                "storage call changed the original image: " + name)
        operations.append(dict(operation=name, generation=generation, result_eax=result,
                               api_events=machine.api_events[start:]))

    def descriptor(state, generation, bound):
        words = struct.unpack("<16I", machine.cpu.mem_read(machine.state, 64))
        expected = (lifecycle.MAGIC, lifecycle.REVISION, state, generation,
                    machine.owner if bound else 0, machine.bank if bound else 0,
                    bank.BANK_BYTES if bound else 0, 0,
                    storage.MAGIC, machine.thread_id, 0, machine.bank if bound else 0,
                    machine.owner if bound else 0, generation if bound else 0, 0, 0)
        require(words == expected, "storage ownership descriptor differs")
        return words

    initial_bank = (struct.pack("<4I", bank.MAGIC, 1, bank.BANK_BYTES, 0)
                    + struct.pack("<HHHII", 0, 65535, 65535, 0, 0) * 40000
                    + b"\xFF\xFF" * 40000 + bytes(65000))
    call("initialize", 1)
    descriptor(lifecycle.EMPTY, 0, False)
    call("acquire", 1)
    descriptor(lifecycle.READY, 1, True)
    require(bytes(machine.cpu.mem_read(machine.bank, bank.BANK_BYTES)) == initial_bank,
            "first allocated bank was not completely initialized")
    call("resolve", machine.bank, 1)
    machine.cpu.mem_write(machine.owner, bytes((index * 37 + 19) & 255 for index in range(NATIVE_BYTES)))
    old_bank = initial_bank[:16] + b"\x7B" * (bank.BANK_BYTES - 16)
    machine.cpu.mem_write(machine.bank + 16, old_bank[16:])
    call("release", 1, 1)
    descriptor(lifecycle.EMPTY, 1, False)
    _unmapped(machine, machine.bank, bank.BANK_BYTES)
    call("resolve", 0, 1)
    native = _native_reset(machine, pe, image, tools, bank.BANK_BYTES)
    call("acquire", 2)
    descriptor(lifecycle.READY, 2, True)
    require(bytes(machine.cpu.mem_read(machine.bank, bank.BANK_BYTES)) == initial_bank,
            "same-address bank reinitialization retained stale data")
    before_stale = len(machine.api_events)
    call("resolve", 0, 1)
    call("release", 0, 1)
    descriptor(lifecycle.READY, 2, True)
    require(all(event["api"] == "GetCurrentThreadId" for event in machine.api_events[before_stale:]),
            "stale handle reached an allocation or release API")
    require(bytes(machine.cpu.mem_read(machine.bank, bank.BANK_BYTES)) == initial_bank,
            "stale handle changed the new bank")
    call("resolve", machine.bank, 2)
    call("release", 1, 2)
    final = descriptor(lifecycle.EMPTY, 2, False)
    _unmapped(machine, machine.bank, bank.BANK_BYTES)
    call("release", 0, 2)
    require(bytes(machine.cpu.mem_read(machine.owner, NATIVE_BYTES)) == bytes(NATIVE_BYTES),
            "post-reset bank operations changed native records")
    ownership_calls = [event for event in machine.api_events if event["api"] != "GetCurrentThreadId"]
    require([(event["api"], event["result"]) for event in ownership_calls]
            == [("VirtualAlloc", machine.bank), ("VirtualFree", 1)] * 2,
            "storage did not allocate and release each binding exactly once")
    require(not machine.owned and not machine.bank_mapped, "model retains an owned allocation")
    require(machine.freed_snapshots == [bytes(4) + old_bank[4:], bytes(4) + initial_bank[4:]],
            "release changed payload beyond revoking magic or failed to revoke it before the API")
    require(machine.child_entries.count("bank.initialize") == 2,
            "actual embedded bank initializer call count differs")
    return dict(status="pass", image_base=image_base, code_base=code_base,
                relocated=image_base != pe.image_base, incoming_direction_flag=bool(flag),
                emitted_storage_sha256=hashlib.sha256(machine.payload.code).hexdigest(),
                operations=operations, native_reset=native, final_storage_words=list(final),
                authored_instruction_counts=dict(authored_counts),
                actual_embedded_child_entries=machine.child_entries,
                actual_authored_storage_executed=True, allocation_and_release_apis_modeled=True,
                release_before_native_reset_verified=True, old_token_rejected_after_address_reuse=True,
                complete_bank_reinitialization_verified=True, final_bank_unmapped=True,
                original_image_unchanged_after_declared_fixture_writes=True)


def run_original(raw):
    """Authenticate original bytes and imports before optional CPU dependencies."""
    pe, relocations, spans, imports = _authenticated_image(raw)
    sources = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}
    tools = _tools()
    from src.world200 import bank_lifecycle, native_bank, native_storage
    from tools.test_world200_native_storage import Machine

    require((native_storage.THREAD_IAT_RVA, native_storage.ALLOC_IAT_RVA, native_storage.FREE_IAT_RVA)
            == tuple(rva for _, rva in IMPORTS)
            and native_storage.GAME_DATA_RVA == GAME_DATA_RVA
            and native_storage.NATIVE_IMAGE_BYTES == pe.image_size,
            "authored storage original-image binding differs")
    try:
        cases = [_case(raw, pe, relocations, tools, Machine, native_storage, bank_lifecycle,
                       native_bank, image_base, code_base, flag)
                 for image_base, code_base in IMAGE_CODE_BASES for flag in (0, 0x400)]
    except tools[1].UcError as error:
        raise FixtureError("storage CPU failed: " + str(error)) from error
    require(sources == {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES},
            "storage CPU source changed during execution; rerun against stable source")
    return dict(schema=SCHEMA, status="pass", original_sha256=ORIGINAL_SHA256,
                tools=dict(capstone=CAPSTONE_VERSION, unicorn=UNICORN_VERSION),
                source_sha256=sources, source_stability_verified=True,
                native_spans=spans, original_import_bindings=imports,
                original_highlow_count=len(relocations), case_count=len(cases), cases=cases,
                original_opcode_cpu_verified=True, native_reset_executed=True, native_reset_modeled=False,
                allocation_and_release_apis_modeled=True, native_allocator_executed=False,
                native_free_executed=False, native_destructive_load_executed=False,
                fixture_sequencing_only=True, installed_hooks=False, candidate_built=False,
                game_runtime_executed=False, windows_runtime_verified=False,
                expanded_world_safe=False, input_verified=False, promotion_ready=False,
                limitations=[
                    "VirtualAlloc, VirtualFree and GetCurrentThreadId are modeled through authenticated original IAT slots; Windows APIs do not execute.",
                    "The actual authored storage/lifecycle/bank code and selected original reset/memset instructions execute in Unicorn.",
                    "Allocation, release, reset and reacquisition are explicitly sequenced by the fixture; no native hook or caller lifetime is established.",
                    "The enclosing map loader, native CRT allocation/free, save loading and scenario admission do not execute.",
                    "READY establishes initialized storage only; native consumers and 200x200 playability remain unverified.",
                    "Consumers must be quiescent across release/reset; generation rejection cannot revoke previously returned raw pointers.",
                ])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path, required=True, help="local supported original clash95.exe")
    args = parser.parse_args(argv)
    try:
        report = run_original(args.original.read_bytes())
    except (OSError, ValueError, RuntimeError, AssertionError) as error:
        print(json.dumps(dict(schema=SCHEMA, status="failed", original_opcode_cpu_verified=False,
                              error=type(error).__name__ + ": " + str(error)), indent=2))
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
