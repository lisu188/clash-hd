"""Synthetic castle screens; no game, capture or display access."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from frame_image import Frame

import castle_ui_center_geometry as geometry


class CenteredNativeScreens(unittest.TestCase):
    # Expected origins independent of the geometry implementation.
    origins = {
        (800, 600): (80, 60), (1024, 768): (192, 144), (1280, 720): (320, 120),
        (1280, 960): (320, 240), (1366, 768): (363, 144), (1920, 1080): (640, 300),
        (2560, 1440): (960, 480), (3440, 1440): (1400, 480), (3840, 2160): (1600, 840),
    }

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.native_path = Path(scratch.name) / "native.png"
        self.frame_path = Path(scratch.name) / "canvas.png"
        self.native = Frame.solid((640, 480), (12, 27, 40))
        self.native.pixels[57:205, 31:301] = (31, 95, 4)
        self.native.save(self.native_path)

    def frame(self, size, offset=(0, 0)):
        screen = Frame.solid(size)
        x, y = self.origins[size]
        x, y = x + offset[0], y + offset[1]
        screen.pixels[y:y+480, x:x+640] = self.native.pixels
        return screen

    def compare(self, frame, selected=None):
        frame.save(self.frame_path)
        width, height = selected or frame.size
        return geometry.compare_native_screen(self.frame_path, self.native_path, f"{width}x{height}")

    def test_exact_native_placement_at_every_preset(self):
        for size, (x, y) in self.origins.items():
            with self.subTest(size=size):
                result = self.compare(self.frame(size))
                self.assertTrue(result["gate"]["passed"], result)
                self.assertEqual(result["center_rect_exclusive"], [x, y, x + 640, y + 480])
                self.assertEqual(result["center_pixel_mismatches"], 0)
                self.assertEqual(result["margin_pixel_mismatches"], dict.fromkeys(("left", "right", "top", "bottom"), 0))

    def test_sparse_corruption_in_each_margin_and_center_counts_pixels(self):
        screen = self.frame((3840, 2160))
        for pt in [(0, 0), (3839, 2159), (1599, 840), (2240, 1319), (1600, 840)]:
            screen.pixels[pt[1], pt[0]] = 255
        result = self.compare(screen)
        self.assertFalse(result["gate"]["passed"])
        self.assertEqual(result["center_pixel_mismatches"], 1)
        self.assertEqual(result["margin_pixel_mismatches"], dict.fromkeys(("left", "right", "top", "bottom"), 1))

    def test_one_pixel_shift_and_origin_echo_fail(self):
        result = self.compare(self.frame((1366, 768), (1, 0)))
        self.assertFalse(result["gate"]["passed"])
        self.assertGreater(result["center_pixel_mismatches"], 0)
        self.assertEqual(result["margin_pixel_mismatches"]["right"], 480)
        screen = self.frame((3840, 2160))
        screen.pixels[:480, :640] = self.native.pixels
        result = self.compare(screen)
        self.assertFalse(result["gate"]["passed"])
        self.assertEqual(result["margin_pixel_mismatches"]["top"], 640 * 480)

    def test_flat_reference_and_unobserved_transparent_pixels_do_not_pass(self):
        self.native = Frame.solid((640, 480))
        self.native.save(self.native_path)
        result = self.compare(self.frame((800, 600)))
        self.assertFalse(result["gate"]["checks"]["native_reference_has_variation"])
        self.assertFalse(result["gate"]["passed"])
        Frame.solid((640, 480), (0, 0, 0, 255)).save(self.native_path)
        screen = Frame.solid((800, 600), (0, 0, 0, 255))
        screen.pixels[0, 0] = 0
        with self.assertRaisesRegex(ValueError, "transparent"):
            self.compare(screen)

    def test_exact_palette_index_and_separate_rgb_surround(self):
        palette = [6, 5, 5, 6, 5, 5, 222, 30, 17] + [0] * (256 * 3 - 9)
        native = Frame.solid((640, 480), 2, palette=palette)
        native.pixels[8, 8] = 0
        native.save(self.native_path)
        screen = Frame.solid((1920, 1080), 0, palette=palette)
        screen.pixels[300:780, 640:1280] = native.pixels
        report = self.compare(screen)
        self.assertTrue(report["gate"]["passed"])
        self.assertEqual(report["expected_margin_rgb"], [6, 5, 5])
        literal = geometry.compare_native_screen(self.frame_path, self.native_path, "1920x1080", rgb_only=True)
        self.assertFalse(literal["gate"]["passed"])
        self.assertEqual(literal["pixel_comparison"], "decoded_rgb")
        self.assertEqual(sum(literal["margin_pixel_mismatches"].values()), 1920 * 1080 - 640 * 480)
        # Same RGB as the correct index at both points.
        screen.pixels[308, 648] = 1
        screen.pixels[1079, 1919] = 1
        actual = self.compare(screen)
        self.assertFalse(actual["gate"]["passed"])
        self.assertEqual(actual["center_pixel_mismatches"], 1)
        self.assertEqual(actual["margin_pixel_mismatches"]["bottom"], 1)
        palette[6] -= 1
        screen = Frame(screen.pixels, palette)
        with self.assertRaisesRegex(ValueError, "palettes differ"):
            self.compare(screen)

    def test_extent_selected_separately_and_native_extent_required(self):
        with self.assertRaisesRegex(ValueError, "1920x1080"):
            self.compare(self.frame((800, 600)), (1920, 1080))
        Frame.solid((639, 480)).save(self.native_path)
        with self.assertRaisesRegex(ValueError, "640x480"):
            self.compare(self.frame((800, 600)))
        with self.assertRaisesRegex(ValueError, "unknown matrix"):
            self.compare(self.frame((800, 600)), (801, 601))

    def test_cli_writes_exact_report_and_requires_matching_reference(self):
        self.frame((800, 600), (0, 1)).save(self.frame_path)
        report_path = self.frame_path.with_suffix(".json")
        command = [sys.executable, "-B", geometry.__file__, str(self.frame_path), "--require-centered",
                   "--resolution", "800x600", "--write-json", str(report_path)]
        missing = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(missing.returncode, 2)
        self.assertIn("supplied together", missing.stderr)
        run = subprocess.run(command + ["--native-reference", str(self.native_path)], capture_output=True, text=True)
        self.assertEqual(run.returncode, 2)
        report = json.loads(report_path.read_text(encoding="ascii"))
        self.assertEqual(report["margin_pixel_mismatches"]["bottom"], 640)


if __name__ == "__main__":
    unittest.main()
