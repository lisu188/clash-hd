"""World200 plan guards and, with a supplied parent, actual x86 ownership tests."""

from __future__ import annotations

import argparse
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.patcher.pe_extension import _old_relocations, inspect_pe
from src.world200 import native_memory as memory
from src.world200.patch_plan import (
    FIXED_BYTES, FOG, GAME_BYTES, GAME_DATA, OCCUPANCY, ROUTES, ROUTE_BYTES,
    TERRAIN, TRAPS, PatchPlan, _fields,
)
from tools.world200_native_init_cpu import _load_image, _tools

PARENT = None


class SourceTests(unittest.TestCase):
    def test_exact_input(self):
        for bad in (b"", b"MZ" + bytes(999), bytearray(20), None):
            with self.assertRaisesRegex(ValueError, "parent SHA"):
                PatchPlan(bad)

    def test_live_planes(self):
        previous = FIXED_BYTES
        for start, n in ((TERRAIN, 40000 * 14), (OCCUPANCY, 40000 * 2),
                         (TRAPS, 40000), (FOG, 5 * 200 * 25), (ROUTES, ROUTE_BYTES)):
            self.assertGreaterEqual(start, previous)
            self.assertEqual(start % 4096, 0)
            previous = start + n
        self.assertLess(previous, GAME_BYTES)
        self.assertEqual(GAME_BYTES - ROUTES, 0x400000)
        self.assertLess(memory.PLAYERS + memory.PLAYER_BYTES * 5, 147174)
        for args in ((1, 4), (0, 3), (0, -4), (GAME_BYTES, 4)):
            with self.assertRaises(ValueError):
                memory._fill(*args)

    def test_fixups(self):
        self.assertEqual(_fields([7, 2], 11), (2, 7))
        for bad in ((-1,), (1, 3), (1, 1), (False,), (8,)):
            with self.assertRaises(ValueError):
                _fields(bad, 11)


class NativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if PARENT is None:
            raise unittest.SkipTest("supply --parent for the local original-backed lane")
        cls.parent = PARENT.read_bytes()
        cls.plan = PatchPlan(cls.parent)
        memory.install(cls.plan)
        cls.raw = cls.plan.build()
        cls.pe = inspect_pe(cls.raw)
        cls.relocations = _old_relocations(cls.raw, cls.pe)[1]

    def test_failure_guards(self):
        plan = PatchPlan(self.parent)
        before = bytes.fromhex("b8 9ef20800")
        after = b"\xb8" + struct.pack("<I", GAME_BYTES)
        with self.assertRaisesRegex(ValueError, "old bytes"):
            plan.edit(0x4011A1, after, before, "wrong direction")
        with self.assertRaisesRegex(ValueError, "split HIGHLOW"):
            plan.edit(0x4011C1, b"\xed", b"\x00", "partial pointer")
        with self.assertRaisesRegex(ValueError, "explicit"):
            plan.edit(0x4011C0, bytes.fromhex("30ed5000"), bytes(4), "lost pointer")
        plan.edit(0x4011A1, before, after, "test edit")
        with self.assertRaisesRegex(ValueError, "overlap"):
            plan.edit(0x4011A1, before, after, "duplicate edit")
        with self.assertRaisesRegex(ValueError, "differs"):
            plan.records(self.parent)
        for slot in (True, -1, 11):
            with self.assertRaises(ValueError):
                PatchPlan(self.parent, resume_slot=slot)

    def test_records(self):
        self.assertEqual(self.raw, self.plan.build())
        self.assertEqual([s.characteristics for s in self.pe.sections[-2:]],
                         [0x60000020, 0xC0000040])
        copy = bytearray(self.parent)
        for change in self.plan.records(self.raw):
            start = change["file_offset"]
            old = bytes.fromhex(change["old_hex"])
            self.assertEqual(copy[start:start + len(old)], old)
            copy[start:start + len(old)] = bytes.fromhex(change["new_hex"])
            self.assertEqual(change["va"], change["rva"] + self.pe.image_base)
        self.assertEqual(copy, self.raw)

    def test_native_ownership(self):
        for base in (0x400000, 0x2400000):
            for success in (False, True):
                with self.subTest(base=hex(base), success=success):
                    self.exercise(base, success)

    def exercise(self, base, success):
        _, uc, reg = _tools()
        gd, stack, stop, temporary = 0x20000000, 0x30000000, 0x31000000, 0x32000000
        delta = base - self.pe.image_base
        image = _load_image(self.raw, self.pe, self.relocations, base)
        cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(base, len(image))
        cpu.mem_write(base, bytes(image))
        for address, size in ((stack, 0x2000), (temporary, 0x2000), (stop, 0x1000),
                              (gd, GAME_BYTES)):
            cpu.mem_map(address, size)
        sentinel = b"\xa5" * GAME_BYTES
        cpu.mem_write(gd, sentinel)
        sp = stack + 0x1000
        requests = []

        def alloc(machine, address, size, data):
            requests.append(machine.reg_read(reg.UC_X86_REG_EAX))
            slot = machine.reg_read(reg.UC_X86_REG_ESP)
            target, = struct.unpack("<I", machine.mem_read(slot, 4))
            machine.reg_write(reg.UC_X86_REG_EAX, gd if success else 0)
            machine.reg_write(reg.UC_X86_REG_ESP, slot + 4)
            machine.reg_write(reg.UC_X86_REG_EIP, target)

        cpu.hook_add(uc.UC_HOOK_CODE, alloc, begin=0x461C00 + delta, end=0x461C00 + delta)

        def run(va, eax=0, until=stop, reverse=False):
            cpu.mem_write(sp, struct.pack("<I", stop))
            cpu.reg_write(reg.UC_X86_REG_EAX, eax)
            cpu.reg_write(reg.UC_X86_REG_ESP, sp)
            cpu.reg_write(reg.UC_X86_REG_EFLAGS, 0x602 if reverse else 0x202)
            cpu.emu_start(va + delta, until, count=2_000_000)
            self.assertEqual(cpu.reg_read(reg.UC_X86_REG_EIP), until)
            self.assertEqual(cpu.reg_read(reg.UC_X86_REG_ESP), sp + (4 if until == stop else 0))
            self.assertEqual(bool(cpu.reg_read(reg.UC_X86_REG_EFLAGS) & 0x400), reverse)

        run(0x4011A0, reverse=bool(delta))
        self.assertEqual(requests, [GAME_BYTES])
        pointer, = struct.unpack("<I", cpu.mem_read(GAME_DATA + delta, 4))
        self.assertEqual(pointer, gd if success else 0)
        expected = bytearray(sentinel)
        if success:
            for n in range(500):
                struct.pack_into("<I", expected, 147174 + 725 * n + 316, 0)
            expected[TERRAIN:] = bytes(GAME_BYTES - TERRAIN)
            expected[OCCUPANCY:OCCUPANCY + 80000] = b"\xff" * 80000
        self.assertTrue(cpu.mem_read(gd, GAME_BYTES) == expected, "allocation side effects")
        if not success:
            return

        cpu.mem_write(gd, sentinel)
        run(0x44B20A, until=0x44B274 + delta)
        expected = bytearray(sentinel)
        expected[OCCUPANCY:OCCUPANCY + 80000] = b"\xff" * 80000
        expected[TRAPS:TRAPS + 40000] = bytes(40000)
        expected[FOG:FOG + 25000] = bytes(25000)
        expected[ROUTES:] = bytes(GAME_BYTES - ROUTES)
        self.assertTrue(cpu.mem_read(gd, GAME_BYTES) == expected, "reset touched terrain or prefix")

        for slot in (*range(5), None):
            fog = bytearray(b"\x7b" * 25000)
            cpu.mem_write(gd + FOG, bytes(fog))
            player = temporary if slot is None else gd + 140024 + 1423 * slot
            run(0x44AD60, eax=player)
            if slot is not None:
                fog[5000 * slot:5000 * (slot + 1)] = bytes(5000)
            self.assertTrue(cpu.mem_read(gd + FOG, 25000) == fog, "wrong fog slot cleared")
            self.assertTrue(cpu.mem_read(player + 57, 1300) == bytes(1300))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path)
    options, rest = parser.parse_known_args()
    PARENT = options.parent
    unittest.main(argv=[sys.argv[0], *rest])
