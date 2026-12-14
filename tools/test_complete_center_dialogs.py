"""Source and CPU checks for physical centering and contextual help."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import complete_center_dialogs as dialogs


class DialogPositions(unittest.TestCase):
    def setUp(self):
        self.edits = {va: (old, new) for va, old, new, _ in dialogs.coordinate_edits()}

    def test_scoped_translation(self):
        self.assertEqual(len(self.edits), 26)
        end = 0
        for va, old, new, reason in sorted(dialogs.coordinate_edits()):
            self.assertGreaterEqual(va, end, reason)
            end = va + len(old)
            self.assertEqual(len(old), len(new), reason)
            self.assertNotEqual(old, new, reason)
            if va == dialogs.CODE:
                self.assertEqual(old, bytes(len(old)))
                self.assertLessEqual(end, dialogs.LIMIT)
            elif va == 0x63244B:
                self.assertEqual((old, new), (b"\x74\x0e", b"\x90\x90"))
            elif old != dialogs.ALLOC_SIZE:
                self.assertEqual(old[:-4], new[:-4])
                before, after = (struct.unpack("<i", buf[-4:])[0] for buf in (old, new))
                self.assertEqual(after, {640: 1920, 480: 1080, 639: 1919, -639: -1919,
                                         479: 1079, -479: -1079}[before])

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_dialog_origins_and_stack(self):
        from unicorn import Uc, UC_ARCH_X86, UC_MODE_32
        from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EDI, UC_X86_REG_ESP, UC_X86_REG_EFLAGS)

        sp = 0x900800
        for shift in (0, 0x12000000):
            cpu = Uc(UC_ARCH_X86, UC_MODE_32)
            cpu.mem_map(0x900000, 0x1000)
            cpu.mem_map(0x446000 + shift, 0x2000)
            cpu.mem_map(0x630000 + shift, 0x1000)
            cpu.mem_write(dialogs.CODE + shift, self.edits[dialogs.CODE][1])
            for site, offset in ((0x446A53, 0xA8), (0x447054, 0xB0), (0x44741F, None)):
                old, call = self.edits[site]
                self.assertEqual(old, dialogs.ALLOC_SIZE)
                cpu.mem_write(site + shift, call)
                for height in (73, 84, 180, 341, 480):
                    before = bytes([0xCC]) * 256
                    cpu.mem_write(sp, before)
                    cpu.reg_write(UC_X86_REG_ESP, sp)
                    cpu.reg_write(UC_X86_REG_EAX, height)
                    cpu.reg_write(UC_X86_REG_EDI, 150)
                    cpu.reg_write(UC_X86_REG_EFLAGS, 0x246)
                    cpu.emu_start(site + shift, site + shift + 5, count=20)
                    expected = bytearray(before)
                    top = (1080 - height) // 2
                    if offset:
                        struct.pack_into("<I", expected, offset, top)
                    self.assertEqual(cpu.mem_read(sp, 256), expected)
                    self.assertEqual(cpu.reg_read(UC_X86_REG_EDI), 150 if offset else top)
                    self.assertEqual(cpu.reg_read(UC_X86_REG_EAX), 188)
                    self.assertEqual(cpu.reg_read(UC_X86_REG_ESP), sp)
                    self.assertEqual(cpu.reg_read(UC_X86_REG_EFLAGS), 0x246)


if __name__ == "__main__":
    unittest.main()
