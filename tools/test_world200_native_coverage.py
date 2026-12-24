"""Check every map access of World200 scans and look-arounds, without launching the game.

The checker knows the four World200 planes, the original places of the same
planes and the gaps between them. It rejects an original stride, an access
beside the planes, a scan that misses or repeats a cell and a look-around that
wraps to the other side of the map. The public part tests the checker with the
address sequences of unrepaired code. With ``--parent`` the installed World200
code runs in Unicorn, and the unrepaired parent has to fail the same check.
"""

from __future__ import annotations

import argparse
from collections import Counter
import math
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.world200.candidate import MODULES
from src.world200.patch_plan import (FIXED_BYTES, FOG, GAME_BYTES, OCCUPANCY, ROUTES,
                                     TERRAIN, TRAPS, PatchPlan)
from tools.test_world200_native_routes import ARMY, BASES, GD, STACK, TYPE_DATA, RouteCPU

PARENT = None
SIZE = 200
PLANES = dict(terrain=(TERRAIN, 14), occupancy=(OCCUPANCY, 2), traps=(TRAPS, 1))
ORIGINAL = dict(terrain=(0, 1400, 14), occupancy=(0x87D56, 200, 2), traps=(0x8CB76, 100, 1))
FOG_COLUMN, FOG_PLAYER, PLAYERS = 25, 5000, 5
ORIGINAL_FOG, PLAYER_RECORD, ORIGINAL_FOG_BYTES = 0x22331, 0x58F, 1300
BUILDINGS = GD + 0x7C6EA
PORT = GD + 0x8F286
VIEW = (29, 16)
EVERY_CELL = Counter((x, y) for x in range(SIZE) for y in range(SIZE))
PLACES = ((150, 170), (128, 40), (99, 100), (0, 0), (198, 198), (0, 198), (198, 0),
          (77, 198), (198, 77), (0, 128))


def locate(offset: int, size: int = 1):
    """(plane, x, y, byte) of an access to the game block, None for a fixed record."""
    for name, (start, stride) in PLANES.items():
        if start <= offset < start + SIZE * SIZE * stride:
            cell, byte = divmod(offset - start, stride)
            if byte + size > stride:
                raise AssertionError(f"access across two {name} cells at +{offset:X}")
            return name, *divmod(cell, SIZE), byte
    if FOG <= offset < FOG + PLAYERS * FOG_PLAYER:
        player, rest = divmod(offset - FOG, FOG_PLAYER)
        return "fog", rest // FOG_COLUMN, rest % FOG_COLUMN * 8, player
    for name, (start, column, _) in ORIGINAL.items():
        if start <= offset < start + 100 * column:
            raise AssertionError(f"original 100x100 {name} plane at +{offset:X}")
    if (0 <= offset - ORIGINAL_FOG < PLAYERS * PLAYER_RECORD and
            (offset - ORIGINAL_FOG) % PLAYER_RECORD < ORIGINAL_FOG_BYTES):
        raise AssertionError(f"original 100x100 fog plane at +{offset:X}")
    if 0 <= offset < FIXED_BYTES or ROUTES <= offset < GAME_BYTES:
        return None
    raise AssertionError(f"access beside the planes at +{offset:X}")


def cells(accesses, plane: str, byte: int | None = None):
    found = [locate(*access) for access in accesses]
    return [(x, y) for name, x, y, b in filter(None, found)
            if name == plane and (byte is None or b == byte)]


def check_scan(accesses, plane: str, byte: int | None = None, *, repeats: int = 1) -> None:
    """A scan of the map visits every cell, none of them more often than allowed."""
    seen = Counter(cells(accesses, plane, byte))
    if seen.keys() != EVERY_CELL.keys():
        raise AssertionError(f"the scan misses {len(EVERY_CELL) - len(seen)} {plane} cells")
    if max(seen.values()) > repeats:
        raise AssertionError(f"the scan repeats {plane} cells")


def check_near(accesses, x: int, y: int, radius: int) -> int:
    """No access beside the planes and none to a cell away from the place of action."""
    count = 0
    for access in accesses:
        place = locate(*access)
        if place is None:
            continue
        count += 1
        name, cx, cy, _ = place
        slack = 7 if name == "fog" else 0  # one byte of fog holds eight cells
        if abs(cx - x) > radius or not -radius - slack <= cy - y <= radius:
            raise AssertionError(f"{name} cell {cx, cy} used for an action at {x, y}")
    return count


