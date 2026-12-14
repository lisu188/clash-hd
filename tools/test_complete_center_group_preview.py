"""CPU tests for click-relative army previews, independent of the retail files."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_group_preview as recipe
from src.patcher import battle_hd_complete_focus as parent
from src.patcher import complete_center_group_preview as panel
from src.patcher import complete_center_map_focus as focus


class RecipeTests(unittest.TestCase):
    def test_isolated_stage_and_authentication(self):
        self.assertEqual(recipe.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(recipe.STAGE, parent.STAGE.removesuffix("-validation") + "-grouppreview-validation")
        self.assertEqual(recipe.REVISION, "complete_hd_tactical_group_preview_1080_v1")
        self.assertIn("src/patcher/complete_center_group_preview.py", recipe.source_hashes())
        with patch.object(parent, "build_candidate") as build, self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown", "1920x1080")
        build.assert_not_called()
        with self.assertRaises(ValueError):
            recipe._install(bytes(2093056))
        with patch.object(recipe, "source_hashes", return_value={}), patch.object(recipe.pe, "_identity"):
            with self.assertRaisesRegex(ValueError, "authenticated map focus"):
                recipe.issue(b"", b"", {}, "")

    def test_only_the_preview_render_and_hold_loop_change(self):
        edits = {va: (old, new) for va, old, new, purpose in recipe.coordinate_edits()}
        self.assertEqual(set(edits), {0x42355A, 0x4237D9, 0x423847, 0x631A10})
        self.assertEqual(edits[panel.PORTRAITS][0].hex(), "e97a461700")
        self.assertEqual(edits[panel.PRESENT][0].hex(), "e8224fffff")
        self.assertEqual(edits[panel.WAIT], (bytes.fromhex("e8d444feffe89f75feff"), b"\x90" * 10))
        self.assertFalse(any(edits[panel.CODE][0]))
        self.assertLessEqual(panel.CODE + len(edits[panel.CODE][1]), panel.LIMIT)
        for _, old, new, purpose in recipe.coordinate_edits():
            self.assertTrue(purpose)
            self.assertNotEqual(old, new)
            self.assertEqual(len(old), len(new))

    def test_shared_location_is_the_same_as_the_existing_unit_tooltip(self):
        start = focus.CODE + len(focus._focus())
        targets, _, code = focus._details(start)
        self.assertEqual(targets[focus.UNIT], start)
        self.assertEqual(code[12], 0xE8)
        self.assertEqual(start + 17 + struct.unpack_from("<i", code, 13)[0], panel.PLACE)
        self.assertLessEqual(start + len(code), panel.CODE)


@unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
class PreviewCPU(unittest.TestCase):
    GAME, SURFACE, STACK = 0x800000, 0x890000, 0x8B0000

    def machine(self, delta=0, count=4, mouse=(1019, 617), shift=0, visible=1):
        import unicorn as uc
        from unicorn import x86_const as x
        self.delta = delta
        self.regs = (x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                     x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP, x.UC_X86_REG_ESP, x.UC_X86_REG_EFLAGS)
        self.setup = (1, 0x1234, 0x3456, 1, panel.CURSOR + delta, 0, 39, self.STACK, 0x297)
        self.ip = x.UC_X86_REG_EIP
        self.cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        self.cpu.mem_map(0x400000 + delta, 0x240000)
        self.cpu.mem_map(self.GAME, 0xC0000)
        for va, _, code, _ in (*focus.coordinate_edits(), *recipe.coordinate_edits()):
            self.cpu.mem_write(va + delta, code)
        self.group = self.GAME + 0x23EE6 + 39 * 725
        self.values = {panel.GAME: self.GAME, panel.MAP: self.SURFACE, panel.PRIMARY: 0x04380780,
                       0x5199D8: 0x40AD40 + delta, 0x526994: 1, 0x511B58: 23, 0x514194: 39,
                       0x526FA0: self.group, panel.CURSOR + 0x38: visible,
                       focus.MOUSE_X: mouse[0] << shift, focus.MOUSE_Y: mouse[1] << shift,
                       focus.MOUSE_SHIFT: shift}
        for va, value in self.values.items():
            self.write(va, value)
        self.cpu.mem_write(self.SURFACE, struct.pack("<HH", 1920, 1080))
        self.cpu.mem_write(self.STACK, b"sentinel")
        self.calls = []
        self.moves = []

        def observe(cpu, address, size, data):
            target = address - delta
            if target not in (panel.COUNT, panel.COPY, 0x460EA0, 0x460F90):
                return
            self.calls.append(target)
            eax, ebx, ecx, edx, _, _, _, esp, _ = self.state()
            if target == panel.COUNT:
                self.assertEqual(eax, self.group)
                cpu.reg_write(self.regs[0], count)
            elif target == panel.COPY:
                self.assertEqual((eax, edx), (self.SURFACE, 0))
                x2, y2, dx, dy = struct.unpack("<4I", cpu.mem_read(esp + 4, 16))
                self.moves.append((ebx, ecx, x2, y2, dx, dy))
            else:
                self.assertEqual(eax, panel.CURSOR + delta)

        for addr in (panel.COUNT, panel.COPY, 0x460EA0, 0x460F90):
            self.cpu.mem_write(addr + delta, b"\xc2\x10\x00" if addr == panel.COPY else b"\xc3")
        self.cpu.hook_add(uc.UC_HOOK_CODE, observe)

    def state(self):
        return tuple(self.cpu.reg_read(reg) for reg in self.regs)

    def write(self, va, value):
        self.cpu.mem_write(va + self.delta, struct.pack("<I", value & 0xFFFFFFFF))

    def run_to(self, pc, end):
        for reg, val in zip(self.regs, self.setup):
            self.cpu.reg_write(reg, val)
        self.cpu.emu_start(pc + self.delta, end + self.delta, count=400)
        self.assertEqual(self.cpu.reg_read(self.ip), end + self.delta)
        self.assertEqual(self.state(), self.setup)
        self.assertEqual(self.cpu.mem_read(self.STACK, 8), b"sentinel")

    def test_only_the_temporary_call_uses_original_portrait_coordinates(self):
        for delta in (0, 0x100000):
            self.machine(delta)
            for caller in (0x4237D2, 0x42382B, 0x4087CD, 0):
                self.cpu.mem_write(self.STACK + 0x4C, struct.pack("<I", caller + delta))
                self.run_to(panel.PORTRAITS, panel.NATIVE if caller == 0x4237D2 else panel.SELECTED)
            self.run_to(panel.WAIT, panel.WAIT + 10)
            self.assertEqual(self.calls, [])

    def test_two_to_ten_units_follow_the_click_and_flip_clear_of_borders(self):
        for delta in (0, 0x100000):
            for count, mouse, shift, x, y in (
                (2, (0, 0), 0, 32, 16),
                (4, (1019, 617), 1, 1051, 633),
                (6, (1850, 300), 0, 1583, 316),
                (8, (500, 979), 2, 532, 897),
                (10, (1919, 1079), 0, 1500, 934),
            ):
                self.machine(delta, count, mouse, shift)
                self.run_to(panel.PRESENT, panel.PRESENT + 5)
                body = 38 * count + 4
                self.assertEqual(self.moves, [(29, 400, 28 + body, 465, x, y),
                                              (413, 400, 415, 465, x + body, y)])
                self.assertEqual(self.calls, [panel.COUNT, 0x460F90, panel.COPY, panel.COPY, 0x460EA0])
                for va, expected in self.values.items():
                    self.assertEqual(self.cpu.mem_read(va + delta, 4), struct.pack("<I", expected))

    def test_preserve_hidden_cursor_and_center_if_shift_is_invalid(self):
        self.machine(visible=0)
        self.write(focus.MOUSE_SHIFT, 32)
        self.run_to(panel.PRESENT, panel.PRESENT + 5)
        self.assertEqual(self.moves[0][-2:], ((1920 - 159) // 2, (1080 - 66) // 2))
        self.assertEqual(self.calls, [panel.COUNT, panel.COPY, panel.COPY])

    def test_invalid_or_unrelated_state_draws_nothing(self):
        for va, bad in ((0x5199D8, 0), (0x526994, 0), (panel.PRIMARY, 0), (panel.MAP, 0),
                        (panel.MAP, self.SURFACE + 4), (panel.MAP, self.SURFACE + 1),
                        (panel.GAME, 0), (0x514194, 500), (0x514194, -1), (0x526FA0, 0)):
            self.machine()
            self.write(va, bad)
            self.run_to(panel.PRESENT, panel.PRESENT + 5)
            self.assertEqual(self.calls, [])
        for count in (0, 1, 11):
            self.machine(count=count)
            self.run_to(panel.PRESENT, panel.PRESENT + 5)
            self.assertEqual(self.calls, [panel.COUNT])


if __name__ == "__main__":
    unittest.main()
