"""Check Court-only coordinates and both native call conventions without a game."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import complete_center_court as court


TEXT_CALLS = (0x44FE5C, 0x44FFFF, 0x450075, 0x4500E8, 0x45015B, 0x4505C0)
BAR_CALLS = (0x45037C, 0x4503C3, 0x45040D)


class CourtTests(unittest.TestCase):
    def test_scoped_sites_and_columns(self):
        end = 0
        edits = court.coordinate_edits()
        for va, old, new, purpose in sorted(edits):
            self.assertGreaterEqual(va, end, purpose)
            self.assertEqual(len(old), len(new), purpose)
            self.assertNotEqual(old, new, purpose)
            end = va + len(old)
        changes = {va: (old, new) for va, old, new, _ in edits}
        old, code = changes.pop(0x62FC00)
        self.assertEqual(old, bytes(len(code)))
        self.assertLessEqual(end, 0x630400)
        for calls, target in ((TEXT_CALLS, 0x40C150), (BAR_CALLS, 0x4024E0)):
            for site in calls:
                old, new = changes.pop(site)
                self.assertEqual(old, struct.pack("<Bi", 0xE8, target - site - 5))
                self.assertEqual(new[0], 0xE8)
        for opcode, delta, sites in (
            (0xBB, 640, (0x44FDF7, 0x44FFE1, 0x450048, 0x4500C2, 0x45013A, 0x450593)),
            (0xB9, 300, (0x44FDF2, 0x44FFDC, 0x45003B, 0x4500C7, 0x450135, 0x450586, 0x44FCF7, 0x44FD3B)),
            (0x68, 300, (0x44FD69,)),
        ):
            for site in sites:
                old, new = changes.pop(site)
                self.assertEqual(old[0], opcode)
                self.assertEqual(new, struct.pack("<BI", opcode, struct.unpack("<I", old[1:])[0] + delta))
        self.assertEqual(changes.pop(0x518DBC), (struct.pack("<3H", 11, 242, 466), struct.pack("<3H", 651, 882, 1106)))
        # Every remaining change must be a Court X/Y pair. No shared dispatch,
        # state, callbacks, terminator or offscreen sprite sites are patched.
        self.assertEqual(set(changes), {0x518DC8 + i * 53 for i in range(10)})

    def test_cursor_targets_follow_descriptor_rows(self):
        rows = {va: (old, new) for va, old, new, _ in court.coordinate_edits()}
        expected = (
            (732, 662), (732, 702), (724, 740),
            (963, 662), (963, 702), (955, 740),
            (1187, 662), (1187, 702), (1179, 740),
            (645, 358),
        )
        positions = []
        for i, point in enumerate(expected):
            old, new = rows[0x518DC8 + i * 53]
            x, y = struct.unpack("<II", old)
            positions.append(struct.unpack("<II", new))
            self.assertEqual(positions[-1], point)
            self.assertEqual(point, (x + 640, y + 300))

        # Cursor probes use a conservative synthetic interior of each sprite.
        def hit(x, y):
            return [i for i, (left, top) in enumerate(positions) if left <= x < left + 40 and top <= y < top + 24]

        for i, (left, top) in enumerate(expected):
            self.assertEqual(hit(left + 36, top + 19), [i])
            self.assertEqual(hit(left - 640 + 36, top - 300 + 19), [])
        self.assertEqual(hit(681, 377), [9])

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_text_and_bar_abi(self):
        import unicorn as uc
        from unicorn import x86_const as x

        for delta in (0, 0x12000000):
            cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
            cpu.mem_map(0x400000 + delta, 0x240000)
            cpu.mem_map(0x800000, 0x2000)
            for site, _, code, _ in court.coordinate_edits():
                cpu.mem_write(site + delta, code)
            regs = (x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                    x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP)
            sp = 0x801000
            cpu.mem_write(0x40C150 + delta, b"\xc3")
            cpu.mem_write(0x4024E0 + delta, b"\xc2\x10\x00")

            def check(site, target, cleanup, registers, args, expected):
                for reg, value in zip(regs, registers):
                    cpu.reg_write(reg, value)
                cpu.reg_write(x.UC_X86_REG_ESP, sp)
                cpu.reg_write(x.UC_X86_REG_EFLAGS, 0x246)
                cpu.mem_write(sp, struct.pack(f"<{len(args) + 1}I", *args, 0xABCD1234))
                pc, after = target + delta, site + delta + 5
                cpu.emu_start(site + delta, 0, count=6 if cleanup else 7)
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), pc)
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), sp - 4)
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_EFLAGS), 0x246)
                self.assertEqual(tuple(cpu.reg_read(reg) for reg in regs), registers)
                frame = struct.pack(f"<{len(args) + 2}I", after, *expected, 0xABCD1234)
                self.assertEqual(cpu.mem_read(sp - 4, len(frame)), frame)
                cpu.emu_start(pc, 0, count=1)
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), after)
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), sp + cleanup)

            labels = ((180, 500, 215), (88, 214, 30), (254, 380, 30),
                      (420, 546, 30), (172, 298, 75), (336, 462, 75))
            for site, (left, right, y) in zip(TEXT_CALLS, labels):
                style = 6 if site == 0x44FE5C else 3
                check(site, 0x40C150, 0, (1, 2, 3, 4, 5, 6, 7),
                      (left, right, y, style, 0x805000), (left + 640, right + 640, y + 300, style, 0x805000))
            for site, left in zip(BAR_CALLS, (299, 88, 510)):
                for top, bottom in ((107, 123), (123, 137), (137, 150), (150, 162), (162, 175)):
                    for width in (0, 61, 123):
                        right = left + width
                        check(site, 0x4024E0, 16, (0x802000, left, top, 0, 5, 6, 7),
                              (right, bottom, left, top), (right, bottom, left + 640, top + 300))


if __name__ == "__main__":
    unittest.main()
