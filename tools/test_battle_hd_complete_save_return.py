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
    def test_scoped_call_and_position_independent_code(self):
        call, dispatch = repair.coordinate_edits()
        self.assertEqual(call[:3], (0x40EC5C, bytes.fromhex("e8df5dffff"), bytes.fromhex("e81ff12100")))
        self.assertEqual(dispatch[:2], (0x62DD80, bytes(66)))
        self.assertEqual(repair.pe._sha(dispatch[2]),
                         "3b58620a777a4d52a4e3ff4f4148213a294bdafea0029aff25eeaf03a3435fb6")
        self.assertLessEqual(repair.castle.CODE + len(repair.castle.emit()), dispatch[0])
        self.assertLessEqual(dispatch[0] + len(dispatch[2]), repair.castle.RX_END)
        self.assertTrue(repair.STAGE.endswith("-savereturn-validation"))

    def test_unknown_original_rejected_before_parent_construction(self):
        with patch.object(repair.previous, "build_candidate") as inherited:
            with self.assertRaises(ValueError):
                repair.build_candidate(b"unknown", repair.RESOLUTION)
            inherited.assert_not_called()

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_top_menu_return_at_both_load_addresses(self):
        for delta in (0, 0x12000000):
            for callback, pending, repaint in (
                (repair.SAVE_ACTION, 0xFFFFFFFF, True),
                (repair.SAVE_ACTION, 6, True),
                (repair.LOAD_ACTION, 0xFFFFFFFF, True),
                (repair.LOAD_ACTION, 0, False),
                (repair.LOAD_ACTION, 6, False),
                (0x409CC0, 0xFFFFFFFF, False),
                (None, 0xFFFFFFFF, False),
            ):
                with self.subTest(delta=hex(delta), callback=callback, pending=pending):
                    self._run_return(delta, callback, pending, repaint)

    def _run_return(self, delta, callback, pending, repaint):
        import unicorn as uc
        from unicorn import x86_const as x

        cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(0x400000 + delta, 0x250000)
        cpu.mem_map(0x800000, 0x2000)
        stack = 0x801000
        def put(address, value):
            cpu.mem_write(address, struct.pack("<I", value))

        def get(address):
            return struct.unpack("<I", cpu.mem_read(address, 4))[0]

        stop = repair.RESOURCE_CALL + 5 + delta
        primary = 0x51D4C0 + delta
        owner = 0x40AD40 + delta
        hook = 0x5199D8 + delta
        put(stack + 8, callback + delta if callback else 0)
        put(repair.PENDING_SLOT + delta, pending)
        put(primary + 0xCC, 1)
        put(hook, 0x4617A0 + delta)
        cpu.reg_write(x.UC_X86_REG_ESP, stack)
        # Execute the caller's real owner restoration immediately before the
        # redirected call, with the original relocated address operands.
        restore = b"\xb8" + struct.pack("<I", primary) + b"\x89\x0d" + struct.pack("<I", hook)
        cpu.mem_write(0x40EC51 + delta, restore)
        for va, _, replacement, _ in repair.coordinate_edits():
            cpu.mem_write(va + delta, replacement)
        # Retail Render_SetResourceHandle exchanges EDX with the handle at
        # EAX+0xcc and returns the previous value in EAX and EDX.
        native_restore = bytes.fromhex("5189d18b90cc0000008988cc00000089d059c3")
        cpu.mem_write(repair.castle.RESTORE_RESOURCE + delta, native_restore)
        cpu.mem_write(repair.panel.RECOMPOSE + delta, b"\xc3")
        registers = (x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                     x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP)
        initial = [123, 42, owner, 77, 9, 10, 11]
        for reg, value in zip(registers, initial):
            cpu.reg_write(reg, value)
        cpu.reg_write(x.UC_X86_REG_EFLAGS, 0x247)
        observed = []

        def watch(machine, pc, size, state):
            target = pc - delta
            if target == repair.castle.RESTORE_RESOURCE:
                self.assertEqual(get(hook), owner)
                self.assertEqual(get(primary + 0xCC), 1)
                observed.append("restore")
            elif target == repair.panel.RECOMPOSE:
                self.assertEqual(get(primary + 0xCC), 77)
                self.assertEqual(get(hook), owner)
                observed.append("recompose")
                for reg in registers:
                    machine.reg_write(reg, 0xBAD)
                machine.reg_write(x.UC_X86_REG_EFLAGS, 0x202)

        cpu.hook_add(uc.UC_HOOK_CODE, watch)
        cpu.emu_start(0x40EC51 + delta, stop, count=50)
        self.assertEqual(observed, ["restore", "recompose"] if repaint else ["restore"])
        self.assertEqual(get(primary + 0xCC), 77)
        self.assertEqual(get(repair.PENDING_SLOT + delta), pending)
        self.assertEqual(get(stack + 8), callback + delta if callback else 0)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), stack)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), stop)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EFLAGS), 0x247)
        self.assertEqual([cpu.reg_read(reg) for reg in registers], [1, 42, owner, 1, 9, 10, 11])


if __name__ == "__main__":
    unittest.main()
