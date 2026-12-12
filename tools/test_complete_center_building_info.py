"""Synthetic CPU tests for the four castle information-page Back controls."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import complete_center_building_info as building


class BuildingInfoTests(unittest.TestCase):
    def test_scoped_draw_and_dispatch(self):
        edits = building.coordinate_edits()
        self.assertEqual(len(edits), 13)
        changes = {va: (old, new) for va, old, new, _ in edits}
        old, code = changes.pop(0x630E00)
        self.assertEqual(old, bytes(len(code)))
        self.assertLessEqual(0x630E00 + len(code), 0x631000)
        for i in range(4):
            self.assertEqual(changes.pop(0x515A90 + 128 * i),
                             (struct.pack("<II", 39, 426), struct.pack("<II", 679, 726)))
            for first, target in ((0x43D9F8, 0x419D80), (0x43DA65, 0x419DC0)):
                site = first + 0x200 * i
                old, new = changes.pop(site)
                self.assertEqual(old, struct.pack("<Bi", 0xE8, target - site - 5))
                self.assertEqual(new[0], 0xE8)
                offset = site + 5 + struct.unpack("<i", new[1:])[0] - 0x630E00
                self.assertGreaterEqual(offset, 0)
                self.assertLess(offset, len(code))
        self.assertFalse(changes)

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_local_draw_and_physical_back(self):
        import unicorn as uc
        from unicorn import x86_const as x

        for delta in (0, 0x12000000):
            cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
            cpu.mem_map(0x400000 + delta, 0x240000)
            cpu.mem_map(0x800000, 0x2000)
            for site, _, code, _ in building.coordinate_edits():
                cpu.mem_write(site + delta, code)

            sp, local = 0x801000, 0x802000
            surface, primary = 0x511230 + delta, 0x51D4C0 + delta
            regs = (x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                    x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP)
            saved = (4, 8, 12, 16, 20, 24)
            draw, poll = 0x419D80 + delta, 0x419DC0 + delta
            cpu.mem_write(draw, b"\xc3")
            cpu.mem_write(poll, b"\xc3")
            seen = []

            def observe(cpu, pc, size, context):
                if pc in (draw, poll):
                    arg = cpu.reg_read(x.UC_X86_REG_EAX)
                    target = struct.unpack("<I", cpu.mem_read(surface, 4))[0]
                    seen.append((pc, arg, target, bytes(cpu.mem_read(arg, 57))))
                    if pc == poll:
                        # Simulate the native Back callback changing the row
                        # state and render device before dispatch returns.
                        cpu.mem_write(arg + 8, struct.pack("<I", 5))
                        cpu.mem_write(surface, struct.pack("<I", 0x800400))
                        cpu.reg_write(x.UC_X86_REG_EAX, 3)

            cpu.hook_add(uc.UC_HOOK_CODE, observe)

            def invoke(site, row):
                cpu.reg_write(x.UC_X86_REG_EAX, row)
                cpu.reg_write(x.UC_X86_REG_ESP, sp)
                for reg, value in zip(regs, saved):
                    cpu.reg_write(reg, value)
                cpu.emu_start(site, site + 5, count=200)
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), site + 5)
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), sp)
                self.assertEqual(tuple(cpu.reg_read(reg) for reg in regs), saved)
                return cpu.reg_read(x.UC_X86_REG_EAX)

            for i in range(4):
                row = 0x515A90 + i * 128 + delta
                tail = bytes(range(41)) + b"\xff" * 4
                cpu.mem_write(row + 8, struct.pack("<I", 1) + tail)
                physical = struct.pack("<III", 679, 726, 1) + tail
                cpu.mem_write(surface, struct.pack("<I", local))
                seen.clear()
                self.assertEqual(invoke(0x43D9F8 + i * 0x200 + delta, row), row)
                self.assertEqual(len(seen), 1)
                stack_copy = seen[0][1]
                self.assertTrue(sp - 128 <= stack_copy < sp)
                self.assertEqual(seen, [(draw, stack_copy, local, struct.pack("<III", 39, 426, 1) + tail)])
                self.assertEqual(cpu.mem_read(row, 57), physical)
                for old in (local, primary):
                    seen.clear()
                    cpu.mem_write(row, physical)
                    cpu.mem_write(surface, struct.pack("<I", old))
                    self.assertEqual(invoke(0x43DA65 + i * 0x200 + delta, row), 3)
                    self.assertEqual(seen, [(poll, row, primary, physical)])
                    self.assertEqual(cpu.mem_read(row, 57), struct.pack("<III", 679, 726, 5) + tail)
                    self.assertEqual(cpu.mem_read(surface, 4), struct.pack("<I", old))


if __name__ == "__main__":
    unittest.main()
