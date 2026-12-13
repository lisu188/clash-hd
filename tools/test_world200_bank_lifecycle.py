"""Synthetic CPU contracts for the uninstalled expanded-bank controller."""

from __future__ import annotations

import hashlib
from importlib.util import find_spec
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.world200 import bank_lifecycle as lifecycle
from src.world200 import native_bank

PAGE = 4096
CONTROL = 0x20001010
OWNER = 0x30001010
BANK = 0x40001010
NATIVE_BYTES = 586398
BANK_BYTES = 705016
STACK_BASE = 0x60000000
STACK_BYTES = 0x4000
INITIAL_SP = STACK_BASE + 0x2000
CODE_BASES = (0x100000, 0x12100000)
ENTRY_NAMES = ("initialize", "prepare", "publish", "resolve", "revoke", "detach")


def align(value):
    return (value + PAGE - 1) & -PAGE


def overlaps(address, size, base, length):
    return address < base + length and base < address + size


class LifecycleSourceTests(unittest.TestCase):
    def test_controller_format_and_emitted_entry_contract(self):
        self.assertEqual(lifecycle.CONTROLLER_BYTES, 32)
        self.assertEqual(lifecycle.MAGIC, int.from_bytes(b"W2LC", "little"))
        self.assertEqual(lifecycle.REVISION, 1)
        self.assertEqual((lifecycle.EMPTY, lifecycle.PREPARING, lifecycle.READY, lifecycle.REVOKED),
                         (0, 1, 2, 3))
        payload = lifecycle.emit()
        self.assertIs(type(payload.code), bytes)
        self.assertEqual(payload, lifecycle.emit())
        self.assertEqual(tuple(name for name, _ in payload.entries), ENTRY_NAMES)
        offsets = [payload.offset(name) for name in ENTRY_NAMES]
        self.assertEqual(len(set(offsets)), len(ENTRY_NAMES))
        self.assertEqual(offsets, sorted(offsets))
        self.assertTrue(all(type(offset) is int and 0 <= offset < len(payload.code)
                            for offset in offsets))

    def test_existing_bank_bytes_and_header_remain_separate(self):
        self.assertEqual(native_bank.BANK_BYTES, BANK_BYTES)
        self.assertEqual(native_bank.HEADER_BYTES, 16)
        lifecycle.emit()
        self.assertEqual(hashlib.sha256(native_bank.emit().code).hexdigest(),
                         "5132968e024c2497b4f84ef79005667eacf329962767d4af162c47150870595f")


