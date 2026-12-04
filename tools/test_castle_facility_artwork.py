#!/usr/bin/env python3
import unittest

from castle_facility_artwork import Sprite, control_pixels, sprite_matches


class SpritePlacements(unittest.TestCase):
    def test_all_opaque_runs_must_match(self):
        sprite = Sprite(3, 2, (1, None, 2, 3, 4, 5))
        canvas = bytes([1, 0, 2, 8, 1, 9, 2, 3, 4, 5, 7, 3, 9, 5])
        self.assertEqual(sprite_matches(canvas, 7, 2, sprite),
                         [dict(origin=[0, 0], size=[3, 2], opaque_indices=5)])

    def test_row_wrap_and_all_transparent_do_not_match(self):
        canvas = bytes([9, 9, 1, 2, 3, 9])
        self.assertEqual(sprite_matches(canvas, 3, 2, Sprite(3, 1, (1, 2, 3))), [])
        self.assertEqual(sprite_matches(canvas, 3, 2, Sprite(2, 1, (None, None))), [])

    def test_multiple_matches_and_zero_palette_index(self):
        canvas = bytes([9, 0, 1, 9, 0, 1])
        matches = sprite_matches(canvas, 3, 2, Sprite(2, 1, (0, 1)))
        self.assertEqual([item["origin"] for item in matches], [[1, 0], [1, 1]])

    def test_control_uses_declared_anchor_offset_and_best_sprite_state(self):
        sprites = {1: Sprite(2, 1, (5, None)), 2: Sprite(2, 1, (7, 9))}
        controls = [dict(origin=[1, 1], sprite_indices=[1, 2])]
        canvas = bytes([0] * 10 + [7, 9])
        rows = control_pixels(canvas, 4, 3, (1, 1), controls, sprites)
        self.assertEqual(rows[0], dict(origin=[2, 2], closest=dict(index=2, mismatches=0, opaque_indices=2)))
        with self.assertRaisesRegex(ValueError, "outside"):
            control_pixels(canvas, 4, 3, (2, 1), controls, sprites)


if __name__ == "__main__":
    unittest.main()
