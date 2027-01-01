"""Deterministic, independently authored inputs for a 200-tile skirmish.

This module describes a new scenario; it does not initialize or patch the game.
Its native-format map envelope is larger than the original loader's usable
100x100 region. A patched, authenticated loader and native initialization are
required before any generated scenario can be called playable.

Coordinates here are explicit (row, column). The expanded-buffer model uses
(x=column, y=row), with row-major arrays. Native map files and FAC coordinates
instead use x first. Export translates these boundaries explicitly. The
first landscape revision also supports woods and blended terrain. The second
one draws whole landscapes with overlay and road layers. No artwork, stock
map, recovered function body or runtime state is distributed.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import struct

from . import landscape, landscape_v4
from .model import WorldBuffers, WorldLayout, integer

GENERATOR_REVISION = "world200_generator_v2"
# Reserved for the five-seat XL generator. Persistence recognizes its explicit
# roster contract; generate_world() must not send it through a two-player recipe.
XL_GENERATOR_REVISION = "world200_xl_generator_v1"
# The turn card supplies its own localized word for "Player".
HUMAN_NAME = "Red"
REVISIONS = (GENERATOR_REVISION, landscape.REVISION, landscape_v4.REVISION)
WORLD_SIZE = 200
MAP_ENVELOPE_BYTES = 280001
CASTLE_SITE_PAIRS = 6
EMPTY = 0xFFFF

# Native foundation anchors are 707/711. This is their screen row-major
# orientation. Native x-major storage orders the same first pattern as
# 707,709,708,710. Rotate a site's footprint, then restamp upright artwork.
FOUNDATIONS = {0: ((707, 708), (709, 710)), 4: ((711, 712), (713, 714))}
_ROTATED_TILE = {707: 710, 708: 709, 709: 708, 710: 707,
                 711: 714, 712: 713, 713: 712, 714: 711}
_ADMITTED_TILES = frozenset((0, 4, *range(707, 715)))
# (delta_y, delta_x, units), translated from the native first-X/second-Y
# human start placement. Recovered variable names called native X a "row".
_FIELD_PACKAGE = ((2, 0, (5,)), (2, 1, (1, 9, 1, 15)),
                  (3, 1, (17, 9)), (-1, 2, (16, 16, 1, 1, 1, 1, 1, 1)))


@dataclass(frozen=True)
class PlayerStart:
    id: int
    name: str
    active: bool
    human: bool
    intelligence: int = 1
    religion: int = 1


@dataclass(frozen=True)
class BuildingStart:
    id: int
    owner: int
    row: int
    column: int
    kind: int = 2
    gold: int = 250
    peasants: int = 100
    garrison: tuple[int, ...] = (17, 0)

    @property
    def cells(self) -> tuple[tuple[int, int], ...]:
        return tuple((self.row + dy, self.column + dx) for dy in (0, 1) for dx in (0, 1))


@dataclass(frozen=True)
class ArmyStart:
    id: int
    owner: int
    row: int
    column: int
    units: tuple[int, ...]


@dataclass(frozen=True)
class GeneratedWorld:
    width: int
    height: int
    seed: int
    generator_revision: str
    terrain: bytes
    overlay: bytes
    roads: bytes
    traps: bytes
    players: tuple[PlayerStart, ...]
    buildings: tuple[BuildingStart, ...]
    armies: tuple[ArmyStart, ...]
    castle_sites: tuple[tuple[int, int], ...]
    theme: int = 0

    @property
    def validation(self) -> dict:
        """Recompute structural findings; caller-supplied success flags cannot win."""
        return validate_world(self)

    def to_map_bytes(self) -> bytes:
        """Return the 200-stride native map envelope, without writing a file.

        Original Map_LoadFromFile reads three 80,000-byte WORD layers, a
        40,000-byte trap layer and a theme byte, but imports only 100x100.
        These native layers address cell (x,y) at x*200+y, so all four public
        row-major arrays are transposed. Starting entities remain separate.
        """
        validate_world(self)
        return (b"".join(_native_map_layer(layer, 2) for layer in (self.terrain, self.overlay, self.roads))
                + _native_map_layer(self.traps, 1) + bytes((self.theme,)))

    def to_world_buffers(self) -> WorldBuffers:
        """Convert known fields into expanded buffers; this is not native state.

        The 14-byte record has three WORD IDs and two resettable DWORD timers.
        Fog remains zero: the future native initializer must perform real unit
        and castle visibility updates before these inputs can become a session.
        Occupancy is the expected final placement. Native construction must
        begin with empty occupancy, create objects, and compare its result.
        """
        validate_world(self)
        layout = WorldLayout(self.width, self.height)
        terrain = bytearray(layout.terrain_size)
        layers = zip(_words(self.terrain), _words(self.overlay), _words(self.roads))
        for index, (tile, overlay, road) in enumerate(layers):
            struct.pack_into("<HHHII", terrain, index * 14, tile, overlay, road, 0, 0)
        occupancy = bytearray(b"\xff\xff" * layout.cell_count)
        for building in self.buildings:
            for row, column in building.cells:
                struct.pack_into("<H", occupancy, layout.occupancy_offset(column, row),
                                 0x8000 + building.id)
        for army in self.armies:
            struct.pack_into("<H", occupancy, layout.occupancy_offset(army.column, army.row), army.id)
        return WorldBuffers(layout, bytes(terrain), bytes(occupancy), self.traps,
                            bytes(layout.visibility_size))


class _Random:
    """Fixed 32-bit recurrence, independent of Python's random module versions."""

    def __init__(self, seed: int):
        self.state = seed ^ 0xA341316C

    def below(self, limit: int) -> int:
        self.state = (1664525 * self.state + 1013904223) & 0xFFFFFFFF
        return (self.state * limit) >> 32