@unittest.skipUnless(find_spec("unicorn"), "optional pinned Unicorn x86 CPU required")
class LifecycleCPU(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import unicorn
        from unicorn import x86_const

        if unicorn.__version__ != "2.1.4":
            raise RuntimeError("Lifecycle CPU fixtures require unicorn==2.1.4")
        cls.uc = unicorn
        cls.x = x86_const

    def machine(self, code_base=CODE_BASES[0]):
        self.payload = lifecycle.emit()
        self.bank_payload = native_bank.emit()
        self.code_base = code_base
        self.bank_code_base = code_base + 0x10000
        self.stop = code_base + 0xF000
        self.assertLess(len(self.payload.code), 0xF000)
        self.assertLess(len(self.bank_payload.code), PAGE)
        self.cpu = self.uc.Uc(self.uc.UC_ARCH_X86, self.uc.UC_MODE_32)
        self.cpu.mem_map(code_base, 0x10000, self.uc.UC_PROT_READ | self.uc.UC_PROT_EXEC)
        self.cpu.mem_write(code_base, self.payload.code)
        self.cpu.mem_map(self.bank_code_base, PAGE, self.uc.UC_PROT_READ | self.uc.UC_PROT_EXEC)
        self.cpu.mem_write(self.bank_code_base, self.bank_payload.code)
        self.control_map = CONTROL - 16
        self.cpu.mem_map(self.control_map, PAGE)
        self.control_initial = b"\xA5" * PAGE
        self.cpu.mem_write(self.control_map, self.control_initial)
        self.cpu.mem_write(CONTROL, bytes(32))
        self.owner_map, self.owner_size = OWNER - 16, align(NATIVE_BYTES + 32)
        self.owner_initial = b"\xC7" * self.owner_size
        self.cpu.mem_map(self.owner_map, self.owner_size, self.uc.UC_PROT_READ)
        self.cpu.mem_write(self.owner_map, self.owner_initial)
        self.bank_map, self.bank_size = BANK - 16, align(BANK_BYTES + 32)
        self.bank_initial = b"\xA5" * self.bank_size
        self.cpu.mem_map(self.bank_map, self.bank_size)
        self.cpu.mem_write(self.bank_map, self.bank_initial)
        self.bank_mapped = True
        self.cpu.mem_map(STACK_BASE, STACK_BYTES)
        self.stack_initial = b"\x5A" * STACK_BYTES
        self.cpu.mem_write(STACK_BASE, self.stack_initial)
        self.events = []
        self.reads = []
        self.flags = 0x646 if code_base == CODE_BASES[0] else 0x202
        return self.cpu

    def control(self):
        return struct.unpack("<8I", bytes(self.cpu.mem_read(CONTROL, 32)))

    def set_control(self, values):
        self.cpu.mem_write(CONTROL, struct.pack("<8I", *values))

    def call(self, name, *, controller=CONTROL, owner=OWNER, bank=BANK, generation=1,
             length=None, raw_bank=False, column=0, row=0, player=0):
        registers = {name: getattr(self.x, "UC_X86_REG_" + name)
                     for name in ("EAX", "ECX", "EDX", "EBX", "EBP", "ESI", "EDI", "ESP", "EIP", "EFLAGS")}
        incoming = dict(EAX=controller, ECX=generation, EDX=owner, EBX=0x24681357,
                        EBP=0x13572468, ESI=0x87654321, EDI=0xABCDEF01)
        if name == "initialize":
            incoming["ECX"] = 32 if length is None else length
        elif name == "prepare":
            incoming.update(EBX=bank, ECX=BANK_BYTES if length is None else length)
        code = self.payload.code
        base = self.code_base
        entry = self.payload.offset(name) if not raw_bank else self.bank_payload.offset(name)
        outputs = {"EAX"}
        if raw_bank:
            incoming.update(EAX=bank, EDX=column, ECX=row, EBX=player)
            if name == "initialize":
                incoming["ECX"] = BANK_BYTES if length is None else length
            if name == "visibility":
                outputs.add("EDX")
            code, base = self.bank_payload.code, self.bank_code_base
        for key, value in incoming.items():
            self.cpu.reg_write(registers[key], value & 0xFFFFFFFF)
        self.cpu.reg_write(registers["ESP"], INITIAL_SP)
        self.cpu.reg_write(registers["EFLAGS"], self.flags)
        arguments = struct.pack("<4I", self.stop, 0x12345678, 0x76543210, 0xCAFEBABE)
        self.cpu.mem_write(INITIAL_SP, arguments)
        self.events, self.reads = [], []
        hooks = []

        def on_code(machine, address, size, _):
            self.assertTrue(base <= address and address + size <= base + len(code),
                            (name, "execution escaped authored code", hex(address)))
            self.assertGreaterEqual(machine.reg_read(registers["ESP"]), INITIAL_SP - 512)
            self.assertLessEqual(machine.reg_read(registers["ESP"]), INITIAL_SP)

        def on_read(machine, access, address, size, value, _):
            if not overlaps(address, size, STACK_BASE, STACK_BYTES):
                self.reads.append((address, size))

        def on_write(machine, access, address, size, value, _):
            if not overlaps(address, size, STACK_BASE, STACK_BYTES):
                self.events.append((address, size, value, self.control()))

        if not raw_bank:
            hooks.append(self.cpu.hook_add(self.uc.UC_HOOK_CODE, on_code))
            hooks.append(self.cpu.hook_add(self.uc.UC_HOOK_MEM_READ, on_read))
            hooks.append(self.cpu.hook_add(self.uc.UC_HOOK_MEM_WRITE, on_write))
        try:
            self.cpu.emu_start(base + entry, self.stop, count=500000)
        finally:
            for hook in hooks:
                self.cpu.hook_del(hook)
        self.assertEqual(self.cpu.reg_read(registers["EIP"]), self.stop, name)
        self.assertEqual(self.cpu.reg_read(registers["ESP"]), INITIAL_SP + 4, name)
        self.assertEqual(self.cpu.reg_read(registers["EFLAGS"]), self.flags, name)
        for key, expected in incoming.items():
            if key not in outputs:
                self.assertEqual(self.cpu.reg_read(registers[key]), expected & 0xFFFFFFFF, (name, key))
        self.assertEqual(bytes(self.cpu.mem_read(INITIAL_SP, len(arguments))), arguments)
        low_size = INITIAL_SP - 512 - STACK_BASE
        self.assertEqual(bytes(self.cpu.mem_read(STACK_BASE, low_size)), self.stack_initial[:low_size])
        after = INITIAL_SP + len(arguments)
        self.assertEqual(bytes(self.cpu.mem_read(after, STACK_BASE + STACK_BYTES - after)),
                         self.stack_initial[after - STACK_BASE:])
        self.assertEqual(bytes(self.cpu.mem_read(self.owner_map, self.owner_size)), self.owner_initial)
        self.assertEqual(bytes(self.cpu.mem_read(self.control_map, 16)), self.control_initial[:16])
        self.assertEqual(bytes(self.cpu.mem_read(CONTROL + 32, PAGE - 48)), self.control_initial[48:])
        if self.bank_mapped:
            self.assertEqual(bytes(self.cpu.mem_read(self.bank_map, 16)), self.bank_initial[:16])
            tail = self.bank_size - BANK_BYTES - 16
            self.assertEqual(bytes(self.cpu.mem_read(BANK + BANK_BYTES, tail)), self.bank_initial[-tail:])
        return self.cpu.reg_read(registers["EAX"])

    def initialize(self):
        self.assertEqual(self.call("initialize"), 1)
        self.assertEqual(self.control(), (lifecycle.MAGIC, 1, 0, 0, 0, 0, 0, 0))

    def prepare(self):
        previous = self.control()[3]
        result = self.call("prepare")
        self.assertEqual(result, previous + 1)
        self.assertEqual(self.control(), (lifecycle.MAGIC, 1, 1, result, OWNER, BANK, BANK_BYTES, 0))
        return result

    def ready(self):
        self.initialize()
        generation = self.prepare()
        self.assertEqual(self.call("initialize", raw_bank=True), 1)
        self.assertEqual(self.call("publish", generation=generation), 1)
        return generation

    def snapshot(self):
        return (bytes(self.cpu.mem_read(CONTROL, 32)),
                bytes(self.cpu.mem_read(BANK, BANK_BYTES)) if self.bank_mapped else None)

    def rejected(self, name, *, no_bank_access=True, **kwargs):
        before = self.snapshot()
        self.assertEqual(self.call(name, **kwargs), 0, (name, kwargs))
        self.assertEqual(self.snapshot(), before, (name, kwargs))
        self.assertEqual(self.events, [], (name, kwargs))
        if no_bank_access:
            self.assertFalse(any(overlaps(address, size, BANK, BANK_BYTES) for address, size in self.reads),
                             (name, kwargs, self.reads))

    def unmap_bank(self):
        self.cpu.mem_unmap(self.bank_map, self.bank_size)
        self.bank_mapped = False

    def test_full_lifecycle_at_two_code_bases_preserves_payload_and_abi(self):
        for base in CODE_BASES:
            with self.subTest(base=hex(base)):
                self.machine(base)
                generation = self.ready()
                content = bytes(self.cpu.mem_read(BANK, BANK_BYTES))
                self.assertEqual(self.call("resolve", generation=generation), BANK)
                self.assertEqual(bytes(self.cpu.mem_read(BANK, BANK_BYTES)), content)
                self.assertEqual(self.call("revoke", generation=generation), 1)
                self.assertEqual(self.control(), (lifecycle.MAGIC, 1, 3, generation, OWNER, BANK, BANK_BYTES, 0))
                self.assertEqual(bytes(self.cpu.mem_read(BANK, BANK_BYTES)), bytes(4) + content[4:])
                self.assertEqual(self.call("detach", generation=generation), BANK)
                self.assertEqual(self.control(), (lifecycle.MAGIC, 1, 0, generation, 0, 0, 0, 0))
                self.rejected("detach", generation=generation)
                self.rejected("initialize")

    def test_fresh_initialization_rejects_wrong_length_and_any_nonzero_word(self):
        self.machine()
        for length in (0, 31, 33, 0xFFFFFFFF):
            self.rejected("initialize", length=length)
        for index in range(8):
            with self.subTest(index=index):
                words = [0] * 8
                words[index] = 1
                self.set_control(words)
                self.rejected("initialize")
        self.set_control([0] * 8)
        self.initialize()
        self.rejected("initialize")

    def test_invalid_controller_pointer_rejects_before_memory_access(self):
        self.machine()
        for name in ENTRY_NAMES:
            for pointer in (0, CONTROL + 1, 0xFFFFFFF0, 0xFFFFFFFC):
                with self.subTest(name=name, pointer=hex(pointer)):
                    self.rejected(name, controller=pointer)
                    self.assertEqual(self.reads, [])

    def test_prepare_rejects_pointer_extents_lengths_and_all_overlap_directions(self):
        self.machine()
        self.initialize()
        invalid = [dict(length=value) for value in (0, BANK_BYTES - 1, BANK_BYTES + 1, 0xFFFFFFFF)]
        invalid += [dict(owner=value) for value in (0, OWNER + 1, 0xFFFFFFFC)]
        invalid += [dict(bank=value) for value in (0, BANK + 1, 0xFFFFFFFC)]
        invalid += [dict(bank=CONTROL), dict(bank=CONTROL - BANK_BYTES + 4),
                    dict(owner=CONTROL), dict(owner=CONTROL - (NATIVE_BYTES & ~3) + 4),
                    dict(bank=OWNER), dict(bank=OWNER - BANK_BYTES + 4),
                    dict(owner=BANK), dict(owner=BANK - (NATIVE_BYTES & ~3) + 4)]
        for arguments in invalid:
            with self.subTest(arguments=arguments):
                self.rejected("prepare", **arguments)

    def test_prepare_requires_empty_consistent_descriptor_and_consumes_generation(self):
        self.machine()
        self.initialize()
        empty = self.control()
        for index, value in ((2, 1), (2, 2), (2, 3), (2, 4), (4, OWNER), (5, BANK), (6, BANK_BYTES)):
            with self.subTest(index=index, value=value):
                words = list(empty)
                words[index] = value
                self.set_control(words)
                self.rejected("prepare")
        self.set_control(empty)
        self.assertEqual(self.prepare(), 1)
        self.rejected("prepare")

    def test_generation_exhaustion_never_wraps_or_resets(self):
        self.machine()
        self.initialize()
        words = list(self.control())
        words[3] = 0xFFFFFFFE
        self.set_control(words)
        self.assertEqual(self.prepare(), 0xFFFFFFFF)
        self.assertEqual(self.call("revoke", generation=0xFFFFFFFF), 1)
        self.assertEqual(self.call("detach", generation=0xFFFFFFFF), BANK)
        self.rejected("prepare")
        self.rejected("initialize")
        self.assertEqual(self.control()[3], 0xFFFFFFFF)

    def test_same_owner_and_bank_reuse_rejects_prior_session_handles(self):
        for base in CODE_BASES:
            with self.subTest(base=hex(base)):
                self.machine(base)
                old = self.ready()
                self.assertEqual(self.call("revoke", generation=old), 1)
                self.assertEqual(self.call("detach", generation=old), BANK)
                current = self.prepare()
                self.assertEqual(current, old + 1)
                self.assertEqual(self.call("initialize", raw_bank=True), 1)
                for name in ("publish", "resolve", "revoke", "detach"):
                    self.rejected(name, generation=old)
                self.assertEqual(self.call("publish", generation=current), 1)
                self.assertEqual(self.call("resolve", generation=current), BANK)
                self.rejected("resolve", generation=old)

    def test_rejection_precedes_bank_access_for_wrong_owner_or_generation(self):
        for ready in (False, True):
            with self.subTest(ready=ready):
                self.machine()
                self.initialize()
                generation = self.prepare()
                if ready:
                    self.assertEqual(self.call("initialize", raw_bank=True), 1)
                    self.assertEqual(self.call("publish", generation=generation), 1)
                self.unmap_bank()
                for name in ("publish", "resolve", "revoke", "detach"):
                    for arguments in (dict(owner=OWNER + 4), dict(owner=0),
                                      dict(generation=0), dict(generation=generation + 1)):
                        self.rejected(name, **arguments)

    def test_closed_states_never_resolve_and_premature_detach_is_rejected(self):
        self.machine()
        self.initialize()
        self.rejected("resolve")
        self.rejected("publish")
        self.rejected("revoke")
        self.rejected("detach")
        generation = self.prepare()
        self.rejected("resolve", generation=generation)
        self.rejected("detach", generation=generation)
        self.assertEqual(self.call("initialize", raw_bank=True), 1)
        self.assertEqual(self.call("publish", generation=generation), 1)
        self.rejected("publish", generation=generation)
        self.rejected("detach", generation=generation)
        self.assertEqual(self.call("revoke", generation=generation), 1)
        self.rejected("resolve", generation=generation)
        self.rejected("publish", generation=generation)

    def test_corrupted_controller_fields_reject_without_touching_bank(self):
        self.machine()
        generation = self.ready()
        ready = self.control()
        for index, value in ((0, 0), (1, 2), (2, 4), (3, 0), (4, 0), (5, 0),
                             (6, BANK_BYTES - 1), (7, 1)):
            words = list(ready)
            words[index] = value
            self.set_control(words)
            for name in ("publish", "resolve", "revoke", "detach"):
                with self.subTest(index=index, name=name):
                    self.rejected(name, generation=generation)
        self.set_control(ready)
        self.assertEqual(self.call("resolve", generation=generation), BANK)

    def test_each_bank_header_word_is_authenticated_before_publish_and_resolve(self):
        self.machine()
        self.initialize()
        generation = self.prepare()
        self.assertEqual(self.call("initialize", raw_bank=True), 1)
        header = bytes(self.cpu.mem_read(BANK, 16))
        for index in range(4):
            with self.subTest(operation="publish", word=index):
                self.cpu.mem_write(BANK + index * 4, b"\xFE" * 4)
                self.rejected("publish", generation=generation, no_bank_access=False)
                self.cpu.mem_write(BANK, header)
        self.assertEqual(self.call("publish", generation=generation), 1)
        for index in range(4):
            with self.subTest(operation="resolve", word=index):
                self.cpu.mem_write(BANK + index * 4, b"\xFE" * 4)
                self.rejected("resolve", generation=generation, no_bank_access=False)
                self.cpu.mem_write(BANK, header)

    def test_corrupt_bank_header_does_not_prevent_revoke_and_detach(self):
        for preparing in (False, True):
            for index in range(4):
                with self.subTest(preparing=preparing, word=index):
                    self.machine()
                    self.initialize()
                    generation = self.prepare()
                    if not preparing:
                        self.assertEqual(self.call("initialize", raw_bank=True), 1)
                        self.assertEqual(self.call("publish", generation=generation), 1)
                    self.cpu.mem_write(BANK + index * 4, b"\xFE" * 4)
                    content = bytes(self.cpu.mem_read(BANK, BANK_BYTES))
                    self.assertEqual(self.call("revoke", generation=generation), 1)
                    self.assertFalse(any(overlaps(address, size, BANK, BANK_BYTES) for address, size in self.reads))
                    self.assertEqual(bytes(self.cpu.mem_read(BANK, BANK_BYTES)), bytes(4) + content[4:])
                    self.assertEqual(self.call("revoke", generation=generation), 1)
                    self.assertEqual(self.call("detach", generation=generation), BANK)
                    self.rejected("detach", generation=generation)

    def test_detach_never_accesses_bank_and_transfers_recorded_pointer_once(self):
        self.machine()
        generation = self.ready()
        self.assertEqual(self.call("revoke", generation=generation), 1)
        self.unmap_bank()
        self.assertEqual(self.call("detach", generation=generation), BANK)
        self.assertFalse(any(overlaps(address, size, BANK, BANK_BYTES) for address, size in self.reads))
        self.assertTrue(all(overlaps(address, size, CONTROL, 32) for address, size, _, _ in self.events))
        self.rejected("detach", generation=generation)
        self.rejected("resolve", generation=generation)

    def test_prepare_revoke_and_detach_publish_state_in_required_order(self):
        self.machine()
        self.initialize()
        self.assertEqual(self.call("initialize", raw_bank=True), 1)
        generation = self.prepare()
        events = list(self.events)
        self.assertEqual(events[0][:3], (BANK, 4, 0))
        self.assertEqual(events[-1][:3], (CONTROL + 8, 4, lifecycle.PREPARING))
        self.assertEqual(events[-1][3], (lifecycle.MAGIC, 1, 0, generation, OWNER, BANK, BANK_BYTES, 0))
        self.assertEqual(self.call("initialize", raw_bank=True), 1)
        self.assertEqual(self.call("publish", generation=generation), 1)
        self.assertEqual([event[:3] for event in self.events], [(CONTROL + 8, 4, lifecycle.READY)])
        self.assertEqual(self.call("revoke", generation=generation), 1)
        self.assertEqual(self.events[0][:3], (CONTROL + 8, 4, lifecycle.REVOKED))
        bank_writes = [event for event in self.events if overlaps(event[0], event[1], BANK, BANK_BYTES)]
        self.assertEqual(len(bank_writes), 1)
        self.assertEqual(bank_writes[0][:3], (BANK, 4, 0))
        self.assertEqual(bank_writes[0][3][2], lifecycle.REVOKED)
        self.assertEqual(self.call("detach", generation=generation), BANK)
        self.assertEqual(self.events[-1][:3], (CONTROL + 8, 4, lifecycle.EMPTY))
        self.assertEqual(self.events[-1][3], (lifecycle.MAGIC, 1, 3, generation, 0, 0, 0, 0))

    def test_prepare_and_revoke_invalidate_existing_raw_bank_access(self):
        self.machine()
        self.initialize()
        self.assertEqual(self.call("initialize", raw_bank=True), 1)
        self.assertEqual(self.call("terrain", raw_bank=True, column=199, row=199), BANK + 16 + 39999 * 14)
        generation = self.prepare()
        self.assertEqual(self.call("terrain", raw_bank=True, column=199, row=199), 0)
        self.assertEqual(self.call("initialize", raw_bank=True), 1)
        self.assertEqual(self.call("publish", generation=generation), 1)
        self.assertEqual(self.call("terrain", raw_bank=True, column=199, row=199), BANK + 16 + 39999 * 14)
        self.assertEqual(self.call("revoke", generation=generation), 1)
        for plane in ("terrain", "occupancy", "traps", "visibility"):
            self.assertEqual(self.call(plane, raw_bank=True, column=199, row=199, player=4), 0)


if __name__ == "__main__":
    unittest.main()