class CheckerContract(unittest.TestCase):
    def test_every_cell_has_one_place_in_every_plane(self):
        for name, (start, stride) in PLANES.items():
            for x, y in ((0, 0), (0, 199), (1, 0), (150, 170), (199, 199)):
                offset = start + stride * (SIZE * x + y)
                self.assertEqual(locate(offset), (name, x, y, 0))
                self.assertEqual(locate(offset + stride - 1), (name, x, y, stride - 1))
                if stride > 1:
                    with self.assertRaisesRegex(AssertionError, "across two"):
                        locate(offset + stride - 1, 2)
            check_scan([(start + stride * n, 1) for n in range(40000)], name)
        self.assertEqual(locate(FOG + 2 * FOG_PLAYER + 25 * 150 + 170 // 8), ("fog", 150, 168, 2))
        self.assertIsNone(locate(0x23EE6))
        for offset in (-1, FIXED_BYTES, TERRAIN - 1, TERRAIN + 560000, OCCUPANCY + 80000,
                       TRAPS + 40000, FOG + 25000, GAME_BYTES):
            with self.assertRaisesRegex(AssertionError, "beside"):
                locate(offset)

    def test_unrepaired_address_formulas_fail(self):
        for name, (start, column, stride) in ORIGINAL.items():
            scan = [(start + column * x + stride * y, 1) for x in range(SIZE) for y in range(SIZE)]
            with self.assertRaisesRegex(AssertionError, "original 100x100"):
                check_scan(scan, name)
            # The new place with the original column size repeats half of the cells.
            moved = PLANES[name][0]
            scan = [(moved + column * x + stride * y, 1) for x in range(SIZE) for y in range(SIZE)]
            with self.assertRaisesRegex(AssertionError, "misses"):
                check_scan(scan, name)
            # The original bounds cover a quarter of the map.
            scan = [(moved + 2 * column * x + stride * y, 1) for x in range(100) for y in range(100)]
            with self.assertRaisesRegex(AssertionError, "misses 30000"):
                check_scan(scan, name)
        with self.assertRaisesRegex(AssertionError, "original 100x100 fog"):
            locate(ORIGINAL_FOG + PLAYER_RECORD + 13 * 99 + 12)

    def test_a_look_around_may_not_wrap_at_the_edge(self):
        def around(x, y, legal):
            return [(OCCUPANCY + 2 * (SIZE * (x + dx) + y + dy), 2)
                    for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                    if not legal or 0 <= x + dx < SIZE and 0 <= y + dy < SIZE]

        for x, y, count in ((150, 170, 9), (0, 0, 4), (199, 199, 4), (0, 77, 6), (77, 199, 6)):
            self.assertEqual(check_near(around(x, y, True), x, y, 1), count)
            if count < 9:
                with self.assertRaises(AssertionError):
                    check_near(around(x, y, False), x, y, 1)


class Observer(RouteCPU):
    """Installed code with a record of every access to the map planes."""

    def __init__(self, raw, base, symbols):
        super().__init__(raw, base, symbols)
        self.accesses, self.facts = [], []
        # Facts, drawing, sound and messages are outside this contract.
        for site in (0x455C90, 0x442F60, 0x418A90, 0x418700, 0x4605D0, 0x404A40, 0x415DF0, 0x47619A):
            self.cpu.mem_write(site + self.delta, b"\x31\xc0\xc3")
        self.cpu.mem_write(0x4207B0 + self.delta, bytes.fromhex("b8ffffff7f c3"))  # late enough

        def access(cpu, kind, address, size, value, state):
            self.accesses.append((address - GD, size))

        def fact(cpu, address, size, state):
            self.facts.append((cpu.reg_read(self.reg["EAX"]), cpu.reg_read(self.reg["EDX"])))

        uc = self.unicorn
        self.cpu.hook_add(uc.UC_HOOK_MEM_READ | uc.UC_HOOK_MEM_WRITE, access,
                          begin=GD, end=GD + GAME_BYTES - 1)
        self.cpu.hook_add(uc.UC_HOOK_CODE, fact, begin=0x455C90 + self.delta, end=0x455C90 + self.delta)

    def observe(self, site, *registers, **options):
        # Code translated before a hook exists does not report its accesses.
        self.cpu.ctl_flush_tb()
        self.accesses.clear()
        result = self.call(site, *registers, limit=100000000, **options)
        return result, list(self.accesses)

    def tile(self, x, y, word=0, value=None):
        address = GD + TERRAIN + 14 * (SIZE * x + y) + 2 * word
        if value is None:
            return self.read(address, "H")
        self.write(address, "H", value)


class NativeCoverage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if PARENT is None:
            raise unittest.SkipTest("local parent not requested")
        cls.parent = PARENT.read_bytes()
        plan = PatchPlan(cls.parent)
        for module in MODULES:
            module.install(plan)
        cls.raw, cls.symbols = plan.build(), plan.symbols

    def cpu(self, base=BASES[1]):
        return Observer(self.raw, base, self.symbols)

    def test_whole_map_scans_visit_every_cell(self):
        for base in BASES:
            c = self.cpu(base)
            sites = {(0, 0), (150, 170), (128, 40), (99, 100), (199, 0), (199, 199)}
            for n, (x, y) in enumerate(sites):
                c.tile(x, y, 0, (707, 711)[n % 2])
            _, seen = c.observe(0x41DB20)
            check_scan(seen, "terrain", 0)
            self.assertEqual(sorted(c.facts), sorted(sites))
            result, seen = c.observe(0x40F3C0, 499)  # army index that is on no cell
            check_scan(seen, "occupancy")
            self.assertEqual(result, 0)
            c.write(GD + OCCUPANCY + 2 * (SIZE * 150 + 170), "H", 499)
            self.assertEqual(c.call(0x40F3C0, 499, limit=100000000), 1)
            _, seen = c.observe(0x442D90)  # no harbour on the map
            check_scan(seen, "terrain", 2)
            self.assertEqual(c.read(PORT, "i"), -1)
            # Village and bridge roads age on free cells only.
            c.write(GD + 0x222F6, "H", 47)
            for x, y in sites:
                c.tile(x, y, 2, 0x36D)
            c.write(GD + OCCUPANCY + 2 * (SIZE * 128 + 40), "H", 7)
            _, seen = c.observe(0x424FD0)
            check_scan(seen, "terrain", 4, repeats=7)
            occupied = {(0, 0), (150, 170), (128, 40)}  # army 0, the index above, army 7
            self.assertEqual({p: c.tile(*p, 2) for p in sites},
                             {p: 0x36D if p in occupied else 0x373 for p in sites})

    def test_harbour_is_found_and_drawn_on_its_own_cells(self):
        ready = (718, 719, 722, 724)
        empty = (720, 721, 726, 727)
        for x, y in PLACES:
            c = self.cpu()
            quad = ((x, y), (x, y + 1), (x + 1, y), (x + 1, y + 1))
            for cell, value in zip(quad, (716, 721, 726, 727)):
                c.tile(*cell, 1, value)
            c.call(0x442D90, limit=100000000)
            self.assertEqual((c.read(PORT), c.read(PORT + 4)), (x, y))
            self.assertEqual([c.tile(*cell, 1) for cell in quad], [716, 719, 722, 724])
            self.assertEqual([c.tile(*cell) for cell in quad], [715, 0, 715, 0])
            c.write(PORT + 20, "I", 0)
            for cell, value in zip(quad, ready):
                c.tile(*cell, 1, value)
            _, seen = c.observe(0x443090)
            self.assertEqual(tuple(c.tile(*cell, 1) for cell in quad), empty)
            self.assertGreater(check_near(seen, x, y, 1), 0)

    def test_animations_cover_the_view_and_nothing_else(self):
        for sx, sy in ((0, 0), (150, 170), (SIZE - VIEW[0], SIZE - VIEW[1])):
            c = self.cpu()
            c.write(GD + 0x222E8, "II", sx, sy)
            _, seen = c.observe(0x406FA0)
            # The partial row below the full ones moves too, but nothing behind the last row of the map.
            rows = range(sy, min(sy + VIEW[1] + 1, SIZE))
            self.assertEqual(set(cells(seen, "terrain")), {(x, y) for x in range(sx, sx + VIEW[0]) for y in rows})

    def test_look_arounds_stay_at_the_place_of_action(self):
        for x, y in PLACES + ((199, 199), (0, 199), (199, 0), (199, 77), (77, 199)):
            c = self.cpu()
            c.write(TYPE_DATA + c.delta + 70, "B", 4)  # sight
            c.write(ARMY, "HH", x, y)
            c.write(ARMY + 18, "B", 3)  # a veteran finds traps
            for site, radius, planes in ((0x40F900, 7, {"fog"}), (0x42B770, 5, {"traps"})):
                with self.subTest(site=hex(site), x=x, y=y):
                    _, seen = c.observe(site, 0)
                    self.assertGreater(check_near(seen, x, y, radius), 0)
                    self.assertEqual({p[0] for p in map(lambda a: locate(*a), seen) if p}, planes)
            if max(x, y) == 199:
                continue  # a large building covers two cells on each axis
            c.write(BUILDINGS, "BBBBB", x, y, 1, 1, 2)
            for site, argument in ((0x457C00, 0), (0x43E0C0, BUILDINGS)):
                with self.subTest(site=hex(site), x=x, y=y):
                    _, seen = c.observe(site, argument)
                    self.assertGreater(check_near(seen, x, y, 3), 0)

    def test_distances_across_the_map(self):
        c = self.cpu()
        for square in sorted({dx * dx + dy * dy for dx in range(SIZE) for dy in range(dx + 1)}):
            self.assertLessEqual(abs(c.call(0x415E40, square) - math.sqrt(square)), 1)
        # The rules get the number of steps. 1000 stands for "no way".
        for start, goal in (((0, 0), (199, 199)), ((199, 0), (0, 199))):
            c.write(GD + OCCUPANCY, "H", 0xFFFF)
            c.write(ARMY, "HH", *start)
            self.assertEqual(c.call(0x453E60, 0, *goal, limit=200000000), 198)

    def test_the_unrepaired_parent_fails(self):
        c = Observer(self.parent, BASES[0], {})
        _, seen = c.observe(0x41DB20)
        with self.assertRaisesRegex(AssertionError, "original 100x100 terrain"):
            check_scan(seen, "terrain", 0)
        c.write(ARMY, "HH", 60, 70)
        c.write(TYPE_DATA + c.delta + 70, "B", 4)
        _, seen = c.observe(0x40F900, 0)
        with self.assertRaisesRegex(AssertionError, "original 100x100 fog"):
            check_near(seen, 60, 70, 7)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--parent", type=Path)
    options, rest = parser.parse_known_args()
    PARENT = options.parent
    unittest.main(argv=[sys.argv[0], *rest])
