"""Source-only checks for castle help tables and 33 x 65 Barracks slots."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import complete_center_barracks as barracks
from src.patcher import complete_center_context as context


class CenterContext(unittest.TestCase):
    def setUp(self):
        self.edits = {va: (old, new) for va, old, new, _ in context.coordinate_edits()}

    def test_only_rectangle_words_and_two_instructions(self):
        end = 0
        self.assertEqual(len(context.coordinate_edits()), 16)
        for va, old, new, reason in sorted(context.coordinate_edits()):
            self.assertGreaterEqual(va, end, reason)
            self.assertEqual(len(old), len(new), reason)
            self.assertNotEqual(old, new, reason)
            end = va + len(old)
        self.assertEqual(self.edits[0x433868], (bytes.fromhex("83fe21"), bytes.fromhex("83fe20")))
        self.assertEqual(self.edits[0x432BAF], (struct.pack("<BI", 5, 63), struct.pack("<BI", 5, 64)))

    def test_inclusive_help_targets_and_language_pointers(self):
        for base, expected in (
            (0x513D08, ((645, 306, 670, 329), (677, 306, 919, 324),
                        (672, 328, 732, 364), (733, 327, 794, 363),
                        (795, 326, 856, 362), (857, 325, 919, 361))),
            (0x514A88, ((839, 309, 1078, 369), (1171, 301, 1259, 376), (901, 382, 1018, 410),
                        (776, 469, 908, 535), (990, 475, 1151, 528), (811, 567, 1126, 676),
                        (1156, 542, 1248, 610), (1156, 627, 1247, 696))),
        ):
            records = []
            for index, (left, top, right, bottom) in enumerate(expected):
                old, new = self.edits[base + 20 * index]
                # Exactly eight bytes. The next twelve hold loader operands.
                self.assertEqual(struct.unpack("<4h", old), (left - 640, top - 300, right - 640, bottom - 300))
                records.append(struct.unpack("<4h", new))
            self.assertEqual(tuple(records), expected)

            def hits(x, y):
                return [i for i, (l, t, r, b) in enumerate(records) if l <= x <= r and t <= y <= b]

            for index, (left, top, right, bottom) in enumerate(expected):
                for x in (left, right, (left + right) // 2):
                    for y in (top, bottom, (top + bottom) // 2):
                        self.assertEqual(hits(x, y), [index])
                        self.assertEqual(hits(x - 640, y - 300), [])
                for x, y in ((left - 1, top), (right + 1, top), (left, top - 1), (left, bottom + 1)):
                    self.assertNotIn(index, hits(x, y))

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_barracks_input_and_cursor_inclusive_edges(self):
        import unicorn as uc
        from unicorn import x86_const as x

        for delta in (0, 0x12000000):
            cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
            cpu.mem_map(0x400000 + delta, 0x250000)
            cpu.mem_map(0x800000, 0x2000)
            for site, _, new, _ in barracks.coordinate_edits() + context.coordinate_edits():
                cpu.mem_write(site + delta, new)

            def run(site, end):
                cpu.reg_write(x.UC_X86_REG_ESP, 0x801000)
                cpu.emu_start(site + delta, end + delta, count=64)
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), end + delta)

            for row in range(2):
                for col in range(6):
                    left, top = 126 + 71 * col, 75 + 131 * row
                    cpu.reg_write(x.UC_X86_REG_EAX, top)
                    run(0x432BAF, 0x432BB4)
                    bottom = cpu.reg_read(x.UC_X86_REG_EAX)
                    cpu.mem_write(0x801000, struct.pack("<I", bottom))
                    cpu.reg_write(x.UC_X86_REG_EDX, left)
                    cpu.reg_write(x.UC_X86_REG_EBX, top)
                    cpu.reg_write(x.UC_X86_REG_ECX, left + 32)
                    run(0x432BE7, 0x460BB0)
                    self.assertEqual(cpu.reg_read(x.UC_X86_REG_EDX), left + 640)
                    self.assertEqual(cpu.reg_read(x.UC_X86_REG_EBX), top + 300)
                    self.assertEqual(cpu.reg_read(x.UC_X86_REG_ECX), left + 672)
                    self.assertEqual(struct.unpack("<I", cpu.mem_read(0x801000, 4))[0], top + 364)
                    for shift in (0, 2):
                        for offset in (0, 32, 33, 34, 70):
                            cpu.reg_write(x.UC_X86_REG_EAX, (left + 640 + offset) << shift)
                            cpu.reg_write(x.UC_X86_REG_ECX, shift)
                            run(0x433830, 0x433835)
                            column, remainder = divmod(cpu.reg_read(x.UC_X86_REG_EAX) - 126, 71)
                            self.assertEqual(column, col)
                            cpu.reg_write(x.UC_X86_REG_ESI, remainder)
                            run(0x433868, 0x43386B)
                            flags = cpu.reg_read(x.UC_X86_REG_EFLAGS)
                            greater = not (flags & 0x40) and bool(flags & 0x80) == bool(flags & 0x800)
                            self.assertEqual(greater, offset >= 33)


if __name__ == "__main__":
    unittest.main()
