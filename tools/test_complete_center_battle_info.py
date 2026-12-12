"""Check position, original targets and stack ownership for tactical inspection."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import complete_center_battle_info as details


class BattleDetailsTests(unittest.TestCase):
    def test_scoped_calls_and_empty_padding(self):
        *calls, (base, old, code, _) = details.coordinate_edits()
        self.assertEqual([(site, pre.hex()) for site, pre, _, _ in calls], [
            (0x42CC12, "e879dafeff"), (0x42CDBB, "e8d0d8feff"), (0x42CD1F, "e81c4c0000"),
        ])
        self.assertEqual(base, 0x62FB00)
        self.assertEqual(old, bytes(len(code)))
        self.assertLessEqual(base + len(code), 0x62FC00)
        for site, pre, post, _ in calls:
            self.assertEqual(len(pre), len(post))
            self.assertEqual(post[0], 0xE8)
            offset = site + 5 + struct.unpack("<i", post[1:])[0] - base
            self.assertGreaterEqual(offset, 0)
            self.assertLess(offset, len(code))

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_native_inspection_arguments_and_returns(self):
        import unicorn as uc
        from unicorn import x86_const as x

        for delta in (0, 0x12000000):
            cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
            cpu.mem_map(0x400000 + delta, 0x240000)
            cpu.mem_map(0x800000, 0x2000)
            for site, _, code, _ in details.coordinate_edits():
                cpu.mem_write(site + delta, code)
            regs = (x.UC_X86_REG_EAX, x.UC_X86_REG_EDX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX,
                    x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP)
            sp = 0x801000
            for site, target, origin, identity, cleanup in (
                (0x42CC12, 0x41A690, (859, 482), (0x803000, 0), 4),
                (0x42CDBB, 0x41A690, (859, 482), (0x80301F, 0), 4),
                (0x42CD1F, 0x431940, (866, 502), (13, 6), 0),
            ):
                with self.subTest(site=hex(site), delta=hex(delta)):
                    cpu.mem_write(sp, struct.pack("<II", 0, 0x1234ABCD))
                    cpu.reg_write(x.UC_X86_REG_ESP, sp)
                    cpu.reg_write(x.UC_X86_REG_EFLAGS, 0x246)
                    saved = (*identity, 13, 6, 12)
                    for reg, value in zip(regs, (100, 100, *saved)):
                        cpu.reg_write(reg, value)
                    pc = target + delta
                    after = site + delta + 5
                    # Model only the original handler's return convention.
                    cpu.mem_write(pc, bytes.fromhex("c20400" if cleanup else "c3"))
                    cpu.emu_start(site + delta, 0, count=4)
                    self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), pc)
                    self.assertEqual(tuple(cpu.reg_read(reg) for reg in regs), (*origin, *saved))
                    self.assertEqual(cpu.reg_read(x.UC_X86_REG_EFLAGS), 0x246)
                    self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), sp - 4)
                    self.assertEqual(cpu.mem_read(sp - 4, 12), struct.pack("<III", after, 0, 0x1234ABCD))
                    cpu.emu_start(pc, 0, count=1)
                    self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), after)
                    self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), sp + cleanup)


if __name__ == "__main__":
    unittest.main()
