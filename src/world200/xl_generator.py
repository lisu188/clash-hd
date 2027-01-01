"""Two authored five-seat landscapes and their pre-construction contract.

This module installs no native hooks or menu entries. All coordinates are
(row, column); native consumers must transpose to (X=column, Y=row).
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace
from functools import lru_cache
import hashlib
from heapq import heappop, heappush
import struct

from . import generator as g
from . import landscape_v4 as tiles
from .model import WorldBuffers, WorldLayout, integer

REVISION = g.XL_GENERATOR_REVISION
STARTS = ((28, 100), (77, 169), (155, 143), (155, 57), (77, 31))
SITE_DELTAS = ((18, -6), (-6, 18))
TREASURE_DELTAS = ((-12, -19), (9, 9))


@dataclass(frozen=True)
class MapEntry:
    map_id: int
    name: str
    seed: int

    @property
    def native_name(self) -> bytes:
        return (self.name + " XL").encode("ascii").ljust(13, b"\0")


CATALOG = (MapEntry(20, "Valdoren", 0x56414C44), MapEntry(21, "Kharadan", 0x4B484152))


def entry(map_id: int) -> MapEntry:
    integer(map_id, 20, 21, "XL map ID")
    return CATALOG[map_id - 20]


@dataclass(frozen=True)
class Layout:
    map_id: int
    name: str
    seed: int
    generator_revision: str
    starts: tuple[tuple[int, int], ...]
    castle_sites: tuple[tuple[int, int], ...]
    terrain: bytes
    overlay: bytes
    roads: bytes
    traps: bytes
    theme: int = 0

    def to_world_buffers(self) -> WorldBuffers:
        """Unoccupied terrain with empty fog, ready for native construction."""
        validate_layout(self)
        records = bytearray(560000)
        for i, cell in enumerate(zip(*layers(self))):
            struct.pack_into("<HHHII", records, 14 * i, *cell, 0, 0)
        return WorldBuffers(WorldLayout(200, 200), bytes(records), b"\xff\xff" * 40000,
                            self.traps, bytes(25000))

    def to_map_bytes(self) -> bytes:
        validate_layout(self)
        return (b"".join(g._native_map_layer(raw, 2) for raw in
                         (self.terrain, self.overlay, self.roads))
                + g._native_map_layer(self.traps, 1) + bytes((self.theme,)))


def layers(layout):
    return tuple(struct.unpack("<40000H", raw) for raw in
                 (layout.terrain, layout.overlay, layout.roads))


def normalize_players(players: tuple[g.PlayerStart, ...]) -> tuple[g.PlayerStart, ...]:
    """Validate all five choices before creating any native object.

    Names contain up to ten encoded native bytes, represented here as Latin-1
    code points so local names round-trip without lossy Unicode conversion.
    """
    if type(players) is not tuple or len(players) != 5:
        raise ValueError("five player records are required")
    result, religion = [], 1
    for seat, player in enumerate(players):
        if type(player) is not g.PlayerStart:
            raise ValueError("invalid player record")
        integer(player.id, seat, seat, "player seat")
        if type(player.active) is not bool or type(player.human) is not bool:
            raise ValueError("player activity and controller must be boolean")
        integer(player.intelligence, 0, 2, "player difficulty")
        integer(player.religion, 0, 1, "player religion")
        if (type(player.name) is not str or not 1 <= len(player.name) <= 10
                or any(not 32 <= ord(char) <= 255 or ord(char) == 127 for char in player.name)):
            raise ValueError("player name must fit ten native bytes")
        if player.active and not player.human:
            player = replace(player, religion=religion)
            religion ^= 1
        result.append(player)
    if sum(p.active for p in players) < 2 or not any(p.active and p.human for p in players):
        raise ValueError("XL requires at least two active seats and one human")
    return tuple(result)


def participant_mask(players) -> int:
    return sum(1 << p.id for p in normalize_players(players) if p.active)


def _protected(row, column, margin=25):
    return any(abs(row-y) <= margin and abs(column-x) <= margin for y, x in STARTS)


def _compose(item: MapEntry) -> Layout:
    """Draw from shared corners. Patches never alter the five equal homelands."""
    random = g._Random(item.seed)
    ground = [tiles.GRASS] * tiles.COUNT
    reserved = bytearray(tiles.COUNT)

    def rectangle(y, x, height, width, kind, *, local=False):
        points = [(row, column) for row in range(y-2, y+height+2)
                  for column in range(x-2, x+width+2)]
        if not local and any(_protected(row, column) or reserved[row * 201 + column]
                             for row, column in points):
            return False
        for row, column in points:
            reserved[row * 201 + column] = 1
        for row in range(y, y+height):
            ground[row*201+x:row*201+x+width] = [kind] * width
        return True

    # Equal local lakes supply optional bridge crossings. The broad dry ways
    # around them remain available even for units that cannot use a bridge.
    for y, x in STARTS:
        rectangle(y-17, x-13, 11, 2, tiles.WATER, local=True)
        if item.map_id == 21:
            rectangle(y-6, x+5, 3, 5, tiles.SAND, local=True)
            rectangle(y+6, x-10, 3, 6, tiles.HILL, local=True)
    # Valdoren has a lake in the contested center; Kharadan has a traversable
    # sand basin. Both are newly drawn and leave every homeland unchanged.
    if item.map_id == 20:
        _require(rectangle(86, 88, 28, 24, tiles.WATER), "central lake overlaps a start")
    else:
        _require(rectangle(80, 80, 38, 38, tiles.SAND), "central basin overlaps a start")
    palette = ((tiles.SAND, 28), (tiles.WATER, 16), (tiles.SWAMP, 9), (tiles.HILL, 12))
    if item.map_id == 21:
        palette = ((tiles.SAND, 45), (tiles.HILL, 18), (tiles.WATER, 10), (tiles.SWAMP, 6))
    for kind, count in palette:
        made = 0
        for _ in range(600):
            height, width = 5 + random.below(12), 5 + random.below(12)
            y, x = 4 + random.below(190-height), 4 + random.below(190-width)
            made += rectangle(y, x, height, width, kind)
            if made == count:
                break

    terrain, overlay, roads = [0] * 40000, [g.EMPTY] * 40000, [g.EMPTY] * 40000
    for i in range(40000):
        corners = tuple(ground[k] for k in tiles._cell_corners(i))
        kinds = set(corners)
        if len(kinds) == 1:
            terrain[i] = tiles.FULL[corners[0]]
        else:
            high, = kinds - {tiles.GRASS}
            mask = sum((kind == high) << bit for bit, kind in enumerate(corners))
            if high == tiles.WATER:
                terrain[i], overlay[i] = tiles.FULL[tiles.WATER], tiles.SHORE[tiles.GRASS][mask]
            else:
                terrain[i] = tiles.MIX[tiles.GRASS, high][mask]

    links = bytearray(40000)

    def road(path):
        for (y, x), (ny, nx) in zip(path, path[1:]):
            a, b = y*200+x, ny*200+nx
            side = {(0, 1): 1, (0, -1): 3, (1, 0): 2, (-1, 0): 0}[ny-y, nx-x]
            links[a] |= 1 << side
            links[b] |= 1 << (side ^ 2)

    sites = []
    for y, x in STARTS:
        # Two equal-length roads leave the castle perimeter toward its sites.
        road([(y+k, x-2) for k in range(3, 19)] + [(y+18, x-k) for k in range(3, 5)])
        road([(y-2, x+k) for k in range(3, 19)] + [(y-k, x+18) for k in range(3, 5)])
        road([(y-12, x+k) for k in range(-18, -8)])
        for dy, dx in SITE_DELTAS:
            row, column = y+dy, x+dx
            sites.append((row, column))
            for oy, pattern in enumerate(g.FOUNDATIONS[0]):
                for ox, tile in enumerate(pattern):
                    terrain[(row+oy)*200+column+ox] = tile
        for dy, dx in TREASURE_DELTAS:
            terrain[(y+dy)*200+x+dx] = 752

    for i, connected in enumerate(links):
        if connected:
            roads[i] = tiles.ROADS[tiles.GRASS][connected]
    for y, x in STARTS:
        for k, piece in enumerate((877, 878, 879)):
            i = (y-12)*200 + x-14+k
            terrain[i], roads[i] = tiles.SHALLOW, piece
            terrain[i-200], terrain[i+200] = 619, 627

    def wood(y, x, height, width):
        for dy in range(height):
            for dx in range(width):
                mask = ((dy > 0 and dx > 0) | (dy > 0 and dx < width-1) << 1
                        | (dy < height-1 and dx < width-1) << 2 | (dy < height-1 and dx > 0) << 3)
                terrain[(y+dy)*200+x+dx] = tiles.WOODS[mask]

    # Keep visible scenery close to the initial castle/field units, not only
    # at the outer edge of the opening camera. Every seat receives the same
    # pair of patches; neither touches constructor or temporary-stack cells.
    if item.map_id == 20:
        for y, x in STARTS:
            wood(y-7, x+4, 4, 6)
            wood(y+5, x-11, 4, 7)
    for y, x in STARTS:
        terrain[(y-2)*200+x] = 80 if item.map_id == 20 else 751

    # Independent woods use complete shared-corner rectangles. Start areas
    # remain unchanged; ordinary detail never invents extra treasure rewards.
    for _ in range(900):
        y, x = 2+random.below(190), 2+random.below(190)
        height, width = 3+random.below(6), 3+random.below(6)
        cells = [(y+dy)*200+x+dx for dy in range(height) for dx in range(width)]
        if any(terrain[i] != 0 or roads[i] != g.EMPTY or _protected(i//200, i%200) for i in cells):
            continue
        wood(y, x, height, width)
    for i, tile in enumerate(terrain):
        if (200 <= i < 39800 and tile in (0, 4) and roads[i] == g.EMPTY
                and not _protected(i//200, i%200) and random.below(100) < 5):
            terrain[i] = ((1, 3, 67, 751, 753) if tile == 0 else (5, 6, 754, 756))[random.below(5 if tile == 0 else 4)]
    return Layout(item.map_id, item.name, item.seed, REVISION, STARTS, tuple(sites),
                  *(struct.pack("<40000H", *layer) for layer in (terrain, overlay, roads)), bytes(40000))


@lru_cache(maxsize=2)
def _canonical(map_id: int) -> Layout:
    result = _compose(entry(map_id))
    validate_layout(result, canonical=False)
    return result


def generate_layout(map_id: int) -> Layout:
    """Return immutable fixed terrain, independent of player choices."""
    return _canonical(entry(map_id).map_id)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_layout(layout: Layout, *, canonical=True) -> None:
    _require(type(layout) is Layout, "expected an XL layout")
    item = entry(layout.map_id)
    _require((layout.name, layout.seed, layout.generator_revision, layout.starts, layout.theme)
             == (item.name, item.seed, REVISION, STARTS, 0), "XL layout identity differs")
    _require(type(layout.theme) is int and type(layout.seed) is int, "invalid XL scalar type")
    for field, size in (("terrain", 80000), ("overlay", 80000), ("roads", 80000), ("traps", 40000)):
        value = getattr(layout, field)
        _require(type(value) is bytes and len(value) == size, "invalid XL " + field)
    _require(layout.traps == bytes(40000), "XL starts require empty traps")
    _require(layout.castle_sites == tuple((y+dy, x+dx) for y, x in STARTS for dy, dx in SITE_DELTAS),
             "XL site positions differ")
    if canonical:
        _require(layout == _canonical(item.map_id), "XL terrain differs from its fixed seed")
        return
    terrain, overlay, roads = layers(layout)
    tiles.validate(terrain, overlay, roads)
    # Verify a full square around each constructor's permanent/temporary cells.
    for y, x in STARTS:
        _require(all(terrain[row*200+column] == 0 and overlay[row*200+column] == roads[row*200+column] == g.EMPTY
                     for row in range(y-1, y+5) for column in range(x-1, x+5)),
                 "XL constructor clearance differs")
    costs = tiles.movement(terrain, roads)
    first = STARTS[0][0]*200+STARTS[0][1]
    reached, work = {first}, deque((first,))
    while work:
        i = work.popleft()
        y, x = divmod(i, 200)
        for ny, nx in ((y-1, x), (y+1, x), (y, x-1), (y, x+1)):
            k = ny*200+nx
            if 0 <= ny < 200 and 0 <= nx < 200 and costs[k] and k not in reached:
                reached.add(k)
                work.append(k)
    _require(len(reached) == sum(bool(cost) for cost in costs), "XL passable land is disconnected")


def _opening(layout, players):
    buildings, armies = [], []
    for player in players:
        if not player.active:
            continue
        y, x = layout.starts[player.id]
        buildings.append(g.BuildingStart(len(buildings), player.id, y, x))
        for dy, dx, units in g._FIELD_PACKAGE:
            armies.append(g.ArmyStart(len(armies), player.id, y+dy, x+dx, units))
    return g.GeneratedWorld(200, 200, layout.seed, REVISION, layout.terrain, layout.overlay,
                            layout.roads, layout.traps, players, tuple(buildings), tuple(armies),
                            layout.castle_sites, layout.theme)


def generate_world(map_id: int, players: tuple[g.PlayerStart, ...]) -> g.GeneratedWorld:
    players = normalize_players(players)
    world = _opening(generate_layout(map_id), players)
    validate_world(world)
    return world


def validate_world(world: g.GeneratedWorld) -> dict:
    _require(type(world) is g.GeneratedWorld, "expected a generated world")
    choices = normalize_players(world.players)
    _require(choices == world.players, "XL computer religions differ from setup order")
    item = next((item for item in CATALOG if item.seed == world.seed), None)
    _require(item is not None and type(world.seed) is int, "unknown XL seed")
    for field in ("width", "height", "theme"):
        _require(type(getattr(world, field)) is int, "invalid XL " + field)
    for group in (world.buildings, world.armies):
        _require(type(group) is tuple, "XL entities must be immutable")
        for entity in group:
            kind = g.BuildingStart if group is world.buildings else g.ArmyStart
            _require(type(entity) is kind, "invalid XL entity")
            fields = ("id", "owner", "row", "column", "kind", "gold", "peasants") if kind is g.BuildingStart else ("id", "owner", "row", "column")
            _require(all(type(getattr(entity, field)) is int for field in fields), "invalid XL entity field")
            units = entity.garrison if kind is g.BuildingStart else entity.units
            _require(type(units) is tuple and all(type(unit) is int for unit in units), "invalid XL units")
    layout = generate_layout(item.map_id)
    expected = _opening(layout, choices)
    _require(world == expected, "XL opening differs from the fixed landscape or equal starting assets")
    return dict(generator_revision=REVISION, seed=world.seed, map_id=item.map_id, width=200, height=200,
                participants=participant_mask(choices), active_players=sum(p.active for p in choices),
                army_count=len(world.armies), building_count=len(world.buildings), castle_site_count=10,
                equal_starting_assets=True, structural_validation=True, native_playable=False,
                runtime_acceptance=False, native_path_costs_verified=False, native_initialization_required=True)


def route_costs(layout: Layout) -> dict:
    """Measure authored ordinary-unit routes; this is not native AI execution."""
    validate_layout(layout)
    terrain, _, roads = layers(layout)
    costs = tiles.movement(terrain, roads)
    for y, x in STARTS:
        for dy in (0, 1):
            for dx in (0, 1):
                costs[(y+dy)*200+x+dx] = 0
    sites, treasures = layout.castle_sites, tuple((y+dy, x+dx) for y, x in STARTS for dy, dx in TREASURE_DELTAS)

    def ring(place):
        y, x = place
        return [(y+dy)*200+x+dx for dy in range(-1, 3) for dx in range(-1, 3)
                if dy in (-1, 2) or dx in (-1, 2)]

    def distances(start):
        best = [1 << 30] * 40000
        heap = [(0, i) for i in ring(start)]
        for _, i in heap:
            best[i] = 0
        while heap:
            spent, i = heappop(heap)
            if spent != best[i]:
                continue
            y, x = divmod(i, 200)
            for ny in range(max(0, y-1), min(200, y+2)):
                for nx in range(max(0, x-1), min(200, x+2)):
                    k = ny*200+nx
                    if not costs[k] or k == i:
                        continue
                    total = spent + ((costs[k]*23) >> 4 if ny != y and nx != x else costs[k])
                    if total < best[k]:
                        best[k] = total
                        heappush(heap, (total, k))
        return best

    rows = []
    for seat, start in enumerate(STARTS):
        distance = distances(start)
        rows.append(dict(seat=seat,
                         sites=[min(distance[i] for i in ring(place)) for place in sites],
                         opponents=[min(distance[i] for i in ring(place)) for place in STARTS],
                         treasures=[distance[y*200+x] for y, x in treasures]))
    return dict(map_id=layout.map_id, name=layout.name, seed=layout.seed,
                layer_sha256={field: hashlib.sha256(getattr(layout, field)).hexdigest()
                              for field in ("terrain", "overlay", "roads", "traps")}, routes=rows)
