"""Public checks for the Complete HD Options controls and top-menu return."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_save_return as dispatch
from src.patcher import complete_center_options as options


class CenterOptions(unittest.TestCase):
    def setUp(self):
        self.edits = {va: (old, new) for va, old, new, _ in options.coordinate_edits()}

    def test_scoped_edits_and_dispatch_preimage(self):
        self.assertEqual(len(options.coordinate_edits()), 16)
        end = 0
        for va, old, new, reason in sorted(options.coordinate_edits()):
            self.assertGreaterEqual(va, end, reason)
            self.assertEqual(len(old), len(new), reason)
            self.assertNotEqual(old, new, reason)
            end = va + len(old)
        previous = dispatch.emit()
        offset = 0x62DDA7 - dispatch.DISPATCH
        self.assertEqual(self.edits[0x62DDA7][0], previous[offset:offset + 6])
        self.assertEqual(dispatch.DISPATCH + len(previous), 0x62DDC2)
        self.assertEqual(self.edits[0x62DDC2][0], bytes(12))
        self.assertLessEqual(end, dispatch.castle.RX_END)

    def test_in_game_background_and_buttons(self):
        for va, opcode, source, target in ((0x4514D9, 0xBB, 132, 772), (0x4514DE, 0xB9, 82, 389)):
            before, after = self.edits[va]
            self.assertEqual(struct.unpack("<BI", before), (opcode, source))
            self.assertEqual(struct.unpack("<BI", after), (opcode, target))
        self.assertEqual((772 + 377 // 2, 389 + 303 // 2), (960, 540))
        positions = ((821, 540), (821, 572), (821, 604), (821, 636), (1052, 550), (1052, 524))
        for index, (x, y) in enumerate(positions):
            old, new = self.edits[0x519410 + 53 * index]
            self.assertEqual(struct.unpack("<2I", old), (x - 640, y - 307))
            self.assertEqual(struct.unpack("<2I", new), (x, y))

    def test_both_slider_tables_keep_full_travel_and_local_offsets(self):
        for base, dy, left, ys in (
            (0x518600, 300, 963, (440, 466, 492)),
            (0x519380, 307, 965, (434, 460, 486)),
        ):
            for index, top in enumerate(ys):
                old, new = self.edits[base + 36 * index]
                x0, x1, y = struct.unpack("<3I", old)
                self.assertEqual((x0, x1, y), (left - 640, left - 640 + 150, top - dy))
                start, end, row = struct.unpack("<3I", new)
                self.assertEqual((start, end, row), (left, left + 150, top))
                for value in (0, 128, 224, 256):
                    native = x0 + (x1 - x0) * value // 256
                    self.assertEqual(start + (end - start) * value // 256, native + 640)

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_only_options_save_and_canceled_load_repaint(self):
        for delta in (0, 0x12000000):
            for callback, pending, repaint in (
                (0x451340, -1, True), (0x451340, 6, True),
                (0x409CE0, -1, True), (0x409CE0, 0, True),
                (0x409D00, -1, True), (0x409D00, 0, False), (0x409D00, 6, False),
                (0x447610, -1, False), (0x409D30, -1, False), (0x409CC0, -1, False), (0, -1, False),
            ):
                with self.subTest(delta=delta, callback=hex(callback), pending=pending):
                    self._check_return(delta, callback, pending, repaint)

    def _check_return(self, delta, callback, pending, repaint):
        import unicorn as uc
        from unicorn import x86_const as x

        cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(0x400000 + delta, 0x250000)
        cpu.mem_map(0x800000, 0x2000)
        stack = 0x801000
        cpu.mem_write(stack + 8, struct.pack("<I", callback + delta if callback else 0))
        slot = struct.pack("<i", pending)
        cpu.mem_write(dispatch.PENDING_SLOT + delta, slot)
        for va, _, code, _ in dispatch.coordinate_edits() + options.coordinate_edits():
            cpu.mem_write(va + delta, code)

        # Stub the two external calls and let the repaint clobber registers
        # and flags. The inherited dispatch must preserve the restore result.
        restore, redraw = dispatch.castle.RESTORE_RESOURCE + delta, dispatch.panel.RECOMPOSE + delta
        cpu.mem_write(restore, b"\xc3")
        cpu.mem_write(redraw, b"\xc3")
        regs = (x.UC_X86_REG_EAX, x.UC_X86_REG_EDX, x.UC_X86_REG_EDI, x.UC_X86_REG_EFLAGS)
        events = []

        def observe(machine, pc, size, state):
            if pc in (restore, redraw):
                events.append(pc)
                values = (1, 2, 3, 0x247) if pc == restore else (4, 5, 6, 0x202)
                for reg, value in zip(regs, values):
                    machine.reg_write(reg, value)

        cpu.hook_add(uc.UC_HOOK_CODE, observe)
        cpu.reg_write(x.UC_X86_REG_ESP, stack)
        start = dispatch.RESOURCE_CALL + delta
        cpu.emu_start(start, start + 5, count=50)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), start + 5)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), stack)
        self.assertEqual(tuple(cpu.reg_read(reg) for reg in regs), (1, 2, 3, 0x247))
        self.assertEqual(events, [restore, redraw] if repaint else [restore])
        self.assertEqual(cpu.mem_read(dispatch.PENDING_SLOT + delta, 4), slot)


if __name__ == "__main__":
    unittest.main()
