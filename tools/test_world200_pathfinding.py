"""Synthetic routes use explicit fixture costs, never pretend to be native AI."""
from __future__ import annotations

from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.world200.model import WorldLayout
from src.world200.pathfinding import (Path as RoutePath, Route, RouteBook, Waypoint,
                                     find_path, native_segment)


def cardinal_cost(a, b):
    return 1 if abs(a[0] - b[0]) + abs(a[1] - b[1]) == 1 else 0


class SearchTests(unittest.TestCase):
    def test_native_consumer_pops_horizontal_x_then_vertical_y(self):
        # Original consumer 00454B24 decrements count, reads its DWORD at
        # +4+4*count, then subtracts army WORD +0 from BL and WORD +2 from BH.
        # Use a non-diagonal route so transposition cannot pass by symmetry.
        path = RoutePath((127, 99), (129, 100),
                         (Waypoint(128, 99, 3), Waypoint(128, 100, 5), Waypoint(129, 100, 8)), 4)
        data = native_segment(path).data
        remaining, = struct.unpack_from("<I", data)
        x, y = 127, 99
        observed = []
        while remaining:
            remaining -= 1
            native_word, = struct.unpack_from("<I", data, 4 + 4 * remaining)
            next_x, next_y = native_word & 255, (native_word >> 8) & 255
            observed.append((next_x - x, next_y - y, native_word >> 16))
            x, y = next_x, next_y
        self.assertEqual(observed, [(1, 0, 3), (0, 1, 5), (1, 0, 8)])
        self.assertEqual((x, y), (129, 100))

    def test_route_crosses_old_grid_and_signed_coordinate_boundaries(self):
        path = find_path(WorldLayout(), (0, 199), (199, 199), cardinal_cost)
        self.assertEqual(path.total_cost, 199)
        self.assertEqual(len(path.steps), 199)
        segment = native_segment(path)
        self.assertEqual((len(segment.data), segment.end, segment.continues), (404, (100, 199), True))
        count, = struct.unpack_from("<I", segment.data)
        native_next = struct.unpack_from("<BBH", segment.data, 4 * count)
        native_last = struct.unpack_from("<BBH", segment.data, 4)
        self.assertEqual(native_next, (1, 199, 1))
        self.assertEqual(native_last, (100, 199, 100))

    def test_wide_cost_search_and_segments_never_use_native_sentinels(self):
        def cost(a, b):
            return 1000 * cardinal_cost(a, b)
        path = find_path(WorldLayout(), (0, 0), (199, 0), cost)
        self.assertEqual(path.total_cost, 199000)
        segment = native_segment(path)
        self.assertEqual(segment.end, (65, 0))
        self.assertEqual(struct.unpack_from("<BBH", segment.data, 4), (65, 0, 65000))
        self.assertTrue(segment.continues)

    def test_route_takes_cheaper_detour_and_honors_blocked_diagonal(self):
        def cost(a, b):
            if not cardinal_cost(a, b):
                return 0
            return 100 if b == (1, 0) else 1
        path = find_path(WorldLayout(3, 2), (0, 0), (2, 0), cost)
        self.assertEqual(path.total_cost, 4)
        self.assertEqual([(s.x, s.y) for s in path.steps], [(0, 1), (1, 1), (2, 1), (2, 0)])
        self.assertIsNone(find_path(WorldLayout(2, 2), (0, 0), (1, 1), lambda a, b: 0))

    def test_long_winding_path_uses_high_flattened_indexes(self):
        # A forced 19,900-step corridor with almost every-other-row traversal.
        corridor = []
        for y in range(0, 200, 2):
            row = [(x, y) for x in (range(200) if y % 4 == 0 else range(199, -1, -1))]
            if corridor:
                corridor.append((row[0][0], y - 1))
            corridor.extend(row)
        positions = {point: index for index, point in enumerate(corridor)}
        def cost(a, b):
            return 200 if a in positions and b in positions and abs(positions[a] - positions[b]) == 1 else 0
        path = find_path(WorldLayout(), corridor[0], corridor[-1], cost)
        self.assertEqual(len(path.steps), len(corridor) - 1)
        self.assertEqual(path.total_cost, (len(corridor) - 1) * 200)
        self.assertLessEqual(path.expanded, 40000)
        self.assertGreater(WorldLayout().index(*corridor[-1]), 32767)

    def test_invalid_costs_and_forged_paths_fail_closed(self):
        for cost in (-1, True, 1.5, 65534):
            with self.assertRaises(ValueError):
                find_path(WorldLayout(2, 2), (0, 0), (1, 0), lambda a, b: cost)
        for path in (RoutePath((0, 0), (2, 0), (Waypoint(2, 0, 1),), 1),
                     RoutePath((0, 0), (1, 0), (Waypoint(1, 0, 65534),), 1),
                     RoutePath((0, 0), (2, 0), (Waypoint(1, 0, 1),), 1)):
            with self.assertRaises(ValueError):
                native_segment(path)


class ContinuationTests(unittest.TestCase):
    def test_continue_replans_and_arrival_clears_destination(self):
        book = RouteBook(WorldLayout(), (Route(0, 3, 0, 199, 199),))
        current = (0, 199)
        ends = []
        while True:
            segment = book.next_segment(0, 3, 0, current, cardinal_cost)
            if segment is None:
                break
            ends.append(segment.end)
            current = segment.end
        self.assertEqual(ends, [(100, 199), (199, 199)])
        self.assertEqual(book.snapshot(), ())

    def test_lifecycle_rejects_recycled_slots_and_ownership_changes(self):
        for generation, owner in ((4, 0), (3, 1)):
            book = RouteBook(WorldLayout(), (Route(499, 3, 0, 199, 199),))
            self.assertIsNone(book.next_segment(499, generation, owner, (0, 199), cardinal_cost))
            self.assertEqual(book.snapshot(), ())

    def test_blocked_destination_stops_without_retrying(self):
        book = RouteBook(WorldLayout(), (Route(0, 3, 0, 199, 199),))
        self.assertIsNone(book.next_segment(0, 3, 0, (0, 199), lambda a, b: 0))
        def unexpected(a, b):
            raise AssertionError("a stopped route must not be retried automatically")
        self.assertIsNone(book.next_segment(0, 3, 0, (0, 199), unexpected))

    def test_replacement_stop_and_restore(self):
        book = RouteBook(WorldLayout())
        book.order(Route(0, 1, 0, 199, 199))
        book.order(Route(0, 1, 0, 100, 99))
        self.assertEqual(book.snapshot()[0].to_record()["x"], 100)
        restored = RouteBook(WorldLayout(), book.snapshot())
        self.assertEqual(restored.snapshot(), book.snapshot())
        restored.cancel(0)
        self.assertEqual(restored.snapshot(), ())
        with self.assertRaises(ValueError):
            RouteBook(WorldLayout(), (Route(0, 1, 0, 1, 1), Route(0, 1, 0, 2, 2)))


if __name__ == "__main__":
    unittest.main()
