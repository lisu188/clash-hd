"""Resume saved orders through the integrated XL layout and pair hooks.

Source checks use synthetic worlds. The opt-in CPU lane runs authenticated
SaveGame, LoadGame, route search and movement instructions on those worlds.
Windows files, rules, rendering and allocation are modeled; no game is launched.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import replace
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.world200 import live_slots, native_routes as routes, native_start as start
from src.world200 import persistence, xl_pairs
from tools.test_world200_persistence import synthetic_snapshot
from tools.test_world200_xl_roster import eliminate, xl_snapshot
from tools.test_xl_pairs import DELTAS, GAME, LABEL, Session, published

ORIGINAL = PARENT = None
TEMP = 0x31000000
TYPE_DATA = 0x512568
GOAL = (20, 22)
MOVING_SLOT = {2: 0, 3: 0, 4: 7}


def cohort(version):
    """Use distinct seats, entity numbers and fog; elimination is modeled."""
    item = xl_snapshot() if version == 4 else synthetic_snapshot()
    native = bytearray(item.native_state)
    occupancy = bytearray(item.world.occupancy)
    facts = item.fac
    if version == 4:
        for seat, army, x, y in ((1, 9, 70, 30), (2, 11, 80, 31)):
            player = start.PLAYER_BASE + seat * start.PLAYER_STRIDE
            struct.pack_into("<i", native, player, 1)
            struct.pack_into("<ii", native, player + 15, 13 * seat, 7 * seat)
            struct.pack_into("<iii", native, player + 23, 1, 0, seat % 3)
            at = start.ARMY_BASE + army * start.ARMY_STRIDE
            struct.pack_into("<hhB", native, at, x, y, seat)
            struct.pack_into("<hB", native, at + 6, 0, seat)
            struct.pack_into("<H", occupancy, 2 * (y * 200 + x), army)
            facts += (f"(gameinfo gracz {seat} komputer 1 inteligencja {seat % 3} "
                      "chrzesc 1)\n").encode("ascii")
    slot = MOVING_SLOT[version]
    at = start.ARMY_BASE + slot * start.ARMY_STRIDE
    native[at + 6:at + 8] = bytes(2)  # Unit zero uses the fixture's movement profile.
    native[at + 14] = 100
    native[at + 316:at + 720] = bytes(404)
    native[at + 720] = 0
    terrain = struct.pack("<HHH8x", 0, 65535, 65535) * 40000
    item = replace(item, native_state=bytes(native), fac=facts, routes=(),
                   native_routes=None if version == 2 else bytes(8192),
                   participants=31 if version == 4 else None,
                   world=replace(item.world, terrain=terrain, occupancy=bytes(occupancy)))
    # Keep all five original participants after two defeats. Seat five owns
    # army seven; the surviving AI in seat two owns army nine.
    if version == 4:
        item = eliminate(eliminate(item, 0), 2)
    return item


class MovingSession(Session):
    """Add the route fixture's external services to the same save/load CPU."""
    def __init__(self, plan, delta, image):
        import unicorn
        super().__init__(plan, delta, image)
        self.cpu.mem_map(TEMP, 0x40000)
        self.allocation = TEMP + 0x1000
        self.calls = Counter()
        self.observed = (0x4443E0, start.LOAD, 0x453110, 0x410330,
                         plan.symbols["world200_route_refill"], routes.SEARCH)
        for address in self.observed:
            self.cpu.hook_add(unicorn.UC_HOOK_CODE, self.observe,
                              begin=address + delta, end=address + delta)
        for address in (0x461C00, 0x461C70, 0x460D80, 0x40A490, 0x4425B0,
                        0x454F50, 0x40D890, 0x40D6D0, 0x40FEF0):
            self.cpu.hook_add(unicorn.UC_HOOK_CODE, self.external,
                              begin=address + delta, end=address + delta)
        self.write(TYPE_DATA + delta + 29, bytes((3, 7, 11, 13, 17, 19, 23, 29, 0)))
        self.write(TYPE_DATA + delta + 30, b"\x01")
        self.call(0x413B10, preserve=False)  # Native terrain-class initialization.

    def observe(self, cpu, address, length, user):
        self.calls[address - self.delta] += 1

    def external(self, cpu, address, length, user):
        result = 0
        if address - self.delta == 0x461C00:
            result = self.allocation
            self.allocation += 0x200
            assert self.allocation < TEMP + 0x40000
        self.returned(result)

    def army(self, slot):
        return GAME + start.ARMY_BASE + slot * start.ARMY_STRIDE

    def position(self, slot):
        return struct.unpack("<hh", self.read(self.army(slot), 4))

    def queue(self, slot):
        at = self.army(slot) + routes.QUEUE
        count = self.dword(at)
        assert count <= 100
        return tuple(struct.unpack("<BBH", self.read(at + i * 4, 4))
                     for i in range(count, 0, -1))

    def order(self, slot, goal=GOAL):
        return self.call(0x453110, slot, *goal, preserve=False)

    def advance_order(self, slot, points):
        self.write(self.army(slot) + 14, bytes((points,)))
        self.call(0x410330, slot, 0, preserve=False)
        return self.position(slot)


