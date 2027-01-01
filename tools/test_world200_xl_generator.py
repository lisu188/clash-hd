"""Frozen XL maps, five-seat opening contracts and optional native cost checks."""
from __future__ import annotations

import argparse
from collections import deque
from dataclasses import replace
import hashlib
from itertools import product
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.world200 import generator as g
from src.world200 import landscape_v4 as scenery
from src.world200 import xl_generator as xl

PARENT = None
DIGESTS = {20: "c3d32ba72d1b40719bdcb947119c5b1d79127f17b3027e8ef5026d216328d1ca",
           21: "3440d9709fe18a24ba08809c22f0d187d9da2046dd6aad710855331ae7c6ae97"}


def players(choices=(1, 3, 0, 0, 0)):
    # Menu choices: closed; human faith 0/1; computer difficulty 0/1/2.
    return tuple(g.PlayerStart(i, f"Ruler {i+1}", bool(choice), choice < 3,
                               max(0, choice-3), int(choice != 1))
                 for i, choice in enumerate(choices))


class RosterTests(unittest.TestCase):
    def test_all_menu_rosters_and_computer_religion_order(self):
        accepted, masks = 0, set()
        for choices in product(range(6), repeat=5):
            original = players(choices)
            valid = sum(bool(c) for c in choices) >= 2 and any(c in (1, 2) for c in choices)
            if not valid:
                with self.assertRaises(ValueError):
                    xl.normalize_players(original)
                continue
            ready = xl.normalize_players(original)
            accepted += 1
            masks.add(xl.participant_mask(ready))
            self.assertEqual([p.religion for p in ready if p.active and not p.human],
                             [1, 0, 1, 0][:sum(p.active and not p.human for p in ready)])
            for before, after in zip(original, ready):
                self.assertEqual(replace(after, religion=before.religion), before)
                if not before.active or before.human:
                    self.assertEqual(after, before)
        self.assertEqual(accepted, 6742)
        self.assertEqual(masks, {n for n in range(32) if n.bit_count() >= 2})

    def test_closed_and_human_seats_do_not_toggle_ai_religion(self):
        ready = xl.normalize_players(players((3, 2, 5, 0, 4)))
        self.assertEqual([p.religion for p in ready], [1, 1, 0, 1, 1])

    def test_invalid_records_fail_before_landscape_construction(self):
        from unittest.mock import patch
        initial = players()
        bad = (list(initial), initial[:-1], initial + initial[:1],
               (replace(initial[0], id=True), *initial[1:]),
               (replace(initial[0], active=1), *initial[1:]),
               (replace(initial[0], human=1), *initial[1:]),
               (replace(initial[0], intelligence=True), *initial[1:]),
               (replace(initial[0], religion=2), *initial[1:]),
               (replace(initial[0], name="x\0y"), *initial[1:]),
               (replace(initial[0], name="\u0105"), *initial[1:]),
               (replace(initial[0], name="x"*11), *initial[1:]),
               players((1, 0, 0, 0, 0)), players((3, 4, 5, 3, 4)))
        with patch.object(xl, "generate_layout", side_effect=AssertionError("late validation")):
            for item in bad:
                with self.subTest(item=item), self.assertRaises(ValueError):
                    xl.generate_world(20, item)
        encoded = (replace(initial[0], name="\x86Ruler"), *initial[1:])
        self.assertEqual(xl.normalize_players(encoded)[0].name.encode("latin1"), b"\x86Ruler")


class LandscapeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.maps = [xl.generate_layout(item.map_id) for item in xl.CATALOG]

    def test_frozen_map_and_native_catalog_identities(self):
        self.assertEqual([(i.map_id, i.name, i.seed) for i in xl.CATALOG],
                         [(20, "Valdoren", 0x56414C44), (21, "Kharadan", 0x4B484152)])
        self.assertEqual(len({item.name.casefold() for item in xl.CATALOG}), 2)
        for item, layout in zip(xl.CATALOG, self.maps):
            self.assertEqual(len(item.native_name), 13)
            self.assertEqual(item.native_name.rstrip(b"\0"), (item.name+" XL").encode("ascii"))
            self.assertLessEqual(len(item.name), 9)
            regenerated = xl._compose(item)
            self.assertEqual(regenerated, layout)
            self.assertEqual(hashlib.sha256(regenerated.to_map_bytes()).hexdigest(), DIGESTS[item.map_id])
            for bad in (-1, 0, 19, 22, True, 20.0, "20"):
                with self.assertRaises(ValueError):
                    xl.generate_layout(bad)
        self.assertNotEqual(self.maps[0].terrain, self.maps[1].terrain)
        self.assertNotEqual(self.maps[0].overlay, self.maps[1].overlay)

    def test_full_artwork_edges_and_equal_local_geography(self):
        for layout in self.maps:
            terrain, overlay, roads = xl.layers(layout)
            scenery.validate(terrain, overlay, roads)
            self.assertEqual(sum(r in scenery.BRIDGE_LINKS for r in roads), 15)
            self.assertEqual(sum(t in scenery.TREASURES for t in terrain), 10)
            self.assertEqual(sum(707 <= t <= 714 for t in terrain), 40)
            for layer in (terrain, overlay, roads):
                neighborhoods = [tuple(layer[(y+dy)*200+x+dx]
                                       for dy in range(-23, 24) for dx in range(-23, 24))
                                 for y, x in layout.starts]
                self.assertTrue(all(n == neighborhoods[0] for n in neighborhoods))
        self.assertEqual(xl.layers(self.maps[0])[0][99*200+99], scenery.FULL[scenery.WATER])
        self.assertEqual(scenery.CORNERS[xl.layers(self.maps[1])[0][99*200+99]], (scenery.SAND,)*4)

    def test_opening_viewports_identify_the_map_equally_for_every_seat(self):
        # xl_layout installs the native initial origin at castle X-14/Y-8.
        # Compare actual layer cells in the 29 by 16 full-tile viewport.
        views = []
        for layout in self.maps:
            map_views = [tuple(tuple(layer[(y+dy)*200+x+dx]
                                     for dy in range(-8, 8) for dx in range(-14, 15))
                               for layer in xl.layers(layout)) for y, x in layout.starts]
            self.assertTrue(all(view == map_views[0] for view in map_views))
            views.append(map_views[0])
        self.assertTrue(views[0] != views[1], "both maps have the same opening viewport")
        changed = sum(first != second for first, second in zip(views[0][0], views[1][0]))
        self.assertGreaterEqual(changed, 40)
        # A distinguishing tree/detail is within two cells of the fourth
        # initial stack, rather than solely at an unexplored view edge.
        for seat, (y, x) in enumerate(xl.STARTS):
            self.assertNotEqual(xl.layers(self.maps[0])[0][(y-2)*200+x],
                                xl.layers(self.maps[1])[0][(y-2)*200+x])

    def test_public_and_native_cell_orders_and_unoccupied_constructor_buffer(self):
        for layout in self.maps:
            buffers, native = layout.to_world_buffers(), layout.to_map_bytes()
            self.assertEqual(buffers.occupancy, b"\xff\xff"*40000)
            self.assertEqual(buffers.visibility, bytes(25000))
            self.assertEqual(buffers.traps, bytes(40000))
            for y, x in ((0, 199), (199, 0), (99, 100), (100, 99), (127, 128), (198, 199), *layout.starts):
                cell = tuple(struct.unpack_from("<H", raw, 2*(y*200+x))[0]
                             for raw in (layout.terrain, layout.overlay, layout.roads))
                self.assertEqual(struct.unpack_from("<HHHII", buffers.terrain, 14*(y*200+x)), (*cell, 0, 0))
                self.assertEqual(tuple(struct.unpack_from("<H", native, offset+2*(x*200+y))[0]
                                       for offset in (0, 80000, 160000)), cell)
            self.assertEqual(len(native), 280001)

    def test_wrong_seed_axes_geometry_or_layers_are_rejected(self):
        layout = self.maps[0]
        mutations = (replace(layout, seed=layout.seed ^ 1), replace(layout, map_id=21),
                     replace(layout, starts=tuple((x, y) for y, x in layout.starts)),
                     replace(layout, castle_sites=layout.castle_sites[1:]),
                     replace(layout, terrain=g._native_map_layer(layout.terrain, 2)),
                     replace(layout, overlay=self.maps[1].overlay), replace(layout, theme=False),
                     replace(layout, traps=b"\1"+layout.traps[1:]))
        for changed in mutations:
            with self.subTest(field=changed.map_id), self.assertRaises(ValueError):
                changed.to_world_buffers()

    def test_equal_routes_to_local_sites_and_treasure_with_measured_opponents(self):
        for layout in self.maps:
            report = xl.route_costs(layout)
            closest = []
            for seat, row in enumerate(report["routes"]):
                self.assertEqual(row["sites"][2*seat:2*seat+2], [50, 50])
                self.assertEqual(row["treasures"][2*seat:2*seat+2], [76, 35])
                closest.append(min(v for i, v in enumerate(row["opponents"]) if i != seat))
                self.assertTrue(all(v < 1 << 30 for v in row["sites"]+row["opponents"]+row["treasures"]))
            self.assertLessEqual(max(closest)*100, min(closest)*106)

    def test_older_generators_keep_every_frozen_encoding(self):
        from tools.test_world200_landscape_v4 import OLDER, NEW
        for revision, seeds in {**OLDER, scenery.REVISION: NEW}.items():
            for seed, expected in seeds.items():
                with self.subTest(revision=revision, seed=seed):
                    world = g.generate_world(seed, revision=revision)
                    self.assertEqual(hashlib.sha256(world.to_map_bytes()).hexdigest(), expected)
        with self.assertRaises(ValueError):
            g.generate_world(xl.CATALOG[0].seed, revision=xl.REVISION)


