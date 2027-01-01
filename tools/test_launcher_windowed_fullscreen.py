"""Physical-pixel display choices and session behavior without desktop access."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src/launcher")]
import presentation as display
import presets


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.main = display.Monitor("a", "Studio", 0, 0, 2560, 1440, True)
        self.left = display.Monitor("b", "Studio", -2563, -300, 2563, 1603)

    def test_same_model_reordered_automatic_and_reconnection(self):
        monitors = [self.left, self.main]
        for order in (monitors, monitors[::-1]):
            self.assertEqual(display.choose_monitor(order, "b").monitor, self.left)
            self.assertEqual(display.choose_monitor(order, "auto").monitor, self.main)
            self.assertEqual(display.choose_monitor(order, "auto", (-410, 0, 300, 580)).monitor, self.left)
            self.assertEqual(display.choose_monitor(order, "auto", (-120, 0, 590, 580)).monitor, self.main)
        for order in ([self.main], [self.main, self.left, replace(self.left, left=2560)]):
            fallback = display.choose_monitor(order, "b")
            self.assertTrue(fallback.temporary)
            self.assertEqual(fallback.monitor, self.main)
        self.assertFalse(display.choose_monitor(monitors, "b").temporary)
        with self.assertRaisesRegex(display.DisplayError, "monitor"):
            display.choose_monitor([], "auto")

    def test_full_monitor_and_odd_margins_use_physical_pixels(self):
        for size, panel, bounds in (
                ("1920x1080", (1920, 1080), (0, 0, 1920, 1080)),
                ("1920x1080", (2560, 1440), (320, 180, 2240, 1260)),
                ("1920x1080", (3840, 2160), (0, 0, 3840, 2160)),
                ("1280x720", (2560, 1600), (0, 80, 2560, 1520)),
                ("1918x1078", (3840, 2160), (2, 2, 3838, 2158)),
                ("800x600", (1920, 1080), (560, 240, 1360, 840))):
            with self.subTest(size=size, panel=panel):
                monitor = replace(self.main, width=panel[0], height=panel[1])
                self.assertEqual(monitor.picture(size), bounds)
        self.assertEqual(self.left.picture("1280x720"), (-2562, -219, -2, 1221))
        with self.assertRaisesRegex(display.DisplayError, "1920x1080"):
            replace(self.main, width=1366, height=768).picture("1920x1080")


class OfferTests(unittest.TestCase):
    def setUp(self):
        self.manifest = presets.load_manifest()
        self.monitor = display.Monitor("a", "Laptop", 0, 0, 1366, 768, True)

    def test_automatic_selects_largest_eligible_named_size_and_matching_stage(self):
        offer = display.compatible_size(self.monitor, self.manifest)
        self.assertEqual(offer.resolution, "1366x768")
        self.assertEqual((offer.profile, offer.stage), presets.hd_recipe("1366x768"))
        self.assertTrue(offer.experimental)
        self.assertIn("Complete HD", offer.describe("completehd"))
        self.assertIn("Modal Widgets", offer.describe("completehd"))
        self.assertIn("experimental", offer.describe("completehd").lower())
        classic = display.compatible_size(replace(self.monitor, width=800, height=600), self.manifest)
        self.assertEqual((classic.profile, classic.resolution, classic.experimental), ("classic", "800x600", False))
        self.assertIsNone(display.compatible_size(replace(self.monitor, height=599), self.manifest))

    def test_explicit_profile_or_stage_cannot_turn_into_automatic_hd(self):
        offer = display.compatible_size(self.monitor, self.manifest, profile="classic")
        self.assertEqual((offer.profile, offer.resolution), ("classic", "1366x768"))
        stage = presets.hd_recipe("1920x1080")[1]
        self.assertIsNone(display.compatible_size(self.monitor, self.manifest, profile="completehd", stage=stage))


if __name__ == "__main__":
    unittest.main()
