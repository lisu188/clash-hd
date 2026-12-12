"""Public tests for Recruit geometry, primary-only rendering and input."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import complete_center_barracks as barracks
from src.patcher import complete_center_recruit as recruit


class CenterRecruit(unittest.TestCase):
    def setUp(self):
        self.edits = {va: (old, new) for va, old, new, _ in recruit.coordinate_edits()}

    def test_scoped_edits_and_skipped_loader_fields(self):
        self.assertEqual(len(recruit.coordinate_edits()), 57)
        self.assertLessEqual(barracks.LIMIT, recruit.CODE)
        end = 0
        for va, old, new, reason in sorted(recruit.coordinate_edits()):
            self.assertGreaterEqual(va, end, reason)
            self.assertEqual(len(old), len(new), reason)
            self.assertNotEqual(old, new, reason)
            end = va + len(old)
            for operand in (0x4352B4, 0x435B92, 0x435DA6):
                self.assertTrue(end <= operand or va >= operand + 4)
        self.assertLessEqual(end, 0x630E00)
        self.assertEqual(self.edits[0x630A00][0], bytes(end - 0x630A00))
        self.assertEqual(self.edits[0x435B90][1], b"\xeb\x04")
        self.assertEqual(self.edits[0x435BB3][1][:2], b"\x5a\xc3")

    def test_physical_buttons_and_help_preserve_native_size(self):
        buttons = ((951, 324), (951, 378), (681, 725), (796, 725), (1030, 725), (1149, 725),
                   (1090, 672), (738, 672))
        for index, (x, y) in enumerate(buttons):
            old, new = self.edits[0x515130 + 53 * index]
            self.assertEqual(struct.unpack("<II", old), (x - 640, y - 300))
            self.assertEqual(struct.unpack("<II", new), (x, y))
        for index in range(12):
            old, new = self.edits[0x515310 + 20 * index]
            x, y, r, b = struct.unpack("<4h", old)
            self.assertEqual(struct.unpack("<4h", new), (x + 640, y + 300, r + 640, b + 300))
        for va, target in ((0x435DF5, 0x419DC0), (0x435A17, 0x435580), (0x435D5D, 0x630A00),
                           (0x435958, 0x630A00)):
            op, rel = struct.unpack("<Bi", self.edits[va][1])
            self.assertEqual((op, va + rel + 5), (0xE8, target))

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_adapters_at_two_load_addresses(self):
        for delta in (0, 0x12000000):
            with self.subTest(delta=hex(delta)):
                self._run(delta)

    def _run(self, delta):
        import unicorn as uc
        from unicorn import x86_const as x

        cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(0x400000 + delta, 0x250000)
        cpu.mem_map(0x800000, 0x2000)
        stack = 0x801000
        for va, (_, code) in self.edits.items():
            cpu.mem_write(va + delta, code)

        def run(site, stop, args=(), eax=0, ebx=0, ecx=0, edx=0):
            cpu.mem_write(stack, struct.pack("<" + "I" * len(args), *args))
            for reg, value in ((x.UC_X86_REG_EAX, eax), (x.UC_X86_REG_EBX, ebx),
                               (x.UC_X86_REG_ECX, ecx), (x.UC_X86_REG_EDX, edx), (x.UC_X86_REG_ESP, stack)):
                cpu.reg_write(reg, value)
            cpu.emu_start(site + delta, stop + delta, count=256)
            self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), stop + delta)
            return tuple(cpu.reg_read(reg) for reg in (x.UC_X86_REG_EAX, x.UC_X86_REG_EBX,
                                                        x.UC_X86_REG_ECX, x.UC_X86_REG_EDX))

        # Local copies retain their source rectangle and only move the destination.
        for va in (0x434BD2, 0x434C96, 0x434CE7, 0x43553A):
            run(va, 0x4024E0, (300, 124, 40, 28))
            self.assertEqual(struct.unpack("<4I", cpu.mem_read(stack, 16)), (300, 124, 680, 328))
        run(0x435373, 0x40C150, (401, 593, 297, 3))
        self.assertEqual(struct.unpack("<4I", cpu.mem_read(stack, 16)), (1041, 1233, 597, 3))
        self.assertEqual(run(0x434164, 0x460BB0, (259,), ebx=195, ecx=112, edx=80)[1:], (495, 752, 720))
        self.assertEqual(struct.unpack("<I", cpu.mem_read(stack, 4))[0], 559)

        # The skipped legacy jumps could have stale loader fields. Return
        # through the original continuations with correct argument cleanup.
        cpu.mem_write(0x4024E0 + delta, b"\xc2\x10\x00")
        cpu.mem_write(0x405020 + delta, b"\xc3")
        cpu.mem_write(0x404A40 + delta, b"\xc3")
        self.assertEqual(run(0x4352AE, 0x4352B8, (593, 357, 401, 288))[3], 0x51D4C0 + delta)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), stack + 16)
        self.assertEqual(run(0x435DA0, 0x435DAA)[0], 0x544CD8 + delta)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), stack)
        self.assertEqual(run(0x435B90, 0x435B9D, edx=77), (0x51D4C0 + delta, 0, 0, 0))
        self.assertEqual(struct.unpack("<I", cpu.mem_read(stack - 4, 4))[0], 77)

        # Execute the native row store and column correction through 434E88.
        cpu.mem_write(0x434E7E + delta, bytes.fromhex("89442410 83f902 7c01 4f"))

        def hit(xpos, ypos, shift):
            xx = run(0x435590, 0x435597, eax=xpos << shift, ecx=shift)[0]
            yy = run(0x43559F, 0x4355A4, ebx=ypos << shift, ecx=shift)[1]
            col, rx = divmod(xx - 426, 48)
            row, ry = divmod(yy - 32, 82)
            cpu.reg_write(x.UC_X86_REG_ESI, rx)
            run(0x4355CD, 0x4355D0)
            inside_x = cpu.reg_read(x.UC_X86_REG_EFLAGS) & 0x41  # below or equal
            run(0x4355D2, 0x4355D5, edx=ry)
            inside_y = cpu.reg_read(x.UC_X86_REG_EFLAGS) & 0x41
            if inside_x and inside_y and 0 <= col < 4 and 0 <= row < 3:
                return row * 4 + col
            return -1

        for shift in (0, 2):
            for row in range(3):
                for col in range(4):
                    cpu.reg_write(x.UC_X86_REG_EDI, col * 48)
                    top = run(0x434E75, 0x434E88, eax=row * 82, ecx=col)[0]
                    left = cpu.reg_read(x.UC_X86_REG_EDI)
                    self.assertEqual((left, top), ((1066, 1114, 1161, 1209)[col], 332 + row * 82))
                    for px, py in ((0, 0), (31, 0), (0, 63), (31, 63), (16, 32)):
                        self.assertEqual(hit(left + px, top + py, shift), row * 4 + col)
                    for px, py in ((-1, 0), (32, 0), (0, -1), (0, 64)):
                        self.assertEqual(hit(left + px, top + py, shift), -1)
            for y, row in ((334, None), (335, 0), (351, 0), (352, 1), (419, 4), (420, None)):
                offset = run(0x435ACF, 0x435AD4, edx=y << shift, ecx=shift)[3]
                index = run(0x435ADB, 0x435AE0, eax=offset, ebx=17, edx=offset)[0]
                self.assertEqual(index if index < 5 else None, row)
            self.assertEqual(run(0x435AFD, 0x435B02, edx=680 << shift, ecx=shift)[3], 680)
            self.assertEqual(run(0x435B28, 0x435B2D, eax=260, edx=940 << shift, ecx=shift)[::3], (940, 940))


if __name__ == "__main__":
    unittest.main()