class OpeningTests(unittest.TestCase):
    def test_all_26_seat_sets_have_equal_assets_and_access(self):
        for item in xl.CATALOG:
            layout = xl.generate_layout(item.map_id)
            terrain, _, roads = xl.layers(layout)
            original_costs = scenery.movement(terrain, roads)
            for mask in range(32):
                if mask.bit_count() < 2:
                    continue
                with self.subTest(map=item.map_id, mask=mask):
                    active = [i for i in range(5) if mask >> i & 1]
                    choices = tuple(1 if i == active[0] else 5 if i in active else 0 for i in range(5))
                    world = xl.generate_world(item.map_id, players(choices))
                    self.assertEqual(world.validation["participants"], mask)
                    self.assertEqual(world.terrain, layout.terrain)
                    self.assertEqual([b.owner for b in world.buildings], active)
                    costs = list(original_costs)
                    occupied = set()
                    for ordinal, b in enumerate(world.buildings):
                        self.assertEqual((b.id, b.kind, b.gold, b.peasants, b.garrison), (ordinal, 2, 250, 100, (17, 0)))
                        self.assertEqual((b.row, b.column), layout.starts[b.owner])
                        for y, x in b.cells:
                            costs[y*200+x] = 0
                            occupied.add((y, x))
                        for k, army in enumerate(world.armies[ordinal*4:ordinal*4+4]):
                            dy, dx, units = g._FIELD_PACKAGE[k]
                            self.assertEqual((army.id, army.owner, army.row, army.column, army.units),
                                             (4*ordinal+k, b.owner, b.row+dy, b.column+dx, units))
                            self.assertNotIn((army.row, army.column), occupied)
                            occupied.add((army.row, army.column))
                            # Unit_AddToGroup's transient stack is clear at its
                            # construction time; the fourth joins from the left.
                            if len(units) > 1:
                                temporary = army.row, army.column + (-1 if k == 3 else 1)
                                self.assertNotIn(temporary, occupied)
                                self.assertEqual(terrain[temporary[0]*200+temporary[1]], 0)
                    first = world.armies[0].row*200+world.armies[0].column
                    reached, work = {first}, deque((first,))
                    while work:
                        i = work.popleft()
                        y, x = divmod(i, 200)
                        for ny, nx in ((y-1, x), (y+1, x), (y, x-1), (y, x+1)):
                            k = ny*200+nx
                            if 0 <= ny < 200 and 0 <= nx < 200 and costs[k] and k not in reached:
                                reached.add(k)
                                work.append(k)
                    self.assertEqual(len(reached), sum(bool(c) for c in costs))
                    self.assertTrue(all(a.row*200+a.column in reached for a in world.armies))
                    self.assertTrue(all(y*200+x in reached for y, x in world.castle_sites))
                    fac = g.generate_fac(world)
                    g.validate_fac(world, fac)
                    self.assertEqual(fac.count(b"(gameinfo "), len(active))
                    self.assertEqual(len(world.to_world_buffers().occupancy), 80000)

    def test_mutated_opening_assets_and_types_fail_before_native_construction(self):
        world = xl.generate_world(20, players((0, 1, 0, 4, 2)))
        changes = (replace(world, theme=False), replace(world, width=100),
                   replace(world, players=players((0, 1, 0, 4, 0))),
                   replace(world, armies=world.armies[1:]),
                   replace(world, armies=(replace(world.armies[0], id=False), *world.armies[1:])),
                   replace(world, buildings=(replace(world.buildings[0], gold=300), *world.buildings[1:])),
                   replace(world, buildings=(replace(world.buildings[0], garrison=(17, False)), *world.buildings[1:])))
        for changed in changes:
            with self.assertRaises(ValueError):
                changed.to_world_buffers()
        self.assertEqual([a.id for a in world.armies], list(range(12)))
        self.assertEqual([b.owner for b in world.buildings], [1, 3, 4])


