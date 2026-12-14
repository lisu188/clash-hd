"""Public CPU contracts for caller-driven storage with modeled Windows calls.

Machine executes the emitted adapter and its unchanged embedded children. Only
GetCurrentThreadId, VirtualAlloc and VirtualFree are fixture implementations;
no original executable, native allocator, installed hook or game is required.
The original-backed opt-in verifier reuses this fixture with its own image.
"""

from __future__ import annotations

from importlib.util import find_spec
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.world200 import bank_lifecycle, native_bank, native_storage as storage

PAGE = 4096
CONTROL = 0x31001010
OWNER = 0x20001000
BANK = 0x30001000
BANK_BYTES = 705016
NATIVE_BYTES = 586398
STACK_BASE, STACK_BYTES = 0x60000000, 0x10000
INITIAL_SP = STACK_BASE + 0xC000
STOP = 0x71000000
API_BASE = 0x70000000
CODE_BASES = (0x10000000, 0x12000000)
IMAGE_BASES = (0x400000, 0x2400000)
ENTRIES = ("initialize", "acquire", "resolve", "release")
OFFSETS = dict(magic=32, owner_tid=36, busy=40, active_receipt=44,
               receipt_owner=48, receipt_generation=52, pending_release=56, fault=60)
API_RVAS = {"GetCurrentThreadId": 0xEA4E8, "VirtualAlloc": 0xEA5DC, "VirtualFree": 0xEA5E0}


def align(value):
    return (value + PAGE - 1) & -PAGE


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def overlaps(address, size, base, length):
    return address < base + length and base < address + size


def expected_bank():
    return (struct.pack("<4I", int.from_bytes(b"W200", "little"), 1, BANK_BYTES, 0)
            + struct.pack("<HHHII", 0, 65535, 65535, 0, 0) * 40000
            + b"\xFF\xFF" * 40000 + bytes(65000))


