"""Source-only checks for the 1080p camera successor and predecessor."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_slot_cursor as previous
from src.patcher import battle_hd_complete_camera as camera


class CameraRecipe(unittest.TestCase):
    def test_isolated_successor(self):
        self.assertEqual(camera.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(camera.STAGE, previous.STAGE.removesuffix("-validation") + "-camera-validation")
        self.assertEqual(camera.REVISION, "complete_hd_tactical_camera_1080_v1")
        with patch.object(previous, "build_candidate") as build:
            with self.assertRaises(ValueError):
                camera.build_candidate(b"unknown", "1920x1080")
            build.assert_not_called()
        with self.assertRaises(ValueError):
            camera._install(bytes(2093056))
        with patch.object(camera, "source_hashes", return_value={}):
            with patch.object(camera.pe, "_identity"), self.assertRaisesRegex(ValueError, "authenticated slot cursor"):
                camera.issue(b"", b"", {}, "")

    def test_exclusive_sites_and_predecessor_coverage(self):
        previous_bytes = {i for va, _, new, _ in previous.coordinate_edits() for i in range(va, va + len(new))}
        self.assertEqual(len(camera.coordinate_edits()), 26)
        seen = set()
        for va, old, new, why in camera.coordinate_edits():
            self.assertTrue(why)
            self.assertEqual(len(old), len(new))
            self.assertNotEqual(old, new)
            changed = set(range(va, va + len(new)))
            self.assertTrue(changed.isdisjoint(previous_bytes | seen))
            seen.update(changed)
        self.assertEqual({va for va, *_ in camera.coordinate_edits() if not 0x40A600 <= va < 0x40A813},
                         {0x40B764, 0x40ABEB, 0x40AAB0, 0x444428, 0x631E00})
        self.assertNotIn(0x444461, seen)  # do not change the save writer
        self.assertNotIn(0x40B76A, seen)  # keep the startup allocation and clamp
        self.assertIn("src/patcher/complete_center_camera.py", camera.source_hashes())


if __name__ == "__main__":
    unittest.main()