class NativeCosts(unittest.TestCase):
    def test_every_authored_cell_for_every_opening_unit_at_both_image_bases(self):
        if PARENT is None:
            self.skipTest("optional authenticated local parent not supplied")
        from src.patcher.pe_extension import inspect_pe
        from src.world200 import native_costs
        from src.world200.native_start import transpose_cells
        from src.world200.patch_plan import PatchPlan
        from tools import test_world200_native_costs as tc
        parent = PARENT.read_bytes()
        plan = PatchPlan(parent)
        native_costs.install(plan)
        candidate = plan.build()
        offset = inspect_pe(parent).file_offset(tc.TYPE_DATA-0x400000, 72)
        cells = set()
        for item in xl.CATALOG:
            cells.update(zip(*xl.layers(xl.generate_layout(item.map_id))))
        units = sorted({0, 17} | {u for _, _, group in g._FIELD_PACKAGE for u in group})
        for base in tc.BASES:
            cpu = tc.WorldCPU(candidate, base)
            cpu.cpu.mem_write(tc.TYPE_DATA+cpu.delta, parent[offset:offset+72])
            for unit in units:
                cpu.write(tc.ARMY+6, "h", unit)
                cpu.call(0x413920, tc.PROFILE, tc.ARMY)
                for tile, cover, road in sorted(cells):
                    cpu.write(tc.GD+tc.TERRAIN+(190*200+132)*14, "HHH", tile, cover, road)
                    cost = cpu.call(0x413F50, tc.ARMY, tc.PROFILE, 190, 132)
                    expected, = scenery.movement([tile], [road])
                    if unit == 15 and expected == 6:
                        expected = 4
                    if unit == 16 and expected == 8:
                        expected = 6
                    self.assertEqual(cost, expected, (hex(base), unit, tile, cover, road))
            for item in xl.CATALOG:
                layout = xl.generate_layout(item.map_id)
                terrain, _, roads = xl.layers(layout)
                native = transpose_cells(layout.to_world_buffers().terrain, 14)
                cpu.cpu.mem_write(tc.GD+tc.TERRAIN, native)
                for seat, (y, x) in enumerate(layout.starts):
                    cpu.write(tc.ARMY+4, "B", seat)
                    for unit in units:
                        cpu.write(tc.ARMY+6, "h", unit)
                        cpu.call(0x413920, tc.PROFILE, tc.ARMY)
                        for dy, dx in ((2, 0), (2, 1), (3, 1), (-1, 2), *xl.SITE_DELTAS,
                                       *xl.TREASURE_DELTAS, (-12, -14), (-12, -13), (-12, -12),
                                       (5, -2), (-2, 5), (-2, 0), (-5, 6), (6, -9), (-7, 4), (5, -11)):
                            row, column = y+dy, x+dx
                            expected, = scenery.movement([terrain[row*200+column]], [roads[row*200+column]])
                            if unit == 15 and expected == 6:
                                expected = 4
                            if unit == 16 and expected == 8:
                                expected = 6
                            self.assertEqual(cpu.call(0x413F50, tc.ARMY, tc.PROFILE, column, row), expected,
                                             (hex(base), item.map_id, seat, unit, row, column))
                self.assertEqual(bytes(cpu.cpu.mem_read(tc.GD+tc.TERRAIN, len(native))), native)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--parent", type=Path)
    options, rest = parser.parse_known_args()
    PARENT = options.parent
    unittest.main(argv=[sys.argv[0], *rest])
