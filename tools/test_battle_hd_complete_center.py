"""Source and CPU contracts for the isolated centered 1080p recipe."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_center as center
from src.patcher import complete_center_menu as menu


class CenterTests(unittest.TestCase):
    def setUp(self):
        self.edits = {va: new for va, _, new, _ in center.coordinate_edits()}

    def value(self, va):
        return int.from_bytes(self.edits[va][-4:], "little")

    def test_scoped_byte_contract(self):
        end = 0
        for va, old, new, purpose in sorted(center.coordinate_edits()):
            self.assertGreaterEqual(va, end, purpose)
            self.assertTrue(old and purpose)
            self.assertEqual(len(old), len(new))
            self.assertNotEqual(old, new)
            end = va + len(old)
        self.assertEqual(center.RESOLUTIONS, ("1920x1080",))
        self.assertTrue(center.STAGE.endswith("-savereturn-centered-validation"))
        with patch.object(center.parent, "build_candidate") as build:
            with self.assertRaises(ValueError):
                center.build_candidate(b"unknown", center.RESOLUTION)
            build.assert_not_called()
        with self.assertRaises(ValueError):
            center._install(bytes(2093056))

    def test_window_and_playable_area_centers(self):
        self.assertEqual(struct.unpack("<4i", self.edits[0x519A00]), (640, 300, 1280, 780))
        self.assertEqual(((self.value(0x41C969) - 562) // 2, (self.value(0x41C993) - 344) // 2),
                         (679, 368))
        for site in (0x42D7E8, 0x42DB54):
            self.assertEqual(32 + (self.value(site) - 342) // 2, 789)
        self.assertEqual(self.value(0x632456) + 320, 960)
        for x, y in ((0x42DA37, 0x42DA32), (0x42DE5F, 0x42DE5A), (0x632524, 0x632529)):
            self.assertEqual((self.value(x), self.value(y)), (896, 540))

    def test_footer_paint_and_return_gate_agree(self):
        for left, right in ((0x40ADA8, 0x40ADA3), (0x40B7A4, 0x40B79F), (0x41B1C1, 0x41B1B7),
                            (0x41BC30, 0x41BC26), (0x56363A, 0x56365A), (0x42EC5E, 0x42EC59)):
            self.assertEqual((self.value(left), self.value(right)), (803, 1116))
        for va in (0x563382, 0x5646C9):
            self.assertEqual((self.value(va + 10), self.value(va), self.value(va + 18)), (798, 1121, 798))
        self.assertEqual(self.value(0x42EC54), 1067)

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_menu_hover_backing_and_dropdown(self):
        import unicorn as uc
        from unicorn import x86_const as x

        for delta in (0, 0x12000000):
            cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
            cpu.mem_map(0x400000 + delta, 0x250000)
            cpu.mem_map(0x800000, 0x2000)
            stack = 0x801000
            for va, _, code, _ in menu.coordinate_edits():
                cpu.mem_write(va + delta, code)

            def run(start, end):
                cpu.reg_write(x.UC_X86_REG_ESP, stack)
                cpu.emu_start(start + delta, end + delta, count=30)
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), end + delta)

            for start, miss in ((0x40E8D6, 0x40E8E3), (0x40EA91, 0x40EB9C)):
                for col in (75, 643, 644, 719, 1284, 1285):
                    cpu.reg_write(x.UC_X86_REG_EDX, col)
                    run(start, start + len(self.edits[start]) if 644 <= col <= 1284 else miss)

            for va, target in ((0x40E948, 0x4024E0), (0x40EBD8, 0x4024E0), (0x40EA53, 0x402850),
                               (0x40E288, 0x402850), (0x40E725, 0x4024E0)):
                cpu.mem_write(stack, struct.pack("<4I", 639, 399, 0, 0))
                cpu.reg_write(x.UC_X86_REG_EBX, 0)
                run(va, target)
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), stack - 4)
                src_x = cpu.reg_read(x.UC_X86_REG_EBX)
                args = struct.unpack("<4I", cpu.mem_read(stack, 16))
                expected = (644, (1283, 399, 0, 0)) if va == 0x40E948 else (0, (639, 399, 644, 0))
                self.assertEqual((src_x, args), expected)

            cpu.mem_write(stack + 100, struct.pack("<H", 30))
            cpu.reg_write(x.UC_X86_REG_EDX, stack + 100)
            cpu.reg_write(x.UC_X86_REG_EAX, 0)
            cpu.reg_write(x.UC_X86_REG_EDI, 25)
            run(0x40DEF4, 0x40DEF9)
            self.assertEqual(cpu.reg_read(x.UC_X86_REG_EAX), 699)


if __name__ == "__main__":
    unittest.main()
