"""World200 plane sites and a local native seeding fixture with real entity code."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.world200 import native_costs, native_draw, native_memory, native_planes, native_start
from src.world200.generator import generate_world
from src.world200.patch_plan import FOG, OCCUPANCY, TERRAIN, TRAPS, PatchPlan
from tools.test_world200_native_costs import GD, TYPE_DATA, WorldCPU

PARENT = None


class SourceTests(unittest.TestCase):
    def test_sites_are_distinct(self):
        sites = (*native_planes.COLUMN_PRODUCTS, *native_planes.TERRAIN_PRODUCTS,
                 *native_planes.OCCUPANCY_FIELDS, *native_planes.LOWER_ROW_FIELDS,
                 *native_planes.TRAP_FIELDS,
                 *(va for _, _, rows in native_planes.STRIDES for va in rows),
                 *(va for _, rows in native_planes.TERRAIN_IMULS for va in rows))
        self.assertEqual(len(sites), len(set(sites)))
        for price in (0x43F280, 0x43F2DE):
            self.assertNotIn(price, sites)

    def test_column_code_checks_registers(self):
        class Fixture:
            def read(self, va, count):
                return bytes((0x8D, 4 + reg * 8))

            def edit(self, va, old, new, reason):
                self.old, self.new = old, new

        f = Fixture()
        for reg in range(8):
            if reg == 4:
                with self.assertRaises(ValueError):
                    native_planes._column(f, 1)
            else:
                native_planes._column(f, 1)
                self.assertEqual(f.old[2], 0xC5 + 8 * reg)
                self.assertEqual(f.new, bytes((156, 193, 224 + reg, 4, 157, 144, 144)))


# The fixture runs the real scans, player defaults, unit creation, merging,
# deletion, castle construction, visibility and camera code. These calls are
# modeled as preserving registers and returning to the immediate caller.
# No rules engine, native file, sound device, or graphics driver is started.
MODELS = {
    "rule engine": (0x451E20, 0x4521D0, 0x452250, 0x454F50, 0x455070, 0x4552D0,
                    0x455DC0, 0x455DF0, 0x456130, 0x451EC0, 0x455C90, 0x455230, 0x455200),
    "resource and presentation": (0x40C5E0, 0x418FE0, 0x40D330, 0x40D890),
    "debug output and generated building name": (0x419120, 0x41E0E0),
}


def run_start(parent: bytes, candidate: bytes, base: int):
    machine = WorldCPU(candidate, base)
    # Undo the cost-only test profile. Keep the authentic table and the
    # actual 00413B10 class initialization performed by WorldCPU.
    from src.patcher.pe_extension import inspect_pe

    pe = inspect_pe(parent)
    address = TYPE_DATA + 29
    offset = pe.file_offset(address - pe.image_base, 9)
    machine.cpu.mem_write(address + machine.delta, parent[offset:offset + 9])
    calls = Counter()
    sites = []

    def external(cpu, address, size, data):
        va = address - machine.delta
        calls[va] += 1
        if va == 0x455C90:
            sites.append((cpu.reg_read(machine.reg["EDX"]), cpu.reg_read(machine.reg["EAX"])))
        sp = cpu.reg_read(machine.reg["ESP"])
        cpu.reg_write(machine.reg["ESP"], sp + 4)
        cpu.reg_write(machine.reg["EIP"], machine.read(sp))

    for group in MODELS.values():
        for va in group:
            machine.cpu.hook_add(machine.unicorn.UC_HOOK_CODE, external,
                                 begin=va + machine.delta, end=va + machine.delta)
    result = machine.call(0x44D250, limit=80_000_000)
    if result != 1:
        raise ValueError(f"Native scenario rejected its placement at base {base:#x}")
    return machine, calls, sites


def explored(c, player):
    fog = c.cpu.mem_read(GD + FOG + 5000 * player, 5000)
    return {(x, y) for x in range(200) for y in range(200)
            if fog[x * 25 + y // 8] & (1 << (y % 8))}


class NativeTests(unittest.TestCase):
    def test_scenario(self):
        if PARENT is None:
            self.skipTest("local parent not requested")
        parent = PARENT.read_bytes()
        for seed, base in ((13, 0x400000), (0xFFFFFFFF, 0x2400000)):
            with self.subTest(seed=seed, base=hex(base)):
                world = generate_world(seed)
                plan = PatchPlan(parent, world=world)
                for module in (native_memory, native_costs, native_planes, native_draw, native_start):
                    module.install(plan)
                self.exercise(parent, plan, base)

    def exercise(self, parent, plan, base):
        world = plan.world
        machine, calls, sites = run_start(parent, plan.build(), base)
        mem = machine.cpu.mem_read
        self.assertEqual(mem(plan.symbols["world200_seeding"] + machine.delta, 1), b"\0")
        self.assertEqual((machine.read(GD + 140000), machine.read(GD + 140004)), (200, 200))
        self.assertEqual(machine.read(GD + 140017), 0xFFFFFFFF)
        self.assertEqual(machine.read(GD + 586374), 0xFFFFFFFF)
        self.assertCountEqual(sites, world.castle_sites)
        self.assertEqual(calls[0x451EC0], 1)
        self.assertEqual(calls[0x455DF0], 2)
        for army in world.armies:
            start = GD + 147174 + 725 * army.id
            self.assertEqual(struct.unpack("<HHB", mem(start, 5)), (army.column, army.row, army.owner))
            self.assertEqual(tuple(machine.read(start + 6 + n * 31, "H") for n in range(len(army.units))),
                             army.units)
        for building in world.buildings:
            start = GD + 509674 + 467 * building.id
            self.assertEqual(tuple(mem(start, 3)), (building.column, building.row, building.owner))
            self.assertEqual(machine.read(start + 438), 250)
            self.assertEqual(machine.read(start + 430, "H") & 0xFFF, 100)
            self.assertEqual(machine.read(start + 16, "H"), 0)
            player = GD + 140024 + 1423 * building.owner
            self.assertEqual((machine.read(player + 15), machine.read(player + 19)),
                             (building.column - 14, building.row - 8))
        human, ai = explored(machine, 0), explored(machine, 1)
        self.assertTrue(human)
        self.assertEqual(ai, {(199 - x, 199 - y) for x, y in human})
        for i in range(2, 5):
            self.assertFalse(explored(machine, i))
        self.assertTrue(mem(GD + FOG + 10000, 15000) == bytes(15000))
        self.assertTrue(mem(GD + 556374, 30000) == bytes(30000), "wrote legacy occupancy or traps")

        expected = world.to_world_buffers().occupancy
        actual = mem(GD + OCCUPANCY, 80000)
        for x in range(200):
            for y in range(200):
                public, native = 2 * (200 * y + x), 2 * (200 * x + y)
                if expected[public:public + 2] != actual[native:native + 2]:
                    self.fail(f"unexpected occupancy at {x},{y}")
        for x, y in ((99, 100), (100, 99), (127, 128), (128, 127), (163, 167), (163, 168),
                     (199, 183), (199, 199)):
            # Disjoint decoys would not suffice to test the legacy stride.
            cell = 200 * x + y
            machine.write(GD + TRAPS + cell, "B", 0x11)
            self.assertEqual(machine.call(0x42B730, x, y, -1), 0x11)
            self.assertEqual(machine.call(0x42B730, x, y, 4), 16)
            self.assertEqual(machine.call(0x42B730, x, y, 1), 0)
            machine.call(0x42B680, x, y)
            self.assertEqual(machine.read(GD + TRAPS + cell, "B"), 0)
            machine.write(GD + TERRAIN + cell * 14, "H", 0x2F3)
            self.assertTrue(machine.call(0x443BB0, x, y))
            machine.write(GD + TERRAIN + cell * 14, "H", 0)
            self.assertFalse(machine.call(0x443BB0, x, y))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path)
    options, rest = parser.parse_known_args()
    PARENT = options.parent
    unittest.main(argv=[sys.argv[0], *rest])
