"""Source-only checks for the 1080p map pointer successor and predecessor."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_camera as previous
from src.patcher import battle_hd_complete_map_pointer as pointer


class PointerRecipe(unittest.TestCase):
    def test_isolated_successor(self):
        self.assertEqual(pointer.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(pointer.STAGE, previous.STAGE.removesuffix("-validation") + "-pointer-validation")
        self.assertEqual(pointer.REVISION, "complete_hd_tactical_map_pointer_1080_v1")
        with patch.object(previous, "build_candidate") as build:
            with self.assertRaises(ValueError):
                pointer.build_candidate(b"unknown", "1920x1080")
            build.assert_not_called()
        with self.assertRaises(ValueError):
            pointer._install(bytes(2093056))
        with patch.object(pointer, "source_hashes", return_value={}):
            with patch.object(pointer.pe, "_identity"), self.assertRaisesRegex(ValueError, "authenticated map camera"):
                pointer.issue(b"", b"", {}, "")

    def test_exclusive_sites_and_predecessor_coverage(self):
        previous_bytes = {i for va, _, new, _ in previous.coordinate_edits() for i in range(va, va + len(new))}
        self.assertEqual(len(pointer.coordinate_edits()), 6)
        seen = set()
        for va, old, new, why in pointer.coordinate_edits():
            self.assertTrue(why)
            self.assertEqual(len(old), len(new))
            self.assertNotEqual(old, new)
            changed = set(range(va, va + len(new)))
            self.assertTrue(changed.isdisjoint(previous_bytes | seen))
            seen.update(changed)
        self.assertEqual({va for va, *_ in pointer.coordinate_edits()}, {0x62F430, 0x62F440, 0x410403, 0x410418, 0x41079A, 0x4107B3})
        self.assertLess(max(seen), 0x62F500)
        self.assertIn("src/patcher/complete_center_map_pointer.py", pointer.source_hashes())

    def test_move_endpoints_and_follow_checks_share_the_same_exclusive_limits(self):
        sites = {va: (old.hex(), new.hex()) for va, old, new, _ in pointer.coordinate_edits() if va < 0x420000}
        self.assertEqual(sites, {
            0x410403: ("8d4709", "8d471d"), 0x410418: ("8d7d07", "8d7d10"),
            0x41079A: ("83c309", "83c31d"), 0x4107B3: ("8d4707", "8d4710"),
        })


if __name__ == "__main__":
    unittest.main()
