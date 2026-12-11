"""Source-only x86 contract for the ordinary 1080p castle exit."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_natural_exit as patch


class NaturalCastleExit(unittest.TestCase):
    def test_patch_ownership(self):
        edits = patch.coordinate_edits()
        self.assertEqual(edits[0][:2], (0x41ED8E, bytes.fromhex("e8ad5cfeff")))
        self.assertEqual(edits[1][0], 0x62DD00)
        self.assertEqual(edits[1][1], bytes(112))
        self.assertEqual(patch.pe._sha(edits[1][2]),
                         "4478cc975fedc9b73e840330c4a430a06cb45ed33c04dbb60fd4e80d9b66c267")

    def run_exit(self, base, rejected):
        import unicorn as uc
        from unicorn import x86_const as x

        def relocate(va):
            return base + va - 0x400000

        machine = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        machine.mem_map(base, 0x250000)
        machine.mem_map(0x7000000, 0x2000)
        stack = 0x7001100
        def put(va, value):
            machine.mem_write(va, struct.pack("<I", value))

        def get(va):
            return struct.unpack("<I", machine.mem_read(va, 4))[0]

        for va, _, new, _ in patch.coordinate_edits():
            machine.mem_write(relocate(va), new)
        # Native 0x404a40 reads EAX and EDX, swaps the resource handle at
        # +0xcc and returns the original handle in EAX and EDX.
        original_set_resource = bytes.fromhex("5189d18b90cc0000008988cc00000089d059c3")
        machine.mem_write(relocate(patch.RESTORE_RESOURCE), original_set_resource)
        machine.mem_write(relocate(patch.RECOMPOSE), b"\xc3")
        primary = relocate(0x51D4C0)
        put(primary + 0xCC, 77)
        owner = relocate(patch.MAP_HOOK)
        put(relocate(patch.canvas.HOOK_OWNER), owner if rejected != "live hook" else owner + 1)
        for field in ("leave_status", "phase", "fault", "native", "owner_tid"):
            value = int(field == "leave_status")
            put(relocate(patch.STATE + patch.canvas.STATE[field]), value ^ int(rejected == field))
        regs = [x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP]
        start = [primary, owner + int(rejected == "saved hook"), 123, 99, 456, 789, 101]
        for reg, value in zip(regs, start):
            machine.reg_write(reg, value)
        machine.reg_write(x.UC_X86_REG_ESP, stack)
        machine.reg_write(x.UC_X86_REG_EFLAGS, 0x247)
        calls = []

        def watch(cpu, pc, size, unused):
            if pc == relocate(patch.RESTORE_RESOURCE):
                calls.append("resource")
            if pc == relocate(patch.RECOMPOSE):
                self.assertEqual(get(primary + 0xCC), 99)
                calls.append("frame and panel")
                for reg in regs:
                    cpu.reg_write(reg, 0x1234)
                cpu.reg_write(x.UC_X86_REG_EFLAGS, 0x202)

        machine.hook_add(uc.UC_HOOK_CODE, watch)
        machine.emu_start(relocate(patch.CALL_SITE), relocate(patch.CALL_SITE + 5), count=140)
        self.assertEqual(calls, ["resource"] if rejected else ["resource", "frame and panel"])
        self.assertEqual(get(primary + 0xCC), 99)
        self.assertEqual([machine.reg_read(reg) for reg in regs], [77, start[1], 123, 77, 456, 789, 101])
        self.assertEqual(machine.reg_read(x.UC_X86_REG_EFLAGS), 0x247)
        self.assertEqual(machine.reg_read(x.UC_X86_REG_ESP), stack)
        self.assertEqual(machine.reg_read(x.UC_X86_REG_EIP), relocate(patch.CALL_SITE + 5))

    @unittest.skipUnless(find_spec("unicorn"), "optional x86 Unicorn required")
    def test_native_and_rebased_return(self):
        for base in (0x400000, 0x12000000):
            for rejected in (None, "live hook", "saved hook", "leave_status", "phase", "fault", "native", "owner_tid"):
                with self.subTest(base=hex(base), rejected=rejected):
                    self.run_exit(base, rejected)


if __name__ == "__main__":
    unittest.main()
