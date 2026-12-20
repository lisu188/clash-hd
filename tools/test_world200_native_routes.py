"""Bounded in-memory tests of the World200 route adapter.

Default checks use authored code only. Pass --parent <local Complete HD PE>
to execute the installed hooks, native path producers, AI and AP movement loop
at preferred and relocated image bases. Nothing writes or launches a game.
"""

from __future__ import annotations

import argparse
import heapq
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.world200 import native_costs, native_memory, native_neighbors, native_planes, native_routes as rt
from src.world200.patch_plan import GAME_BYTES, OCCUPANCY, ROUTES, TERRAIN, TRAPS, PatchPlan
from tools.test_world200_native_costs import (
    ARMY, BASES, BRIDGES, GD, STACK, STOP, STRIDE, TEMP, TYPE_DATA, WorldCPU,
)

PARENT = None
Q = ARMY + rt.QUEUE
TAG = GD + ROUTES
BUDGET = 50000000


def address(plane, x, y, stride):
    return GD + plane + stride * (x * 200 + y)


class RouteCPU(WorldCPU):
    def __init__(self, raw, base, symbols):
        super().__init__(raw, base)
        self.symbols = symbols
        # Model only allocation, deallocation and calls outside the movement
        # contract. The search, profile, cost grid, corner formatter, order
        # dispatch, movement, occupancy and AP math execute native instructions.
        self.cpu.mem_write(0x461C00 + self.delta, b"\xa1" + struct.pack("<I", TEMP + 0x800)
                           + b"\x81\x05" + struct.pack("<II", TEMP + 0x800, 0x200) + b"\xc3")
        self.write(TEMP + 0x800, "I", TEMP + 0x1000)
        self.cpu.mem_write(0x461C70 + self.delta, b"\xc3")
        for site in (0x460D80, 0x40A490, 0x4425B0, 0x454F50, 0x40D890, 0x40D6D0, 0x40FEF0):
            self.cpu.mem_write(site + self.delta, b"\x31\xc0\xc3")
        self.write(GD + OCCUPANCY, "H", 0)

    def invoke(self, site, *, stop=None, **registers):
        """Enter a helper or a hooked span with an explicit native ABI."""
        if isinstance(site, str):
            site = self.symbols["world200_route_" + site]
        sp = STACK + 0xF000
        self.write(sp, "I", STOP)
        for reg, value in dict(ESP=sp, EFLAGS=2, **registers).items():
            self.cpu.reg_write(self.reg[reg], value)
        end = STOP if stop is None else stop + self.delta
        self.cpu.emu_start(site + self.delta, end, count=BUDGET)
        if self.cpu.reg_read(self.reg["EIP"]) != end:
            raise AssertionError(f"unfinished execution at {site:08X}")
        return self.cpu.reg_read(self.reg["EAX"])

    def order(self, goal=(199, 199)):
        return self.call(0x453110, 0, *goal, limit=BUDGET)

    def queue(self):
        count = self.read(Q)
        if count > 100:
            raise AssertionError("overflowed native queue")
        return [struct.unpack("<BBH", self.cpu.mem_read(Q + i * 4, 4))
                for i in range(count, 0, -1)]

    def tag(self):
        return struct.unpack("<8BII", self.cpu.mem_read(TAG, 16))

    def advance(self, ap):
        self.write(ARMY + 14, "B", ap)
        self.call(0x410330, 0, 0, limit=3 * BUDGET)
        return self.read(ARMY, "H"), self.read(ARMY + 2, "H"), self.read(ARMY + 14, "B")


