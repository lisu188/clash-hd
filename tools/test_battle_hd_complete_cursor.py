"""Source-only checks for the 1080p cursor recipe and its predecessor guards."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_polish as previous
from src.patcher import battle_hd_complete_cursor as cursor


class CursorRecipe(unittest.TestCase):
    def test_isolated_successor(self):
        self.assertEqual(cursor.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(cursor.STAGE, previous.STAGE.removesuffix("-validation") + "-cursor-validation")
        self.assertEqual(cursor.REVISION, "complete_hd_tactical_cursor_1080_v1")
        with patch.object(previous, "build_candidate") as build:
            with self.assertRaises(ValueError):
                cursor.build_candidate(b"unknown", "1920x1080")
            build.assert_not_called()
        with self.assertRaises(ValueError):
            cursor._install(bytes(2093056))
        with patch.object(cursor, "source_hashes", return_value={}):
            with patch.object(cursor.pe, "_identity"), self.assertRaisesRegex(ValueError, "authenticated overlay"):
                cursor.issue(b"", b"", {}, "")

    def test_disjoint_and_guarded(self):
        seen = set()
        end = 0
        edits = cursor.coordinate_edits()
        self.assertEqual(len(edits), 18)
        for va, old, new, purpose in sorted(edits):
            self.assertTrue(purpose)
            self.assertGreaterEqual(va, end, purpose)
            self.assertEqual(len(old), len(new), purpose)
            self.assertNotEqual(old, new, purpose)
            end = va + len(old)
            if va >= 0x62F700 and va < 0x632000:
                self.assertEqual(old, bytes(len(old)), purpose)
            seen.add(va)
        self.assertTrue({0x451640, 0x631000, 0x513D08, 0x514A88, 0x433868, 0x432BAF}.issubset(seen))


if __name__ == "__main__":
    unittest.main()
