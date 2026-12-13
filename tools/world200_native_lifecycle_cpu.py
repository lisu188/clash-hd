#!/usr/bin/env python3
"""Read-only CPU evidence for explicit bank transitions around a native reset.

The fixture sequences authored controller operations and the authored bank
initializer around the authenticated original map-reset call and memset body.
It supplies mapped allocations, a native owner pointer and caller frames. No
native hook is installed, no allocator or free implementation is executed, and
no executable is patched, written or launched as a Windows/game process.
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

SCHEMA = "clash95_world200_native_lifecycle_cpu_v1"
IMAGE_BASES = (0x400000, 0x2400000)
GAME_DATA_GLOBAL = 0x5202E4
NATIVE_BYTES = 586398
NATIVE_BASE, BANK_BASE, CONTROL_BASE = 0x20001000, 0x30001000, 0x31001000
STACK_BASE, INITIAL_SP, RETURN_STOP = 0x70000000, 0x70000800, 0x7F000000
PAGE = 4096
SPANS = (
    ("map_import_reset_request", 0x44AE9D, 0x44AEBA,
     "c4693b2149ee94104f5f39661731a452026ce62ead59cc1911405be6f31375f8", (0x4AEAA, 0x4AEB1)),
    ("native_memset_wrapper", 0x473FD8, 0x473FF0,
     "72d0f071ad4527d35d1d3a72d27ba6c438a17144868c4d381f451485bbcbb3ec", ()),
    ("native_memset_impl", 0x487CF0, 0x487D21,
     "8bd4126f640ec6f565a8e4069e0dbd027d32ee12da3ec9d6ff52ce2151aa7365", ()),
    ("native_memset_aligned_dwords", 0x487D27, 0x487D93,
     "3c03f427d6c627dab0595d319b3ca81fc73e01c5838787422314b02b94658876", ()),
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
        require(hashlib.sha256(data).hexdigest() == digest, "native reset span differs: " + name)
        owned = tuple(sorted(rva for rva in relocations if first <= pe.image_base + rva < end))
        require(owned == expected_relocations and all(pe.image_base + rva + 4 <= end for rva in owned),
                "native reset relocation ownership differs: " + name)
        rows.append(dict(name=name, va=first, rva=first - pe.image_base,
                         file_offset=offset, size=end - first, sha256=digest,
                         owned_highlow_rvas=list(owned)))
    return pe, relocations, rows


def _case(raw, pe, relocations, tools, lifecycle, bank, image_base, direction_flag):
    capstone, unicorn, registers = tools
    delta = image_base - pe.image_base
    controller_code, bank_code = lifecycle.emit(), bank.emit()
    controller_code_base = 0x10000000 + (0x2000000 if delta else 0)
    bank_code_base = controller_code_base + 0x1000000
    image = _load_image(raw, pe, relocations, image_base)
    struct.pack_into("<I", image, GAME_DATA_GLOBAL - pe.image_base, NATIVE_BASE)
    decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)

    def decode(data, base):
        decoded, cursor = {}, base
        for instruction in decoder.disasm(data, base):
            require(instruction.address == cursor, "instruction decoder left a gap")
            decoded[cursor] = bytes(instruction.bytes)
            cursor += instruction.size
        require(cursor == base + len(data), "instruction decoder did not cover the complete span")
        return decoded

    native_code = {}
    for _, first, end, _, _ in SPANS:
        native_code.update(decode(bytes(image[first - pe.image_base:end - pe.image_base]), first + delta))
    code_maps = {"lifecycle": decode(controller_code.code, controller_code_base),
                 "bank_initialize": decode(bank_code.code, bank_code_base), "native_reset": native_code}
    cpu = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
    cpu.mem_map(image_base, pe.image_size)
    cpu.mem_write(image_base, bytes(image))
    cpu.mem_protect(image_base, pe.image_size, unicorn.UC_PROT_READ)
    for section in pe.sections:
        if section.characteristics & 0x20000000:
            cpu.mem_protect(image_base + section.rva, _align(section.memory_size),
                            unicorn.UC_PROT_READ | unicorn.UC_PROT_EXEC)
    for base, payload in ((controller_code_base, controller_code.code), (bank_code_base, bank_code.code)):
        cpu.mem_map(base, _align(len(payload)), unicorn.UC_PROT_READ | unicorn.UC_PROT_EXEC)
        cpu.mem_write(base, payload)
    regions = {}
    for name, base, size in (("native", NATIVE_BASE, NATIVE_BYTES),
                             ("bank", BANK_BASE, bank.BANK_BYTES), ("controller", CONTROL_BASE, 32)):
        start, extent = base - PAGE, _align(size) + 2 * PAGE
        cpu.mem_map(start, extent, unicorn.UC_PROT_READ | unicorn.UC_PROT_WRITE)
        cpu.mem_write(start, b"\xA5" * extent)
        regions[name] = (base, size, start, extent)
    cpu.mem_write(CONTROL_BASE, bytes(32))
    cpu.mem_map(STACK_BASE, PAGE, unicorn.UC_PROT_READ | unicorn.UC_PROT_WRITE)
    cpu.mem_map(RETURN_STOP, PAGE, unicorn.UC_PROT_READ | unicorn.UC_PROT_EXEC)
    ids = {key: getattr(registers, "UC_X86_REG_" + key)
           for key in ("EAX", "EBX", "ECX", "EDX", "ESI", "EDI", "EBP", "ESP", "EIP", "EFLAGS")}
    phase = None
    stop = None
    stopped = False
    instructions, read_counts, write_counts = Counter(), Counter(), Counter()
    events, operations = [], []
    coverage = bytearray(NATIVE_BYTES)
    native_writes = native_reads = 0
    stack_low = INITIAL_SP
    native_entries = Counter()

    def reg(key):
        return cpu.reg_read(ids[key])

    def inside(address, size, base, length):
        return base <= address and address + size <= base + length

    def descriptor():
        return struct.unpack("<8I", cpu.mem_read(CONTROL_BASE, 32))

    def on_code(machine, address, size, _):
        nonlocal stopped, stack_low
        stack_low = min(stack_low, reg("ESP"))
        require(INITIAL_SP - 128 <= reg("ESP") <= INITIAL_SP + 4, "stack escaped fixture frame")
        if address == stop:
            stopped = True
            machine.emu_stop()
            return
        allowed = code_maps[phase]
        require(address in allowed, "execution escaped authenticated/authored closure: " + hex(address))
        expected = allowed[address]
        require(size == len(expected) and bytes(machine.mem_read(address, size)) == expected,
                "executed instruction differs")
        instructions[phase] += 1
        if phase == "native_reset":
            for name, first, _, _, _ in SPANS:
                if address == first + delta:
                    native_entries[name] += 1

    def on_read(machine, access, address, size, value, _):
        nonlocal native_reads
        read_counts[phase] += 1
        if inside(address, size, INITIAL_SP - 128, 132):
            return
        if phase == "native_reset":
            require((address == GAME_DATA_GLOBAL + delta and size == 4)
                    or inside(address, size, NATIVE_BASE, NATIVE_BYTES),
                    "native reset read escaped native owner/global/frame: " + hex(address))
            native_reads += 1
            return
        require(inside(address, size, CONTROL_BASE, 32) or inside(address, size, BANK_BASE, bank.BANK_BYTES),
                "authored data read escaped controller/bank/frame: " + hex(address))

    def on_write(machine, access, address, size, value, _):
        nonlocal native_writes
        write_counts[phase] += 1
        if inside(address, size, INITIAL_SP - 128, 128):
            return
        if phase == "native_reset":
            require(inside(address, size, NATIVE_BASE, NATIVE_BYTES) and size in (1, 4) and value == 0,
                    "native reset wrote outside zeroed native payload: " + hex(address))
            if native_writes == 0:
                require(descriptor()[2] == lifecycle.REVOKED and bytes(machine.mem_read(BANK_BASE, 4)) == bytes(4),
                        "native mutation started before expanded-bank revocation")
                events.append(dict(event="first_native_payload_write", address=address))
            offset = address - NATIVE_BASE
            require(not any(coverage[offset:offset + size]), "native reset wrote a payload byte more than once")
            coverage[offset:offset + size] = b"\x01" * size
            native_writes += 1
            return
        if phase == "bank_initialize":
            require(inside(address, size, BANK_BASE, bank.BANK_BYTES), "bank initializer escaped its allocation")
        else:
            require(inside(address, size, CONTROL_BASE, 32) or address == BANK_BASE and size == 4,
                    "lifecycle write escaped controller or bank magic")
        if address == CONTROL_BASE + 8 and size == 4:
            events.append(dict(event="controller_state", state=value))
        if address == BANK_BASE and size == 4:
            events.append(dict(event="bank_magic", value=value))

    cpu.hook_add(unicorn.UC_HOOK_CODE, on_code)
    cpu.hook_add(unicorn.UC_HOOK_MEM_READ, on_read)
    cpu.hook_add(unicorn.UC_HOOK_MEM_WRITE, on_write)

    def call(kind, name, *, eax=CONTROL_BASE, ecx=0, edx=NATIVE_BASE, ebx=BANK_BASE):
        nonlocal phase, stop, stopped, stack_low
        phase, stopped, stack_low = kind, False, INITIAL_SP
        incoming = dict(EAX=eax, EBX=ebx, ECX=ecx, EDX=edx, ESI=0x27182818, EDI=0x10203040,
                        EBP=0x50607080, ESP=INITIAL_SP, EFLAGS=0x202 | direction_flag)
        for key, value in incoming.items():
            cpu.reg_write(ids[key], value)
        stack = bytearray(b"\x5A" * PAGE)
        struct.pack_into("<4I", stack, INITIAL_SP - STACK_BASE, RETURN_STOP, 0x12345678, 0x87654321, 0xCAFEBABE)
        cpu.mem_write(STACK_BASE, bytes(stack))
        if kind == "native_reset":
            entry, stop = SPANS[0][1] + delta, SPANS[0][2] + delta
        else:
            payload, base = (controller_code, controller_code_base) if kind == "lifecycle" else (bank_code, bank_code_base)
            entry, stop = base + payload.offset(name), RETURN_STOP
        first_event = len(events)
        before_instructions = instructions[kind]
        try:
            cpu.emu_start(entry, 0, count=1000000)
        except unicorn.UcError as error:
            raise FixtureError("Unicorn execution failed in " + name + ": " + str(error)) from error
        require(stopped and reg("EIP") == stop, "entry did not stop within instruction bound: " + name)
        require(bytes(cpu.mem_read(STACK_BASE, INITIAL_SP - STACK_BASE - 128)) == stack[:INITIAL_SP - STACK_BASE - 128]
                and bytes(cpu.mem_read(INITIAL_SP, STACK_BASE + PAGE - INITIAL_SP)) == stack[INITIAL_SP - STACK_BASE:],
                "caller frame or stack canaries changed: " + name)
        if kind == "native_reset":
            expected = dict(EAX=NATIVE_BASE, EBX=NATIVE_BYTES, ECX=25, EDX=0,
                            ESI=0x5188D0 + delta, EDI=INITIAL_SP, EBP=incoming["EBP"], ESP=INITIAL_SP)
            require(reg("EFLAGS") & 0x600 == incoming["EFLAGS"] & 0x600,
                    "native reset changed interrupt/direction flags")
        else:
            expected = {key: value for key, value in incoming.items() if key != "EAX"}
            expected["ESP"] = INITIAL_SP + 4
        for key, value in expected.items():
            require(reg(key) == value, name + " changed output/preserved register: " + key)
        operation = dict(name=name, kind=kind, result_eax=reg("EAX"),
                         instruction_count=instructions[kind] - before_instructions,
                         stack_bytes_below_entry=INITIAL_SP - stack_low, events=events[first_event:])
        operations.append(operation)
        return reg("EAX"), operation["events"]

    def expect_descriptor(state, generation, bound=True):
        expected = (lifecycle.MAGIC, lifecycle.REVISION, state, generation,
                    NATIVE_BASE if bound else 0, BANK_BASE if bound else 0,
                    bank.BANK_BYTES if bound else 0, 0)
        require(descriptor() == expected, "controller descriptor differs")

    def lifecycle_call(name, expected, generation=0, length=None):
        result, rows = call("lifecycle", name, ecx=generation if length is None else length)
        require(result == expected, "lifecycle result differs: " + name)
        return rows

    initialized_bank = (struct.pack("<4I", bank.MAGIC, 1, 705016, 0)
                        + struct.pack("<HHHII", 0, 65535, 65535, 0, 0) * 40000
                        + b"\xFF\xFF" * 40000 + bytes(65000))
    lifecycle_call("initialize", 1, length=32)
    expect_descriptor(lifecycle.EMPTY, 0, False)
    prepared = lifecycle_call("prepare", 1, length=bank.BANK_BYTES)
    require(prepared[0] == dict(event="bank_magic", value=0)
            and prepared[-1] == dict(event="controller_state", state=lifecycle.PREPARING),
            "prepare did not invalidate bank before publishing PREPARING")
    result, _ = call("bank_initialize", "initialize", eax=BANK_BASE, ecx=bank.BANK_BYTES)
    require(result == 1 and bytes(cpu.mem_read(BANK_BASE, bank.BANK_BYTES)) == initialized_bank,
            "first bank initialization differs")
    lifecycle_call("publish", 1, 1)
    expect_descriptor(lifecycle.READY, 1)
    lifecycle_call("resolve", BANK_BASE, 1)
    native_old = bytes((index * 37 + 19) & 255 for index in range(NATIVE_BYTES))
    bank_old = initialized_bank[:16] + b"\x7B" * (bank.BANK_BYTES - 16)
    cpu.mem_write(NATIVE_BASE, native_old)
    cpu.mem_write(BANK_BASE, bank_old)
    revoked = lifecycle_call("revoke", 1, 1)
    require(revoked == [dict(event="controller_state", state=lifecycle.REVOKED), dict(event="bank_magic", value=0)],
            "revocation order differs")
    expect_descriptor(lifecycle.REVOKED, 1)
    revoked_bank = bytes(4) + bank_old[4:]
    require(bytes(cpu.mem_read(BANK_BASE, bank.BANK_BYTES)) == revoked_bank,
            "revoke changed bank payload beyond its magic")
    before_reset_controller = bytes(cpu.mem_read(CONTROL_BASE, 32))
    call("native_reset", "original_map_reset")
    require(all(coverage) and native_writes == NATIVE_BYTES // 4 + NATIVE_BYTES % 4,
            "native memset did not write the complete payload exactly once")
    require(bytes(cpu.mem_read(NATIVE_BASE, NATIVE_BYTES)) == bytes(NATIVE_BYTES), "native reset payload is not zero")
    require(bytes(cpu.mem_read(CONTROL_BASE, 32)) == before_reset_controller
            and bytes(cpu.mem_read(BANK_BASE, bank.BANK_BYTES)) == revoked_bank,
            "native reset touched the controller or expanded bank")
    require(native_entries == Counter({name: 1 for name, _, _, _, _ in SPANS}),
            "native memset closure did not enter each authenticated function exactly once")
    lifecycle_call("resolve", 0, 1)
    detached = lifecycle_call("detach", BANK_BASE, 1)
    require(detached[-1] == dict(event="controller_state", state=lifecycle.EMPTY),
            "detach did not publish EMPTY last")
    expect_descriptor(lifecycle.EMPTY, 1, False)
    lifecycle_call("detach", 0, 1)
    require(bytes(cpu.mem_read(BANK_BASE, bank.BANK_BYTES)) == revoked_bank,
            "detach changed transferred bank memory")
    lifecycle_call("prepare", 2, length=bank.BANK_BYTES)
    expect_descriptor(lifecycle.PREPARING, 2)
    result, _ = call("bank_initialize", "initialize", eax=BANK_BASE, ecx=bank.BANK_BYTES)
    require(result == 1 and bytes(cpu.mem_read(BANK_BASE, bank.BANK_BYTES)) == initialized_bank,
            "new-session bank initialization retained stale payload")
    lifecycle_call("publish", 1, 2)
    lifecycle_call("resolve", 0, 1)
    lifecycle_call("resolve", BANK_BASE, 2)
    expect_descriptor(lifecycle.READY, 2)
    require(bytes(cpu.mem_read(image_base, pe.image_size)) == image, "loaded original image changed")
    require(bytes(cpu.mem_read(NATIVE_BASE, NATIVE_BYTES)) == bytes(NATIVE_BYTES),
            "new bank binding changed reset native records")
    for name, (base, size, start, extent) in regions.items():
        require(bytes(cpu.mem_read(start, PAGE)) == b"\xA5" * PAGE
                and bytes(cpu.mem_read(base + size, start + extent - base - size)) == b"\xA5" * (start + extent - base - size),
                "allocation redzone changed: " + name)
    return dict(status="pass", case="fixture_sequence_native_reset_and_same_address_rebind",
                image_base=image_base, relocated=image_base != pe.image_base, incoming_direction_flag=bool(direction_flag),
                controller_code_base=controller_code_base, bank_code_base=bank_code_base,
                operations=operations, native_entry_counts=dict(native_entries),
                instruction_counts=dict(instructions), native_payload_write_operations=native_writes,
                native_payload_bytes_written_once=sum(coverage), native_data_reads=native_reads,
                native_bank_or_controller_accesses=0, native_reset_executed=True, native_reset_modeled=False,
                revocation_before_native_mutation_verified=True, old_token_rejected_after_address_reuse=True,
                transfer_at_most_once_verified=True, complete_bank_reinitialization_verified=True,
                image_unchanged=True, payload_and_redzones_verified=True, caller_abi_verified=True,
                final_controller=list(descriptor()))


def run_original(raw):
    """Reject unsupported input before importing optional CPU tooling."""
    pe, relocations, spans = _authenticated_image(raw)
    tools = _tools()
    from src.world200 import bank_lifecycle, native_bank

    cases = [_case(raw, pe, relocations, tools, bank_lifecycle, native_bank, base, flag)
             for base in IMAGE_BASES for flag in (0, 0x400)]
    return dict(schema=SCHEMA, status="pass", original_sha256=ORIGINAL_SHA256,
                tools=dict(capstone=CAPSTONE_VERSION, unicorn=UNICORN_VERSION),
                source_sha256={relative: hashlib.sha256((ROOT / relative).read_bytes()).hexdigest()
                               for relative in ("tools/world200_native_lifecycle_cpu.py", "tools/world200_native_init_cpu.py",
                                                "src/world200/bank_lifecycle.py", "src/world200/native_bank.py",
                                                "src/patcher/pe_extension.py")},
                native_spans=spans, original_highlow_count=len(relocations), case_count=len(cases), cases=cases,
                original_opcode_cpu_verified=True, native_reset_executed=True, native_reset_modeled=False,
                native_allocator_executed=False, native_free_executed=False, native_destructive_load_executed=False,
                fixture_sequencing_only=True, installed_hooks=False, candidate_built=False,
                game_runtime_executed=False, windows_runtime_verified=False,
                expanded_world_safe=False, input_verified=False, promotion_ready=False,
                modeled_setup=["Mapped native-state, expanded-bank and controller allocations with redzones.",
                               "Native gameData global, caller frames and initial register values.",
                               "Prior-session payloads and explicit host sequencing of lifecycle entry points."],
                limitations=[
                    "The original reset call and complete selected memset closure execute; the enclosing map loader and scenario initialization do not.",
                    "Lifecycle calls are explicitly sequenced by the fixture and are not installed native hooks.",
                    "Prepare/detach bind and transfer caller-owned storage; they neither allocate nor free it.",
                    "Allocation failure, actual allocator/free behavior, destructive save loading and complete lifetime integration remain unverified.",
                    "READY identifies initialized storage, not adapted native consumers or playable World200 state.",
                    "Generation checks reject an old handle after same-address reuse; raw pointers previously returned to consumers still require caller quiescence.",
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