def _words(raw: bytes) -> tuple[int, ...]:
    return struct.unpack("<40000H", raw)


def _native_map_layer(raw: bytes, cell_bytes: int) -> bytes:
    """Translate public y-major cells to the native file's x-major cells."""
    native = bytearray(len(raw))
    for column in range(WORLD_SIZE):
        for row in range(WORLD_SIZE):
            source = (row * WORLD_SIZE + column) * cell_bytes
            target = (column * WORLD_SIZE + row) * cell_bytes
            native[target:target + cell_bytes] = raw[source:source + cell_bytes]
    return bytes(native)


def _mirror(row: int, column: int, extent: int = 1) -> tuple[int, int]:
    return WORLD_SIZE - extent - row, WORLD_SIZE - extent - column


def _separated(first: tuple[int, int], second: tuple[int, int], gap: int) -> bool:
    return max(abs(first[0] - second[0]), abs(first[1] - second[1])) >= gap


def _write_mirrored(tiles: list[int], row: int, column: int, value: int) -> None:
    tiles[row * WORLD_SIZE + column] = value
    other_row, other_column = _mirror(row, column)
    tiles[other_row * WORLD_SIZE + other_column] = value


def generate_world(seed: int, *, revision: str = GENERATOR_REVISION) -> GeneratedWorld:
    """Generate a source-only scenario for one human and one equal-start AI."""
    integer(seed, 0, 0xFFFFFFFF, "seed")
    if type(revision) is not str or revision not in REVISIONS:
        raise ValueError("unsupported generator revision")
    if revision == landscape_v4.REVISION:
        return _populate(seed, revision, *landscape_v4.compose(_Random(seed ^ 0x5B1D7C43).below))
    random = _Random(seed)
    start = (24 + random.below(20), 24 + random.below(20))
    opposite = _mirror(*start, extent=2)
    tiles = [0] * (WORLD_SIZE * WORLD_SIZE)

    # Plain land connects the entire map. Seeded desert islands change the
    # movement-cost geography while preserving its half-turn symmetry.
    for _ in range(32):
        row, column = random.below(100), random.below(200)
        radius_y, radius_x = 5 + random.below(10), 5 + random.below(10)
        for y in range(max(0, row - radius_y), min(200, row + radius_y + 1)):
            for x in range(max(0, column - radius_x), min(200, column + radius_x + 1)):
                if (y - row) ** 2 * radius_x ** 2 + (x - column) ** 2 * radius_y ** 2 <= radius_x ** 2 * radius_y ** 2:
                    _write_mirrored(tiles, y, x, 4)

    # A clear symmetric start region includes the castle and all four stacks.
    for row in range(start[0] - 4, start[0] + 7):
        for column in range(start[1] - 4, start[1] + 7):
            _write_mirrored(tiles, row, column, 0)

    sites: list[tuple[int, int]] = []

    def add_site_pair(candidate: tuple[int, int]) -> bool:
        other = _mirror(*candidate, extent=2)
        pair = (candidate, other)
        if not _separated(candidate, other, 14):
            return False
        if any(not _separated(point, anchor, 18) for point in pair for anchor in (start, opposite)):
            return False
        if any(not _separated(point, old, 14) for point in pair for old in sites):
            return False
        sites.extend(pair)
        return True

    # Each player has one equally close expansion; the remaining pairs vary.
    add_site_pair((start[0], start[1] + 26))
    for _ in range(2048):
        if len(sites) == 2 * CASTLE_SITE_PAIRS:
            break
        add_site_pair((12 + random.below(76), 12 + random.below(176)))
    if len(sites) != 2 * CASTLE_SITE_PAIRS:
        raise ValueError("could not place the bounded symmetric castle sites")
    for index in range(0, len(sites), 2):
        row, column = sites[index]
        ground = tiles[row * WORLD_SIZE + column]
        pattern = FOUNDATIONS[ground]
        for anchor_row, anchor_column in sites[index:index + 2]:
            for dy in (0, 1):
                for dx in (0, 1):
                    tiles[(anchor_row + dy) * WORLD_SIZE + anchor_column + dx] = pattern[dy][dx]

    if revision == landscape.REVISION:
        tiles = landscape.decorate(tiles, start, sites, _Random(seed ^ 0xBE6189C5).below)
    empty = (EMPTY,) * (WORLD_SIZE * WORLD_SIZE)
    return _populate(seed, revision, start, sites, tiles, empty, empty)


