"""Run the 1080p top menu copy sites against synthetic map and primary pixels."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_menu_backing as recipe
from src.patcher import complete_center_castle_menu as castle
from src.patcher import complete_center_menu as menu


class MapBackingTests(unittest.TestCase):
    def test_scope_and_parent_calls(self):
        self.assertEqual(recipe.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(recipe.STAGE, recipe.parent.STAGE.removesuffix("-validation") + "-menubacking-validation")
        self.assertIn("src/patcher/battle_hd_complete_menu_backing.py", recipe.source_hashes())
        self.assertEqual(menu.SHIFT, 644)
        inherited = {va: new for va, _, new, _ in menu.coordinate_edits()}
        changes = recipe.coordinate_edits()
        self.assertEqual({va for va, *_ in changes[:-1]}, {0x40E948, 0x40E3FE, 0x40EBD8})
        for va, old, new, purpose in changes[:-1]:
            self.assertEqual(old, inherited[va])
            self.assertEqual(new, b"\xe8" + struct.pack("<i", recipe.CODE - va - 5))
            self.assertTrue(purpose)
        code, old, new, _ = changes[-1]
        self.assertEqual(code, recipe.CODE)
        self.assertEqual(old, bytes(len(new)))
        self.assertLessEqual(menu.CODE + len(inherited[menu.CODE]), code)
        self.assertLessEqual(code + len(new), castle.CODE)
        self.assertFalse({va for va, *_ in changes} & {va for va, *_ in castle.coordinate_edits()})

    def test_identity_gates(self):
        with patch.object(recipe.parent, "build_candidate") as build, self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown", "1920x1080")
        build.assert_not_called()
        with self.assertRaises(ValueError):
            recipe._install(bytes(2093056))
        with patch.object(recipe.pe, "_identity"), self.assertRaisesRegex(ValueError, "map caption predecessor"):
            recipe.issue(b"", b"", {}, "")

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_live_map_preserved_through_close_and_dropdown(self):
        for delta in (0, 0x12000000):
            for fixed in (False, True):
                with self.subTest(delta=delta, fixed=fixed):
                    self.exercise(delta, fixed)

    def exercise(self, delta, fixed):
        import unicorn as uc
        from unicorn import x86_const as x

        cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(0x400000 + delta, 0x250000)
        cpu.mem_map(0x800000, 0x4000)
        stack, backing, scratch = 0x801000, 0x802000, 0x803000
        edits = menu.coordinate_edits() + castle.coordinate_edits()
        if fixed:
            edits += recipe.coordinate_edits()
        for va, _, data, _ in edits:
            cpu.mem_write(va + delta, data)
        cpu.mem_write(castle.MAP_SURFACE + delta, struct.pack("<I", backing))
        cpu.mem_write(castle.MENU_SURFACE + delta, struct.pack("<I", scratch))
        regs = (x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX,
                x.UC_X86_REG_EDX, x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP)

        def reach(site, source, dest, left, top, right, bottom, *, shift_y=0):
            values = (source, left, top, dest, 41, 58, 69)
            for reg, value in zip(regs, values):
                cpu.reg_write(reg, value)
            cpu.reg_write(x.UC_X86_REG_ESP, stack)
            cpu.reg_write(x.UC_X86_REG_EFLAGS, 0x247)
            cpu.mem_write(stack, struct.pack("<4I", right, bottom, left, top) + b"tail")
            cpu.emu_start(site + delta, 0x4024E0 + delta, count=64)
            self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), 0x4024E0 + delta)
            self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), stack - 4)
            self.assertEqual(cpu.reg_read(x.UC_X86_REG_EFLAGS), 0x247)
            actual = tuple(cpu.reg_read(reg) for reg in regs)
            self.assertEqual(actual[:1] + actual[2:], values[:1] + values[2:])
            frame = bytes(cpu.mem_read(stack - 4, 24))
            ret, end, lower, dx, dy, sentinel = struct.unpack("<5I4s", frame)
            self.assertEqual((ret, lower, dy, sentinel), (site + delta + 5, bottom, top + shift_y, b"tail"))
            self.assertEqual(end - actual[1], right - left)
            return actual[1], end, dx

        # Each line stands in for an independently repainted terrain row.
        # Only the middle of the visible map is explored. Returning to the
        # primary must restore that row without changing its backing in fog.
        row = bytes(644) + bytes((i % 251) + 1 for i in range(640)) + bytes(636)
        display, terrain = bytearray(row), bytearray(row)

        def copy(site, source, dest, rect):
            left, right, dx = reach(site, source, dest, *rect)
            data = (terrain if source else display)[left:right + 1]
            self.assertEqual(len(data), rect[2] - rect[0] + 1)
            target = terrain if dest else display
            target[dx:dx + len(data)] = data

        whole = (0, 0, 639, 399)
        copy(recipe.CAPTURE, 0, backing, whole)
        self.assertEqual(terrain[:640], bytes(640) if fixed else row[644:1284])
        self.assertEqual(terrain[640:], row[640:])

        display[644:1284] = bytes(640)
        copy(recipe.DROPDOWN, backing, 0, (122, 25, 252, 154))
        self.assertEqual(display[766:897], row[766:897])
        self.assertEqual(display[765], 0)
        self.assertEqual(display[897], 0)
        copy(recipe.RESTORE, backing, 0, whole)
        self.assertEqual(display, row)
        self.assertEqual(terrain == display, fixed)

        # Highlight reads originate in the 640-wide scratch buffer, while
        # castle uses that shared routine with the map as its work surface.
        for site in (0x40E725, 0x40E7EA):
            self.assertEqual(reach(site, scratch, 0, 122, 25, 252, 154), (122, 252, 766))
            cpu.mem_write(castle.MENU_SURFACE + delta, struct.pack("<I", backing))
            self.assertEqual(reach(site, backing, 0, 122, 25, 252, 154, shift_y=300), (122, 252, 762))
            cpu.mem_write(castle.MENU_SURFACE + delta, struct.pack("<I", scratch))


if __name__ == "__main__":
    unittest.main()
