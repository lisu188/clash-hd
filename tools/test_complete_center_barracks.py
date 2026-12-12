"""Verify the Barracks command table, local redraws, slot input and primary overlays."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import complete_center_barracks as barracks


class BarracksTests(unittest.TestCase):
    def test_scoped_edits_and_descriptor_geometry(self):
        rows = barracks.coordinate_edits()
        edits = {va: new for va, _, new, _ in rows}
        self.assertEqual(len(edits), 25)
        end = 0
        for va, old, new, purpose in sorted(rows):
            self.assertGreaterEqual(va, end, purpose)
            self.assertEqual(len(old), len(new), purpose)
            self.assertNotEqual(old, new, purpose)
            end = va + len(old)
        self.assertEqual(rows[-1][:2], (0x630600, bytes(len(rows[-1][2]))))
        self.assertLessEqual(end, 0x630A00)
        self.assertNotIn(0x432C0B, edits)  # inherited slot copier
        for i, x in enumerate((679, 795, 912, 1025, 1143)):
            self.assertEqual(struct.unpack("<II", edits[0x514FC0 + 53 * i]), (x, 726))
        for va, x in ((0x433CF5, 795), (0x433D11, 912), (0x433D2D, 1025),
                      (0x433FA7, 2560), (0x433FB1, 2560), (0x433FBB, 2560)):
            self.assertEqual(edits[va], struct.pack("<BI", 0xB8, x))
        self.assertEqual(struct.unpack("<4h", edits[0x515100]), (1173, 320, 1265, 399))
        self.assertEqual(edits[0x432F94] + edits[0x432F99], struct.pack("<BIBI", 0xB9, 589, 0xBB, 860))

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_input_canvas_and_primary(self):
        import unicorn as uc
        from unicorn import x86_const as x

        for delta in (0, 0x12000000):
            cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
            cpu.mem_map(0x400000 + delta, 0x250000)
            cpu.mem_map(0x800000, 0x4000)
            for va, _, data, _ in barracks.coordinate_edits():
                cpu.mem_write(va + delta, data)
            stack = 0x802000
            regs = (x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                    x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP)

            def run(start, end, values, expected, args=()):
                for reg, value in zip(regs, values):
                    cpu.reg_write(reg, value)
                cpu.reg_write(x.UC_X86_REG_ESP, stack)
                cpu.reg_write(x.UC_X86_REG_EFLAGS, 0x246)
                if args:
                    cpu.mem_write(stack, struct.pack("<%dI" % len(args), *args))
                cpu.emu_start(start + delta, end + delta, count=500)
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), end + delta, hex(start))
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), stack - (4 if args else 0))
                self.assertEqual(tuple(cpu.reg_read(reg) for reg in regs), expected, hex(start))
                if args:
                    self.assertEqual(cpu.reg_read(x.UC_X86_REG_EFLAGS), 0x246)
                    frame = cpu.mem_read(stack - 4, 4 + 4 * len(args))
                    self.assertEqual(struct.unpack_from("<I", frame)[0], start + delta + 5)
                    return struct.unpack_from("<%dI" % len(args), frame, 4)

            values = (0x514FC0 + delta, 15, 20, 33, 45, 54, 77)
            cpu.mem_write(0x419D80 + delta, b"\xc3")
            draws = []

            def record(machine, pc, size, state):
                ptr = machine.reg_read(x.UC_X86_REG_EAX)
                draws.append(machine.mem_read(ptr, 5 * 53 + 4))
                machine.reg_write(x.UC_X86_REG_EAX, 0xFFFF)

            cpu.hook_add(uc.UC_HOOK_CODE, record, begin=0x419D80 + delta, end=0x419D80 + delta)
            for site, hidden in ((0x433E27, False), (0x4339B1, True)):
                table = bytearray(b"Z" * (5 * 53) + b"\xff" * 4)
                local = table.copy()
                for i, left in enumerate((39, 155, 272, 385, 503)):
                    if hidden and i in (1, 2, 3):
                        left = 1920
                    struct.pack_into("<II", table, 53 * i, left + 640, 726)
                    struct.pack_into("<II", local, 53 * i, left, 426)
                cpu.mem_write(values[0], bytes(table))
                run(site, site + 5, values, values)
                self.assertEqual(draws.pop(), local)
                self.assertEqual(cpu.mem_read(values[0], len(table)), table)
            cpu.mem_write(0x460EA0 + delta, b"\xc3")
            run(0x433A1F, 0x433A24, values, values)
            self.assertEqual(cpu.mem_read(0x511230 + delta, 4), struct.pack("<I", 0x51D4C0 + delta))

            for shift in (0, 2):
                for va, index, offset, first in ((0x433830, 0, 640, 126), (0x43383D, 1, 300, 75)):
                    for pixel in (first, offset + first - 1, offset + first, offset + first + 71):
                        before = list(values)
                        before[index], before[2] = pixel << shift, shift
                        after = before.copy()
                        after[index] = (pixel - offset) & 0xFFFFFFFF
                        run(va, va + 5, before, tuple(after))
                        flags = cpu.reg_read(x.UC_X86_REG_EFLAGS)
                        self.assertEqual(bool(flags & 0x80) != bool(flags & 0x800), pixel < offset + first)

            args = (545, 613, 53, 3, 123, 1000)
            self.assertEqual(run(0x432C66, 0x40C150, values, values, args), (1185, 1253, 353, 3, 123, 1000))
            panel = (0x801000, 220, 289, 0x51D4C0 + delta, 1, 2, 3)
            self.assertEqual(run(0x433273, 0x4024E0, panel, panel, (422, 405, 220, 289)), (422, 405, 860, 589))
            for va in (0x432BE7, 0x432F5C, 0x4331D5):
                before = (0x544CD8 + delta, 75, 158, 126, 1, 2, 3)
                after = (before[0], 375, 798, 766, 1, 2, 3)
                self.assertEqual(run(va, 0x460BB0, before, after, (138,)), (438,))


if __name__ == "__main__":
    unittest.main()
