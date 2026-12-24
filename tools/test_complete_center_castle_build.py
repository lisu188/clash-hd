"""Upgrade castle walls without a crash; show a new building and the money inside the window.

Every emitted step runs on its own. The routines they call are stubs: blending, copying
and the bar with the castle's name and goods.
"""

from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import test_complete_center_pages as former
from src.patcher import battle_hd_complete_castle_build as recipe
from src.patcher import complete_center_castle_build as castle
from src.patcher import patch_clash95_hd as early

base, pages, branch = former.base, former.pages, former.base.branch
CANVAS = 0x670000                 # Stands for the castle's own 640x480 picture.
LINES, LINE, HINTS = 3, 40, 28    # The castle menu has three lines of 40 bytes; three hints end each line.


def rows(*names):
    groups = dict(castle.castle_edits())
    return {va: (old, new) for name in names or groups for va, old, new, _purpose in groups[name]}


class Layout(unittest.TestCase):
    def test_stage_and_edits(self):
        self.assertTrue(recipe.STAGE.endswith("-haze-wall-validation"))
        self.assertLess(len(recipe.STAGE), 512)
        self.assertNotEqual(recipe.STAGE, recipe.parent.STAGE)
        self.assertNotEqual(recipe.parent.CANDIDATE_SHA256, recipe.CANDIDATE_SHA256)
        self.assertEqual([name for name, _rows in castle.castle_edits()], ["castle-steps", "menu-table", "new-building"])
        taken = set()
        for va, (old, _new) in former.rows().items():
            taken |= set(range(va, va + len(old)))
        for va, (old, new) in rows().items():
            with self.subTest(hex(va)):
                self.assertNotEqual(old, new)
                self.assertEqual(len(old), len(new))
                span = set(range(va, va + len(old)))
                self.assertFalse(taken & span)  # neither the former repair nor another row
                taken |= span
                if va >= pages.CODE:
                    self.assertEqual(old, bytes(len(old)))  # new code goes into free room only
                    self.assertLessEqual(va + len(new), castle.LIMIT)

    def test_the_menu_table_is_whole_again(self):
        self.assertEqual(castle.TABLE_END, castle.TABLE + 10 + LINES * LINE)
        start, code = castle.PANEL
        old, new = rows("menu-table")[start]
        self.assertEqual((old, new), (code, bytes(len(code))))
        for line in range(LINES):
            hints = castle.TABLE + 10 + LINE * line + HINTS
            touched = [at for at in range(hints, hints + 12) if start <= at < start + len(code)]
            self.assertEqual(len(touched), 10 if line == LINES - 1 else 0)  # only the last line was damaged

    def test_the_bytes_of_the_early_build_are_taken_back_exactly(self):
        written = {patch.offset: patch for patch in early.generate_patches(early.parse_resolution("1920x1080"))
                   if patch.group == "right-bottom-compose-proof"}
        for va, offset in ((castle.PANEL[0], 0x112080), (castle.PANEL_JUMP[0], 0x351A5)):
            with self.subTest(hex(va)):
                before, after = written[offset].old, written[offset].new
                old, new = rows("menu-table")[va]
                self.assertEqual((before, after), (new.ljust(len(before), b"\0"), old.ljust(len(after), b"\0")))

    def test_only_the_way_to_the_screen_moves(self):
        calls = rows("new-building")
        targets = {0x420CC1: (castle.BLEND, castle.STEP["fade-in"]), 0x420C29: (castle.COPY, pages.COPY),
                   0x420C4F: (castle.BAR, castle.STEP["money-bar"])}
        self.assertEqual(calls, {site: (branch(site, old), branch(site, new)) for site, (old, new) in targets.items()})
        self.assertNotIn(0x420C11, calls)  # the copy into the castle's own picture was right

    def test_unrecognized_inputs_rejected(self):
        with self.assertRaises(ValueError):
            recipe._install(b"unknown")
        for resolution in ("1920x1080", "1280x720"):
            with self.assertRaises(ValueError):
                recipe.build_candidate(b"unknown", resolution)


@unittest.skipUnless(base.uc, "Unicorn is required for 32-bit instruction execution")
class Steps(base.Emulated):
    REGISTERS = former.Steps.REGISTERS

    def machine(self, delta):
        vm = self.memory(delta)
        for va, (_old, new) in rows("castle-steps", "new-building").items():
            vm.mem_write(va + delta, new)
        return vm

    def look(self, vm, at):
        x86 = base.x86
        stack = struct.unpack("<7I", vm.mem_read(vm.reg_read(x86.UC_X86_REG_ESP), 28))
        return at, {name: vm.reg_read(getattr(x86, "UC_X86_REG_" + name)) for name in ("EAX", "EBX", "ECX", "EDX")}, stack

    def test_a_new_building_fades_in_inside_the_window(self):
        for delta in base.DELTAS:
            with self.subTest(hex(delta)):
                vm = self.machine(delta)
                vm.mem_write(self.STACK + 0x1000, struct.pack("<6I", 130, 634, 276, 409, 162, 77))
                stubs = {castle.BLEND: b"\xc2\x18\x00"}  # RET 0x18
                ((_at, seen, stack),) = self.run_to(vm, 0x420CC1, 0x420CC6, delta, stubs, self.REGISTERS, self.look)
                self.assertEqual(stack, (0x420CC6 + delta, 130, 634, 276, 409 + 640, 162 + 300, 77))
                self.assertEqual(seen, {name: self.REGISTERS[name] for name in seen})
                self.assertEqual(self.registers(vm), dict(self.REGISTERS, ESP=self.STACK + 0x1018))

    def test_the_money_goes_through_the_castles_picture(self):
        for delta in base.DELTAS:
            with self.subTest(hex(delta)):
                vm = self.machine(delta)
                word = lambda va: struct.unpack("<I", vm.mem_read(va + delta, 4))[0]
                vm.mem_write(pages.PICTURE + delta, base.dword(CANVAS + delta))
                vm.mem_write(pages.WORK + delta, base.dword(pages.SCREEN + delta))  # what the game has just chosen
                stubs = {castle.BAR: bytes.fromhex("31c0 c3"), castle.COPY: b"\xc2\x10\x00"}  # the bar spoils EAX
                look = lambda vm, at: (*self.look(vm, at), word(pages.WORK))
                bar, copy = self.run_to(vm, 0x420C4F, 0x420C54, delta, stubs, self.REGISTERS, look)
                self.assertEqual((bar[0], bar[3]), (castle.BAR, CANVAS + delta))  # drawn into the picture
                self.assertEqual((copy[0], copy[1]), (castle.COPY, dict(EAX=CANVAS + delta, EDX=0, EBX=5, ECX=5)))
                self.assertEqual(copy[2][1:5], (280, 64, 640 + 5, 300 + 5))
                self.assertEqual(word(pages.WORK), pages.SCREEN + delta)  # the screen stays the target
                self.assertEqual(self.registers(vm), dict(self.REGISTERS, ESP=self.STACK + 0x1000))


if __name__ == "__main__":
    unittest.main()
