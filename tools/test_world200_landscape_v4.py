"""Landscape v4: tile borders, balance and ways of generated 200x200 maps.

The checks need no game file. ``--parent <exe>`` adds a local comparison with
the movement cost function of the game, ``--report <n>`` prints the measured
shares and distances of the first n seeds instead of running the tests.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import hashlib
from heapq import heappop, heappush
import os
from pathlib import Path
import struct
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.world200 import generator, landscape
from src.world200 import landscape_v4 as scenery

PARENT = None
SEEDS = 100
SIDE = scenery.SIDE


def generate(seed):
    return generator.generate_world(seed, revision=scenery.REVISION)


def layers(world):
    return tuple(list(struct.unpack("<40000H", raw)) for raw in (world.terrain, world.overlay, world.roads))


def digest(world):
    return hashlib.sha256(world.to_map_bytes()).hexdigest()


def march(costs, start, goal):
    """Cheapest way between two castles in movement points and in steps.

    A diagonal step costs 23/16 of the entered cell, rounded down, as in the game.
    """
    def ring(place):
        return [y * SIDE + x for y in range(place[0]-1, place[0]+3) for x in range(place[1]-1, place[1]+3)
                if y in (place[0]-1, place[0]+2) or x in (place[1]-1, place[1]+2)]

    goals = set(ring(goal))
    heap = [(0, 0, i) for i in ring(start)]
    best = {i: 0 for _, _, i in heap}
    while heap:
        spent, steps, i = heappop(heap)
        if spent > best[i]:
            continue
        if i in goals:
            return spent, steps
        y, x = divmod(i, SIDE)
        for ny in range(max(0, y-1), min(SIDE, y+2)):
            for nx in range(max(0, x-1), min(SIDE, x+2)):
                k = ny * SIDE + nx
                if costs[k] and k != i:
                    total = spent + (costs[k] * 23 >> 4 if ny != y and nx != x else costs[k])
                    if total < best.get(k, 1 << 30):
                        best[k] = total
                        heappush(heap, (total, steps+1, k))
    return None


def kinds(tiles, roads):
    count = Counter()
    for tile, road in zip(tiles, roads):
        if road != scenery.EMPTY:
            kind = "bridge" if road in scenery.BRIDGE_LINKS else "road"
        elif tile in scenery.ROCK_TILES:
            kind = "rock"
        elif scenery.CORNERS[tile][0] == scenery.WATER:
            kind = "water"
        elif tile == 7 or 20 <= tile <= 31:
            kind = "swamp"
        elif 161 <= tile <= 185:
            kind = "hill"
        elif 45 <= tile <= 96:
            kind = "wood" if tile in scenery.WOOD_CORNERS else "tree"
        else:
            kind = "sand" if scenery.COSTS[tile] == 5 else "grass"
        count[kind] += 1
        count["treasure"] += tile in scenery.TREASURES and road == scenery.EMPTY
    return count


def measure(seed):
    """Generate one map; its own validation already runs inside."""
    begun = time.perf_counter()
    world = generate(seed)
    spent = time.perf_counter() - begun
    tiles, overlay, roads = layers(world)
    costs = scenery.movement(tiles, roads)
    start, enemy = ((b.row, b.column) for b in world.buildings)
    wide = scenery.ways(tiles, roads, start)
    land = {i for i, cost in enumerate(costs) if cost}
    near = {i + step for i in wide for step in (-SIDE-1, -SIDE, -SIDE+1, -1, 0, 1, SIDE-1, SIDE, SIDE+1)}
    dry = [0 if road in scenery.BRIDGE_LINKS else cost for cost, road in zip(costs, roads)]
    return dict(seed=seed, seconds=spent, start=start, kinds=kinds(tiles, roads), mirrored=costs == costs[::-1],
                there=march(costs, start, enemy), back=march(costs, enemy, start) if seed < 5 else None,
                dry=march(dry, start, enemy), nooks=len(land - near), land=len(land),
                near_site=min(march(costs, start, site)[0] for site in sorted(
                    world.castle_sites, key=lambda s: max(abs(s[0]-start[0]), abs(s[1]-start[1])))[:2]),
                overlay=len(set(overlay)))


def measure_all(count):
    with ProcessPoolExecutor(max_workers=min(6, os.cpu_count() or 1)) as pool:
        return list(pool.map(measure, range(count), chunksize=4))


class LandscapeV4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = generate(13)
        cls.layers = layers(cls.world)

    def test_older_layouts_are_unchanged(self):
        expected = {}
        for revision, digests in OLDER.items():
            for seed, value in digests.items():
                with self.subTest(revision=revision, seed=seed):
                    self.assertEqual(digest(generator.generate_world(seed, revision=revision)), value)
                expected[revision] = True
        self.assertEqual(set(expected), set(generator.REVISIONS) - {scenery.REVISION})

    def test_one_seed_gives_one_map(self):
        for seed, value in NEW.items():
            with self.subTest(seed=seed):
                self.assertEqual(digest(generate(seed)), value)
        self.assertEqual(self.world, generate(13))
        self.assertEqual(self.world.validation["generator_revision"], scenery.REVISION)
        records = self.world.to_world_buffers().terrain
        self.assertEqual([struct.unpack_from("<HHHII", records, 14 * i) for i in range(40000)],
                         [(*cell, 0, 0) for cell in zip(*self.layers)])

    def test_hundred_seeds(self):
        rows = measure_all(SEEDS)
        self.assertEqual([row["seed"] for row in rows], list(range(SEEDS)))
        for row in rows:
            with self.subTest(seed=row["seed"]):
                share = {kind: count / 400 for kind, count in row["kinds"].items()}
                self.assertTrue(row["mirrored"])
                self.assertEqual(row["kinds"]["bridge"], 12)
                for kind, low, high in LIMITS:
                    self.assertTrue(low <= share[kind] <= high, (kind, share[kind]))
                self.assertTrue(300 <= row["there"][0] <= 700, row["there"])
                self.assertLessEqual(row["dry"][0], 1400)
                self.assertLessEqual(row["near_site"], 200)
                # Notches between rocks are the only places without a wide way.
                self.assertLessEqual(row["nooks"], row["land"] // 100)
                if row["back"]:
                    self.assertEqual(row["there"][0], row["back"][0])
        self.assertLess(sorted(row["seconds"] for row in rows)[SEEDS // 2], 6)

    def test_cut_trees_of_the_former_layout_are_found(self):
        former = generator.generate_world(13, revision=landscape.REVISION)
        tiles, overlay, roads = layers(former)
        with self.assertRaisesRegex(ValueError, "two grounds|tree is cut"):
            scenery.borders(tiles, overlay, roads)
        # Without its shorelines the same map fails only because of its woods.
        plain = [tile if tile in scenery.WOOD_CORNERS else 0 for tile in tiles]
        with self.assertRaisesRegex(ValueError, "tree is cut"):
            scenery.borders(plain, overlay, roads)
        # The new woods pass alone, too.
        plain = [tile if tile in scenery.WOOD_CORNERS else 0 for tile in self.layers[0]]
        scenery.borders(plain, overlay, roads)

    def test_every_single_fault_is_found(self):
        terrain, overlay, roads = self.layers
        shores = [i for i, cover in enumerate(overlay) if cover in scenery.SHORE_CORNERS]
        bridge = next(i for i, road in enumerate(roads) if road in (878, 881))
        peak = next(i for i, cover in enumerate(overlay) if cover in scenery.PEAKS)
        faults = (
            ("shore", 1, shores[0], scenery.EMPTY, "two grounds"),
            ("other shore", 1, shores[0], 740, "two grounds"),
            ("wood", 0, terrain.index(49), 45, "tree is cut"),
            ("lone wood", 0, terrain.index(0, 300), 49, "tree is cut"),
            ("crown", 0, terrain.index(54), 49, "tree crown"),
            ("sand", 0, terrain.index(14), 9, "two grounds"),
            ("swamp", 0, terrain.index(21), 26, "two grounds"),
            ("hill", 0, terrain.index(165), 0, "two grounds"),
            ("rock side", 0, terrain.index(199), 201, "rock piece"),
            ("tall rock", 0, terrain.index(207), 187, "tall rock"),
            ("peak", 1, peak, scenery.EMPTY, "without its peak"),
            ("stray peak", 1, terrain.index(0, 300), 212, "without its rock"),
            ("road end", 2, roads.index(823), scenery.EMPTY, "road ends"),
            ("road turn", 2, roads.index(823), 824, "road ends"),
            ("bridge", 2, bridge, scenery.EMPTY, "bridge"),
            ("unknown", 0, 500, 32, "unadmitted"),
        )
        for name, layer, index, value, message in faults:
            with self.subTest(fault=name):
                changed = [list(part) for part in self.layers]
                self.assertNotEqual(changed[layer][index], value)
                changed[layer][index] = value
                with self.assertRaisesRegex(ValueError, message):
                    scenery.validate(*changed)

    def test_three_cell_corridor_stops_at_map_edges_and_a_missing_bridge(self):
        grass, water = (scenery.FULL[k] for k in (scenery.GRASS, scenery.WATER))
        tiles = [grass] * (3 * SIDE) + [water] * (scenery.CELLS - 3 * SIDE)
        roads = [scenery.EMPTY] * scenery.CELLS
        # The top row is the north side of the only passable corridor.
        tiles[7] = water
        roads[7] = next(iter(scenery.BRIDGE_LINKS))
        self.assertEqual(scenery.ways(tiles, roads, (3, 1)), set(range(SIDE + 1, 2 * SIDE - 1)))
        self.assertEqual(scenery.ways(tiles, roads, (3, 1), bridges=False), set(range(SIDE + 1, SIDE + 6)))

    def test_outer_rows_and_ownership_of_the_layers(self):
        terrain, overlay, roads = self.layers
        for index in (5, 39990):
            changed = list(terrain)
            changed[index] = 81
            with self.assertRaisesRegex(ValueError, "first and last row"):
                scenery.validate(changed, overlay, roads)
        # A passable detail for only one player is a legal border but no fair map.
        place = next(i for i, tile in enumerate(terrain) if tile == 0 and terrain[-1-i] == 0
                     and roads[i] == roads[-1-i] == scenery.EMPTY and overlay[i] == scenery.EMPTY and 2000 < i < 19000)
        changed = list(terrain)
        changed[place] = 81
        with self.assertRaisesRegex(ValueError, "not mirrored"):
            generator.validate_world(replace(self.world, terrain=struct.pack("<40000H", *changed)))
        with self.assertRaisesRegex(ValueError, "empty overlay"):
            generator.validate_world(replace(self.world, generator_revision=landscape.REVISION))

    def test_costs_of_the_game(self):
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
        offset = inspect_pe(parent).file_offset(tc.TYPE_DATA - 0x400000, 72)
        units = sorted({u for a in self.world.armies for u in a.units} | {0})
        cells = set(zip(*self.layers))
        for seed in (0, 1):
            cells |= set(zip(*layers(generate(seed))))
        base = tc.BASES[0]
        c = tc.WorldCPU(candidate, base)
        c.cpu.mem_write(tc.TYPE_DATA + c.delta, parent[offset:offset+72])
        differ = Counter()
        for unit in units:
            c.write(tc.ARMY + 6, "h", unit)
            c.call(0x413920, tc.PROFILE, tc.ARMY)
            for tile, cover, road in sorted(cells):
                c.write(tc.GD + tc.TERRAIN + (190*200+132)*14, "HHH", tile, cover, road)
                cost = c.call(0x413F50, tc.ARMY, tc.PROFILE, 190, 132)
                expected, = scenery.movement([tile], [road])
                self.assertEqual(bool(cost), bool(expected), (unit, tile, cover, road))
                if cost != expected:
                    differ[unit, expected, cost] += 1
        # Two kinds of units have ground of their own: one walks through woods
        # as over grass, the other one is faster on hills. All others agree.
        self.assertEqual(set(differ), {(15, 6, 4), (16, 8, 6)})


OLDER = {
    generator.GENERATOR_REVISION: {
        0: "f8a5f8256e27860ab59812f4f3b15a67196fea3254c2c90e0ea51aba606be593",
        13: "9dd66ed538ad10ce0e03c2df360986d811af488187e251f99848e9ccccc406ef",
        0xFFFFFFFF: "2bee6201d952f5d35d34cab8245c8407dcde14f768c5e391b3646cc654ef02f4",
    },
    landscape.REVISION: {
        0: "c7e18d4a394ca4ee1162100a9dd8d776991380466d01bf0aa995aba1a809ddb4",
        13: "abed3639f4c09b198ed74a4ee5a8110d4a7d6fbdbe18d830295de1f6abbbb7a5",
        0xFFFFFFFF: "1c87dff88b19e833b3c61436a3ebf4d6e59d6f231d1db601275988e96d34a4ee",
    },
}
NEW = {
    7: "77db3dffb72a159526f6cacad365cf9a994290b18a742ad8f081b25bc645c86b",
    13: "9c86e945bc90d052b0c5a0bd6ceb65fb82b737bd599c0260221a3dd00f9d1358",
    0xDEADBEEF: "7a3a2dc3886cabe1e9c0ffb025d2566b60e29515fd5e7eb4c1e56244dedb720b",
}
# Lowest and highest share of every kind in per cent of the map.
LIMITS = (("water", 4, 14), ("swamp", 2, 12), ("rock", 1, 6), ("hill", 0.5, 7), ("sand", 7, 20),
          ("wood", 7, 16), ("tree", 2, 9), ("road", 1, 5), ("grass", 38, 65))


def report(count):
    rows = measure_all(count)
    print("seed start seconds way(points/steps) dry-way first-site nooks " + " ".join(name for name, _, _ in LIMITS) + " treasure")
    for row in rows:
        share = [row["kinds"][name] / 400 for name, _, _ in LIMITS]
        print(row["seed"], "%d,%d" % row["start"], "%.2f" % row["seconds"], "%.0f/%d" % row["there"], "%.0f/%d" % row["dry"],
              "%.0f" % row["near_site"], row["nooks"], " ".join("%.1f" % value for value in share), row["kinds"]["treasure"])
    for name, pick in (("way", lambda r: r["there"][0]), ("dry", lambda r: r["dry"][0]), ("site", lambda r: r["near_site"]),
                       ("nooks", lambda r: r["nooks"]), ("seconds", lambda r: r["seconds"]),
                       ("treasure", lambda r: r["kinds"]["treasure"]),
                       *((kind, lambda r, kind=kind: r["kinds"][kind] / 400) for kind, _, _ in LIMITS)):
        values = sorted(map(pick, rows))
        print(f"{name}: lowest {values[0]:.1f} mean {sum(values)/len(values):.1f} highest {values[-1]:.1f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--parent", type=Path)
    parser.add_argument("--report", type=int)
    options, rest = parser.parse_known_args()
    PARENT = options.parent
    if options.report:
        report(options.report)
    else:
        unittest.main(argv=[sys.argv[0], *rest])