class Source(unittest.TestCase):
    def test_cohorts_keep_the_declared_versions_and_elimination_history(self):
        for version in (2, 3, 4):
            item = cohort(version)
            encoded = persistence.encode_save(item)
            self.assertEqual(struct.unpack_from("<I", encoded, 8)[0], version)
            self.assertEqual(persistence.decode_save(encoded), item)
            if version == 4:
                self.assertEqual(item.participants, 31)
                active = [struct.unpack_from("<i", item.native_state,
                          start.PLAYER_BASE + p * start.PLAYER_STRIDE)[0] for p in range(5)]
                self.assertEqual(active, [0, 1, 0, 1, 1])
                self.assertEqual(item.fac.count(b"(gameinfo gracz "), 5)


class NativeOrders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if PARENT is None:
            raise unittest.SkipTest("local --original and --parent required")
        cls.plan = xl_pairs.prepare(ORIGINAL.read_bytes(), PARENT.read_bytes())
        cls.image = cls.plan.build()

    def test_v2_empty_queue_replans_once_without_a_replacement_order(self):
        for delta in DELTAS:
            with self.subTest(delta=hex(delta)):
                item = replace(cohort(2), routes=(dict(army_id=0, army_generation=7,
                               owner=0, x=GOAL[0], y=GOAL[1], purpose="move"),))
                item = persistence.decode_save(persistence.encode_save(item))
                staged = live_slots._pack(item)
                m = MovingSession(self.plan, delta, self.image)
                m.files = published(1, pair=(staged, item.fac))
                self.assertEqual(m.call("freeze", 3, 1), 1)
                self.assertEqual(m.load(1), 1)
                self.assertEqual(m.queue(0), ())
                self.assertEqual(m.dword(m.army(0) + 716), routes.LEGACY_QUEUE)
                old = m.position(0)
                self.assertNotEqual(m.advance_order(0, 17), old)
                self.assertTrue(m.queue(0))
                self.assertEqual(m.dword(m.army(0) + 716), 0)
                self.assertEqual(m.calls[self.plan.symbols["world200_route_refill"]], 1)
                m.fac = item.fac
                m.write(LABEL, item.label)
                self.assertEqual(m.save(), 1)
                self.assertEqual(m.verified(1)[0], 1)
                self.assertEqual(m.load(1), 1)
                self.assertEqual(m.advance_order(0, 255), GOAL)
                self.assertEqual(m.queue(0), ())
                self.assertEqual(m.read(GAME + start.ROUTES, 16), bytes(16))
                self.assertEqual(m.calls[0x453110], 0)

    def test_saved_orders_continue_after_reload_and_a_second_save(self):
        for delta in DELTAS:
            for version in (2, 3, 4):
                with self.subTest(delta=hex(delta), version=version):
                    item = cohort(version)
                    m = MovingSession(self.plan, delta, self.image)
                    m.install_data(1, (live_slots._pack(item), item.fac))
                    slot = MOVING_SLOT[version]
                    owner = m.read(m.army(slot) + 4, 1)[0]
                    self.assertEqual(m.order(slot), 1)
                    initial = m.position(slot)
                    self.assertNotEqual(m.advance_order(slot, 17), initial)
                    self.assertTrue(m.queue(slot))
                    self.assertEqual(m.save(), 1)
                    generation, binary, fac = m.verified(1)
                    self.assertEqual(generation, 1)
                    saved = live_slots._unpack(binary, fac)
                    self.assertEqual(saved.routes[0]["owner"], owner)
                    self.assertEqual((saved.routes[0]["x"], saved.routes[0]["y"]), GOAL)
                    if version == 2:
                        # Round-trip the pending native queue through the real v2
                        # public framing, then let its staging adapter rebuild
                        # the live book without changing its destination.
                        saved = replace(saved, native_routes=None)
                    public = persistence.encode_save(saved)
                    self.assertEqual(struct.unpack_from("<I", public, 8)[0], version)
                    saved = persistence.decode_save(public)
                    staged = live_slots._pack(saved)
                    fresh = MovingSession(self.plan, delta, self.image)
                    fresh.files = published(0) | published(1, pair=(staged, saved.fac))
                    self.assertEqual(fresh.call("freeze", 3, 0), 1)
                    self.assertEqual(fresh.load(0), 1)
                    self.assertEqual(fresh.read(GAME + start.ROUTES, 8192), bytes(8192))
                    self.assertEqual(fresh.call("freeze", 3, 1), 1)
                    self.assertEqual(fresh.load(1), 1)
                    self.assertEqual(fresh.position(slot), m.position(slot))
                    self.assertEqual(fresh.queue(slot), m.queue(slot))
                    self.assertEqual(fresh.read(GAME + start.FOG, 25000),
                                     staged[start.SEED_OFFSET-25000:start.SEED_OFFSET])
                    old_queue_end = fresh.queue(slot)[-1][:2]
                    self.assertNotEqual(fresh.advance_order(slot, 90), old_queue_end)
                    self.assertGreater(fresh.calls[self.plan.symbols["world200_route_refill"]], 0)
                    self.assertGreater(fresh.calls[routes.SEARCH], 0)
                    fresh.fac = saved.fac
                    fresh.write(LABEL, saved.label)
                    self.assertEqual(fresh.save(), 1)
                    self.assertEqual(fresh.verified(1)[0], 1)
                    self.assertEqual(fresh.call("freeze", 3, 0), 1)
                    self.assertEqual(fresh.load(0), 1)
                    self.assertEqual(fresh.read(GAME + start.ROUTES, 8192), bytes(8192))
                    self.assertEqual(fresh.call("freeze", 3, 1), 1)
                    self.assertEqual(fresh.load(1), 1)
                    self.assertEqual(fresh.advance_order(slot, 255), GOAL)
                    self.assertEqual(fresh.queue(slot), ())
                    self.assertEqual(fresh.read(GAME + start.ROUTES + slot * 16, 16), bytes(16))
                    self.assertEqual(fresh.save(), 1)
                    final = live_slots._unpack(*fresh.verified(1)[1:])
                    # The same two AP grants without a reload are the oracle
                    # for native occupancy, revealed fog and pending orders.
                    m.advance_order(slot, 90)
                    self.assertEqual(m.advance_order(slot, 255), GOAL)
                    self.assertEqual(m.save(), 1)
                    uninterrupted = live_slots._unpack(*m.verified(1)[1:])
                    self.assertEqual(final.world, uninterrupted.world)
                    self.assertEqual(final.native_routes, uninterrupted.native_routes)
                    self.assertEqual(fresh.read(fresh.army(slot), start.ARMY_STRIDE),
                                     m.read(m.army(slot), start.ARMY_STRIDE))
                    self.assertEqual(final.routes, ())
                    self.assertEqual(final.participants, item.participants)
                    self.assertEqual(final.fac, item.fac)
                    for seat in range(5):
                        old = item.world.visibility[seat*5000:(seat+1)*5000]
                        new = final.world.visibility[seat*5000:(seat+1)*5000]
                        if seat == owner:
                            self.assertNotEqual(new, old)
                            self.assertTrue(all(a & b == a for a, b in zip(old, new)))
                        else:
                            self.assertEqual(new, old)
                    if version == 4:
                        for seat in range(5):
                            at = start.PLAYER_BASE + seat * start.PLAYER_STRIDE
                            self.assertEqual(final.native_state[at:at+15], item.native_state[at:at+15])
                            self.assertEqual(final.native_state[at+23:at+57], item.native_state[at+23:at+57])
                    self.assertEqual(fresh.calls[start.LOAD], 4)
                    self.assertGreaterEqual(fresh.calls[0x410330], 2)
                    self.assertEqual(fresh.calls[0x453110], 0)  # No replacement order after loading.


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original", type=Path)
    parser.add_argument("--parent", type=Path)
    args, rest = parser.parse_known_args()
    if bool(args.parent) != bool(args.original):
        parser.error("--original and --parent are required together")
    ORIGINAL, PARENT = args.original, args.parent
    unittest.main(argv=[sys.argv[0], *rest])
