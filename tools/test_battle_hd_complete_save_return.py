"""Verify the native action contract of the 1080p Save return without launching the game."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_save_return as repair


class SaveReturnTests(unittest.TestCase):
    def test_scoped_tail_and_position_independent_code(self):
        tail, dispatch = repair.coordinate_edits()
        self.assertEqual(tail[:3], (0x409CF4, bytes.fromhex("e907ea0000"), bytes.fromhex("e987402200")))
        self.assertEqual(dispatch[:3], (0x62DD80, bytes(15), bytes.fromhex("e87ba9deff9c60e8154c0000619dc3")))
        self.assertLessEqual(repair.castle.CODE + len(repair.castle.emit()), dispatch[0])
        self.assertLessEqual(dispatch[0] + len(dispatch[2]), repair.castle.RX_END)
        self.assertTrue(repair.STAGE.endswith("-savereturn-validation"))

    def test_unknown_original_rejected_before_parent_construction(self):
        with patch.object(repair.previous, "build_candidate") as inherited:
            with self.assertRaises(ValueError):
                repair.build_candidate(b"unknown", repair.RESOLUTION)
            inherited.assert_not_called()

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_save_action_at_both_load_addresses(self):
        for delta in (0, 0x12000000):
            for dialog_result in (6, 0xFFFFFFFF):
                with self.subTest(delta=hex(delta), dialog_result=dialog_result):
                    self._run_action(delta, dialog_result)

    def _run_action(self, delta, dialog_result):
        import unicorn as uc
        from unicorn import x86_const as x

        cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(0x400000 + delta, 0x250000)
        cpu.mem_map(0x800000, 0x2000)
        stack = 0x801000
        stop = 0x410000 + delta
        cpu.mem_write(stack, struct.pack("<I", stop))
        cpu.reg_write(x.UC_X86_REG_ESP, stack)
        cpu.mem_write(repair.SAVE_ACTION + delta, bytes.fromhex("b801000000e866b00300e8a19e0100b801000000"))
        for va, _, replacement, _ in repair.coordinate_edits():
            cpu.mem_write(va + delta, replacement)
        dialog, refresh = 0x444D50, 0x423B90
        expected = [dialog, refresh, repair.REDRAW, repair.panel.RECOMPOSE]
        for target in expected:
            cpu.mem_write(target + delta, b"\xc3")
        registers = (x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                     x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP)
        observed = []

        def watch(machine, pc, size, state):
            target = pc - delta
            if target not in expected:
                return
            observed.append(target)
            if target == dialog:
                self.assertEqual(machine.reg_read(x.UC_X86_REG_EAX), 1)
                machine.reg_write(x.UC_X86_REG_EAX, dialog_result)
            elif target == refresh:
                self.assertEqual(machine.reg_read(x.UC_X86_REG_EAX), dialog_result)
            elif target == repair.REDRAW:
                self.assertEqual(machine.reg_read(x.UC_X86_REG_EAX), 1)
                for index, reg in enumerate(registers):
                    machine.reg_write(reg, 100 + index)
                machine.reg_write(x.UC_X86_REG_EFLAGS, 0x247)
            else:
                for reg in registers:
                    machine.reg_write(reg, 0xBAD)
                machine.reg_write(x.UC_X86_REG_EFLAGS, 0x202)

        cpu.hook_add(uc.UC_HOOK_CODE, watch)
        cpu.emu_start(repair.SAVE_ACTION + delta, stop, count=40)
        self.assertEqual(observed, expected)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), stack + 4)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), stop)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EFLAGS), 0x247)
        self.assertEqual([cpu.reg_read(reg) for reg in registers], list(range(100, 107)))


if __name__ == "__main__":
    unittest.main()
