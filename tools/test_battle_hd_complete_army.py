"""Verify the 1080p selected-army meter and map-only footer capture."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_army as army
from src.patcher import battle_hd_complete_center as center
from src.patcher import complete_center_field as field


class ArmyFooterTests(unittest.TestCase):
    def test_scoped_successor_and_padding(self):
        self.assertEqual(army.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(army.STAGE, center.STAGE.removesuffix("-validation") + "-army-validation")
        with patch.object(center, "build_candidate") as build:
            with self.assertRaises(ValueError):
                army.build_candidate(b"unknown", "1920x1080")
            build.assert_not_called()
        with self.assertRaises(ValueError):
            army._install(bytes(2093056))
        code = army.emit()
        self.assertLessEqual(field.CODE + len(field.emit()[0]), army.CODE)
        self.assertLessEqual(army.CODE + len(code), field.END)
        edits = {va: (old, new) for va, old, new, _ in army.coordinate_edits()}
        self.assertEqual(len(edits), 8)
        self.assertEqual(edits[army.CODE], (bytes(len(code)), code))
        call = struct.pack("<Bi", 0xE8, army.CODE - army.CAPTURE - 5)
        self.assertEqual(edits[army.CAPTURE], (bytes.fromhex("e8d9fbfdff"), call))

    def test_native_meter_and_cursor_translate_together(self):
        edits = {va: (old, new) for va, old, new, _ in army.coordinate_edits()}
        for va, opcode, native, expected in (
            (0x406A1F, 0xBA, 343, 986), (0x406A2C, 0xB9, 503, 1146),
            (0x406A36, 0x68, 476, 1076), (0x406A45, 0xBB, 468, 1068),
            (0x406B7C, 0x68, 468, 1068), (0x406B81, 0x68, 363, 1006),
        ):
            self.assertEqual(edits[va], (struct.pack("<BI", opcode, native),
                                         struct.pack("<BI", opcode, expected)), hex(va))

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_capture_preserves_native_blit_abi(self):
        import unicorn as uc
        from unicorn import x86_const as x

        callers = (0x40ADB2, 0x40B7AE, 0x41B1CB, 0x41BC3A)
        self.assertEqual(army.MAP_RETURNS, callers)
        for delta in (0, 0x12000000):
            cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
            cpu.mem_map(0x400000 + delta, 0x250000)
            cpu.mem_map(0x800000, 0x4000)
            sp, surface = 0x801000, 0x802000
            for va, _, code, _ in army.coordinate_edits():
                cpu.mem_write(va + delta, code)
            cpu.mem_write(army.MAP_SURFACE + delta, struct.pack("<I", surface))
            cpu.mem_write(army.DRAW_FRAME + delta, b"\xc3")
            draws = []

            def draw(machine, pc, size, state):
                draws.append(pc)
                machine.reg_write(x.UC_X86_REG_EAX, result)

            cpu.hook_add(uc.UC_HOOK_CODE, draw, begin=army.DRAW_FRAME + delta, end=army.DRAW_FRAME + delta)
            regs = (x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                    x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP)

            def capture(caller, *, left=803, top=1066, right=1116, bottom=1079,
                        source=0, dest=0x803000, dx=0, dy=0, admit=True):
                draws.clear()
                values = [source, left, top, dest, 1079, 1066, 7]
                for reg, value in zip(regs, values):
                    cpu.reg_write(reg, value)
                cpu.reg_write(x.UC_X86_REG_ESP, sp)
                cpu.reg_write(x.UC_X86_REG_EFLAGS, 0x246)
                # The initializer's caller is 40 bytes above the pending blit return PC.
                args = struct.pack("<11I", right, bottom, dx, dy, right, left, 11, 12, 13, caller + delta, 76)
                cpu.mem_write(sp, args)
                cpu.emu_start(army.CAPTURE + delta, army.BLIT + delta, count=100)
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), army.BLIT + delta)
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), sp - 4)
                frame = struct.pack("<I", army.CAPTURE + delta + 5) + args
                self.assertEqual(cpu.mem_read(sp - 4, len(frame)), frame)
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_EFLAGS), 0x246)
                self.assertEqual(len(draws), int(admit))
                values[0] = surface if admit and result else source
                self.assertEqual([cpu.reg_read(reg) for reg in regs], values)

            result = 1
            for pc in callers:
                capture(pc)
            for pc in (0x422390, 0x42EC6D, callers[0] + 1):
                capture(pc, admit=False)
            for mismatch in (dict(left=802), dict(top=1065), dict(right=1117), dict(bottom=1078),
                             dict(dest=0), dict(source=surface + 32), dict(dx=1), dict(dy=1)):
                capture(callers[0], **mismatch, admit=False)
            result = 0
            capture(callers[0])


if __name__ == "__main__":
    unittest.main()
