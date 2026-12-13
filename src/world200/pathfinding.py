"""Bounded wide-cost search and native-sized route segments.

The engine adapter must supply its real movement/occupancy/bridge edge cost.
This module does not substitute a generic terrain rule for the native rules,
execute turns, or install a pathfinding hook in the game.
"""
from __future__ import annotations

from dataclasses import dataclass
import heapq
import struct
from typing import Callable

from .model import ARMY_LIMIT, PLAYER_COUNT, WorldLayout, integer

Coordinate = tuple[int, int]
EdgeCost = Callable[[Coordinate, Coordinate], int]
NEIGHBORS = ((0, -1), (-1, 0), (1, 0), (0, 1), (-1, -1), (1, -1), (-1, 1), (1, 1))
NATIVE_PATH_STEPS = 100
NATIVE_MAX_COST = 65533  # FFFE and FFFF are native distance sentinels.
U32_MAX = (1 << 32) - 1


def coordinate(layout: WorldLayout, value: Coordinate) -> Coordinate:
    if type(value) is not tuple or len(value) != 2:
        raise ValueError("a coordinate must be an (x, y) tuple")
    layout.index(*value)
    return value


@dataclass(frozen=True)
class Waypoint:
    x: int
    y: int
    cost: int


@dataclass(frozen=True)
class Path:
    start: Coordinate
    goal: Coordinate
    steps: tuple[Waypoint, ...]
    expanded: int

    @property
    def total_cost(self) -> int:
        return self.steps[-1].cost if self.steps else 0


def find_path(layout: WorldLayout, start: Coordinate, goal: Coordinate, edge_cost: EdgeCost) -> Path | None:
    """Dijkstra search; zero edge cost means blocked, including diagonal rules.

    Each settled cell is expanded at most once. At most eight edges per world
    cell enter the queue; indexes and distances never use signed 16-bit fields.
    The callback receives current and next coordinates and must use one stable
    world snapshot for the duration of this call.
    """
    if type(layout) is not WorldLayout or not callable(edge_cost):
        raise ValueError("checked layout and movement-cost callback required")
    coordinate(layout, start)
    coordinate(layout, goal)
    source, target = layout.index(*start), layout.index(*goal)
    if source == target:
        return Path(start, goal, (), 0)
    distances = [U32_MAX] * layout.cell_count
    parents = [-1] * layout.cell_count
    settled = bytearray(layout.cell_count)
    distances[source] = 0
    pending = [(0, source)]
    expanded = 0
    while pending:
        distance, current = heapq.heappop(pending)
        if settled[current] or distance != distances[current]:
            continue
        settled[current] = 1
        expanded += 1
        if current == target:
            steps = []
            while current != source:
                x, y = layout.coordinates(current)
                steps.append(Waypoint(x, y, distances[current]))
                current = parents[current]
                if current < 0 or len(steps) >= layout.cell_count:
                    raise ValueError("invalid predecessor chain")
            return Path(start, goal, tuple(reversed(steps)), expanded)
        x, y = layout.coordinates(current)
        for dx, dy in NEIGHBORS:
            nx, ny = x + dx, y + dy
            if not (0 <= nx < layout.width and 0 <= ny < layout.height):
                continue
            neighbor = layout.index(nx, ny)
            if settled[neighbor]:
                continue
            cost = integer(edge_cost((x, y), (nx, ny)), 0, NATIVE_MAX_COST, "movement edge cost")
            if cost == 0:
                continue
            total = distance + cost
            if total >= U32_MAX:
                raise ValueError("path cost exceeds unsigned 32-bit search capacity")
            if total < distances[neighbor]:
                distances[neighbor] = total
                parents[neighbor] = current
                heapq.heappush(pending, (total, neighbor))
    return None


@dataclass(frozen=True)
class NativeSegment:
    """404-byte native stack: count followed by reverse-ordered X/Y/cost.

    X is screen-horizontal, matching native army WORD +0; Y matches WORD +2.
    This tuple order is independent of the expanded bank's row-major layout.
    """
    data: bytes
    end: Coordinate
    continues: bool


