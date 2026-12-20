"""Check native World200 neighbor guards without launching the game."""

from __future__ import annotations

import argparse
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.world200 import native_costs, native_memory, native_neighbors as edges, native_planes
from src.world200 import native_routes as rt
from src.world200.patch_plan import OCCUPANCY, TERRAIN, TRAPS, PatchPlan
from tools.test_world200_native_routes import ARMY, BASES, GD, STACK, STRIDE, TYPE_DATA, RouteCPU, address

PARENT = None
CORNERS = ((0, 0), (0, 199), (199, 0), (199, 199), (71, 0), (190, 199), (0, 121), (199, 153))
NEIGHBORS = ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1),
             (-1, 0), (-1, -1), (-1, -1), (0, -1), (1, -1), (0, -1))


def legal(x, y):
    return 0 <= x < 200 and 0 <= y < 200


def native_distance(squared):
    # 415E40 stops as soon as the integer estimate and quotient differ
    # by at most one. For example, 74 yields 9 while 77 yields 8.
    if squared < 4:
        return 1
    estimate = 2 + squared // 20
    while abs(estimate - squared // estimate) > 1:
        estimate = (estimate + squared // estimate) // 2
    return estimate


def radius(center_x, center_y, distance, *, hide=False):
    for i in range(-distance, distance):
        for j in range(-distance, distance):
            dx, dy = (j, i) if hide else (i, j)
            x, y = center_x + dx, center_y + dy
            if legal(x, y) and native_distance(dx * dx + dy * dy) <= distance:
                yield address(OCCUPANCY, x, y, 2)


class NeighborContract(unittest.TestCase):
    def test_limit_opcodes_and_native_continuations(self):
        class Record:
            def __init__(self):
                self.edits = {}
                self.hooks = {}

            def edit(self, va, before, after, reason):
                self.edits[va] = before, after

            def hook(self, va, before, body, reason, *, fixups=(), resume=True):
                self.hooks[va] = body(0x700000), tuple(fixups)

        plan = Record()
        edges.install(plan)
        limits = edges.ARMY_LIMITS + edges.BUILDING_LIMITS
        self.assertEqual(len(set(site for site, old in limits)), len(limits))
        for site, opcode in limits:
            old, new = plan.edits[site]
            self.assertEqual(bytes.fromhex(opcode), old)
            if len(old) == 2:
                self.assertEqual(new, b"\x73" + old[1:])
            else:
                self.assertEqual(new, b"\x0f\x83" + old[2:])
        for site, reject in ((0x4441C3, 0x444258), (0x4441E1, 0x444258),
                             (0x443FA7, 0x44409E), (0x443FBF, 0x44409E),
                             (0x444320, 0x4443A9), (0x424502, 0x424B90)):
            body, fields = plan.hooks[site]
            self.assertEqual(body[-6:-4], b"\x0f\x83")
            self.assertEqual(0x700000 + len(body) + struct.unpack("<i", body[-4:])[0], reject)
            self.assertEqual(fields, (5,) if site == 0x4441C3 else ())


class NativeNeighbors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if PARENT is None:
            raise unittest.SkipTest("local parent not requested")
        plan = PatchPlan(PARENT.read_bytes())
        for module in (native_memory, native_planes, edges, native_costs, rt):
            module.install(plan)
        cls.raw = plan.build()
        cls.symbols = plan.symbols

    def observe(self, base):
        c = RouteCPU(self.raw, base, self.symbols)
        c.cpu.mem_write(GD + OCCUPANCY, b"\xff\xff" * 40000)
        reads = []

        def observe(cpu, access, addr, size, value, state):
            reads.append((cpu.reg_read(c.reg["EIP"]) - c.delta, addr))

        c.cpu.hook_add(c.unicorn.UC_HOOK_MEM_READ, observe,
                       begin=ARMY, end=GD + TRAPS + 40000 + 0x1000)
        return c, reads

    def test_exact_native_visibility_reads_at_edges(self):
        for base in BASES:
            c, reads = self.observe(base)
            c.write(TYPE_DATA + c.delta + 70, "B", 4)
            for value in range(129):
                self.assertEqual(native_distance(value), c.call(0x415E40, value))
            for x, y in CORNERS:
                c.write(ARMY, "HH", x, y)
                for level in (0, 3):
                    with self.subTest(base=hex(base), x=x, y=y, level=level):
                        c.write(ARMY + 18, "B", level)
                        reads.clear()
                        self.assertEqual(c.call(0x444150, 0), 0)
                        expected = [address(OCCUPANCY, x + dx, y + dy, 2)
                                    for dx, dy in NEIGHBORS if legal(x + dx, y + dy)]
                        self.assertEqual([a for ip, a in reads if ip == 0x4441E7], expected)
                        self.assertEqual([a for ip, a in reads if ip == 0x444350],
                                         list(radius(x, y, 4)) if level == 3 else [])
                reads.clear()
                # Run just the radius scan, stopping before speech and redraw.
                c.invoke(0x443F6D, ESI=ARMY, stop=0x44403C)
                self.assertEqual([a for ip, a in reads if ip == 0x443FC5],
                                 list(radius(x, y, 8, hide=True)))

    def test_last_slot_and_invalid_records(self):
        c, reads = self.observe(BASES[1])
        for site, limit in ((0x444150, 500), (0x443EB0, 500), (0x457C00, 100)):
            for bad in (-1, limit):
                reads.clear()
                self.assertEqual(c.call(site, bad), 0)
                self.assertEqual(reads, [])
        c.write(ARMY + STRIDE * 499, "HHBBh", 1, 0, 1, 0, 0)
        for slot in (499, 500, 32768, 65535):
            c.write(address(OCCUPANCY, 1, 0, 2), "H", slot)
            reads.clear()
            c.call(0x444150, 0)
            self.assertEqual([a for ip, a in reads if ip == 0x44420B],
                             [ARMY + STRIDE * 499 + 6] if slot == 499 else [])
        for slot in (99, 100):
            target = GD + rt.BUILDINGS + slot * rt.BUILDING_STRIDE
            c.write(target, "BBBBB", 199, 0, 1, 0, 1)
            c.write(address(OCCUPANCY, 199, 0, 2), "H", 32768 + slot)
            reads.clear()
            self.assertEqual(c.call(0x423CF0, 199, 2), int(slot == 99))
            self.assertEqual([a for ip, a in reads if ip == 0x423D46],
                             [target + 4] if slot == 99 else [])

    def test_build_footprints_and_perimeters(self):
        c, reads = self.observe(BASES[1])
        for kind, width in ((0, 1), (1, 2), (2, 2), (3, 1)):
            for x, y in ((0, 0), (198, 198), (199, 199), (150, 0), (199, 39)):
                with self.subTest(kind=kind, x=x, y=y):
                    c.write(ARMY, "HH", x, y)
                    c.write(0x5202EC + c.delta, "I", 3)
                    reads.clear()
                    c.call(0x41DBA0, x, y, 0, kind)
                    self.assertEqual(c.read(0x5202EC + c.delta), 3)
                    footprint = []
                    ring = []
                    if legal(x + width - 1, y + width - 1):
                        footprint = [(x + dx, y + dy) for dx in range(width) for dy in range(width)]
                        if kind != 3:
                            ring = [(i, j) for i in range(x - 1, x + width + 1)
                                    for j in range(y - 1, y + width + 1) if legal(i, j)]
                    self.assertEqual([a for ip, a in reads if ip == 0x41DCB4],
                                     [address(OCCUPANCY, i, j, 2) for i, j in footprint])
                    self.assertEqual([a for ip, a in reads if ip == 0x42B747],
                                     [address(TRAPS, i, j, 1) for i, j in footprint])
                    self.assertEqual([a for ip, a in reads if ip == 0x41DE13],
                                     [address(OCCUPANCY, i, j, 2) for i, j in ring])
        c.write(ARMY, "HH", 198, 198)
        c.write(address(TRAPS, 199, 198, 1), "B", 2)
        reads.clear()
        self.assertEqual(c.call(0x41DBA0, 198, 198, 0, 1), 0)
        self.assertEqual(c.read(0x5202EC + c.delta), 3)
        self.assertEqual([a for ip, a in reads if ip == 0x42B747],
                         [address(TRAPS, x, y, 1) for x, y in ((198, 198), (198, 199), (199, 198))])

    def test_port_collection_and_approach_edges(self):
        c, reads = self.observe(BASES[1])
        for x, y in ((0, 0), (198, 198), (57, 198), (198, 31), (199, 121), (197, 199), (-1, 0)):
            c.write(GD + 0x8F286, "iiii", x, y, 0, 1)
            reads.clear()
            self.assertEqual(c.call(0x443550), 0)
            valid = 0 <= x < 199 and 0 <= y < 199
            expected = [address(OCCUPANCY, i, j, 2) for i in range(x - 1, x + 3)
                        for j in range(y - 1, y + 3) if valid and legal(i, j)]
            self.assertEqual([a for ip, a in reads if ip == 0x44382E], expected)
            if not valid:
                self.assertEqual(c.call(0x443240), 0)
        c.cpu.mem_write(GD + OCCUPANCY, bytes(80000))
        for x, y in ((0, 0), (198, 198), (77, 198), (198, 51)):
            reads.clear()
            c.write(STACK + 0xF00C, "II", x, y)
            c.invoke(0x443611, ESI=0, EDI=0, EBP=0, stop=0x443654)
            expected = [address(OCCUPANCY, i, j, 2) for i in range(x - 1, x + 3)
                        for j in range(y - 1, y + 3) if legal(i, j)
                        and not (x <= i < x + 2 and y <= j < y + 2)]
            self.assertCountEqual([a for ip, a in reads if ip == 0x443633], expected)
        for site in (0x415210, 0x43FBA0):
            for slot, x, y in ((500, 7, 8), (0, 200, 1), (0, 12, 200), (0, 0, -1)):
                reads.clear()
                self.assertEqual(c.call(site, slot, x, y), 0)
                self.assertEqual(reads, [])
        for site in (0x408140, 0x408200, 0x4082F0, 0x408390, 0x42B3F0):
            for x, y in ((200, 0), (0, -1), (-1, 200)):
                reads.clear()
                self.assertEqual(c.call(site, x, y), 0)
                self.assertEqual(reads, [])

    def test_road_lookups_never_wrap_y(self):
        probes = ((0x423BB0, -1, 0), (0x423C50, 1, 0), (0x423CF0, 0, -1), (0x423E10, 0, 1))
        for base in BASES:
            c, reads = self.observe(base)
            for x, y in CORNERS + ((77, 1), (188, 2), (121, 177), (200, 1), (2, -1), (-1, 2)):
                for site, dx, dy in probes:
                    with self.subTest(base=hex(base), x=x, y=y, site=hex(site)):
                        reads.clear()
                        self.assertEqual(c.call(site, x, y), 0)
                        expected = []
                        if legal(x, y) and legal(x + dx, y + dy):
                            if dy == -1 and y >= 2:
                                expected.append(address(OCCUPANCY, x, y - 2, 2))
                            expected.append(address(TERRAIN, x + dx, y + dy, 14) + 4)
                        self.assertEqual([a for ip, a in reads], expected)

    def test_outside_road_construction_exits_before_lookup(self):
        c, reads = self.observe(BASES[1])
        for x, y in ((-1, 0), (0, -1), (200, 1), (2, 200)):
            reads.clear()
            for site in (0x423E90, 0x423F30, 0x424120):
                self.assertEqual(c.call(site, x, y), 0)
            self.assertEqual(c.call(0x424020, 1, 1, x, y), 0)
            for start, end in (((x, y), (1, 1)), ((1, 1), (x, y))):
                c.write(STACK + 0xF008, "I", start[0] & 0xFFFFFFFF)
                c.write(STACK + 0xF028, "I", start[1] & 0xFFFFFFFF)
                c.invoke(0x424502, ESI=end[0], EBP=end[1], stop=0x424B90)
            self.assertEqual(reads, [])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--parent", type=Path)
    options, rest = parser.parse_known_args()
    PARENT = options.parent
    unittest.main(argv=[sys.argv[0], *rest])
