"""The empty end of the unit table is empty again: the barracks offer only units that exist."""

from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import test_complete_center_castle_build as former
from src.patcher import battle_hd_complete_unit_table as recipe
from src.patcher import complete_center_unit_table as units
from src.patcher import patch_clash95_hd as early

DATA = 0x401E00       # Address minus file offset in the game's data section.
CODE = 0x400C00       # The same for its code.


def rows():
    return {va: (old, new) for _group, edits in units.table_edits() for va, old, new, _purpose in edits}


def early_patches():
    """What the early build for this size writes, by address."""
    out = {}
    for patch in early.generate_patches(early.parse_resolution("1920x1080")):
        if patch.group in ("castle-ui-centered-input", "right-bottom-compose-proof"):
            out[patch.offset + (DATA if patch.offset >= 0xEA200 else CODE)] = patch
    return out


def offered(records):
    """The list of the barracks: every record whose first field is not zero (0x4359B0)."""
    return [n for n in range(units.ROOM) if struct.unpack_from("<I", records, n * units.RECORD)[0]]


class UnitTable(unittest.TestCase):
    def test_stage_and_edits(self):
        self.assertTrue(recipe.STAGE.endswith("-haze-unit-validation"))
        self.assertLess(len(recipe.STAGE), 512)
        self.assertNotEqual(recipe.STAGE, recipe.parent.STAGE)
        self.assertNotEqual(recipe.CANDIDATE_SHA256, recipe.parent.CANDIDATE_SHA256)
        self.assertEqual([group for group, _rows in units.table_edits()], [units.RESTORED])
        taken = set()
        for va, (old, _new) in former.rows().items():
            taken |= set(range(va, va + len(old)))
        for va, (old, new) in rows().items():
            with self.subTest(hex(va)):
                self.assertEqual(len(old), len(new))
                self.assertNotEqual(old, new)
                span = set(range(va, va + len(old)))
                self.assertFalse(taken & span)  # neither the castle repair nor another row
                taken |= span

    def test_everything_the_early_build_wrote_into_the_table_is_cleared(self):
        written = {va: patch for va, patch in early_patches().items() if units.TABLE <= va < units.EMPTY[1]}
        self.assertEqual(len(written), 5)
        cleared = {at + i: byte for at, code, _what in units.LEFTOVERS for i, byte in enumerate(code)}
        for at, code, _what in units.LEFTOVERS:
            self.assertEqual(rows()[at], (code, bytes(len(code))))
        for va, patch in written.items():
            with self.subTest(hex(va)):
                self.assertEqual(patch.old, bytes(len(patch.old)))  # the original has zeros there
                self.assertEqual(list(patch.new), [cleared.pop(va + i, 0) for i in range(len(patch.new))])
        self.assertFalse(any(cleared.values()))  # and nothing else is touched

    def test_the_last_way_in_is_the_originals_again(self):
        va, old, new = units.STRIP_JUMP
        patch = early_patches()[va]
        self.assertEqual((patch.old, patch.new), (new, old))
        self.assertEqual(va + 5 + struct.unpack_from("<i", old, 1)[0], units.LEFTOVERS[-1][0])

    def test_the_barracks_offer_no_unit_without_a_record(self):
        table = bytearray(units.ROOM * units.RECORD)
        for kind in range(units.KINDS):
            struct.pack_into("<I", table, kind * units.RECORD, 0x4ED000 + kind)
        self.assertEqual(offered(table), list(range(units.KINDS)))
        for va, (old, _new) in rows().items():
            if va >= units.EMPTY[0]:
                table[va - units.TABLE:va - units.TABLE + len(old)] = old
        self.assertGreater(max(offered(table)), units.KINDS)  # what the earlier builds did
        for va, (_old, new) in rows().items():
            if va >= units.EMPTY[0]:
                table[va - units.TABLE:va - units.TABLE + len(new)] = new
        self.assertEqual(offered(table), list(range(units.KINDS)))

    def test_the_strip_lay_beside_the_castle_picture(self):
        code = units.LEFTOVERS[-1][1]
        top, left = (struct.unpack_from("<I", code, at + 1)[0] for at in (6, 11))
        self.assertEqual((code[6], code[11]), (0x68, 0x68))
        self.assertTrue(left >= 640 and top >= 480)  # so nothing is lost with it


if __name__ == "__main__":
    unittest.main()