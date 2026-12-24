"""Strike the lightning into the battlefield and put the ground behind it back.

The emitted step runs, and beside it the call that it replaces. The copy routine is a stub.
"""

from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import test_complete_center_map_menu as base
from src.patcher import battle_hd_complete_lightning as recipe
from src.patcher import complete_center_lightning as lightning

places, dword, x86 = base.places, base.dword, base.x86
CALL = 0x42C3D9


def rows():
    (name, edits), = lightning.lightning_edits()
    assert name == "battle-lightning"
    return {va: (old, new) for va, old, new, _purpose in edits}


def numbers(which):
    """The places in the old (0) or new (1) instructions."""
    value = {va: struct.unpack_from("<I", pair[which], 1)[0] for va, pair in rows().items()
             if va not in (CALL, lightning.CODE)}
    return dict(bolt=(value[0x42C34B], value[0x42C33E]), ground=(value[0x42C3C2], value[0x42C3BD]),
                behind=(value[0x42C3B8], value[0x42C39F]))


class Layout(unittest.TestCase):
    def test_stage_and_edits(self):
        self.assertTrue(recipe.STAGE.endswith("-haze-bolt-validation"))
        self.assertLess(len(recipe.STAGE), 512)
        self.assertNotEqual(recipe.STAGE, recipe.parent.STAGE)
        self.assertNotEqual(recipe.parent.CANDIDATE_SHA256, recipe.CANDIDATE_SHA256)
        taken = set()
        for edits in base.groups().values():
            for va, old, _new, _purpose in edits:
                taken |= set(range(va, va + len(old)))
        for va, (old, new) in rows().items():
            with self.subTest(hex(va)):
                self.assertNotEqual(old, new)
                self.assertEqual(len(old), len(new))
                span = set(range(va, va + len(old)))
                self.assertFalse(taken & span)  # neither a former repair nor another row
                taken |= span
        old, new = rows()[lightning.CODE]
        self.assertEqual(old, bytes(len(old)))  # new code goes into free room only
        self.assertLessEqual(lightning.CODE + len(new), places.LIMIT)

    def test_the_bolt_strikes_the_field_beside_the_message(self):
        width, height = lightning.SIZE
        left, top, right, bottom = lightning.FIELD
        self.assertEqual((right - left, bottom - top), (16 * 64, 7 * 64))
        self.assertEqual(numbers(0), dict(bolt=(100, 16), ground=(50, 16), behind=(200, 16)))
        new = numbers(1)
        x, y = new["bolt"]
        self.assertEqual((x, y), lightning.BOLT)
        self.assertTrue(left < x and x + width < lightning.MESSAGE_LEFT)
        self.assertTrue(top <= y and y + height <= bottom)
        # The game puts back what lies behind the bolt, both corners included, and nothing of the message.
        self.assertEqual(new["ground"], (x, y))
        self.assertEqual(new["behind"], (x, y))
        self.assertLess(new["behind"][0] + width, lightning.MESSAGE_LEFT)

    def test_unrecognized_inputs_rejected(self):
        with self.assertRaises(ValueError):
            recipe._install(b"unknown")
        for resolution in ("1920x1080", "1280x720"):
            with self.assertRaises(ValueError):
                recipe.build_candidate(b"unknown", resolution)


@unittest.skipUnless(base.uc, "Unicorn is required for 32-bit instruction execution")
class Step(base.Emulated):
    WORDS = (900, 800, 50, 16, 5, 6)  # right and lower edge, then the left and upper edge of the target

    def reach(self, delta, repaired):
        vm = self.memory(delta)
        old, new = rows()[CALL]
        vm.mem_write(CALL + delta, new if repaired else old)
        vm.mem_write(lightning.CODE + delta, rows()[lightning.CODE][1])
        vm.mem_write(self.STACK + 0x1000, b"".join(map(dword, self.WORDS)))

        def look(vm, at):
            esp = vm.reg_read(x86.UC_X86_REG_ESP)
            return at, self.registers(vm), struct.unpack("<7I", vm.mem_read(esp, 28))

        values = dict(EAX=0x11, EBX=0x22, ECX=0x33, EDX=0, ESI=0x55, EDI=0x66, EBP=0x77)
        (at, state, stack), = self.run_to(vm, CALL, CALL + 5, delta, {places.COPY: b"\xc3"}, values, look)
        self.assertEqual((at, stack[0]), (places.COPY, CALL + 5 + delta))
        return state, stack[1:]

    def test_the_step_changes_two_words_and_nothing_else(self):
        for delta in base.DELTAS:
            with self.subTest(hex(delta)):
                before, after = self.reach(delta, False), self.reach(delta, True)
                self.assertEqual(before[1], self.WORDS)
                self.assertEqual(after[1], (*self.WORDS[:2], *lightning.BOLT, *self.WORDS[4:]))
                self.assertEqual(after[0], before[0])


if __name__ == "__main__":
    unittest.main()
