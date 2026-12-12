"""Check the in-game Options repaint and cursor backing without a retail image."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import complete_center_cursor_restore as cursor


class OptionsCursorTests(unittest.TestCase):
    def test_only_options_return(self):
        (site, old, call, _), (base, padding, code, _) = cursor.coordinate_edits()
        self.assertEqual((site, old.hex()), (0x451640, "e8bb70fcff"))
        self.assertEqual(base, 0x631000)
        self.assertEqual(call, struct.pack("<Bi", 0xE8, base - site - 5))
        self.assertEqual(padding, bytes(len(code)))
        self.assertLessEqual(base + len(code), 0x631400)

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_visibility_backing_and_return(self):
        for delta in (0, 0x12000000):
            for visible in (0, 1):
                with self.subTest(delta=hex(delta), visible=visible):
                    self.check_return(delta, visible)

    def check_return(self, delta, visible):
        import unicorn as uc
        from unicorn import x86_const as x

        cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(0x400000 + delta, 0x240000)
        cpu.mem_map(0x800000, 0x2000)
        for site, _, code, _ in cursor.coordinate_edits():
            cpu.mem_write(site + delta, code)
        sp, start = 0x801000, 0x451640 + delta
        pointer, flag = 0x544CD8 + delta, 0x544D10 + delta
        hide, repaint, show = (va + delta for va in (0x460F90, 0x418700, 0x460EA0))
        for target in (hide, repaint, show):
            cpu.mem_write(target, b"\xc3")
        regs = (x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP)
        before, after = (1, 2, 3, 4, 5, 6, 7), (8, 9, 10, 11, 12, 13, 14)

        def set_regs(values, flags):
            for reg, value in zip(regs, values):
                cpu.reg_write(reg, value)
            cpu.reg_write(x.UC_X86_REG_EFLAGS, flags)

        def observe(cpu, pc, size, context):
            if pc not in (hide, repaint, show):
                return
            calls.append(pc)
            shown = int.from_bytes(cpu.mem_read(flag, 4), "little")
            if pc == repaint:
                self.assertEqual(shown, 0)
                self.assertEqual(tuple(cpu.reg_read(reg) for reg in regs), before)
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_EFLAGS), 0x246)
                # Represent the lower strip at the OK button under the pointer.
                pixels["primary"] = "map"
                set_regs(after, 0x203)
            else:
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_EAX), pointer)
                self.assertEqual(shown, int(pc == hide))
                if pc == hide:
                    pixels["primary"] = pixels["backing"]
                else:
                    pixels["backing"] = pixels["primary"]
                    pixels["primary"] = "pointer"
                cpu.mem_write(flag, struct.pack("<I", 1 - shown))
                set_regs((0xDEAD,) * 7, 0x202)

        calls = []
        pixels = dict(primary="pointer" if visible else "options", backing="options")
        cpu.hook_add(uc.UC_HOOK_CODE, observe)
        cpu.mem_write(flag, struct.pack("<I", visible))
        cpu.mem_write(sp, b"sentinel")
        cpu.reg_write(x.UC_X86_REG_ESP, sp)
        set_regs(before, 0x246)
        cpu.emu_start(start, start + 5, count=80)
        self.assertEqual(calls, [hide, repaint, show] if visible else [repaint])
        self.assertEqual(pixels["backing" if visible else "primary"], "map")
        self.assertEqual(cpu.mem_read(flag, 4), struct.pack("<I", visible))
        self.assertEqual(tuple(cpu.reg_read(reg) for reg in regs), after)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EFLAGS), 0x203)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), sp)
        self.assertEqual(cpu.mem_read(sp, 8), b"sentinel")
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), start + 5)


if __name__ == "__main__":
    unittest.main()
