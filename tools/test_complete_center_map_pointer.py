"""Synthetic x86 checks for selected-unit and movement cursor viewport selection."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import complete_center_map_pointer as pointer


SITE, CODE, LIMIT = 0x62F430, 0x62F440, 0x62F500
HD, FALLBACK = 0x62F421, 0x4E99C0
OWNER, SURFACE = 0x40AD40, 0x900040
BASES = (0, 0x12000000)
MAP_CURSORS = (
    0x5196A0, 0x5196C8, 0x5196F0, 0x519718, 0x519808, 0x519830, 0x519858,
    0x519880, 0x5198A8, 0x5198D0, 0x5198F8, 0x519920,
)


class PointerEditTests(unittest.TestCase):
    def test_only_battle_fallback_jump_and_reserved_padding(self):
        edits = {}
        for address, old, new, purpose in pointer.coordinate_edits():
            self.assertTrue(purpose)
            self.assertNotIn(address, edits)
            self.assertEqual(len(old), len(new))
            edits[address] = old, new
        self.assertEqual(set(edits), {SITE, CODE})
        before, jump = edits[SITE]
        self.assertEqual(before, bytes.fromhex("e98ba5ebff"))
        self.assertEqual(jump, b"\xe9" + struct.pack("<i", CODE - SITE - 5))
        padding, body = edits[CODE]
        self.assertGreater(len(body), 0)
        self.assertEqual(padding, bytes(len(body)))
        self.assertLessEqual(CODE + len(body), LIMIT)


@unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
class PointerViewportTests(unittest.TestCase):
    def test_ordinary_selected_movement_preview_and_wait_cursors(self):
        for delta in BASES:
            for cursor in MAP_CURSORS:
                with self.subTest(delta=hex(delta), cursor=hex(cursor)):
                    self.exercise(delta, cursor, HD)

    def test_other_metadata_uses_existing_switch(self):
        # Reject every aligned descriptor in the gap and both neighbors of
        # each exact cursor address, even when the map owner is active.
        others = (0, 0x519678, *range(0x519740, 0x519808, 40), 0x519948)
        neighbors = [address + shift for address in MAP_CURSORS for shift in (-1, 1)]
        for delta in BASES:
            for cursor in (*others, *neighbors):
                with self.subTest(delta=hex(delta), cursor=hex(cursor)):
                    self.exercise(delta, cursor, FALLBACK)

    def test_wrong_owner_modal_or_surface_retains_native_path(self):
        for delta in BASES:
            for context in (
                dict(owner=0), dict(owner=0x4617A0), dict(owner=0x42E8B0),
                dict(modal=1), dict(modal=0x100), dict(surface=0),
                dict(size=(640, 480)), dict(size=(1920, 480)), dict(size=(640, 1080)),
            ):
                with self.subTest(delta=hex(delta), context=context):
                    self.exercise(delta, 0x5196C8, FALLBACK, **context)

    def test_preferred_address_is_not_a_relocated_identity(self):
        delta = BASES[1]
        self.exercise(delta, 0x5196A0 - delta, FALLBACK)
        self.exercise(delta, 0x5196C8 - delta, FALLBACK)
        self.exercise(delta, 0x5196C8, FALLBACK, owner=OWNER - delta)

    def exercise(self, delta, cursor, expected, *, owner=OWNER, modal=0,
                 surface=SURFACE, size=(1920, 1080)):
        import unicorn as uc
        from unicorn import x86_const as x

        cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(0x400000 + delta, 0x240000)
        cpu.mem_map(0x800000, 0x2000)
        for address, _, code, _ in pointer.coordinate_edits():
            cpu.mem_write(address + delta, code)

        def relocate(address):
            return address + delta if address else 0

        for address, value in ((0x5199D8, relocate(owner)), (0x596000, modal), (0x5202E0, surface)):
            cpu.mem_write(address + delta, struct.pack("<I", value))
        cpu.mem_protect(0x400000 + delta, 0x240000, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        if surface:
            cpu.mem_map(0x900000, 0x1000)
            cpu.mem_write(surface, struct.pack("<HH", *size))
            cpu.mem_protect(0x900000, 0x1000, uc.UC_PROT_READ)

        sp = 0x801000
        cpu.mem_write(sp, b"sentinel")
        regs = (x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP, x.UC_X86_REG_ESP)
        before = (0x1111, 0x2222, 0x3333, relocate(cursor), 0x5555, 0x6666, 0x7777, sp)
        for reg, value in zip(regs, before):
            cpu.reg_write(reg, value)

        # Both continuations belong to the inherited viewport code. Stop
        # before either consumes a register or pushes the chosen height.
        def observe(cpu, pc, length, context):
            if pc in (HD + delta, FALLBACK + delta):
                cpu.emu_stop()

        cpu.hook_add(uc.UC_HOOK_CODE, observe)
        cpu.emu_start(SITE + delta, LIMIT + delta, count=256)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), expected + delta)
        self.assertEqual(tuple(cpu.reg_read(reg) for reg in regs), before)
        self.assertEqual(cpu.mem_read(sp, 8), b"sentinel")


if __name__ == "__main__":
    unittest.main()