def native_segment(path: Path) -> NativeSegment:
    if type(path) is not Path:
        raise ValueError("a checked path is required")
    # Validate manually constructed paths as well as find_path's return value.
    world = WorldLayout()
    coordinate(world, path.start)
    coordinate(world, path.goal)
    if type(path.steps) is not tuple:
        raise ValueError("path steps must be immutable")
    previous, previous_cost = path.start, 0
    for step in path.steps:
        if type(step) is not Waypoint:
            raise ValueError("invalid waypoint")
        coordinate(world, (step.x, step.y))
        integer(step.cost, previous_cost + 1, U32_MAX - 1, "cumulative movement cost")
        if (max(abs(step.x - previous[0]), abs(step.y - previous[1])) != 1
                or step.cost - previous_cost > NATIVE_MAX_COST):
            raise ValueError("path contains an invalid movement edge")
        previous, previous_cost = (step.x, step.y), step.cost
    if previous != path.goal:
        raise ValueError("path does not terminate at its destination")
    selected = []
    for step in path.steps[:NATIVE_PATH_STEPS]:
        if step.cost > NATIVE_MAX_COST:
            break
        selected.append(step)
    if path.steps and not selected:
        raise ValueError("first movement edge cannot fit a native route segment")
    packed = struct.pack("<I", len(selected))
    packed += b"".join(struct.pack("<BBH", step.x, step.y, step.cost) for step in reversed(selected))
    packed += bytes(4 * (NATIVE_PATH_STEPS - len(selected)))
    end = (selected[-1].x, selected[-1].y) if selected else path.start
    return NativeSegment(packed, end, len(selected) != len(path.steps))


@dataclass(frozen=True)
class Route:
    army_id: int
    army_generation: int
    owner: int
    x: int
    y: int
    purpose: str = "move"

    def validate(self, layout: WorldLayout) -> None:
        integer(self.army_id, 0, ARMY_LIMIT - 1, "army slot")
        integer(self.army_generation, 0, U32_MAX, "army generation")
        integer(self.owner, 0, PLAYER_COUNT - 1, "army owner")
        layout.index(self.x, self.y)
        if self.purpose != "move":
            raise ValueError("unsupported route purpose")

    def to_record(self) -> dict:
        return {key: getattr(self, key) for key in
                ("army_id", "army_generation", "owner", "x", "y", "purpose")}


class RouteBook:
    """Explicit movement continuation; it never schedules a turn or retries.

    The native adapter owns slot generations. Destruction, merge and split must
    invalidate the affected slots before reuse, and ownership changes cancel an
    existing order. Call next_segment only at the normal native move boundary.
    """
    def __init__(self, layout: WorldLayout, routes: tuple[Route, ...] = ()) -> None:
        if type(layout) is not WorldLayout or type(routes) is not tuple:
            raise ValueError("checked layout and immutable route list required")
        self.layout = layout
        self._routes: dict[int, Route] = {}
        for route in routes:
            if type(route) is not Route:
                raise ValueError("invalid route")
            route.validate(layout)
            if route.army_id in self._routes:
                raise ValueError("duplicate army route")
            self._routes[route.army_id] = route

    def order(self, route: Route) -> None:
        if type(route) is not Route:
            raise ValueError("invalid route")
        route.validate(self.layout)
        self._routes[route.army_id] = route

    def cancel(self, army_id: int) -> None:
        integer(army_id, 0, ARMY_LIMIT - 1, "army slot")
        self._routes.pop(army_id, None)

    def snapshot(self) -> tuple[Route, ...]:
        return tuple(self._routes[key] for key in sorted(self._routes))

    def next_segment(self, army_id: int, army_generation: int, owner: int,
                     position: Coordinate, edge_cost: EdgeCost) -> NativeSegment | None:
        integer(army_id, 0, ARMY_LIMIT - 1, "army slot")
        integer(army_generation, 0, U32_MAX, "army generation")
        integer(owner, 0, PLAYER_COUNT - 1, "army owner")
        coordinate(self.layout, position)
        route = self._routes.get(army_id)
        if route is None:
            return None
        if (army_generation, owner) != (route.army_generation, route.owner):
            self.cancel(army_id)
            return None
        if position == (route.x, route.y):
            self.cancel(army_id)
            return None
        path = find_path(self.layout, position, (route.x, route.y), edge_cost)
        if path is None:
            self.cancel(army_id)
            return None
        return native_segment(path)
