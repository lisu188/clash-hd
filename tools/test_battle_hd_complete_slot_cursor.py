"""Source-only checks for the 1080p slot cursor successor and predecessor."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_turn as previous
from src.patcher import battle_hd_complete_slot_cursor as slots


class SlotCursorRecipe(unittest.TestCase):
    def test_isolated_successor(self):
        self.assertEqual(slots.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(slots.STAGE, previous.STAGE.removesuffix("-validation") + "-slotcursor-validation")
        self.assertEqual(slots.REVISION, "complete_hd_tactical_slot_cursor_1080_v1")
        with patch.object(previous, "build_candidate") as build:
            with self.assertRaises(ValueError):
                slots.build_candidate(b"unknown", "1920x1080")
            build.assert_not_called()
        with self.assertRaises(ValueError):
            slots._install(bytes(2093056))
        with patch.object(slots, "source_hashes", return_value={}):
            with patch.object(slots.pe, "_identity"), self.assertRaisesRegex(ValueError, "authenticated player turn"):
                slots.issue(b"", b"", {}, "")

    def test_exclusive_sites_and_predecessor_coverage(self):
        previous_bytes = {i for va, _, new, _ in previous.coordinate_edits() for i in range(va, va + len(new))}
        self.assertEqual(len(slots.coordinate_edits()), 3)
        seen = set()
        for va, old, new, why in slots.coordinate_edits():
            self.assertTrue(why)
            self.assertEqual(len(old), len(new))
            self.assertNotEqual(old, new)
            changed = set(range(va, va + len(new)))
            self.assertTrue(changed.isdisjoint(previous_bytes | seen))
            seen.update(changed)
        self.assertNotIn(0x409D1B, seen)  # successful Load returns here
        self.assertIn("src/patcher/complete_center_save_cursor.py", slots.source_hashes())


if __name__ == "__main__":
    unittest.main()
