"""Leave a Keep, and a castle, through the shared map repaint.

The emitted code runs. The map painter and the castle's next step are stubs.
"""

from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import test_complete_center_backdrop as fixtures
from src.patcher import battle_hd_complete_keep_return as recipe
from src.patcher import complete_center_keep_return as keep

click, controls = keep.click, keep.controls
bg = click.bg
uc, x86, dword, branch = fixtures.uc, fixtures.x86, fixtures.dword, controls._branch
DEFAULT_RENDERER, KEEP_RENDERER = 0x4617A0, 0x440BB0


def rows(edits, name):
    return dict(edits)[name]


class Layout(unittest.TestCase):
    def test_stage_and_edits(self):
        self.assertTrue(recipe.STAGE.endswith("-haze-keep-validation"))
        self.assertLess(len(recipe.STAGE), 512)
        self.assertNotIn(recipe.STAGE, (recipe.parent.STAGE, recipe.parent.parent.STAGE))
        self.assertNotEqual(recipe.parent.CANDIDATE_SHA256, recipe.CANDIDATE_SHA256)
        touched = set()
        for va, old, new, purpose in rows(keep.return_edits(), "keep-return"):
            self.assertTrue(old and purpose)
            self.assertNotEqual(old, new)
            self.assertEqual(len(old), len(new))
            span = set(range(va, va + len(old)))
            self.assertFalse(touched & span)
            touched |= span
        self.assertLessEqual(keep.TAIL + len(keep.subroutine()), click.LIMIT)

    def test_the_shared_part_is_the_castle_code_unchanged(self):
        former = click.map_return()
        self.assertEqual(former[-5:], branch(keep.TAIL, controls.CONTINUE, 0xE9))
        self.assertEqual(keep.TAIL + 5, click.CODE + len(former))
        tail = rows(keep.return_edits(), "keep-return")[0]
        self.assertEqual(tail[0], keep.TAIL)
        self.assertEqual(tail[1], former[-5:].ljust(len(tail[1]), b"\0"))

    def test_unrecognized_inputs_rejected(self):
        with self.assertRaises(ValueError):
            recipe._install(b"unknown")
        for resolution in ("1920x1080", "1280x720"):
            with self.assertRaises(ValueError):
                recipe.build_candidate(b"unknown", resolution)


@unittest.skipUnless(uc, "Unicorn is required for 32-bit instruction execution")
class LeaveBuilding(unittest.TestCase):
    STACK = 0x2000000

    def leave(self, site, renderer, delta, *, repaired=True):
        """Return every (stub, active renderer, EAX) between the exit's call and its return."""
        vm = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        vm.mem_map(bg.BASE + delta, 0x300000)
        vm.mem_map(self.STACK, 0x2000)
        vm.mem_write(controls.RESTORE + delta, branch(controls.RESTORE, controls.MAP_CODE))
        vm.mem_write(keep.LEAVE + delta, branch(keep.LEAVE, controls.REPAINT))
        layers = [rows(click.click_edits(), "map-return-row")]
        if repaired:
            layers.append(rows(keep.return_edits(), "keep-return"))
        for layer in layers:
            for va, old, new, _ in layer:
                self.assertEqual(bytes(vm.mem_read(va + delta, len(old))), old)
                vm.mem_write(va + delta, new)
        # The painter may use every caller-saved register.
        vm.mem_write(controls.REPAINT + delta, b"\xb8" + dword(5) + b"\xb9" + dword(6) + b"\xba" + dword(7) + b"\xc3")
        vm.mem_write(controls.CONTINUE + delta, b"\xc3")
        vm.mem_write(bg.RENDERER + delta, dword(renderer + delta))
        kept = dict(EBX=1, ESI=2, EDI=3, EBP=4)
        for name, value in dict(kept, EAX=1, ESP=self.STACK + 0x1000).items():
            vm.reg_write(getattr(x86, "UC_X86_REG_" + name), value)
        seen = []

        def observe(vm, address, _size, _):
            active, = struct.unpack("<I", vm.mem_read(bg.RENDERER + delta, 4))
            seen.append((address - delta, active - delta, vm.reg_read(x86.UC_X86_REG_EAX)))

        for va in (controls.REPAINT, controls.CONTINUE):
            vm.hook_add(uc.UC_HOOK_CODE, observe, begin=va + delta, end=va + delta)
        vm.emu_start(site + delta, site + 5 + delta, timeout=5_000_000)
        self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), site + 5 + delta)
        self.assertEqual(vm.reg_read(x86.UC_X86_REG_ESP), self.STACK + 0x1000)
        self.assertEqual({name: vm.reg_read(getattr(x86, "UC_X86_REG_" + name)) for name in kept}, kept)
        self.assertEqual(vm.mem_read(bg.RENDERER + delta, 4), dword(renderer + delta))
        return seen

    def test_the_former_call_painted_the_map_as_the_keep(self):
        self.assertEqual(self.leave(keep.LEAVE, KEEP_RENDERER, 0, repaired=False),
                         [(controls.REPAINT, KEEP_RENDERER, 1)])

    def test_a_keep_is_left_with_one_repaint_as_the_map(self):
        for delta in (0, 0x600000):
            with self.subTest(delta=hex(delta)):
                self.assertEqual(self.leave(keep.LEAVE, KEEP_RENDERER, delta),
                                 [(controls.REPAINT, bg.MAP_OWNER, 1)])

    def test_a_castle_is_left_as_before(self):
        for delta in (0, 0x600000):
            for renderer in (DEFAULT_RENDERER, bg.MAP_OWNER):
                with self.subTest(delta=hex(delta), renderer=hex(renderer)):
                    before = self.leave(controls.RESTORE, renderer, delta, repaired=False)
                    self.assertEqual(before, self.leave(controls.RESTORE, renderer, delta))
                    self.assertEqual([row[:2] for row in before],
                                     [(controls.REPAINT, bg.MAP_OWNER), (controls.CONTINUE, renderer)])


if __name__ == "__main__":
    unittest.main()
