#!/usr/bin/env python3
"""Artificial save layout and frame tests. No game files or captures."""

import struct
import unittest

from PIL import Image

import completehd_fog_audit as fog


class FogTests(unittest.TestCase):
    def setUp(self):
        self.save = bytearray(586414)
        struct.pack_into('<2I', self.save, 16 + 0x222E0, 100, 100)
        self.image = Image.new('RGB', (1920, 1080))
        for x, y in ((17, 7), (17, 8), (99, 99)):
            self.save[16 + 0x22331 + x*13 + y//8] |= 1 << (y % 8)
            l, t = 1681 + x*2, 23 + y*2
            self.image.paste('green', (l, t, l+2, t+2))
        self.save[16 + 0x22331 + 12] = 0xf0
        self.image.paste('green', (32+7*64, 16+5*64, 32+8*64, 16+7*64))
        self.image.paste('white', (1681, 23, 1881, 24))
        self.image.paste('gold', (1696, 1000, 1888, 1064))
        self.image.putpixel((400, 400), (1, 2, 3))

    def check_frame(self, camera=(10, 2), pointer=(400, 400)):
        return fog.audit(self.save, self.image, camera, pointer)

    def test_column_stride_bit_order_partial_byte_and_hud(self):
        self.image.putpixel((32+6*64, 16+5*64), (5, 6, 7))
        result, checked = self.check_frame()
        self.assertTrue(result['passed'], result)
        self.assertEqual(result['explored'], 3)
        self.assertEqual(checked, {(17, 7), (17, 8)})
        self.assertEqual(result['boundary_skipped'], 10)
        self.assertGreater(result['dark_checked'], 350)

    def test_clipped_terrain_and_shifted_camera_fail(self):
        self.assertFalse(self.check_frame(camera=(11, 2))[0]['passed'])
        self.image.paste('black', (32+7*64, 16+5*64, 32+8*64, 16+6*64))
        result, _ = self.check_frame()
        self.assertFalse(result['passed'])
        self.assertEqual(result['missing'], [(17, 7)])

    def test_far_pixel_leak_and_minimap_disagreement_are_independent(self):
        result, _ = self.check_frame(pointer=(500, 500))
        self.assertFalse(result['passed'])
        self.assertEqual(result['leaks'], [(15, 8)])
        self.assertEqual(result['minimap_mismatches'], 0)
        self.image.paste('green', (1681, 25, 1683, 27))
        result, _ = self.check_frame()
        self.assertFalse(result['passed'])
        self.assertEqual(result['leaks'], [])
        self.assertEqual(result['minimap_mismatches'], 1)

    def test_unsupported_save_camera_pointer_and_resolution_rejected(self):
        with self.assertRaises(ValueError):
            fog.explored(self.save[:-1])
        with self.assertRaises(ValueError):
            self.check_frame(camera=(72, 0))
        with self.assertRaises(ValueError):
            self.check_frame(pointer=(1700, 100))
        with self.assertRaises(ValueError):
            fog.audit(self.save, Image.new('RGB', (640, 480)), (0, 0), (100, 100))
        struct.pack_into('<I', self.save, 16 + 0x222E0, 50)
        with self.assertRaises(ValueError):
            fog.explored(self.save)


if __name__ == '__main__':
    unittest.main()
