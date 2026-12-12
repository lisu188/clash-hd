"""Exercise the centered Complete HD tactical board without a retail executable."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_1080_core as core
from src.patcher import battle_hd_complete_rebase as rebase
from src.patcher import complete_center_field as field

BASE = 0x62E000


class CenterFieldTests(unittest.TestCase):
    def test_preimages_and_tactical_padding(self):
        blob, _ = core.build_core()
        spans = set()
        for va, old, new, note in field.coordinate_edits():
            self.assertTrue(note)
            self.assertEqual(len(old), len(new))
            span = set(range(va, va + len(old)))
            self.assertTrue(span.isdisjoint(spans))
            spans.update(span)
            if va >= BASE:
                self.assertEqual(blob[va-BASE:va-BASE+len(old)], old)
            if va == field.CODE:
                self.assertLessEqual(va + len(old), field.END)
                self.assertEqual(old, bytes(len(old)))
            self.assertFalse(any(BASE + r + n in span for r in rebase.ABSOLUTE32 for n in range(4)))

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_centered_paths(self):
        for delta in (0, 0x12000000):
            with self.subTest(delta=hex(delta)):
                self._exercise(delta)

    def _exercise(self, delta):
        import unicorn as uc
        from unicorn import x86_const as x

        cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(0x400000 + delta, 0x250000)
        cpu.mem_map(0x800000, 0x4000)
        stack, board, bp = 0x801000, 0x802000, 0x803000
        read, write = cpu.reg_read, cpu.reg_write
        ax, bx, cx, dx = x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX
        si, di, sp = x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_ESP

        def put(address, value):
            cpu.mem_write(address, struct.pack("<I", value))

        def get(address):
            return struct.unpack("<I", cpu.mem_read(address, 4))[0]

        def run(start, end):
            write(sp, stack)
            cpu.emu_start(start + delta, end + delta, count=500)
            self.assertEqual(read(x.UC_X86_REG_EIP), end + delta)
            self.assertEqual(read(sp), stack + (4 if start == BASE + 0x100 else 0))

        blob, _ = core.build_core()
        cpu.mem_write(BASE + delta, blob)
        for offset in rebase.ABSOLUTE32:
            if offset < len(blob):
                operand = BASE + delta + offset
                put(operand, get(operand) + delta)
        for va, _, new, _ in field.coordinate_edits():
            cpu.mem_write(va + delta, new)
        put(field.BOARD + delta, board)
        put(field.SURFACE + delta, 0xCAFE)
        write(x.UC_X86_REG_EBP, bp)
        copies = []

        def observe(machine, pc, size, state):
            if pc - delta == 0x4024E0:
                copies.append((read(ax), read(dx), read(bx), read(cx),
                               *struct.unpack("<4I", cpu.mem_read(read(sp) + 4, 16))))
            else:
                copies.append((pc - delta, read(ax)))

        for va, code in ((0x4024E0, "c21000"), (0x460BB0, "c20400"), (0x460EA0, "c3")):
            cpu.mem_write(va + delta, bytes.fromhex(code))
            cpu.hook_add(uc.UC_HOOK_CODE, observe, begin=va + delta, end=va + delta)

        for cols, rows in ((1, 1), (14, 5), (16, 7), (20, 7)):
            put(board + 804, cols)
            put(board + 800, rows)
            left, top = 896 - cols * 32, 540 - rows * 32
            right, bottom = left + 64 * cols, top + 64 * rows
            for shift in (0, 2, 6):
                put(0x54512C + delta, shift)
                for sx, sy in ((32, 16), (left-1, top), (left, top-1), (left, top),
                               (right-1, bottom-1), (right, top), (left, bottom), (1760, 500)):
                    put(0x544CFC + delta, sx << shift)
                    put(0x544D00 + delta, sy << shift)
                    put(stack, 0x600000 + delta)
                    run(BASE + 0x100, 0x600000)
                    inside = left <= sx < right and top <= sy < bottom
                    self.assertEqual(read(x.UC_X86_REG_EFLAGS) & 1, int(not inside))
                    self.assertEqual((read(ax), read(dx)), ((sx-left)//64, (sy-top)//64)
                                     if inside else (0xFFFFFFFF, 0xFFFFFFFF))

            write(si, 32)
            write(ax, 0)
            run(0x62E600, 0x62E605)
            self.assertEqual((read(si), read(ax)), (left, top))
            put(bp - 12, top)
            run(0x62F200, 0x62F25B)
            self.assertEqual((read(bx), read(cx)), (left, top))
            self.assertEqual(struct.unpack("<4I", cpu.mem_read(stack + 4, 16)), (left, top, right-1, bottom-1))

            put(stack + 8, 32 + 64 * (cols - 1))
            put(stack + 12, 16 + 64 * (rows - 1))
            write(si, 32 + 64 * cols)
            write(di, 64 * (rows - 1))
            run(0x62E6C0, 0x62E6C6)
            self.assertEqual((get(stack + 8), get(stack + 12), read(si), read(di)),
                             (right-64, bottom-64, right, bottom))

            put(bp + 0x3E, 32)
            put(bp + 0x42, 16)
            put(bp + 0x56, 32 + cols * 64 - 1)
            write(ax, 16 + rows * 64 - 1)
            run(0x428C88, 0x428C91)
            self.assertEqual((read(ax), get(bp + 0x42), read(cx), get(bp + 0x32)),
                             (left, top, right-1, bottom-1))
            write(ax, bottom + 5)
            write(si, top - 4)
            run(0x428E86, 0x428E9C)
            self.assertEqual((read(si), read(ax)), (top, bottom))
            for visible in (0, 1):
                copies.clear()
                put(field.CURSOR + delta + 0x38, visible)
                run(0x62E86C, field.FULL_RETURN)
                copy = (0xCAFE, 0, left, top, right-1, bottom-1, left, top)
                self.assertEqual(copies, [(0x460BB0, field.CURSOR + delta), copy,
                                          (0x460EA0, field.CURSOR + delta)] if visible else [copy])
                write(x.UC_X86_REG_EBP, bp)

        for cols, rows in ((0, 7), (21, 7), (20, 0), (20, 8)):
            put(board + 804, cols)
            put(board + 800, rows)
            copies.clear()
            run(0x62E86C, field.FULL_RETURN)
            self.assertEqual(copies, [])


if __name__ == "__main__":
    unittest.main()
