#!/usr/bin/env python3
"""Artificial save layout and frame tests. No game files or captures."""

import struct
import unittest

from frame_image import Frame, crop

import completehd_fog_audit as fog


class FogTests(unittest.TestCase):
    def setUp(self):
        self.save = bytearray(586414)
        struct.pack_into('<2I', self.save, 16 + 0x222E0, 100, 100)
        self.image = Frame.solid((1920, 1080))
        for x, y in ((17, 7), (17, 8), (99, 99)):
            self.save[16 + 0x22331 + x*13 + y//8] |= 1 << (y % 8)
            l, t = 1681 + x*2, 23 + y*2
            crop(self.image.pixels, (l, t, l+2, t+2))[:] = (0, 128, 0)
        self.save[16 + 0x22331 + 12] = 0xf0
        crop(self.image.pixels, (32+7*64, 16+5*64, 32+8*64, 16+7*64))[:] = (0, 128, 0)
        crop(self.image.pixels, (1681, 23, 1881, 24))[:] = 255
        crop(self.image.pixels, (1696, 1000, 1888, 1064))[:] = (255, 215, 0)
        self.image.pixels[400, 400] = (1, 2, 3)

    def check_frame(self, camera=(10, 2), pointer=(400, 400)):
        return fog.audit(self.save, self.image, camera, pointer)

    def test_column_stride_bit_order_partial_byte_and_hud(self):
        self.image.pixels[16+5*64, 32+6*64] = (5, 6, 7)
        result, checked = self.check_frame()
        self.assertTrue(result['passed'], result)
        self.assertEqual(result['explored'], 3)
        self.assertEqual(checked, {(17, 7), (17, 8)})
        self.assertEqual(result['boundary_skipped'], 10)
        self.assertGreater(result['dark_checked'], 350)

    def test_clipped_terrain_and_shifted_camera_fail(self):
        self.assertFalse(self.check_frame(camera=(11, 2))[0]['passed'])
        crop(self.image.pixels, (32+7*64, 16+5*64, 32+8*64, 16+6*64))[:] = 0
        result, _ = self.check_frame()
        self.assertFalse(result['passed'])
        self.assertEqual(result['missing'], [(17, 7)])

    def test_far_pixel_leak_and_minimap_disagreement_are_independent(self):
        result, _ = self.check_frame(pointer=(500, 500))
        self.assertFalse(result['passed'])
        self.assertEqual(result['leaks'], [(15, 8)])
        self.assertEqual(result['minimap_mismatches'], 0)
        crop(self.image.pixels, (1681, 25, 1683, 27))[:] = (0, 128, 0)
        result, _ = self.check_frame()
        self.assertFalse(result['passed'])
        self.assertEqual(result['leaks'], [])
        self.assertEqual(result['minimap_mismatches'], 1)

    def test_bare_map_checks_the_entire_minimap_corner_and_pointer_area(self):
        image = Frame.solid((1920, 1080))
        crop(image.pixels, (1696, 1000, 1888, 1064))[:] = (255, 215, 0)
        result, checked = fog.audit_bare_map(self.save, image, (36, 24))
        self.assertTrue(result['passed'], result)
        self.assertNotIn('minimap_mismatches', result)
        self.assertEqual(checked, set())
        self.assertEqual(result['dark_checked'], 29 * 16 - 3)
        for pixel in ((400, 400), (1887, 16)):
            image.pixels[pixel[1], pixel[0]] = (1, 0, 0)
        result, _ = fog.audit_bare_map(self.save, image, (36, 24))
        self.assertFalse(result['passed'])
        self.assertEqual(result['leaks'], [(64, 24), (41, 30)])

    def test_original_ai_banner_and_live_camera(self):
        image = Frame.solid((640, 480))
        crop(image.pixels, (416, 400, 608, 464))[:] = (255, 215, 0)
        crop(image.pixels, (32, 16, 96, 144))[:] = (0, 128, 0)
        result, checked = fog.audit_bare_map(self.save, image, (17, 7))
        self.assertTrue(result['passed'], result)
        self.assertEqual(checked, {(17, 7), (17, 8)})
        self.assertEqual(result['dark_checked'] + result['boundary_skipped'], 9 * 7 - 5)
        self.assertFalse(fog.audit_bare_map(self.save, image, (15, 7))[0]['passed'])
        for camera in ((-1, 0), (92, 0), (0, 94)):
            with self.assertRaises(ValueError):
                fog.audit_bare_map(self.save, image, camera)
        with self.assertRaises(ValueError):
            fog.audit_bare_map(self.save, Frame.solid((800, 600)), (0, 0))

    def test_fractional_corner_checks_each_uncovered_pixel_and_the_exact_outline(self):
        image = Frame.solid((2050, 1082))
        # At camera zero the 1986 x 1050 terrain projects to 63 x 33 pixels
        # inside a one-pixel outline. Three of the four samples of (31,16)
        # are white. The remaining one must be black for this unexplored tile.
        for x, y in ((17, 7), (17, 8), (99, 99)):
            l, t = 1811 + x*2, 23 + y*2
            crop(image.pixels, (l, t, l+2, t+2))[:] = (0, 128, 0)
        crop(image.pixels, (32+17*64, 16+7*64, 32+18*64, 16+9*64))[:] = (0, 128, 0)
        image.pixels[[22, 56], 1810:1875] = 255
        image.pixels[22:57, [1810, 1874]] = 255

        def check():
            return fog.audit_framed(self.save, image, (0, 0), (400, 400))[0]

        result = check()
        self.assertTrue(result['passed'], result)
        self.assertEqual(result['minimum_samples'], 1)
        image.pixels[55, 1873] = (1, 0, 0)
        self.assertEqual(check()['minimap_mismatches'], 1)
        image.pixels[55, 1873] = 0
        image.pixels[56, 1874] = 0
        result = check()
        self.assertFalse(result['passed'])
        self.assertEqual(result['minimap_mismatches'], 0)
        self.assertEqual(result['outline_mismatches'], 1)
        with self.assertRaises(ValueError):
            fog.audit_framed(self.save, image, (70, 0), (400, 400))
        with self.assertRaises(ValueError):
            fog.audit_framed(self.save, image, (69, 84), (1811, 23))

    def test_unsupported_save_camera_pointer_and_resolution_rejected(self):
        with self.assertRaises(ValueError):
            fog.explored(self.save[:-1])
        with self.assertRaises(ValueError):
            self.check_frame(camera=(72, 0))
        with self.assertRaises(ValueError):
            self.check_frame(pointer=(1700, 100))
        with self.assertRaises(ValueError):
            fog.audit(self.save, Frame.solid((640, 480)), (0, 0), (100, 100))
        struct.pack_into('<I', self.save, 16 + 0x222E0, 50)
        with self.assertRaises(ValueError):
            fog.explored(self.save)


if __name__ == '__main__':
    unittest.main()
