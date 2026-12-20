"""Synthetic tactical casualty checks. No original files are needed."""

from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import completehd_tactical_loss as loss


class LossTests(unittest.TestCase):
    def setUp(self):
        self.sprite = {(0, 0): 11, (1, 0): 23, (63, 63): 0}
        self.after = bytes([11]) * (1920 * 1080)
        self.before = bytearray(self.after)
        self.before[656 * 1920 + 929] = 23
        self.before[719 * 1920 + 991] = 0

    def audit(self, *, sprite=None, tile=(14, 22), camera=(0, 12)):
        return loss.compare(bytes(self.before), self.after, self.sprite if sprite is None else sprite,
                            tile=tile, camera=camera)

    def test_exact_sprite_including_black_and_an_unchanged_opaque_pixel(self):
        self.assertEqual(self.audit(), dict(tile=[14, 22], camera=[0, 12], opaque_pixels=3,
            changed_pixels=2, unchanged_under_sprite=1, changed_bounds=[929, 656, 991, 719]))

    def test_every_pixel_must_match(self):
        for x, y in ((0, 0), (929, 656), (930, 656), (991, 719), (1790, 1024), (1919, 1079)):
            with self.subTest(position=(x, y)):
                offset = 1920 * y + x
                self.before[offset] ^= 1
                with self.assertRaises(ValueError):
                    self.audit()
                self.before[offset] ^= 1

    def test_unchanged_map_and_reversed_results_fail(self):
        with self.assertRaises(ValueError):
            loss.compare(self.after, bytes(self.before), self.sprite, tile=(14, 22), camera=(0, 12))
        self.after = bytes(self.before)
        with self.assertRaisesRegex(ValueError, "No visible"):
            self.audit()

    def test_invalid_inputs_and_projection_fail(self):
        for tile, camera in (((14, 22), (1, 12)), ((14, 22), (-1, 12)), ((25, 12), (0, 12)),
                             ((28, 27), (0, 12)), ((15, 11), (0, 12)), ((29, 22), (0, 12)),
                             ((14, 28), (0, 12)), ((100, 22), (0, 12)), ((14, 22), (False, 12)),
                             ((14, 22), (0, 85)), ((14,), (0, 12))):
            with self.subTest(tile=tile, camera=camera), self.assertRaises(ValueError):
                self.audit(tile=tile, camera=camera)
        self.before.pop()
        with self.assertRaisesRegex(ValueError, "packed"):
            self.audit()

    def test_off_tile_and_missing_pixels_fail(self):
        for sprite in ({}, {(0, -1): 7}, {(64, 0): 0}, {(1, 0): 23}, self.sprite | {(1, 0): 22}):
            with self.subTest(sprite=sprite), self.assertRaises(ValueError):
                self.audit(sprite=sprite)

    def test_invalid_palette_or_offset(self):
        for key, index in (((True, 1), 0), ((2, 1.0), 4), ((0, 0), False), ((1, 0), 256), ((0, 1), -1)):
            with self.subTest(key=key, index=index), self.assertRaises(ValueError):
                self.audit(sprite=self.sprite | {key: index})

    def test_matching_size_does_not_authorize_another_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            art, a, b = root / "archive", root / "a", root / "b"
            art.write_bytes(b"other")
            with self.assertRaisesRegex(ValueError, "different map"):
                loss.compare_files(a, a, art, tile=(14, 22), camera=(0, 12))
            with self.assertRaisesRegex(ValueError, "length"):
                loss.compare_files(a, b, art, tile=(14, 22), camera=(0, 12))
            with patch.object(loss, "NORMAL_BYTES", 5), self.assertRaisesRegex(ValueError, "Unknown"):
                loss.compare_files(a, b, art, tile=(14, 22), camera=(0, 12))

    def test_exact_input_files_and_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            art, a, b = root / "archive", root / "a", root / "b"
            art.write_bytes(b"local")
            a.write_bytes(self.before)
            b.write_bytes(self.after)
            with (patch.object(loss, "NORMAL_BYTES", 5),
                  patch.object(loss, "NORMAL_SHA256", sha256(b"local").hexdigest()),
                  patch.object(loss, "resource_member", return_value=b"test") as member,
                  patch.object(loss, "decode_sprite", return_value="sprite") as decode,
                  patch.object(loss, "sprite_pixels", return_value=self.sprite) as pixels):
                result = loss.compare_files(a, b, art, tile=(14, 22), camera=(0, 12))
                self.assertEqual(result, self.audit())
                member.assert_called_once_with(b"local", ("GFX", "UNITS_GO", "CAVL1.S32"))
                decode.assert_called_once_with(b"test", 0)
                pixels.assert_called_once_with("sprite", 0, 0)
                b.write_bytes(self.after[:-1])
                with self.assertRaisesRegex(ValueError, "length"):
                    loss.compare_files(a, b, art, tile=(14, 22), camera=(0, 12))


if __name__ == "__main__":
    unittest.main()