class Machine:
    """Shared emulator; hooks exist only during adapter calls.

    map_image=False leaves the original image range entirely unmapped. The
    caller maps its authenticated image, then explicitly calls install_iat()
    and set_owner(). Calls preserve the owner bytes present at their start,
    allowing an independently instrumented native reset between adapter calls.
    api_callback(machine, event) runs at a stopped OS boundary and may invoke
    call() recursively; the suspended x86 context is restored afterward.
    """

    def __init__(self, *, code_base=CODE_BASES[0], image_base=IMAGE_BASES[0],
                 flags=0x202, map_image=True, code_override=None):
        import unicorn as uc
        from unicorn import x86_const as x

        require(uc.__version__ == "2.1.4", "storage CPU fixture requires unicorn==2.1.4")
        self.uc, self.x = uc, x
        self.cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        self.ids = {name: getattr(x, "UC_X86_REG_" + name)
                    for name in ("EAX", "ECX", "EDX", "EBX", "EBP", "ESI", "EDI", "ESP", "EIP", "EFLAGS")}
        self.image_base, self.code_base, self.flags = image_base, code_base, flags
        self.payload = storage.emit(base_va=code_base, image_base=image_base)
        self.code = self.payload.code if code_override is None else code_override
        require(len(self.code) == len(self.payload.code), "replacement code extent differs")
        self.cpu.mem_map(code_base, align(len(self.code)), uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        self.cpu.mem_write(code_base, self.code)
        self.state, self.owner, self.bank = CONTROL, OWNER, BANK
        self.stop, self.stack_base, self.sp = STOP, STACK_BASE, INITIAL_SP
        self.state_map = CONTROL - 16
        self.owner_map, self.owner_size = OWNER - PAGE, align(NATIVE_BYTES) + 2 * PAGE
        self.bank_map, self.bank_size = BANK - PAGE, align(BANK_BYTES) + 2 * PAGE
        for base, size in ((self.state_map, PAGE), (self.owner_map, self.owner_size),
                           (STACK_BASE, STACK_BYTES)):
            self.cpu.mem_map(base, size, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
            self.cpu.mem_write(base, b"\xA5" * size)
        self.cpu.mem_write(CONTROL, bytes(64))
        self.cpu.mem_write(OWNER, b"\xC7" * NATIVE_BYTES)
        self.cpu.mem_map(STOP, PAGE, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        self.cpu.mem_map(API_BASE, PAGE, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        self.gateways = {API_BASE + index * 0x100: name for index, name in enumerate(API_RVAS)}
        for address in self.gateways:
            self.cpu.mem_write(address, b"\xCC")
        self.bank_mapped = False
        self.owned = set()
        self.thread_id = 0x10203
        self.allocation_result = BANK
        self.free_result = 1
        self.api_callback = None
        self.child_callback = None
        self.api_events, self.trace, self.child_entries, self.freed_snapshots = [], [], [], []
        self.wrapper_instructions = 0
        self.depth, self._hooks, self._boundary = 0, [], None
        self.last_api_events, self.last_trace = [], []
        if map_image:
            self.cpu.mem_map(image_base, 0x162000, uc.UC_PROT_READ)
            self.install_iat()
            self.set_owner(OWNER)

    def reg(self, name):
        return self.cpu.reg_read(self.ids[name])

    def install_iat(self):
        for gateway, name in self.gateways.items():
            self.cpu.mem_write(self.image_base + API_RVAS[name], struct.pack("<I", gateway))

    def set_owner(self, value):
        self.cpu.mem_write(self.image_base + 0x1202E4, struct.pack("<I", value))

    def words(self):
        return struct.unpack("<16I", bytes(self.cpu.mem_read(self.state, 64)))

    def write_word(self, offset, value):
        self.cpu.mem_write(self.state + offset, struct.pack("<I", value))

    def bank_bytes(self):
        return bytes(self.cpu.mem_read(self.bank, BANK_BYTES))

    def map_bank(self):
        require(not self.bank_mapped and BANK not in self.owned, "model allocated a live bank twice")
        self.cpu.mem_map(self.bank_map, self.bank_size, self.uc.UC_PROT_READ | self.uc.UC_PROT_WRITE)
        self.cpu.mem_write(self.bank_map, b"\xA5" * self.bank_size)
        self.cpu.mem_write(self.bank, bytes(BANK_BYTES))
        self.bank_mapped = True
        self.owned.add(BANK)

    def unmap_bank(self):
        require(self.bank_mapped, "bank is already unmapped")
        self.cpu.mem_unmap(self.bank_map, self.bank_size)
        self.bank_mapped = False

    def _guards(self):
        require(bytes(self.cpu.mem_read(self.state_map, 16)) == b"\xA5" * 16, "state leading redzone changed")
        require(bytes(self.cpu.mem_read(CONTROL + 64, PAGE - 80)) == b"\xA5" * (PAGE - 80),
                "state trailing redzone changed")
        require(bytes(self.cpu.mem_read(self.owner_map, PAGE)) == b"\xA5" * PAGE, "native leading redzone changed")
        tail = self.owner_size - PAGE - NATIVE_BYTES
        require(bytes(self.cpu.mem_read(OWNER + NATIVE_BYTES, tail)) == b"\xA5" * tail,
                "native trailing redzone changed")
        if self.bank_mapped:
            require(bytes(self.cpu.mem_read(self.bank_map, PAGE)) == b"\xA5" * PAGE, "bank leading redzone changed")
            tail = self.bank_size - PAGE - BANK_BYTES
            require(bytes(self.cpu.mem_read(BANK + BANK_BYTES, tail)) == b"\xA5" * tail,
                    "bank trailing redzone changed")

    def _install_hooks(self):
        def code(cpu, address, size, _):
            require(self.code_base <= address and address + size <= self.code_base + self.payload.lifecycle_offset,
                    "wrapper execution escaped its declared bytes")
            self.wrapper_instructions += 1
            require(STACK_BASE <= self.reg("ESP") < STACK_BASE + STACK_BYTES, "wrapper stack escaped fixture")

        def boundary(cpu, address, size, _):
            require(address in self.gateways, "execution escaped a modeled OS entry")
            self._boundary = address
            cpu.emu_stop()

        def read(cpu, access, address, size, value, _):
            self.trace.append(("read", address, size, self.reg("EIP")))

        def write(cpu, access, address, size, value, _):
            self.trace.append(("write", address, size, self.reg("EIP")))
            require(not overlaps(address, size, self.image_base, 0x162000), "adapter wrote the original image")
            require(not overlaps(address, size, OWNER, NATIVE_BYTES), "adapter wrote native gameData")

        self._hooks.append(self.cpu.hook_add(self.uc.UC_HOOK_CODE, code, begin=self.code_base,
                                            end=self.code_base + self.payload.lifecycle_offset - 1))
        self._hooks.append(self.cpu.hook_add(self.uc.UC_HOOK_CODE, boundary, begin=API_BASE, end=API_BASE + PAGE - 1))
        for base, size in ((self.state_map, PAGE), (self.owner_map, self.owner_size),
                           (self.image_base, 0x162000), (self.code_base, len(self.code)), (BANK, 16)):
            self._hooks.append(self.cpu.hook_add(self.uc.UC_HOOK_MEM_READ, read, begin=base, end=base + size - 1))
            self._hooks.append(self.cpu.hook_add(self.uc.UC_HOOK_MEM_WRITE, write, begin=base, end=base + size - 1))
        for label, offset in (("bank.initialize", self.payload.bank_offset + native_bank.emit().offset("initialize")),
                              *(("lifecycle." + name, self.payload.lifecycle_offset + off)
                                for name, off in bank_lifecycle.emit().entries)):
            def entered(cpu, address, size, _, label=label):
                self.child_entries.append(label)
                if self.child_callback is not None:
                    self.child_callback(self, label)
            address = self.code_base + offset
            self._hooks.append(self.cpu.hook_add(self.uc.UC_HOOK_CODE, entered, begin=address, end=address))

    def _service_api(self, address):
        name, sp = self.gateways[address], self.reg("ESP")
        argc = {"GetCurrentThreadId": 0, "VirtualAlloc": 4, "VirtualFree": 3}[name]
        values = struct.unpack("<" + "I" * (argc + 1), bytes(self.cpu.mem_read(sp, 4 * (argc + 1))))
        return_va, arguments = values[0], values[1:]
        require(self.code_base <= return_va < self.code_base + self.payload.lifecycle_offset,
                "OS return address is outside the wrapper")
        require(not self.reg("EFLAGS") & 0x400, "Windows API called with DF set")
        require(self.words()[10] == 1, "Windows API called without busy ownership")
        if name == "VirtualAlloc":
            require(arguments == (0, BANK_BYTES, 0x3000, 4), "VirtualAlloc arguments differ")
        elif name == "VirtualFree":
            require(arguments == (BANK, 0, 0x8000) and BANK in self.owned, "VirtualFree lacks the exact model allocation")
        event = dict(api=name, arguments=list(arguments), esp=sp, return_va=return_va,
                     incoming_eflags=self.reg("EFLAGS"), state=list(self.words()), depth=self.depth)
        self.api_events.append(event)
        if self.api_callback is not None:
            self.api_callback(self, event)
        if name == "GetCurrentThreadId":
            result = self.thread_id
        elif name == "VirtualAlloc":
            result = self.allocation_result
            if result == BANK:
                self.map_bank()
        else:
            result = self.free_result
            if result:
                self._guards()
                self.freed_snapshots.append(self.bank_bytes())
                self.unmap_bank()
                self.owned.remove(BANK)
        event["result"] = result
        for key, value in (("EAX", result), ("ECX", 0xCBAD1234), ("EDX", 0xDAD04242),
                           ("EFLAGS", 0xAD7), ("ESP", sp + 4 * (argc + 1)), ("EIP", return_va)):
            self.cpu.reg_write(self.ids[key], value)

    def call(self, name, *, state=CONTROL, owner=OWNER, generation=1, length=64, flags=None):
        outer = self.depth == 0
        saved = None if outer else self.cpu.context_save()
        sp = self.sp if outer else self.reg("ESP") - 0x800
        before_owner = bytes(self.cpu.mem_read(self.owner_map, self.owner_size))
        before_stack = bytes(self.cpu.mem_read(STACK_BASE, STACK_BYTES))
        api_start, trace_start = len(self.api_events), len(self.trace)
        incoming = dict(EAX=state, EDX=owner, ECX=length if name == "initialize" else generation,
                        EBX=0x24681357, EBP=0x13572468, ESI=0x87654321, EDI=0xABCDEF01)
        incoming_flags = self.flags if flags is None else flags
        self.depth += 1
        try:
            if outer:
                self._install_hooks()
            for key, value in incoming.items():
                self.cpu.reg_write(self.ids[key], value)
            self.cpu.reg_write(self.ids["ESP"], sp)
            self.cpu.reg_write(self.ids["EFLAGS"], incoming_flags)
            arguments = struct.pack("<4I", STOP, 0x12345678, 0x76543210, 0xCAFEBABE)
            self.cpu.mem_write(sp, arguments)
            if name.startswith("child."):
                offset = self.payload.lifecycle_offset + bank_lifecycle.emit().offset(name.split(".", 1)[1])
            else:
                offset = self.payload.offset(name)
            pc = self.code_base + offset
            for _ in range(32):
                self._boundary = None
                self.cpu.emu_start(pc, STOP, count=1000000)
                pc = self.reg("EIP")
                if pc == STOP:
                    break
                require(self._boundary == pc and pc in self.gateways, "adapter did not return or reach an OS boundary")
                self._service_api(pc)
                pc = self.reg("EIP")
            require(self.reg("EIP") == STOP, "adapter exceeded the OS call budget")
            require(self.reg("ESP") == sp + 4, "adapter stack balance differs")
            require(self.reg("EFLAGS") == incoming_flags, "adapter did not preserve caller flags")
            for key, value in incoming.items():
                if key != "EAX":
                    require(self.reg(key) == value, "adapter did not preserve " + key)
            require(bytes(self.cpu.mem_read(sp, len(arguments))) == arguments, "caller arguments changed")
            low = sp - 4096 - STACK_BASE
            high = sp + len(arguments) - STACK_BASE
            require(bytes(self.cpu.mem_read(STACK_BASE, low)) == before_stack[:low], "stack leading guard changed")
            require(bytes(self.cpu.mem_read(STACK_BASE + high, STACK_BYTES - high)) == before_stack[high:],
                    "stack trailing guard changed")
            require(bytes(self.cpu.mem_read(self.owner_map, self.owner_size)) == before_owner,
                    "adapter changed native owner storage")
            require(bytes(self.cpu.mem_read(self.code_base, len(self.code))) == self.code, "authored code changed")
            self._guards()
            return self.reg("EAX")
        finally:
            self.depth -= 1
            if outer:
                for hook in self._hooks:
                    self.cpu.hook_del(hook)
                self._hooks.clear()
            else:
                self.cpu.context_restore(saved)
            self.last_api_events = self.api_events[api_start:]
            self.last_trace = self.trace[trace_start:]


class StorageSourceTests(unittest.TestCase):
    def test_explicit_layout_entries_and_unchanged_embedded_children(self):
        self.assertEqual(storage.STORAGE_BYTES, 64)
        self.assertEqual(storage.MAGIC, int.from_bytes(b"W2S1", "little"))
        self.assertEqual(storage.OFFSETS, OFFSETS)
        payload = storage.emit(base_va=CODE_BASES[0], image_base=IMAGE_BASES[0])
        self.assertEqual(payload, storage.emit(base_va=CODE_BASES[0], image_base=IMAGE_BASES[0]))
        self.assertEqual(tuple(name for name, _ in payload.entries), ENTRIES)
        self.assertEqual(len(set(payload.offset(name) for name in ENTRIES)), 4)
        self.assertTrue(all(0 <= payload.offset(name) < payload.lifecycle_offset for name in ENTRIES))
        child, bank = bank_lifecycle.emit().code, native_bank.emit().code
        self.assertEqual(payload.code[payload.lifecycle_offset:payload.lifecycle_offset + len(child)], child)
        self.assertEqual(payload.code[payload.bank_offset:payload.bank_offset + len(bank)], bank)

    def test_declared_relocations_independently_reproduce_rebased_bytes(self):
        first = storage.emit(base_va=CODE_BASES[0], image_base=IMAGE_BASES[0])
        second = storage.emit(base_va=CODE_BASES[1], image_base=IMAGE_BASES[1])
        data, fields = bytearray(first.code), set()
        targets = set()
        for row in first.relocations:
            self.assertIn(row.kind, ("abs32", "rel32"))
            self.assertTrue(0 <= row.offset <= first.lifecycle_offset - 4)
            self.assertFalse(fields.intersection(range(row.offset, row.offset + 4)))
            fields.update(range(row.offset, row.offset + 4))
            actual = struct.unpack_from("<I", data, row.offset)[0]
            expected = row.target if row.kind == "abs32" else (row.target - first.base_va - row.offset - 4) & 0xFFFFFFFF
            self.assertEqual(actual, expected)
            targets.add(row.target)
            if row.kind == "abs32":
                struct.pack_into("<I", data, row.offset, actual + 0x2000000)
        self.assertTrue({IMAGE_BASES[0] + rva for rva in API_RVAS.values()} <= targets)
        self.assertIn(IMAGE_BASES[0] + 0x1202E4, targets)
        self.assertEqual(bytes(data), second.code)

    def test_invalid_emission_ranges_are_rejected(self):
        for arguments in (dict(base_va=0), dict(base_va=True), dict(base_va=3),
                          dict(base_va=0xFFFFFFFC), dict(base_va=CODE_BASES[0], image_base=0),
                          dict(base_va=CODE_BASES[0], image_base=0x400001),
                          dict(base_va=CODE_BASES[0], image_base=0xFFFF0000),
                          dict(base_va=IMAGE_BASES[0] + 0x1000)):
            with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                storage.emit(**arguments)


@unittest.skipUnless(find_spec("unicorn"), "optional pinned Unicorn x86 CPU required")
class StorageCPU(unittest.TestCase):
    def ready(self, **kwargs):
        machine = Machine(**kwargs)
        self.assertEqual(machine.call("initialize"), 1)
        self.assertEqual(machine.call("acquire"), 1)
        return machine

    def rejected(self, machine, name, *, same_state=True, no_api=True, **kwargs):
        before = machine.words()
        bank_accesses = []
        def bank_access(cpu, access, address, size, value, _):
            bank_accesses.append((access, address, size))
        hook = machine.cpu.hook_add(machine.uc.UC_HOOK_MEM_READ | machine.uc.UC_HOOK_MEM_WRITE,
                                    bank_access, begin=BANK, end=BANK + BANK_BYTES - 1)
        try:
            self.assertEqual(machine.call(name, **kwargs), 0)
        finally:
            machine.cpu.hook_del(hook)
        self.assertEqual(bank_accesses, [])
        if same_state:
            self.assertEqual(machine.words(), before)
        if no_api:
            self.assertEqual(machine.last_api_events, [])
        self.assertFalse(any(overlaps(address, size, BANK, BANK_BYTES)
                             for _, address, size, _ in machine.last_trace))

    def test_successful_allocation_full_payload_release_and_abi_at_both_bases_and_df(self):
        for code_base, image_base in zip(CODE_BASES, IMAGE_BASES):
            for flags in (0x202, 0x646):
                with self.subTest(code_base=hex(code_base), image_base=hex(image_base), flags=hex(flags)):
                    m = self.ready(code_base=code_base, image_base=image_base, flags=flags)
                    self.assertEqual(m.bank_bytes(), expected_bank())
                    self.assertEqual(m.words()[:8], (bank_lifecycle.MAGIC, 1, 2, 1, OWNER, BANK, BANK_BYTES, 0))
                    self.assertEqual(m.words()[8:], (storage.MAGIC, m.thread_id, 0, BANK, OWNER, 1, 0, 0))
                    m.cpu.mem_write(BANK + 12345, b"recognizable old session")
                    before = m.bank_bytes()
                    self.assertEqual(m.call("resolve"), BANK)
                    self.assertEqual(m.bank_bytes(), before)
                    self.assertEqual(m.call("release"), 1)
                    self.assertFalse(m.bank_mapped)
                    self.assertEqual(m.owned, set())
                    self.assertEqual(m.freed_snapshots, [bytes(4) + before[4:]])
                    self.assertEqual(m.words()[:8], (bank_lifecycle.MAGIC, 1, 0, 1, 0, 0, 0, 0))
                    self.assertEqual(m.words()[10:], (0, 0, 0, 0, 0, 0))
                    self.rejected(m, "resolve")
                    self.rejected(m, "release")
                    self.assertGreater(m.wrapper_instructions, 0)

    def test_initialize_rejects_nonfresh_state_lengths_and_invalid_pointers(self):
        m = Machine()
        for arguments in (dict(length=63), dict(length=65), dict(state=0),
                          dict(state=CONTROL + 1), dict(state=0xFFFFFFFC)):
            self.rejected(m, "initialize", **arguments)
        for offset in (0, 44, 60):
            m.write_word(offset, 1)
            self.rejected(m, "initialize")
            m.write_word(offset, 0)
        self.assertEqual(m.call("initialize"), 1)
        self.rejected(m, "initialize")

    def test_null_allocation_keeps_exact_state_and_does_not_consume_generation(self):
        m = Machine()
        self.assertEqual(m.call("initialize"), 1)
        m.allocation_result = 0
        before = m.words()
        self.assertEqual(m.call("acquire"), 0)
        self.assertEqual(m.words(), before)
        self.assertEqual([row["api"] for row in m.last_api_events], ["GetCurrentThreadId", "VirtualAlloc"])
        self.assertFalse(m.bank_mapped)
        m.allocation_result = BANK
        self.assertEqual(m.call("acquire"), 1)

    def test_zero_thread_id_and_foreign_thread_cannot_acquire_ownership(self):
        m = Machine()
        m.thread_id = 0
        self.rejected(m, "initialize", no_api=False)
        self.assertEqual(m.words(), (0,) * 16)
        m.thread_id = 7
        self.assertEqual(m.call("initialize"), 1)
        m.thread_id = 8
        self.rejected(m, "acquire", no_api=False)
        self.assertEqual([row["api"] for row in m.last_api_events], ["GetCurrentThreadId"])
        self.assertFalse(m.bank_mapped)

    def test_owner_change_during_allocation_rolls_back_exact_receipt_once(self):
        m = Machine()
        self.assertEqual(m.call("initialize"), 1)
        before = m.words()
        def changed_owner(machine, event):
            if event["api"] == "VirtualAlloc":
                machine.set_owner(OWNER + 4)
        m.api_callback = changed_owner
        self.assertEqual(m.call("acquire"), 0)
        self.assertEqual(m.words(), before)
        self.assertEqual([row["api"] for row in m.last_api_events],
                         ["GetCurrentThreadId", "VirtualAlloc", "VirtualFree"])
        self.assertFalse(m.bank_mapped)
        m.api_callback = None
        m.set_owner(OWNER)
        self.assertEqual(m.call("acquire"), 1)

    def test_failed_release_quarantines_receipt_without_any_automatic_retry(self):
        m = self.ready()
        m.free_result = 0
        self.assertEqual(m.call("release"), 0)
        self.assertTrue(m.bank_mapped)
        self.assertEqual(m.words()[2], 0)
        self.assertEqual(m.words()[10:], (0, 0, 0, 0, BANK, storage.FAULT_RELEASE_FAILED))
        self.assertEqual(m.bank_bytes()[:4], bytes(4))
        before_events = len(m.api_events)
        for name in ENTRIES:
            self.rejected(m, name)
        self.assertEqual(len(m.api_events), before_events)
        self.assertEqual(m.owned, {BANK})

    def test_failed_rollback_release_keeps_the_unbound_owned_allocation_quarantined(self):
        m = Machine()
        self.assertEqual(m.call("initialize"), 1)
        def changed_owner(machine, event):
            if event["api"] == "VirtualAlloc":
                machine.set_owner(OWNER + 4)
        m.api_callback, m.free_result = changed_owner, 0
        self.assertEqual(m.call("acquire"), 0)
        self.assertEqual(m.words()[2:4], (0, 0))
        self.assertEqual(m.words()[10:], (0, 0, 0, 0, BANK, storage.FAULT_RELEASE_FAILED))
        self.assertEqual(m.bank_bytes(), bytes(BANK_BYTES))
        self.assertEqual([row["api"] for row in m.last_api_events],
                         ["GetCurrentThreadId", "VirtualAlloc", "VirtualFree"])
        for name in ENTRIES:
            self.rejected(m, name)

    def test_failed_publish_runs_real_revoke_detach_and_releases_once(self):
        for freed in (0, 1):
            with self.subTest(free_succeeded=bool(freed)):
                m = Machine()
                self.assertEqual(m.call("initialize"), 1)
                def corrupt_header(machine, child):
                    if child == "lifecycle.publish":
                        machine.cpu.mem_write(BANK, bytes(4))
                m.child_callback, m.free_result = corrupt_header, freed
                self.assertEqual(m.call("acquire"), 0)
                self.assertEqual(m.words()[:8], (bank_lifecycle.MAGIC, 1, 0, 1, 0, 0, 0, 0))
                self.assertEqual(m.child_entries[-3:],
                                 ["lifecycle.publish", "lifecycle.revoke", "lifecycle.detach"])
                self.assertEqual([row["api"] for row in m.last_api_events].count("VirtualFree"), 1)
                self.assertEqual(m.words()[10:14], (0, 0, 0, 0))
                self.assertEqual(m.words()[14:], (0, 0) if freed else (BANK, storage.FAULT_RELEASE_FAILED))
                self.assertEqual(m.bank_mapped, not bool(freed))

    def test_busy_wrong_thread_owner_and_generation_reject_before_bank_access(self):
        m = self.ready()
        m.unmap_bank()
        for name in ("resolve", "release"):
            for arguments in (dict(owner=OWNER + 4), dict(generation=0), dict(generation=2)):
                self.rejected(m, name, **arguments)
        m.write_word(40, 1)
        for name in ENTRIES:
            self.rejected(m, name)
        m.write_word(40, 0)
        m.thread_id += 1
        for name in ("resolve", "release"):
            self.rejected(m, name, no_api=False)
            self.assertEqual([row["api"] for row in m.last_api_events], ["GetCurrentThreadId"])

    def test_injected_child_and_mismatched_receipts_do_not_authorize_free(self):
        m = Machine()
        self.assertEqual(m.call("initialize"), 1)
        m.cpu.mem_write(CONTROL, struct.pack("<8I", bank_lifecycle.MAGIC, 1, 2, 7, OWNER, BANK, BANK_BYTES, 0))
        self.rejected(m, "resolve", generation=7)
        self.rejected(m, "release", generation=7)
        m = self.ready()
        good = bytes(m.cpu.mem_read(CONTROL, 64))
        m.unmap_bank()
        for offset, value in ((44, BANK + 4), (48, OWNER + 4), (52, 2), (20, BANK + 4)):
            m.cpu.mem_write(CONTROL, good)
            m.write_word(offset, value)
            self.rejected(m, "resolve")
            self.rejected(m, "release")

    def test_reentry_at_every_os_boundary_rejects_without_mutating_owner(self):
        m = Machine(flags=0x646)
        boundaries = []
        def reenter(machine, event):
            boundaries.append(event["api"])
            before, calls = machine.words(), len(machine.api_events)
            for name in ENTRIES:
                self.assertEqual(machine.call(name), 0)
                self.assertEqual(machine.words(), before)
            self.assertEqual(len(machine.api_events), calls)
        m.api_callback = reenter
        self.assertEqual(m.call("initialize"), 1)
        self.assertEqual(m.call("acquire"), 1)
        self.assertEqual(m.call("resolve"), BANK)
        self.assertEqual(m.call("release"), 1)
        self.assertEqual(set(boundaries), set(API_RVAS))

    def test_invalid_or_aliased_allocations_are_not_accessed_or_freed(self):
        for result in (BANK + 1, 0xFFFFFFFC, CONTROL, CONTROL - BANK_BYTES + 4,
                       OWNER, OWNER - BANK_BYTES + 4, IMAGE_BASES[0] + 0x1000,
                       CODE_BASES[0] + 0x1000, INITIAL_SP - 64):
            with self.subTest(result=hex(result)):
                m = Machine()
                self.assertEqual(m.call("initialize"), 1)
                m.allocation_result = result
                self.assertEqual(m.call("acquire"), 0)
                self.assertEqual(m.words()[3], 0)
                self.assertEqual(m.words()[10], 0)
                self.assertEqual(m.words()[14:], (0, storage.FAULT_BAD_ALLOCATION))
                self.assertFalse(m.bank_mapped)
                self.assertNotIn("VirtualFree", [row["api"] for row in m.last_api_events])
                self.assertNotIn("bank.initialize", m.child_entries)
                if result in (OWNER, OWNER - BANK_BYTES + 4,
                              IMAGE_BASES[0] + 0x1000, CODE_BASES[0] + 0x1000):
                    self.assertFalse(any(overlaps(address, size, result, BANK_BYTES)
                                         for _, address, size, _ in m.last_trace))

    def test_release_remains_available_after_global_owner_change_and_header_corruption(self):
        m = self.ready()
        m.set_owner(OWNER + 4)
        m.cpu.mem_write(BANK, b"\xFE" * 16)
        self.rejected(m, "resolve", no_api=False)
        self.assertEqual(m.call("release"), 1)
        self.assertFalse(m.bank_mapped)
        self.assertEqual(m.freed_snapshots[0][:16], bytes(4) + b"\xFE" * 12)

    def test_release_accepts_explicitly_revoked_child_with_issued_receipt(self):
        m = self.ready()
        self.assertEqual(m.call("child.revoke"), 1)
        self.assertEqual(m.words()[2], bank_lifecycle.REVOKED)
        self.assertEqual(m.call("release"), 1)
        self.assertFalse(m.bank_mapped)

    def test_same_address_reuse_rejects_old_generation_and_reinitializes_every_byte(self):
        m = self.ready()
        m.cpu.mem_write(BANK + 16, b"\xCD" * (BANK_BYTES - 16))
        self.assertEqual(m.call("release"), 1)
        self.assertEqual(m.call("acquire"), 2)
        self.assertEqual(m.bank_bytes(), expected_bank())
        for name in ("resolve", "release"):
            self.rejected(m, name, generation=1)
        self.assertEqual(m.call("resolve", generation=2), BANK)
        self.assertEqual(m.call("release", generation=2), 1)

    def test_last_generation_is_usable_once_and_exhaustion_precedes_os_calls(self):
        m = Machine()
        self.assertEqual(m.call("initialize"), 1)
        m.write_word(12, 0xFFFFFFFE)
        self.assertEqual(m.call("acquire"), 0xFFFFFFFF)
        self.assertEqual(m.call("resolve", generation=0xFFFFFFFF), BANK)
        self.assertEqual(m.call("release", generation=0xFFFFFFFF), 1)
        self.assertEqual(m.words()[3], 0xFFFFFFFF)
        self.rejected(m, "acquire")
        self.rejected(m, "initialize")

    def test_descriptor_change_at_thread_boundary_latches_terminal_fault(self):
        m = Machine()
        self.assertEqual(m.call("initialize"), 1)
        def tamper(machine, event):
            machine.write_word(48, OWNER)
        m.api_callback = tamper
        self.assertEqual(m.call("acquire"), 0)
        self.assertEqual(m.words()[15], storage.FAULT_STATE_CHANGED)
        self.assertEqual(m.words()[10], 0)
        self.assertEqual([row["api"] for row in m.last_api_events], ["GetCurrentThreadId"])
        self.assertFalse(m.bank_mapped)
        for name in ENTRIES:
            self.rejected(m, name)

    def test_descriptor_change_during_allocation_retains_exact_unpublished_receipt(self):
        m = Machine()
        self.assertEqual(m.call("initialize"), 1)
        def tamper(machine, event):
            if event["api"] == "VirtualAlloc":
                machine.write_word(48, OWNER + 4)
        m.api_callback = tamper
        self.assertEqual(m.call("acquire"), 0)
        self.assertEqual(m.words()[2:4], (0, 0))
        self.assertEqual(m.words()[10:12], (0, 0))
        self.assertEqual(m.words()[14:], (BANK, storage.FAULT_STATE_CHANGED))
        self.assertEqual(m.bank_bytes(), bytes(BANK_BYTES))
        self.assertNotIn("VirtualFree", [row["api"] for row in m.last_api_events])
        for name in ENTRIES:
            self.rejected(m, name)

    def test_failed_free_with_descriptor_tampering_retains_real_pending_receipt(self):
        m = self.ready()
        def tamper(machine, event):
            if event["api"] == "VirtualFree":
                machine.write_word(56, 0)
        m.api_callback, m.free_result = tamper, 0
        self.assertEqual(m.call("release"), 0)
        self.assertEqual(m.words()[14:], (BANK, storage.FAULT_STATE_CHANGED))
        self.assertEqual(m.owned, {BANK})
        self.assertTrue(m.bank_mapped)
        for name in ENTRIES:
            self.rejected(m, name)


if __name__ == "__main__":
    unittest.main()
