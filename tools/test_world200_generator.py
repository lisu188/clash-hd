#!/usr/bin/env python3
"""Source-only large-world generation, topology and envelope regressions."""
from __future__ import annotations

from collections import deque
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.world200.generator import (GENERATOR_REVISION, generate_fac, generate_world,
                                   validate_fac, validate_world)


def terrain_with(world, row: int, column: int, tile: int):
    raw = bytearray(world.terrain)
    struct.pack_into("<H", raw, 2 * (200 * row + column), tile)
    return replace(world, terrain=bytes(raw))


class GeneratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = generate_world(0x10203040)

    def test_seed_rejects_non_uint32_values(self):
        for seed in (-1, 0x100000000, True, False, 1.0, "1", None):
            with self.subTest(seed=seed), self.assertRaises(ValueError):
                generate_world(seed)
        self.assertEqual(generate_world(0).seed, 0)
        self.assertEqual(generate_world(0xFFFFFFFF).seed, 0xFFFFFFFF)

    def test_one_human_one_ai_and_equal_native_human_assets(self):
        world = self.world
        self.assertEqual(world.players[0].name, "Red")
        self.assertEqual([(p.id, p.active, p.human, p.intelligence) for p in world.players],
                         [(0, True, True, 1), (1, True, False, 1),
                          (2, False, False, 1), (3, False, False, 1), (4, False, False, 1)])
        self.assertEqual([(b.owner, b.kind, b.gold, b.peasants, b.garrison) for b in world.buildings],
                         [(0, 2, 250, 100, (17, 0)), (1, 2, 250, 100, (17, 0))])
        roster = [(5,), (1, 9, 1, 15), (17, 9), (16, 16, 1, 1, 1, 1, 1, 1)]
        self.assertEqual([a.units for a in world.armies[:4]], roster)
        self.assertEqual([a.units for a in world.armies[4:]], roster)
        castle = world.buildings[0]
        # Native X is the first coordinate: cavalry starts two screen rows
        # below its castle, not two columns to the right.
        positions = [(castle.row + 2, castle.column), (castle.row + 2, castle.column + 1),
                     (castle.row + 3, castle.column + 1), (castle.row - 1, castle.column + 2)]
        self.assertEqual([(a.row, a.column) for a in world.armies[:4]], positions)
        self.assertEqual([(a.row, a.column) for a in world.armies[4:]],
                         [(199 - row, 199 - column) for row, column in positions])
        self.assertLessEqual(len(world.armies), 500)
        self.assertLessEqual(len(world.buildings), 100)
        self.assertTrue(all(len(a.units) <= 10 for a in world.armies))
        self.assertTrue(all(len(b.garrison) <= 12 for b in world.buildings))

    def test_100_seeds_reproduce_symmetric_connected_legal_starts(self):
        terrain_hashes, site_layouts = set(), set()
        rotated_tiles = {707: 710, 710: 707, 708: 709, 709: 708,
                         711: 714, 714: 711, 712: 713, 713: 712}
        for seed in (*range(98), 0x80000000, 0xFFFFFFFF):
            with self.subTest(seed=seed):
                world = generate_world(seed)
                self.assertEqual(world, generate_world(seed))
                self.assertEqual(world.generator_revision, GENERATOR_REVISION)
                terrain_hashes.add(sha256(world.terrain).hexdigest())
                site_layouts.add(world.castle_sites)
                values = struct.unpack("<40000H", world.terrain)
                self.assertTrue(set(values) <= {0, 4, 707, 708, 709, 710, 711, 712, 713, 714})
                self.assertTrue(all(values[39999 - i] == rotated_tiles.get(value, value)
                                    for i, value in enumerate(values)))
                castle_cells = set()
                for building in world.buildings:
                    for dy in (0, 1):
                        for dx in (0, 1):
                            index = (building.row + dy) * 200 + building.column + dx
                            self.assertEqual(values[index], 0)
                            castle_cells.add(index)
                self.assertEqual(len(castle_cells), 8)
                self.assertEqual({39999 - index for index in castle_cells}, castle_cells)
                army_cells = [army.row * 200 + army.column for army in world.armies]
                self.assertEqual(len(set(army_cells)), 8)
                self.assertFalse(set(army_cells) & castle_cells)
                self.assertTrue(all(values[index] == 0 for index in army_cells))
                self.assertEqual({39999 - index for index in army_cells}, set(army_cells))
                self.assertEqual(len(world.castle_sites), 12)
                for row, column in world.castle_sites:
                    self.assertIn((198 - row, 198 - column), world.castle_sites)
                    footprint = tuple(values[(row + dy) * 200 + column + dx]
                                      for dy, dx in ((0, 0), (0, 1), (1, 0), (1, 1)))
                    self.assertIn(footprint, ((707, 708, 709, 710), (711, 712, 713, 714)))

                # Independent index-based traversal, excluding only castle
                # footprints. No generator validator result supplies this pass.
                seen = bytearray(40000)
                first = army_cells[0]
                seen[first] = 1
                pending = deque((first,))
                while pending:
                    index = pending.popleft()
                    row, column = divmod(index, 200)
                    neighbors = []
                    if row:
                        neighbors.append(index - 200)
                    if row < 199:
                        neighbors.append(index + 200)
                    if column:
                        neighbors.append(index - 1)
                    if column < 199:
                        neighbors.append(index + 1)
                    for neighbor in neighbors:
                        if not seen[neighbor] and neighbor not in castle_cells:
                            seen[neighbor] = 1
                            pending.append(neighbor)
                self.assertEqual(sum(seen), 39992)
                self.assertTrue(all(seen[index] for index in army_cells))
                self.assertTrue(all(seen[row * 200 + column] for row, column in world.castle_sites))
        self.assertEqual(len(terrain_hashes), 100, "seed must vary terrain, not just its metadata")
        self.assertEqual(len(site_layouts), 100, "seed must vary expansion layout")

    def test_map_envelope_has_native_layer_order_and_200_stride(self):
        world = self.world
        raw = world.to_map_bytes()
        self.assertEqual(len(raw), 280001)
        self.assertNotEqual(raw[:80000], world.terrain, "this asymmetric world needs a real storage transpose")
        self.assertEqual(raw[80000:160000], b"\xff" * 80000)
        self.assertEqual(raw[160000:240000], b"\xff" * 80000)
        self.assertEqual(raw[240000:280000], bytes(40000))
        self.assertEqual(raw[280000:], b"\x00")
        for row, column in ((0, 0), (0, 199), (99, 100), (100, 99), (127, 128), (199, 199)):
            expected = struct.unpack_from("<H", world.terrain, 400 * row + 2 * column)[0]
            self.assertEqual(struct.unpack_from("<H", raw, 400 * column + 2 * row)[0], expected)
        for row, column in world.castle_sites:
            anchor = struct.unpack_from("<H", world.terrain, 400 * row + 2 * column)[0]
            # Inspect screen-right and screen-down in native x-major storage.
            offset = 400 * column + 2 * row
            self.assertEqual(struct.unpack_from("<H", raw, offset)[0], anchor)
            self.assertEqual(struct.unpack_from("<H", raw, offset + 400)[0], anchor + 1)
            self.assertEqual(struct.unpack_from("<H", raw, offset + 2)[0], anchor + 2)
            self.assertEqual(struct.unpack_from("<H", raw, offset + 402)[0], anchor + 3)

    def test_all_export_layers_translate_asymmetric_synthetic_payload(self):
        terrain = bytearray(self.world.terrain)
        overlay = bytearray(self.world.overlay)
        roads = bytearray(self.world.roads)
        traps = bytearray(self.world.traps)
        # Public cells (row=7,column=128) and (row=128,column=7) have
        # different values in every layer; the non-diagonal offsets are literal.
        for layer, first, second in ((terrain, 4, 0), (overlay, 728, 739), (roads, 866, 949)):
            struct.pack_into("<H", layer, 3056, first)
            struct.pack_into("<H", layer, 51214, second)
        traps[1528], traps[25607] = 1, 2
        source = replace(self.world, terrain=bytes(terrain), overlay=bytes(overlay),
                         roads=bytes(roads), traps=bytes(traps))
        # This isolated format-adapter fixture deliberately bypasses the
        # generator's empty-overlay/road/trap policy to observe those transposes.
        # It is neither a generated-scenario acceptance nor a runtime fixture.
        with patch("src.world200.generator.validate_world", return_value={}):
            raw = source.to_map_bytes()
        for offset, expected in ((51214, 4), (3056, 0), (131214, 728),
                                 (83056, 739), (211214, 866), (163056, 949)):
            self.assertEqual(struct.unpack_from("<H", raw, offset)[0], expected)
        self.assertEqual((raw[265607], raw[241528]), (1, 2))

    def test_expanded_buffers_encode_known_fields_and_all_entity_footprints(self):
        world = self.world
        buffers = world.to_world_buffers()
        self.assertEqual((len(buffers.terrain), len(buffers.occupancy), len(buffers.traps), len(buffers.visibility)),
                         (560000, 80000, 40000, 25000))
        self.assertEqual(buffers.visibility, bytes(25000), "native initialization still owns initial visibility")
        self.assertEqual(buffers.traps, bytes(40000))
        for index in (0, 99, 100, 127, 128, 199, 200, 20100, 39999):
            self.assertEqual(struct.unpack_from("<HHHII", buffers.terrain, index * 14),
                             (struct.unpack_from("<H", world.terrain, index * 2)[0], 65535, 65535, 0, 0))
        expected_occupancy = {}
        for castle in world.buildings:
            for dy in (0, 1):
                for dx in (0, 1):
                    expected_occupancy[(castle.row + dy) * 200 + castle.column + dx] = 32768 + castle.id
        for army in world.armies:
            expected_occupancy[army.row * 200 + army.column] = army.id
        actual = {index: value for index, (value,) in enumerate(struct.iter_unpack("<H", buffers.occupancy)) if value != 65535}
        self.assertEqual(actual, expected_occupancy)

    def test_canonical_fac_matches_controllers_sites_and_completed_castles(self):
        world = self.world
        raw = generate_fac(world)
        lines = raw.decode("ascii").splitlines()
        self.assertEqual(lines[:4], ["(initial-fact)", "(misja -1)",
                                    "(gameinfo gracz 0 komputer 0 inteligencja 1 chrzesc 1)",
                                    "(gameinfo gracz 1 komputer 1 inteligencja 1 chrzesc 1)"])
        self.assertEqual(lines[4:6], ["(zbudowano zamek 0)", "(zbudowano zamek 1)"])
        self.assertEqual(set(lines[6:]), {f"(zamek_place {column} {row})" for row, column in world.castle_sites})
        self.assertEqual(len(lines), 18)
        self.assertTrue(any(row >= 100 or column >= 100 for row, column in world.castle_sites))
        row, column = next(site for site in world.castle_sites
                           if site[0] != site[1] and (site[1], site[0]) not in world.castle_sites)
        self.assertIn(f"(zamek_place {column} {row})", lines)
        self.assertNotIn(f"(zamek_place {row} {column})", lines)
        validate_fac(world, raw)
        for bad in (raw.replace(b"komputer 1", b"komputer 0"), raw + b"(misja -1)\n", raw[:-1], bytearray(raw)):
            with self.assertRaises(ValueError):
                validate_fac(world, bad)

    def test_no_validation_result_claims_native_playability(self):
        result = validate_world(self.world)
        self.assertEqual(result["connected_land_cells"], 39992)
        self.assertTrue(result["structural_validation"])
        self.assertTrue(result["native_initialization_required"])
        self.assertFalse(result["native_playable"])
        self.assertFalse(result["runtime_acceptance"])
        self.assertFalse(result["native_path_costs_verified"])
        result["native_playable"] = True
        self.assertFalse(self.world.validation["native_playable"], "mutating a report must not change its evidence class")

    def test_unadmitted_tiles_or_asymmetric_land_fail(self):
        for tile in (45, 222, 65535, 4):
            with self.subTest(tile=tile), self.assertRaises(ValueError):
                # A starting castle's underlying tile must stay clear plain.
                building = self.world.buildings[0]
                validate_world(terrain_with(self.world, building.row, building.column, tile))
        values = struct.unpack("<40000H", self.world.terrain)
        index = next(i for i, value in enumerate(values) if value == 0 and i < 100)
        with self.assertRaisesRegex(ValueError, "mirrored"):
            validate_world(terrain_with(self.world, *divmod(index, 200), 4))

    def test_anchor_only_or_wrong_foundation_orientation_fails(self):
        row, column = self.world.castle_sites[0]
        for dy, dx in ((0, 1), (1, 0), (1, 1)):
            with self.subTest(cell=(dy, dx)), self.assertRaisesRegex(ValueError, "2x2"):
                validate_world(terrain_with(self.world, row + dy, column + dx, 0))
        self.assertNotEqual(row, 198 - row)
        wrong = replace(self.world, castle_sites=self.world.castle_sites[:-1] + (self.world.castle_sites[0],))
        with self.assertRaises(ValueError):
            validate_world(wrong)

    def test_bad_entities_and_unbalanced_start_fail(self):
        world = self.world
        for changed in (replace(world.buildings[0], gold=400), replace(world.buildings[0], row=199),
                        replace(world.buildings[0], id=100), replace(world.buildings[0], garrison=(True, 0))):
            with self.subTest(castle=changed), self.assertRaises(ValueError):
                validate_world(replace(world, buildings=(changed, world.buildings[1])))
        for changed in (replace(world.armies[0], id=500), replace(world.armies[0], owner=2),
                        replace(world.armies[0], units=(34,)),
                        replace(world.armies[0], row=world.buildings[0].row, column=world.buildings[0].column)):
            with self.subTest(army=changed), self.assertRaises(ValueError):
                validate_world(replace(world, armies=(changed, *world.armies[1:])))
        with self.assertRaises(ValueError):
            validate_world(replace(world, players=(*world.players[:2], replace(world.players[2], active=True), *world.players[3:])))

    def test_changed_revision_storage_and_metadata_fail_closed(self):
        world = self.world
        changes = ({"width": 100}, {"height": True}, {"seed": False}, {"theme": 1},
                   {"generator_revision": "unknown"}, {"terrain": world.terrain[:-2]},
                   {"terrain": bytearray(world.terrain)}, {"overlay": b"\x00" + world.overlay[1:]},
                   {"roads": b"\x00" + world.roads[1:]}, {"traps": b"\x01" + world.traps[1:]})
        for change in changes:
            with self.subTest(fields=tuple(change)), self.assertRaises(ValueError):
                validate_world(replace(world, **change))


if __name__ == "__main__":
    unittest.main()
