"""Cover cursor composition inside the panel, in a margin, and crossing a panel edge."""
import unittest
from types import SimpleNamespace

from PIL import Image
import hd_peasants_primary_reference as reference


class PrimaryReferenceTests(unittest.TestCase):
    def setUp(self):
        self.before = Image.new("L", (640, 480), 7)
        self.mask = ((0, 0), (1, 0), (1, 1))

    def frame(self, width, height, pos):
        after = self.before.copy()
        expected = Image.new("L", (width, height))
        expected.paste(self.before, ((width-640)//2, (height-480)//2))
        for i, (x, y) in enumerate(self.mask):
            point = (pos[0]+x, pos[1]+y)
            after.putpixel(point, 11+i)
            expected.putpixel(point, 11+i)
        return after, expected

    def test_known_cursor_overlap_does_not_hide_unrelated_pixels(self):
        for size, pos, inside in (((1280,720), (320,166), 3), ((1280,720), (319,166), 2),
                                  ((3840,2160), (320,166), 0)):
            with self.subTest(size=size, pos=pos):
                after, expected = self.frame(*size, pos)
                def check():
                    return reference.compare(expected.tobytes(), *size, self.before.tobytes(), after.tobytes(),
                                             self.mask, pos)
                result = check()
                self.assertTrue(result["passed"])
                self.assertEqual(result["cursor_samples_inside_center"], inside)
                self.assertEqual(result["center_vs_original_before_cursor"]["different_indices"], inside)
                expected.putpixel((size[0]-1,size[1]-1), 1)
                result = check()
                self.assertFalse(result["passed"])
                self.assertEqual(result["margins_with_observed_cursor"]["bottom"]["different_indices"], 1)

    def test_rejects_unrelated_change_between_original_cursor_phases(self):
        pos = (320,166)
        after, expected = self.frame(1280,720,pos)
        after.putpixel((10,20),9)
        with self.assertRaisesRegex(ValueError, "outside the known cursor"):
            reference.compare(expected.tobytes(),1280,720,self.before.tobytes(),after.tobytes(),self.mask,pos)

    def test_requires_the_observed_color_even_inside_the_known_cursor(self):
        pos = (320,166)
        after, expected = self.frame(1280,720,pos)
        expected.putpixel(pos,99)
        result = reference.compare(expected.tobytes(),1280,720,self.before.tobytes(),after.tobytes(),self.mask,pos)
        self.assertFalse(result["passed"])
        self.assertEqual(result["center_with_observed_cursor"]["different_indices"],1)

    def test_rejects_truncated_pixels_and_odd_dimensions(self):
        for size in ((1281,720),(1280,720)):
            with self.assertRaises(ValueError):
                reference.compare(b"bad",*size,self.before.tobytes(),self.before.tobytes(),self.mask,(320,166))

    def test_cursor_phases_can_have_independently_observed_origins(self):
        retail, actual = (320, 166), (4, 166)
        after, _ = self.frame(1280, 720, retail)
        _, expected = self.frame(1280, 720, actual)
        result = reference.compare(expected.tobytes(), 1280, 720, self.before.tobytes(), after.tobytes(),
                                   self.mask, retail, actual)
        self.assertTrue(result["passed"])
        self.assertEqual(result["cursor_origin"], actual)
        self.assertEqual(result["retail_cursor_origin"], retail)

    def test_map_cursor_preserves_both_wrong_colors_and_stale_background(self):
        sprite = SimpleNamespace(width=2, height=2, pixels=(3, None, 2, None))
        copied, result = reference.map_cursor_background(bytes([3, 5, 9, 0]), bytes(4), (2, 2), (0, 0), sprite)
        self.assertEqual(copied, bytes([0, 5, 9, 0]))
        self.assertEqual(result["opaque_color_mismatches"], 1)
        self.assertEqual(result["transparent_background_mismatches"], 1)


if __name__ == "__main__":
    unittest.main()
