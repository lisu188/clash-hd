"""Check the centered castle menu and the shared map dropdown at two load addresses."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import complete_center_castle_menu as castle
from src.patcher import complete_center_menu as menu


class CastleMenuTests(unittest.TestCase):
    def test_scoped_calls_and_padding(self):
        inherited = {va: new for va, _, new, _ in menu.coordinate_edits()}
        end = 0
        edits = castle.coordinate_edits()
        self.assertEqual(len(edits), 13)
        for va, old, new, purpose in sorted(edits):
            self.assertGreaterEqual(va, end, purpose)
            self.assertEqual(len(old), len(new), purpose)
            self.assertNotEqual(old, new, purpose)
            if va in inherited:
                self.assertEqual(old, inherited[va], purpose)
            end = va + len(old)
        self.assertEqual(set(inherited) & {va for va, *_ in edits},
                         {0x40DEF4, 0x40E288, 0x40E434, 0x40E725, 0x40E7EA})
        self.assertEqual(edits[-1][0], menu.LIMIT)
        self.assertEqual(edits[-1][1], bytes(len(edits[-1][2])))
        self.assertLessEqual(end, 0x62FB00)

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_castle_and_map_routes(self):
        import unicorn as uc
        from unicorn import x86_const as x

        for delta in (0, 0x12000000):
            cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
            cpu.mem_map(0x400000 + delta, 0x250000)
            cpu.mem_map(0x800000, 0x4000)
            stack, surface = 0x801000, 0x802000
            for va, _, data, _ in menu.coordinate_edits() + castle.coordinate_edits():
                cpu.mem_write(va + delta, data)

            regs = (x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                    x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP)

            def run(start, end, before, after, args=None, expected=None):
                for reg, value in zip(regs, before):
                    cpu.reg_write(reg, value)
                cpu.reg_write(x.UC_X86_REG_ESP, stack)
                cpu.reg_write(x.UC_X86_REG_EFLAGS, 0x246)
                if args is not None:
                    cpu.mem_write(stack, struct.pack("<4I", *args))
                cpu.emu_start(start + delta, end + delta, count=80)
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), end + delta, hex(start))
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), stack if args is None else stack - 4)
                self.assertEqual(tuple(cpu.reg_read(reg) for reg in regs), after, hex(start))
                if args is not None:
                    self.assertEqual(cpu.reg_read(x.UC_X86_REG_EFLAGS), 0x246)
                    frame = struct.pack("<5I", start + delta + 5, *expected)
                    self.assertEqual(cpu.mem_read(stack - 4, len(frame)), frame, hex(start))

            tail = (2, 7, surface, 17, 10, 52)
            for start, lower, upper, hit in ((0x42093D, 1150, 1279, 0x420944), (0x42094B, 300, 365, 0x420963)):
                for value in (0, lower - 1, lower, upper, upper + 1):
                    end = hit if lower <= value <= upper else 0x420950
                    run(start, end, (value, *tail), ((value - lower) & 0xFFFFFFFF, *tail))
            run(0x4209D4, 0x4209D9, (11, *tail), (11, 1149, 7, surface, 17, 10, 52))
            run(0x4209F1, 0x4209F6, (11, 1149, 7, surface, 17, 10, 52), (11, 1149, 300, surface, 17, 12, 52))
            run(0x42237F, 0x42238B, (11, *tail), (830, 755, 7, 1095, 17, 10, 52))
            run(0x420A37, 0x4024E0, (0, 300, 0, surface, 17, 10, 52), (0, 940, 300, surface, 17, 10, 52),
                (639, 300, 300, 0), (1279, 600, 300, 0))

            for backing, terrain, dx, dy in ((surface, surface, 640, 300),
                                             (surface + 32, surface, 644, 0), (0, 0, 644, 0)):
                cpu.mem_write(0x523F60 + delta, struct.pack("<I", backing))
                cpu.mem_write(0x5202E0 + delta, struct.pack("<I", terrain))
                for va, target in ((0x40E288, 0x402850), (0x40E434, 0x402850),
                                   (0x40E725, 0x4024E0), (0x40E7EA, 0x4024E0)):
                    values = (surface, 400, 90, 0, 17, 10, 52)
                    run(va, target, values, values, (490, 112, 400, 90), (490, 112, 400 + dx, 90 + dy))
                for descriptor, left, top in ((0x513E08, 500, 60), (0x513FA8, 360, 80)):
                    cpu.mem_write(descriptor + delta, struct.pack("<HH", left, top))
                    row_regs = (2, 7, descriptor + delta, 17, 10, 52)
                    run(0x40DEF4, 0x40DEF9, (0, *row_regs), (left + 10 + dx, *row_regs))
                    run(0x40DF05, 0x40DF0A, (top, *row_regs), (top + 25 + dy, *row_regs))


if __name__ == "__main__":
    unittest.main()
