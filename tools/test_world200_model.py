"""Synthetic storage/geometry checks; no game assets or runtime are used."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.world200.model import WorldBuffers, WorldLayout, WorldView


class StorageTests(unittest.TestCase):
    def test_capacity_and_old_boundary_do_not_alias(self):
        layout = WorldLayout()
        self.assertEqual((layout.terrain_size, layout.occupancy_size, layout.traps_size,
                          layout.visibility_size), (560000, 80000, 40000, 25000))
        for width, height in ((200, 200), (128, 200), (200, 128), (101, 101)):
            layout = WorldLayout(width, height)
            indices = {layout.index(x, y) for y in range(height) for x in range(width)}
            self.assertEqual(len(indices), width * height)
            for index in (0, 99, 100, 127, 128, width * height - 1):
                self.assertEqual(layout.index(*layout.coordinates(index)), index)
        self.assertEqual(WorldLayout().coordinates(32768), (168, 163))
        self.assertEqual(WorldLayout().terrain_offset(199, 199), 559986)

    def test_every_visibility_bit_has_a_unique_owner(self):
        layout = WorldLayout()
        addresses = {layout.visibility_address(p, x, y)
                     for p in range(5) for x in range(200) for y in range(200)}
        self.assertEqual(len(addresses), 200000)
        self.assertEqual(layout.visibility_address(4, 199, 199), (24999, 128))

    def test_invalid_coordinates_and_mutable_storage_rejected(self):
        for width, height in ((True, 200), (201, 200), (200, 0), (100.0, 100)):
            with self.assertRaises(ValueError):
                WorldLayout(width, height)
        layout = WorldLayout(1, 1)
        world = WorldBuffers(layout, bytes(14), b"\xff\xff", b"\x00", bytes(5))
        for x, y in ((-1, 0), (0, -1), (200, 0), (0, 200), (True, 1)):
            with self.assertRaises(ValueError):
                WorldLayout().index(x, y)
        with self.assertRaises(ValueError):
            replace(world, terrain=bytearray(14))
        with self.assertRaises(ValueError):
            replace(world, occupancy=b"\xff")
        with self.assertRaises(ValueError):
            replace(world, traps=b"\x20")
        with self.assertRaises(ValueError):
            replace(world, visibility=b"\x02" + bytes(4))
        self.assertTrue(replace(world, visibility=b"\x01" + bytes(4)).visible(0, 0, 0))


class GeometryTests(unittest.TestCase):
    def test_minimap_is_one_pixel_per_tile_with_exclusive_edges(self):
        view = WorldView(WorldLayout())
        self.assertEqual(view.minimap_origin, (1674, 16))
        left, top, right, bottom = view.minimap_content
        self.assertEqual((right - left, bottom - top), (200, 200))
        for x, y in ((0, 0), (99, 100), (127, 128), (199, 199)):
            self.assertEqual(view.minimap_world(left + x, top + y), (x, y))
        for x, y in ((left - 1, top), (left, top - 1), (right, top), (left, bottom)):
            self.assertIsNone(view.minimap_world(x, y))

    def test_all_camera_corners_keep_outline_inside_minimap(self):
        view = WorldView(WorldLayout())
        self.assertEqual(view.max_scroll, (171, 184))
        self.assertEqual(view.camera_centered_on(0, 0), (0, 0))
        self.assertEqual(view.camera_centered_on(199, 199), (171, 184))
        for x in (0, 171):
            for y in (0, 184):
                current = replace(view, scroll_x=x, scroll_y=y)
                left, top, right, bottom = current.minimap_outline
                a, b, c, d = current.minimap_content
                self.assertTrue(a <= left < right <= c and b <= top < bottom <= d)
        self.assertEqual(replace(view, scroll_x=171, scroll_y=184).minimap_outline[2:],
                         view.minimap_content[2:])

    def test_legacy_geometry_still_rejects_larger_worlds(self):
        from src.patcher.framed_viewport import FramedViewport
        with self.assertRaises(ValueError):
            FramedViewport(1920, 1080).world_view(200, 200)
        with self.assertRaises(ValueError):
            WorldView(WorldLayout(), screen_width=1280, screen_height=720)


if __name__ == "__main__":
    unittest.main()