class RouteContract(unittest.TestCase):
    def test_distance_window_and_storage(self):
        self.assertGreater(rt.BUCKETS, 255 * 23 // 16)
        self.assertEqual(rt.BUCKETS & (rt.BUCKETS - 1), 0)
        self.assertLess(rt.SEGMENT * 2, 98)
        self.assertLess(rt.SEGMENT * (255 * 23 // 16), 65534)
        self.assertLessEqual(rt.GENERATION + 4, rt.SCRATCH)
        self.assertLessEqual(rt.END, GAME_BYTES)

    def test_search_relocation_fields(self):
        fields = []
        blob = rt._search(0x700000, fields)
        self.assertEqual(len(set(fields)), len(fields))
        absolute = {struct.unpack_from("<I", blob, n)[0] for n in fields}
        self.assertEqual(absolute, {0x5202E4, 0x52556C, 0x415347, 0x415661, 0x415A91, 0x43FC42, 0x4433A8})
        self.assertTrue(blob.endswith(bytes.fromhex("61 c20400")))

    def test_marker_call_is_relative_and_preserves_the_native_store(self):
        body = rt._draw_step(0x700000, 0x712345)
        call = body.index(b"\xe8")
        self.assertEqual(0x700000 + call + 5 + struct.unpack_from("<i", body, call + 1)[0], 0x712345)
        self.assertEqual(body, rt._draw_step(0x1700000, 0x1712345))
        self.assertTrue(body.startswith(bytes.fromhex("8b4a04 3b542440")))
        self.assertTrue(body.endswith(bytes.fromhex("58 894c2444")))


class NativeRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if PARENT is None:
            raise unittest.SkipTest("local parent not requested")
        plan = PatchPlan(PARENT.read_bytes())
        for module in (native_memory, native_planes, native_neighbors, native_costs, rt):
            module.install(plan)
        cls.raw = plan.build()
        cls.symbols = plan.symbols

    def cpu(self, base=BASES[1]):
        return RouteCPU(self.raw, base, self.symbols)

    def test_seed_13_scout_saves_one_point_by_skipping_a_woodland_cell(self):
        from src.world200 import landscape
        from src.world200.generator import generate_world
        from src.world200.native_start import transpose_cells

        world = generate_world(13, revision=landscape.REVISION)
        terrain = transpose_cells(world.to_world_buffers().terrain, 14)
        for base in BASES:
            c = self.cpu(base)
            c.cpu.mem_write(GD + TERRAIN, terrain)
            c.write(GD + OCCUPANCY, "H", 0xFFFF)
            c.write(address(OCCUPANCY, 49, 40, 2), "H", 0)
            c.write(ARMY, "HHBBh", 49, 40, 1, 0, world.armies[0].units[0])
            self.assertEqual(c.order((51, 42)), 1)
            self.assertEqual(c.queue(), [(49, 41, 4), (50, 42, 9), (51, 42, 15)])
            self.assertEqual(c.advance(36), (51, 42, 21))
            self.assertEqual(c.queue(), [])

    def test_draw_decodes_only_the_live_cross_at_both_load_bases(self):
        for base in BASES:
            c = self.cpu(base)

            def paint(index, expected):
                sp = STACK + 0xF000
                c.write(sp + 0x40, "II", Q, 0xDEADC0DE)
                registers = dict(EAX=c.read(Q)-1-index, EDX=Q+index*4, EBX=0xFFFFFFFF,
                                 EDI=177, ESI=161, EBP=0xABCDEF)
                order = bytes(c.cpu.mem_read(Q, 404))
                tag = c.tag()
                c.invoke(0x4184E9, stop=0x4184F0, **registers)
                self.assertEqual(c.read(sp + 0x44), expected)
                self.assertEqual(c.cpu.reg_read(c.reg["ECX"]), expected)
                for reg, value in dict(registers, ESP=sp).items():
                    self.assertEqual(c.cpu.reg_read(c.reg[reg]), value, reg)
                self.assertEqual(c.cpu.mem_read(Q, 404), order)
                self.assertEqual(c.tag(), tag)

            with self.subTest(base=hex(base)):
                self.assertEqual(c.order((177, 161)), 1)
                paint(0, 0xFFFF0000 | 161 << 8 | 177)
                paint(1, c.read(Q + 8))
                paint(c.read(Q)-1, c.read(Q + c.read(Q)*4))
                for offset, fmt, changed in ((1, "B", 0), (4, "B", 199), (8, "I", 0)):
                    record = bytes(c.cpu.mem_read(TAG, 16))
                    c.write(TAG + offset, fmt, changed)
                    paint(0, c.read(Q + 4))
                    c.cpu.mem_write(TAG, record)
                self.assertEqual(c.order((3, 1)), 1)
                paint(0, c.read(Q + 4))

    def test_queued_ai_move_click_confirmation_and_action_points(self):
        for base in BASES:
            with self.subTest(base=hex(base)):
                c = self.cpu(base)
                c.write(TYPE_DATA + c.delta + 30, "B", 1)
                self.assertEqual(c.order(), 1)
                self.assertEqual(c.queue(), [(v, v, v) for v in range(1, 49)])
                self.assertEqual(c.tag(), (1, 1, 199, 199, 48, 48, 0, 0, 1, 0))
                # Normal terrain uses the near-object rule, one step short.
                self.assertEqual(c.call(0x453E60, 0, 199, 199, limit=BUDGET), 198)
                self.assertEqual(c.order(), 1)
                self.assertEqual(c.read(GD + rt.GENERATION), 1)
                self.assertEqual(c.call(0x415CD0, Q, 199, 199), 1)
                self.assertEqual(c.call(0x415CD0, Q, 48, 48), 0)
                click = c.invoke(0x409B9E, stop=0x409BA4, EDX=Q)
                self.assertEqual(click & 0xFFFF, 0xC7C7)
                self.assertEqual(c.advance(17), (17, 17, 0))
                self.assertEqual(c.queue(), [(17 + v, 17 + v, v) for v in range(1, 32)])
                self.assertEqual(c.advance(90), (107, 107, 0))
                self.assertEqual(c.tag()[4:6], (144, 144))
                self.assertEqual(c.advance(120), (199, 199, 28))
                self.assertEqual(c.queue(), [])
                self.assertEqual(c.tag(), (0,) * 10)
                self.assertEqual(c.read(GD + rt.GENERATION), 4)
                occupancy = bytearray(b"\xff\xff" * 40000)
                occupancy[-2:] = b"\0\0"
                self.assertEqual(c.cpu.mem_read(GD + OCCUPANCY, len(occupancy)), occupancy)

    def test_high_unsigned_index_and_wide_winding_cost(self):
        c = self.cpu()
        # A one-cell snake, with alternating gates. Distances must exceed
        # both legacy WORD sentinels. An unsigned index above 32767 is needed.
        walls = bytearray(40000)
        for y in range(1, 200, 2):
            gate = 199 if y % 4 == 1 else 0
            for x in range(200):
                walls[x * 200 + y] = 0 if x == gate else 2
        c.cpu.mem_write(GD + TRAPS, bytes(walls))
        self.assertEqual(c.order((0, 198)), 1)
        self.assertEqual(c.queue(), [(v, 0, v * 7) for v in range(1, 49)])
        self.assertGreater(c.read(GD + rt.SCRATCH + 8), 19000)
        self.assertGreater(c.read(GD + rt.SCRATCH + rt.DIST + 198 * 4), 65535)
        self.assertEqual(c.call(0x453E60, 0, 0, 198, limit=BUDGET), 999)
        c.write(GD + TRAPS + 199 * 200 + 1, "B", 2)
        self.assertEqual(c.call(rt.SEARCH, 0, 0, 0, 0, args=(198,), limit=BUDGET), 0)
        self.assertEqual(c.call(0x453E60, 0, 0, 198, limit=BUDGET), 1000)
        self.assertEqual(c.read(GD + OCCUPANCY, "H"), 0)
        self.assertEqual(c.tag()[2:4], (0, 198))  # failed probes preserve the order

    def test_corner_bridge_and_new_obstacle(self):
        c = self.cpu()
        for x, y in ((0, 0), (1, 0), (1, 1)):
            c.write(address(TERRAIN, x, y, 14) + 4, "H", 0)
        self.assertEqual(c.order((1, 1)), 1)
        self.assertEqual(c.queue(), [(1, 0, 2), (1, 1, 4)])
        self.assertEqual(c.order((199, 199)), 1)
        self.assertEqual(c.tag()[0], rt.TILE)
        # A newly occupied final target makes the next segment fail closed.
        c.write(address(OCCUPANCY, 199, 199, 2), "H", 32768)
        c.write(ARMY, "HH", *c.tag()[4:6])
        c.write(Q, "I", 0)
        self.assertEqual(c.invoke("refill", ESI=ARMY), 0)
        self.assertEqual(c.tag(), (0,) * 10)
        self.assertEqual(c.read(Q), 0)

    def test_approaches_and_replaced_building(self):
        c = self.cpu()
        x, y = 188, 171
        building = GD + rt.BUILDINGS + 7 * rt.BUILDING_STRIDE
        c.write(building, "BBBBB", x, y, 1, 0, 1)
        for dx in (0, 1):
            for dy in (0, 1):
                c.write(address(OCCUPANCY, x + dx, y + dy, 2), "H", 32775)
        before = bytes(c.cpu.mem_read(GD + TERRAIN, 40000 * 14 + 0x20000))
        for mode, wrapper in ((rt.NEAR_TILE, 0x415210), (rt.BUILDING, 0x415450),
                              (rt.NEAR_BUILDING, 0x415970)):
            result = c.call(wrapper, 0, x if mode == rt.NEAR_TILE else 7, y, limit=BUDGET)
            self.assertNotEqual(result, 0)
            self.assertEqual(c.read(result), 48)
            self.assertEqual(c.cpu.mem_read(GD + TERRAIN, len(before)), before)
            c.invoke("publish", ESI=result, EDI=Q)
            c.cpu.mem_write(Q, bytes(c.cpu.mem_read(result, 404)))
            self.assertEqual(c.tag()[:4], (mode, 1, x, y))
            self.assertEqual(c.tag()[-1], 0 if mode == rt.NEAR_TILE else 7)
        c.write(ARMY, "HH", *c.tag()[4:6])
        c.write(Q, "I", 0)
        c.write(address(OCCUPANCY, x, y, 2), "H", 32776)
        self.assertEqual(c.invoke("refill", ESI=ARMY), 0)
        self.assertEqual(c.tag(), (0,) * 10)
        c.write(building, "B", 199)
        self.assertEqual(c.call(0x415450, 0, 7), 0)

    def test_reverse_weighted_search_matches_independent_distance(self):
        c = self.cpu()
        source, target = (199, 197), (3, 37)
        start, goal = (x * 200 + y for x, y in (source, target))
        c.write(GD + OCCUPANCY, "H", 65535)
        c.write(ARMY, "HH", *source)
        c.write(address(OCCUPANCY, *source, 2), "H", 0)
        terrain, traps, costs = bytearray(40000 * 14), bytearray(40000), bytearray(40000)
        for i in range(40000):
            x, y = divmod(i, 200)
            road = (7 * x + 11 * y) % 23 < 7
            blocked = (17 * x + 37 * y) % 57 < 8 and i not in (start, goal)
            traps[i] = 2 if blocked else 0
            costs[i] = 0 if blocked or i == start else 3 if road else 7
            struct.pack_into("<HHH", terrain, i * 14, 0, 65535, 0 if road else 65535)
        c.cpu.mem_write(GD + TERRAIN, bytes(terrain))
        c.cpu.mem_write(GD + TRAPS, bytes(traps))
        # A separate binary heap uses only the fixture's terrain and traps.
        distance = [float("inf")] * 40000
        distance[start] = 0
        heap = [(0, start)]
        while heap:
            d, i = heapq.heappop(heap)
            if distance[i] != d:
                continue
            if i == goal:
                break
            x, y = divmod(i, 200)
            for nx in range(max(0, x - 1), min(200, x + 2)):
                for ny in range(max(0, y - 1), min(200, y + 2)):
                    j = nx * 200 + ny
                    if not costs[j]:
                        continue
                    step = costs[j] * 23 // 16 if nx != x and ny != y else costs[j]
                    if distance[j] > d + step:
                        distance[j] = d + step
                        heapq.heappush(heap, (distance[j], j))
        self.assertNotEqual(distance[goal], float("inf"))
        self.assertNotEqual(c.call(rt.SEARCH, 0, *source, target[0],
                                   args=(target[1],), limit=BUDGET), 0)
        scratch = GD + rt.SCRATCH
        self.assertEqual(bytes(c.cpu.mem_read(scratch + rt.COST, 40000)), bytes(costs))
        self.assertEqual(c.read(scratch + rt.DIST + 4 * goal), distance[goal])
        count = c.read(scratch + 8)
        self.assertGreater(count, 100)
        self.assertLess(count, 40000)
        reverse = struct.unpack(f"<{count}I", c.cpu.mem_read(scratch + rt.TRACE, 4 * count))
        self.assertEqual(reverse[0], goal)
        x, y = source
        cumulative = 0
        for i in reversed(reverse):
            nx, ny = divmod(i, 200)
            self.assertEqual(max(abs(x - nx), abs(y - ny)), 1)
            self.assertGreater(costs[i], 0)
            cumulative += costs[i] * 23 // 16 if x != nx and y != ny else costs[i]
            self.assertEqual(distance[i], cumulative)
            x, y = nx, ny

    def test_temple_and_port_handoff(self):
        for mode, site, x in ((rt.TEMPLE, 0x43FBA0, 199), (rt.PORT, 0x443240, 198)):
            with self.subTest(mode=mode):
                c = self.cpu()
                c.write(GD + 0x8F286, "iiii", 198, 198, 0, 1)
                before = bytes(c.cpu.mem_read(GD + TERRAIN, 40000 * 14))
                path = c.call(site, 0, x, 198, limit=BUDGET)
                self.assertNotEqual(path, 0)
                c.invoke("publish", ESI=path, EDI=Q)
                c.cpu.mem_write(Q, bytes(c.cpu.mem_read(path, 404)))
                self.assertEqual(c.tag()[:4], (mode, 1, x, 198))
                c.write(ARMY, "HH", *c.tag()[4:6])
                c.write(Q, "I", 0)
                self.assertEqual(c.invoke("refill", ESI=ARMY), 1)
                self.assertEqual(c.tag()[:4], (mode, 1, x, 198))
                self.assertEqual(c.tag()[8], 2)
                self.assertEqual(bytes(c.cpu.mem_read(GD + TERRAIN, len(before))), before)
                if mode == rt.PORT:
                    c.write(GD + 0x8F286, "ii", 197, 197)
                    c.write(ARMY, "HH", *c.tag()[4:6])
                    c.write(Q, "I", 0)
                    self.assertEqual(c.invoke("refill", ESI=ARMY), 0)
                    self.assertEqual(c.tag(), (0,) * 10)

    def test_slot_lifecycle_and_explicit_replacement(self):
        c = self.cpu()
        self.assertEqual(c.order(), 1)
        self.assertEqual(c.order((3, 5)), 1)
        self.assertEqual(c.tag(), (0,) * 10)
        self.assertEqual(c.queue()[-1][:2], (3, 5))
        self.assertEqual(c.order(), 1)
        second = ARMY + STRIDE
        for start, stop, registers in (
            (0x409C27, 0x409C32, dict(EAX=GD, EBP=0)),  # stopped/failed human order
            (0x40F730, 0x40F735, dict(EAX=ARMY)),       # killed
            (0x40F800, 0x40F805, dict(EAX=ARMY)),       # removed
            (0x40F4FA, 0x40F504, dict(ECX=ARMY)),       # reused
            (0x422D95, 0x422D9C, dict(EBP=ARMY)),       # merged target
            (0x42321D, 0x423224, dict(EBP=ARMY, EBX=second)),  # split
        ):
            with self.subTest(start=hex(start)):
                for slot in (0, 1):
                    c.write(TAG + slot * 16, "I", 1)
                    c.write(Q + slot * STRIDE, "I", 10)
                c.invoke(start, stop=stop, **registers)
                self.assertEqual(c.tag(), (0,) * 10)
                self.assertEqual(c.read(Q), 0)
                self.assertEqual(c.read(TAG + 16), int(start != 0x42321D))
                self.assertEqual(c.read(Q + STRIDE), 0 if start == 0x42321D else 10)

    def test_stale_route_fails_closed_and_legacy_refills_once(self):
        c = self.cpu()
        self.assertEqual(c.order(), 1)
        tag = bytes(c.cpu.mem_read(TAG, 16))
        queue = bytes(c.cpu.mem_read(Q, 404))
        for field, fmt, value in ((TAG + 1, "B", 3), (TAG + 8, "I", 0),
                                  (TAG + 8, "I", 2), (TAG + 4, "B", 5),
                                  (Q, "I", 101), (Q, "I", 0), (ARMY + 6, "h", -1)):
            c.cpu.mem_write(Q, queue)
            c.cpu.mem_write(TAG, tag)
            c.write(field, fmt, value)
            c.invoke("check", ESI=ARMY)
            self.assertEqual(c.read(Q), 0)
            self.assertEqual(c.read(TAG), 0)
        c.write(ARMY + 6, "h", 0)
        c.cpu.mem_write(TAG, tag)
        c.write(TAG + 4, "H", 0)
        c.write(Q + 4, "H", 0)
        c.write(Q + 400, "I", rt.LEGACY_QUEUE)
        c.write(ARMY + 14, "B", 100)
        self.assertEqual(c.call(0x411F60, 0, limit=BUDGET), 1)
        self.assertEqual(c.read(Q), 48)
        self.assertEqual(c.read(Q + 400), 0)
        self.assertEqual(c.tag()[8], 2)
        self.assertEqual(c.call(0x411F60, 0), 1)
        self.assertEqual(c.tag()[8], 2)

    def test_source_target_bounds_and_exhausted_generation(self):
        c = self.cpu()
        for slot, x, y, gx, gy in ((500, 0, 0, 1, 1), (0, -1, 0, 2, 2), (0, 0, 200, 1, 1),
                                    (0, 1, 0, 2, 2), (0, 0, 0, 200, 1), (0, 0, 0, 1, 200)):
            self.assertEqual(c.call(rt.SEARCH, slot, x, y, gx, args=(gy,)), 0)
        c.write(GD + rt.GENERATION, "I", 0xFFFFFFFF)
        self.assertEqual(c.order(), 0)
        self.assertEqual(c.read(GD + rt.GENERATION), 0xFFFFFFFF)
        self.assertEqual(c.read(Q), 0)
        self.assertEqual(c.tag(), (0,) * 10)
        self.assertEqual(c.order((1, 0)), 1)
        self.assertEqual(c.queue(), [(1, 0, 7)])
        self.assertEqual(c.read(GD + rt.GENERATION), 0xFFFFFFFF)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--parent", type=Path)
    options, rest = parser.parse_known_args()
    PARENT = options.parent
    unittest.main(argv=[sys.argv[0], *rest])
