"""Source and CPU checks for the non-playable bottom strip in Complete HD."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_map_pointer as parent
from src.patcher import battle_hd_complete_south as recipe
from src.patcher import complete_center_south as south


class RecipeTests(unittest.TestCase):
    def test_isolated_stage_and_authentication(self):
        self.assertEqual(recipe.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(recipe.STAGE, parent.STAGE.removesuffix("-validation") + "-south-validation")
        self.assertEqual(recipe.REVISION, "complete_hd_tactical_south_frame_1080_v1")
        self.assertIn("src/patcher/complete_center_south.py", recipe.source_hashes())
        with patch.object(parent, "build_candidate") as build, self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown", "1920x1080")
        build.assert_not_called()
        with self.assertRaises(ValueError):
            recipe._install(bytes(2093056))
        with patch.object(recipe, "source_hashes", return_value={}), patch.object(recipe.pe, "_identity"):
            with self.assertRaisesRegex(ValueError, "authenticated map pointer"):
                recipe.issue(b"", b"", {}, "")

    def test_only_pre_panel_call_and_unused_code(self):
        self.assertEqual(recipe.coordinate_edits(), south.coordinate_edits())
        hook, body = recipe.coordinate_edits()
        self.assertEqual(hook[:2], (0x5637D3, bytes.fromhex("e8edfbffff")))
        self.assertEqual(hook[2], struct.pack("<Bi", 0xE8, 0x62F900 - 0x5637D8))
        self.assertEqual(body[0], 0x62F900)
        self.assertEqual(body[1], bytes(len(body[2])))
        self.assertLessEqual(body[0] + len(body[2]), 0x62FB00)
        self.assertEqual(body[2][:5], struct.pack("<Bi", 0xE8, 0x5633C5 - 0x62F905))
        for _, old, new, purpose in (hook, body):
            self.assertTrue(purpose)
            self.assertNotEqual(old, new)
            self.assertEqual(len(old), len(new))


@unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
class SouthernFrameTests(unittest.TestCase):
    def test_entire_surface_and_registers(self):
        for delta in (0, 0x12000000):
            for state in ((29, 16, 0, 0), (50, 50, 21, 34), (100, 100, 0, 84)):
                with self.subTest(delta=delta, state=state):
                    self.exercise(delta, state, draw=True, flags=0x646 if delta else 0x202)

    def test_inland_small_invalid_and_off_map_are_unchanged(self):
        for state in (
            (50, 50, 21, 33), (50, 50, 21, 35), (50, 50, 22, 34),
            (50, 50, -1, 34), (50, 50, 0, -1), (28, 16, 0, 0),
            (29, 15, 0, -1), (101, 100, 0, 84), (100, 101, 0, 85),
            (0, 0, 0, 0), (-1, 50, 0, 34), (50, -1, 0, -17),
        ):
            with self.subTest(state=state):
                self.exercise(0, state, draw=False)

    def test_rejected_guard_never_reads_world_or_surface(self):
        for result in (0, 2, -1):
            self.exercise(0x12000000, None, draw=False, guard=result)

    def exercise(self, delta, state, *, draw, guard=1, flags=0x202):
        import unicorn as uc
        from unicorn import x86_const as x

        cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(0x400000 + delta, 0x240000)
        cpu.mem_map(0x800000, 0x2000)
        for address, _, code, _ in recipe.coordinate_edits():
            cpu.mem_write(address + delta, code)

        # The existing guard is modeled by its return value. An actual CALL
        # through the patched site must reach it before accessing any pointer.
        cpu.mem_write(0x5633C5 + delta, struct.pack("<BiB", 0xB8, guard, 0xC3))
        game, surface, pixels = 0x900000, 0x930000, 0xA00000
        if state is not None:
            cpu.mem_map(game, 0x31000)
            cpu.mem_write(0x5202E0 + delta, struct.pack("<II", surface, game))
            cpu.mem_write(game + 0x222E0, struct.pack("<4i", *state))
            cpu.mem_write(surface, struct.pack("<HHI", 1920, 1080, pixels))
            cpu.mem_protect(game, 0x31000, uc.UC_PROT_READ)
            size = 1920 * 1080
            before = bytearray((bytes(range(251)) * (size // 251 + 1))[:size])
            cpu.mem_map(pixels, (size + 4095) & ~4095)
            cpu.mem_write(pixels, bytes(before))
            if not draw:
                cpu.mem_protect(pixels, (size + 4095) & ~4095, uc.UC_PROT_READ)
        cpu.mem_protect(0x400000 + delta, 0x240000, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        regs = (x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP, x.UC_X86_REG_ESP,
                x.UC_X86_REG_EFLAGS)
        values = (0x1111, 0x2222, 0x3333, 0x4444, 0x5555, 0x6666, 0x7777, 0x801000, flags)
        cpu.mem_write(0x801000, b"sentinel")
        for reg, value in zip(regs, values):
            cpu.reg_write(reg, value)
        cpu.emu_start(0x5637D3 + delta, 0x5637D8 + delta, count=65000)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), 0x5637D8 + delta)
        self.assertEqual(tuple(cpu.reg_read(reg) for reg in regs), (guard & 0xFFFFFFFF, *values[1:]))
        self.assertEqual(cpu.mem_read(0x801000, 8), b"sentinel")
        if state is not None:
            expected = before.copy()
            if draw:
                for y in range(24):
                    strip = before[32 * 1920 + 1888 + y:448 * 1920 + 1888 + y:1920]
                    row = (1040 + y) * 1920
                    expected[row + 32:row + 1696] = 4 * strip
            self.assertTrue(cpu.mem_read(pixels, size) == expected, "surface differs from the pixel oracle")


if __name__ == "__main__":
    unittest.main()
