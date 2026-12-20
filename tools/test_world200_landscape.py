"""Landscape regression tests. --parent opts into local x86 terrain-cost checks."""
from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.world200 import generator, landscape

PARENT = None


def generate(seed):
    return generator.generate_world(seed, revision=landscape.REVISION)


class LandscapeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = generate(13)
        cls.tiles = struct.unpack("<40000H", cls.world.terrain)

    def test_seed_and_revision(self):
        old = generator.generate_world(13)
        self.assertEqual(hashlib.sha256(old.to_map_bytes()).hexdigest(),
                         "9dd66ed538ad10ce0e03c2df360986d811af488187e251f99848e9ccccc406ef")
        self.assertEqual(hashlib.sha256(self.world.to_map_bytes()).hexdigest(),
                         "abed3639f4c09b198ed74a4ee5a8110d4a7d6fbdbe18d830295de1f6abbbb7a5")
        self.assertEqual(self.world, generate(13))
        self.assertEqual((self.world.armies, self.world.buildings, self.world.castle_sites),
                         (old.armies, old.buildings, old.castle_sites))
        self.assertEqual(generator.generate_fac(old), generator.generate_fac(self.world))
        with self.assertRaisesRegex(ValueError, "revision"):
            generator.generate_world(13, revision="unknown")
        with self.assertRaisesRegex(ValueError, "unadmitted"):
            generator.validate_world(replace(self.world, generator_revision=generator.GENERATOR_REVISION))

    def test_coverage_and_cost_symmetry(self):
        for seed in (0, 13, 2390, 0xDEADBEEF, 0xFFFFFFFF):
            world = generate(seed)
            report = world.validation
            self.assertEqual(report["generator_revision"], landscape.REVISION)
            self.assertEqual(report["connected_land_cells"], 39992)
            tiles = struct.unpack("<40000H", world.terrain)
            self.assertTrue(landscape.LAND <= set(tiles))
            self.assertNotIn(7, tiles)
            def surface(tile):
                if tile in (4, 5, 6, 711, 712, 713, 714) or 8 <= tile <= 15:
                    return "sand"
                return "woods" if 45 <= tile <= 82 else "grass"
            costs = list(map(surface, tiles))
            self.assertEqual(costs, costs[::-1])
            for y, x in world.castle_sites:
                anchor = tiles[y * 200 + x]
                for dy in range(-1, 3):
                    for dx in range(-1, 3):
                        if dy in (-1, 2) or dx in (-1, 2):
                            self.assertEqual(tiles[(y+dy)*200+x+dx], 4 if anchor == 711 else 0)

    def test_invalid_joins_and_incomplete_tree(self):
        for old, new, error in ((4, 0, "sand boundary"), (49, 45, "woodland edge"),
                                (54, 49, "incomplete tree crown"), (0, 7, "unadmitted")):
            tiles = list(self.tiles)
            tiles[tiles.index(old)] = new
            with self.assertRaisesRegex(ValueError, error):
                generator.validate_world(replace(self.world, terrain=struct.pack("<40000H", *tiles)))

    def test_start_units_on_every_admitted_tile(self):
        if PARENT is None:
            self.skipTest("local parent not requested")
        from src.patcher.pe_extension import inspect_pe
        from src.world200 import native_costs
        from src.world200.patch_plan import PatchPlan
        from tools import test_world200_native_costs as tc

        parent = PARENT.read_bytes()
        plan = PatchPlan(parent)
        native_costs.install(plan)
        candidate = plan.build()
        # Undo the fixture's synthetic movement table for unit zero.
        offset = inspect_pe(parent).file_offset(tc.TYPE_DATA - 0x400000, 72)
        types = {u for a in self.world.armies for u in a.units}
        types.update(u for b in self.world.buildings for u in b.garrison)
        self.assertEqual(types, {0, 1, 5, 9, 15, 16, 17})
        for base in tc.BASES:
            c = tc.WorldCPU(candidate, base)
            c.cpu.mem_write(tc.TYPE_DATA + c.delta, parent[offset:offset+72])
            for unit in sorted(types):
                c.write(tc.ARMY + 6, "h", unit)
                c.call(0x413920, tc.PROFILE, tc.ARMY)
                for tile in sorted(landscape.LAND | set(range(707, 715)) | {7}):
                    c.write(tc.GD + tc.TERRAIN + (190*200+132)*14, "HHH", tile, 65535, 65535)
                    cost = c.call(0x413F50, tc.ARMY, tc.PROFILE, 190, 132)
                    expected = 4
                    if tile == 7:
                        expected = 0  # Impassable control, excluded from the generator.
                    elif 45 <= tile <= 82 and unit != 15:
                        expected = 6
                    elif 4 <= tile <= 15 or tile >= 711:
                        expected = 5
                    self.assertEqual(cost, expected, (base, unit, tile))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--parent", type=Path)
    options, rest = parser.parse_known_args()
    PARENT = options.parent
    unittest.main(argv=[sys.argv[0], *rest])