def _populate(seed, revision, start, sites, tiles, overlay, roads) -> GeneratedWorld:
    """Add both castles and their equal rosters to the finished ground."""
    opposite = _mirror(*start, extent=2)
    players = tuple(PlayerStart(player, HUMAN_NAME if player == 0 else "Computer" if player == 1 else f"Closed {player + 1}",
                                player < 2, player == 0) for player in range(5))
    buildings = (BuildingStart(0, 0, *start), BuildingStart(1, 1, *opposite))
    armies: list[ArmyStart] = []
    for slot, (dy, dx, units) in enumerate(_FIELD_PACKAGE):
        position = (start[0] + dy, start[1] + dx)
        armies.append(ArmyStart(slot, 0, *position, units))
    for army in tuple(armies):
        armies.append(ArmyStart(army.id + 4, 1, *_mirror(army.row, army.column), army.units))
    world = GeneratedWorld(200, 200, seed, revision,
                           *(struct.pack("<40000H", *layer) for layer in (tiles, overlay, roads)), bytes(40000),
                           players, buildings, tuple(armies), tuple(sorted(sites)))
    validate_world(world)
    return world


def validate_world(world: GeneratedWorld) -> dict:
    """Validate the authored topology and start contract, without native claims."""
    if type(world) is GeneratedWorld and world.generator_revision == XL_GENERATOR_REVISION:
        from .xl_generator import validate_world as validate_xl_world
        return validate_xl_world(world)

    def require(condition: bool, message: str) -> None:
        if not condition:
            raise ValueError(message)

    require(type(world) is GeneratedWorld, "expected a generated world")
    integer(world.seed, 0, 0xFFFFFFFF, "seed")
    integer(world.width, 200, 200, "world width")
    integer(world.height, 200, 200, "world height")
    integer(world.theme, 0, 0, "map theme")
    require(type(world.generator_revision) is str and world.generator_revision in REVISIONS,
            "unsupported generator revision")
    for name, length in (("terrain", 80000), ("overlay", 80000), ("roads", 80000), ("traps", 40000)):
        value = getattr(world, name)
        require(type(value) is bytes and len(value) == length, f"{name} layer has invalid storage")
    layered = world.generator_revision == landscape_v4.REVISION
    require(layered or world.overlay == b"\xff\xff" * 40000 and world.roads == b"\xff\xff" * 40000,
            "generator requires empty overlay and road layers")
    require(world.traps == bytes(40000), "generator requires an empty trap layer")
    tiles = _words(world.terrain)
    decorated = world.generator_revision == landscape.REVISION
    allowed = (landscape_v4.LAND if layered else
               _ADMITTED_TILES | landscape.LAND if decorated else _ADMITTED_TILES)
    require(set(tiles) <= allowed, "terrain contains an unadmitted native tile ID")
    costs = None
    if decorated:
        landscape.validate(tiles)
    elif layered:
        roads = _words(world.roads)
        landscape_v4.validate(tiles, _words(world.overlay), roads)
        costs = landscape_v4.movement(tiles, roads)
    require(any(tile == 4 for tile in tiles), "seeded desert variation is missing")

    require(type(world.players) is tuple and len(world.players) == 5, "five player slots are required")
    for slot, player in enumerate(world.players):
        require(type(player) is PlayerStart, "invalid player record")
        integer(player.id, slot, slot, "player slot")
        require(type(player.active) is bool and player.active == (slot < 2), "only players zero and one may be active")
        require(type(player.human) is bool and player.human == (slot == 0), "player zero must be human and player one AI")
        integer(player.intelligence, 1, 1, "AI intelligence")
        integer(player.religion, 1, 1, "religion")
        require(type(player.name) is str and player.name.isascii() and 0 < len(player.name) <= 10
                and all(32 <= ord(char) <= 126 for char in player.name), "player name must fit the native ten-byte label")

    require(type(world.buildings) is tuple and len(world.buildings) == 2, "two starting castles are required")
    blocked: set[tuple[int, int]] = set()
    for slot, building in enumerate(world.buildings):
        require(type(building) is BuildingStart, "invalid castle record")
        integer(building.id, slot, slot, "castle slot")
        integer(building.owner, slot, slot, "castle owner")
        integer(building.row, 4, 195, "castle row")
        integer(building.column, 4, 195, "castle column")
        integer(building.kind, 2, 2, "castle type")
        integer(building.gold, 250, 250, "starting gold")
        integer(building.peasants, 100, 100, "starting population")
        require(type(building.garrison) is tuple and building.garrison == (17, 0)
                and all(type(unit) is int for unit in building.garrison), "starting castle garrison differs")
        for cell in building.cells:
            require(cell not in blocked and tiles[cell[0] * 200 + cell[1]] == 0, "castles require distinct clear footprints")
            blocked.add(cell)
    first, second = world.buildings
    require((second.row, second.column) == _mirror(first.row, first.column, 2), "castle footprints are not mirrored")

    require(type(world.armies) is tuple and len(world.armies) == 8, "eight starting armies are required")
    occupied = set(blocked)
    for slot, army in enumerate(world.armies):
        require(type(army) is ArmyStart, "invalid army record")
        integer(army.id, slot, slot, "army slot")
        integer(army.owner, slot // 4, slot // 4, "army owner")
        integer(army.row, 0, 199, "army row")
        integer(army.column, 0, 199, "army column")
        dy, dx, package = _FIELD_PACKAGE[slot % 4]
        position = (first.row + dy, first.column + dx)
        if slot >= 4:
            position = _mirror(*position)
        require((army.row, army.column) == position, "army start is not the mirrored native human package")
        require(type(army.units) is tuple and army.units == package
                and all(type(unit) is int for unit in army.units), "starting army units differ")
        require(position not in occupied and tiles[position[0] * 200 + position[1]] == 0,
                "army start overlaps another entity or lacks clear ground")
        occupied.add(position)

    require(type(world.castle_sites) is tuple and len(world.castle_sites) == CASTLE_SITE_PAIRS * 2,
            "twelve unclaimed castle sites are required")
    site_cells: set[tuple[int, int]] = set()
    for site in world.castle_sites:
        require(type(site) is tuple and len(site) == 2, "castle site needs row and column")
        row, column = site
        integer(row, 1, 197, "site row")
        integer(column, 1, 197, "site column")
        require(_mirror(row, column, 2) in world.castle_sites, "unpaired castle site")
        anchor = tiles[row * 200 + column]
        require(anchor in (707, 711), "castle site lacks a native anchor")
        pattern = FOUNDATIONS[0 if anchor == 707 else 4]
        require(all(_separated(site, (b.row, b.column), 18) for b in world.buildings), "castle site too close to a starting castle")
        for dy in (0, 1):
            for dx in (0, 1):
                cell = row + dy, column + dx
                require(cell not in occupied and cell not in site_cells, "castle sites overlap entities or each other")
                require(tiles[cell[0] * 200 + cell[1]] == pattern[dy][dx], "castle foundation artwork is not a complete oriented 2x2 site")
                site_cells.add(cell)
    require(sum(707 <= tile <= 714 for tile in tiles) == len(site_cells), "undeclared castle foundation tiles")
    if layered:
        # Rocks, shores and roads have light and shadow, so their pictures
        # differ. The cost of every step is what has to be equal.
        require(costs == costs[::-1], "movement costs are not mirrored")
        ways = landscape_v4.ways(tiles, roads, (first.row, first.column), bridges=False)
        require(all((row + dy) * 200 + column + dx in ways for dy in (-2, 3) for dx in (-2, 3)
                    for row, column in ((first.row, first.column), (second.row, second.column), *world.castle_sites)),
                "a castle or site has no wide land way")
    else:
        rotations = {**_ROTATED_TILE, **landscape.ROTATE} if decorated else _ROTATED_TILE
        require(all(tiles[-1 - index] == rotations.get(tile, tile) for index, tile in enumerate(tiles)),
                "land topology or castle-site orientation is not mirrored")

    # Four-neighbor connectivity with occupied castle cells removed is a
    # conservative topology check. It is not a native path-cost or AI oracle.
    origin = world.armies[0].row, world.armies[0].column
    visited = {origin}
    queue = deque((origin,))
    while queue:
        row, column = queue.popleft()
        for next_row, next_column in ((row - 1, column), (row + 1, column),
                                      (row, column - 1), (row, column + 1)):
            cell = next_row, next_column
            if (0 <= next_row < 200 and 0 <= next_column < 200 and cell not in blocked and cell not in visited
                    and (costs is None or costs[next_row * 200 + next_column])):
                visited.add(cell)
                queue.append(cell)
    land = 40000 if costs is None else sum(cost > 0 for cost in costs)
    require(len(visited) == land - len(blocked), "land is disconnected")
    require(all(site in visited for site in world.castle_sites), "an expansion is unreachable")
    require(all((army.row, army.column) in visited for army in world.armies), "an army start is isolated")
    return {"generator_revision": world.generator_revision, "seed": world.seed,
            "width": 200, "height": 200, "active_players": 2, "army_count": 8,
            "building_count": 2, "castle_site_count": len(world.castle_sites),
            "connected_land_cells": len(visited), "mirrored_topology": True,
            "equal_starting_assets": True, "structural_validation": True,
            "native_playable": False, "runtime_acceptance": False,
            "native_path_costs_verified": False, "native_initialization_required": True}


def generate_fac(world: GeneratedWorld) -> bytes:
    """Generate only the known free-game/player/completed-castle/site facts.

    Native army/castle object facts and process-local handles must be created by
    the future native initializer. These statements are source scenario inputs.
    """
    validate_world(world)
    lines = ["(initial-fact)", "(misja -1)"]
    lines.extend(f"(gameinfo gracz {player.id} komputer {int(not player.human)} inteligencja {player.intelligence} chrzesc {player.religion})"
                 for player in world.players if player.active)
    lines.extend(f"(zbudowano zamek {building.id})" for building in world.buildings)
    # Native Rules_LogCastleSiteFact takes X then Y, unlike the public tuple.
    lines.extend(f"(zamek_place {column} {row})" for row, column in world.castle_sites)
    return ("\n".join(lines) + "\n").encode("ascii")


def validate_fac(world: GeneratedWorld, raw: bytes) -> None:
    """Check canonical generator facts; arbitrary later session facts are separate."""
    if type(raw) is not bytes or raw != generate_fac(world):
        raise ValueError("FAC does not match the generated scenario")
