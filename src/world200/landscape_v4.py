"""Corner-matched scenery for the third skirmish layout (generator v4).

Every cell has four corners and every inner corner is shared by four cells.
The map is drawn on these shared corners first and the tiles are looked up
from them afterwards, so no shoreline, wood or road is cut at a tile border.
``validate`` reads finished layers back into corners and checks every pair of
touching cells without knowing how they were made.

All numbers are native selectors. The game reads the artwork from its own
installation. Arrays are row-major. Only integers are used, therefore a seed
gives the same map on every computer, and everything that costs movement is
equal under a half turn of the map.
"""
from __future__ import annotations

from collections import deque
from heapq import heappop, heappush


REVISION = "world200_generator_v4"
SIDE = 200
POINTS = SIDE + 1
CELLS = SIDE * SIDE
COUNT = POINTS * POINTS
EMPTY = 0xFFFF
SITE_PAIRS = 6
GRASS, SAND, SWAMP, WATER, HILL = range(5)

# Corner bits run clockwise: NW 1, NE 2, SE 4, SW 8. Two opposite corners
# (5 and 10) exist only for shores.
_SIDES = (4, 12, 8, 6, 9, 2, 3, 1)


def _series(first, *masks):
    return {mask: first + i for i, mask in enumerate(masks)}


FULL = {GRASS: 0, SAND: 4, SWAMP: 7, WATER: 595, HILL: 165}
MIX = {
    (GRASS, SAND): {1: 19, 2: 18, 3: 9, 4: 16, 6: 12, 7: 10, 8: 17, 9: 11, 11: 8, 12: 14, 13: 13, 14: 15},
    (GRASS, SWAMP): _series(20, *_SIDES, 14, 13, 7, 11),
    (GRASS, HILL): _series(174, *_SIDES, 14, 13, 7, 11),
    (SAND, HILL): _series(161, 4, 12, 8, 6, 15, 9, 2, 3, 1, 7, 14, 13, 11),
}
# A shore is an overlay with its own ground on a water cell.
SHORE = {
    GRASS: {**_series(563, *_SIDES, 11, 7, 13, 14), 10: 740, 5: 741},
    SAND: {**_series(543, *_SIDES, 11, 7, 13, 14), 10: 742, 5: 743},
    SWAMP: {**_series(575, *_SIDES, 11, 7, 13, 14), 10: 744, 5: 745},
}
# Road links run clockwise as well: north 1, east 2, south 4, west 8. The
# pieces are opaque and bring their own ground.
_LINKS = (6, 12, 3, 9, 5, 10, 7, 13, 11, 14, 15)
ROADS = {
    GRASS: {**_series(819, *_LINKS), **_series(949, 4, 1, 8, 2)},
    SAND: {6: 849, 12: 850, 3: 852, 9: 854, **_series(855, 5, 10, 7, 13, 11, 14, 15), **_series(953, 4, 1, 8, 2)},
    SWAMP: _series(834, *_LINKS),
}
# (north or west ground, south or east ground, links)
CROSSINGS = {(GRASS, SAND, 5): 845, (SAND, GRASS, 5): 846, (SAND, GRASS, 10): 847, (GRASS, SAND, 10): 848,
             (GRASS, SWAMP, 10): 830, (SWAMP, GRASS, 10): 831, (GRASS, SWAMP, 5): 832, (SWAMP, GRASS, 5): 833}
# Bridges cross a channel of three straight cells: links, road pieces, the
# shallow water below them and the water of the two neighbouring rows.
SHALLOW = 603
BRIDGES = {10: ((877, 878, 879), 619, 627), 5: ((880, 881, 882), 635, 611)}
BRIDGE_LINKS = {piece: links for links, (pieces, _, _) in BRIDGES.items() for piece in pieces}
# Small trees stand on the shared corners. No piece has three of them, so a
# wood is made of rectangles of at least two by two cells.
WOODS = {4: 45, 12: 46, 8: 47, 6: 48, 15: 49, 9: 50, 2: 51, 3: 52, 1: 53}
CROWN = (54, 55, 56, 57)
# Trees which stand inside one cell, with native frequencies.
SINGLES = (82,) * 9 + (81,) * 8 + (80,) * 6 + (79,) * 3 + (58,) * 3 + (78, 78, 77, 84, 85, 88)
EDGE_TREES = {9: 59, 6: 60, 4: 61, 12: 62, 8: 63, 2: 64, 3: 65, 1: 66}
# Closed sides (neighbouring rock) to rock pieces on grass and on sand.
ROCKS = {
    GRASS: {6: 746, 12: 747, 14: 187, 7: 197, 13: 198, 15: 187, 3: 199, 11: 200, 9: 201, 2: 748, 10: 200, 8: 749},
    SAND: {6: 216, 12: 217, 14: 187, 7: 186, 13: 188, 15: 187, 3: 189, 11: 190, 9: 191, 2: 218, 10: 190, 8: 219},
}
TALL = (207, 208, 209, 210)              # one tall rock of two by two inner cells
# Peaks stand in the open cell above a rock: the first ones of a row, those
# which follow another peak, and the last ones after another peak.
PEAKS_FIRST = (214, 214, 211)
PEAKS_NEXT = {None: (213, 211, 212), 214: (212, 213), 211: (213, 212), 212: (213, 212), 213: (211,)}
PEAKS_LAST = {None: (215, 213), 214: (215,), 211: (215, 213), 212: (215, 213), 213: (211,)}
PEAKS = frozenset(range(211, 216))
FOUNDATION = {GRASS: (707, 708, 709, 710), SAND: (711, 712, 713, 714)}
# Per thousand open cells. 752 and 755 hide a treasure for a builder.
GRASS_DETAIL = ((1, 8), (3, 5), (67, 2), (751, 10), (752, 9), (753, 8))
SAND_DETAIL = ((5, 12), (6, 8), (754, 9), (755, 9), (756, 6))
TREASURES = frozenset((752, 755))


def _corner_table():
    def spread(low, high, mask):
        return tuple(high if mask >> bit & 1 else low for bit in range(4))

    table = {tile: (ground,) * 4 for ground, tile in FULL.items()}
    for (low, high), tiles in MIX.items():
        table.update((tile, spread(low, high, mask)) for mask, tile in tiles.items())
    table.update((tile, spread(GRASS, SAND, mask)) for mask, tile in EDGE_TREES.items())
    for tile in (*WOODS.values(), *CROWN, *SINGLES, *FOUNDATION[GRASS], *(t for t, _ in GRASS_DETAIL)):
        table[tile] = (GRASS,) * 4
    for tile in (*FOUNDATION[SAND], *(t for t, _ in SAND_DETAIL)):
        table[tile] = (SAND,) * 4
    for tile in (SHALLOW, *(t for _, a, b in BRIDGES.values() for t in (a, b))):
        table[tile] = (WATER,) * 4
    shores = {tile: spread(ground, WATER, mask) for ground, tiles in SHORE.items() for mask, tile in tiles.items()}
    roads = {tile: ((ground,) * 4, links) for ground, tiles in ROADS.items() for links, tile in tiles.items()}
    for (first, second, links), tile in CROSSINGS.items():
        roads[tile] = (first, first, second, second) if links == 5 else (first, second, second, first), links
    return table, shores, roads


CORNERS, SHORE_CORNERS, ROAD_CORNERS = _corner_table()
WOOD_CORNERS = {**{tile: mask for mask, tile in WOODS.items()}, **dict.fromkeys(CROWN, 15)}
ROCK_TILES = frozenset(t for tiles in ROCKS.values() for t in tiles.values()) | set(TALL)
LAND = frozenset(CORNERS) | ROCK_TILES
OVERLAYS = frozenset(SHORE_CORNERS) | PEAKS
ROAD_PIECES = frozenset(ROAD_CORNERS) | set(BRIDGE_LINKS)


def _cost(tile):
    """Native movement class of a tile without a road; zero is impassable."""
    if tile == FULL[SWAMP] or tile in ROCK_TILES or CORNERS[tile][0] == WATER:
        return 0
    if 45 <= tile <= 96:
        return 6
    if 20 <= tile <= 31:
        return 7
    if 161 <= tile <= 185:
        return 8
    return 5 if 4 <= tile <= 15 or 711 <= tile <= 714 or 754 <= tile <= 756 else 4


COSTS = {tile: _cost(tile) for tile in LAND}
ROAD_COST = 3


def movement(terrain, roads):
    """Cost of entering every cell for an ordinary land unit."""
    return [ROAD_COST if road != EMPTY else COSTS[tile] for tile, road in zip(terrain, roads)]


class _Retry(Exception):
    """This draw has no room for a required feature. The next draw follows."""


def _opposite(place):
    return SIDE - 2 - place[0], SIDE - 2 - place[1]


def _noise(below, *octaves):
    """Integer value noise from 0 to 255, equal under a half turn."""
    total, weights = [0] * COUNT, 0
    for step, weight in octaves:
        nodes = SIDE // step + 1
        grid = [below(256) for _ in range(nodes * nodes)]
        for i in range(len(grid) // 2):
            grid[-1-i] = grid[i]
        blend = [d * d * (3*step - 2*d) * 256 // step**3 for d in range(step)]
        weights += weight
        for y in range(SIDE // 2 + 1):
            top, down = divmod(y, step)
            low, high = 256 - blend[down], blend[down]
            line = [a * low + b * high for a, b in
                    zip(grid[top*nodes:(top+1)*nodes], grid[(top+1)*nodes:(top+2)*nodes])]
            at = y * POINTS
            for first, second in zip(line, line[1:]):
                base, slope = weight * first * 256, weight * (second-first)
                for part in blend:
                    total[at] += (base + slope * part) >> 16
                    at += 1
            total[y*POINTS + SIDE] += weight * line[-1] >> 8
    for i in range(COUNT // 2 + 1):
        total[i] = total[-1-i] = total[i] // weights
    return total


def _level(values, percent):
    """The value which the given share of the entries exceeds."""
    return sorted(values)[len(values) * (100-percent) // 100]


def _around(points, reach=1):
    grown = set(points)
    for i in points:
        for row in range(i - reach*POINTS, i + reach*POINTS + 1, POINTS):
            grown.update(range(row-reach, row+reach+1))
    return grown


def _solid(points):
    """Drop thin parts and stray pieces, then close holes, slits and open diagonals."""
    kept = set()
    for i in points:
        if i+1 in points and i+POINTS in points and i+POINTS+1 in points:
            kept.update((i, i+1, i+POINTS, i+POINTS+1))
    best, seen = [], set()
    for first in sorted(kept):
        if first in seen:
            continue
        seen.add(first)
        piece, work = [], [first]
        while work:
            i = work.pop()
            piece.append(i)
            for k in (i-POINTS, i-1, i+1, i+POINTS):
                if k in kept and k not in seen:
                    seen.add(k)
                    work.append(k)
        if len(piece) > len(best):
            best = piece
    kept = set(best)
    while kept:
        rows, columns = [i // POINTS for i in kept], [i % POINTS for i in kept]
        top, bottom, left, right = min(rows)-2, max(rows)+1, min(columns)-2, max(columns)+1
        # Walk around the patch over whole cells. Corners which this walk
        # cannot touch lie in a hole or in a slit too narrow for a cell.
        seen, work = {(top, left)}, [(top, left)]
        outside = set()
        while work:
            y, x = work.pop()
            k = y*POINTS + x
            outside.update((k, k+1, k+POINTS, k+POINTS+1))
            for ny, nx in ((y-1, x), (y+1, x), (y, x-1), (y, x+1)):
                k = ny*POINTS + nx
                if (top <= ny <= bottom and left <= nx <= right and (ny, nx) not in seen
                        and k not in kept and k+1 not in kept and k+POINTS not in kept and k+POINTS+1 not in kept):
                    seen.add((ny, nx))
                    work.append((ny, nx))
        more = {y*POINTS + x for y in range(top, bottom+2) for x in range(left, right+2)} - outside - kept
        if not more:
            # All open diagonals of one round are closed together, so the
            # result does not depend on an order and stays symmetric.
            for i in kept:
                if i+POINTS+1 in kept and i+1 not in kept and i+POINTS not in kept:
                    more.update((i+1, i+POINTS))
                if i+POINTS-1 in kept and i-1 not in kept and i+POINTS not in kept:
                    more.update((i-1, i+POINTS))
        if not more:
            break
        kept |= more
    return kept


def _compact(cells):
    """Close slits of one or two cells between rocks and widen single columns."""
    while True:
        more = set()
        for i in cells:
            for step in (1, SIDE):
                if i+step not in cells:
                    if i+2*step in cells:
                        more.add(i+step)
                    elif i+3*step in cells:
                        more.update((i+step, i+2*step))
            if i-1 not in cells and i+1 not in cells:
                more.add(i+1)
        if not more:
            return cells
        cells = cells | more


def _closed(rock, i):
    """Sides of a rock that show no ground. A notch between two rocks counts."""
    north, east, south, west = rock[i-SIDE], rock[i+1], rock[i+SIDE], rock[i-1]
    left, right = rock[i-SIDE-1], rock[i-SIDE+1]
    north = north or left and not west or right and not east
    east = east or right and rock[i+SIDE+1]
    west = west or left and rock[i+SIDE-1]
    return bool(north) | bool(east) << 1 | bool(south) << 2 | bool(west) << 3


class _Plan:
    """One draw. Every change is made at a place and at its half-turn partner."""

    def __init__(self, below):
        self.below = below
        self.ground = bytearray(COUNT)
        self.fixed = bytearray(COUNT)       # corners that later steps must keep
        self.near = bytearray(COUNT)        # no room for another obstacle
        self.rock = bytearray(CELLS)
        self.clear = bytearray(CELLS)       # castles, foundations, their rings and the armies: no road
        self.bare = bytearray(CELLS)        # the same and the yard of a start: no tree, no detail
        self.links = bytearray(CELLS)
        self.bridges = []
        edge = b"\1" * POINTS
        for row in (0, 1, SIDE-1, SIDE):
            self.fixed[row*POINTS:(row+1)*POINTS] = edge

    # Shared helpers -----------------------------------------------------
    def paint(self, points, material):
        for i in points:
            for k in (i, COUNT-1-i):
                self.ground[k], self.fixed[k] = material, 1

    def keep_off(self, points, reach=5):
        """Leave at least three passable cells between two obstacles."""
        mark = b"\1" * (2*reach + 1)
        for i in points:
            for k in (i, COUNT-1-i):
                for row in range(k - reach*POINTS, k + reach*POINTS + 1, POINTS):
                    self.near[row-reach:row+reach+1] = mark

    def room(self, points):
        """True if a new obstacle fits here and beside its own partner."""
        if not points or any(self.near[i] for i in points):
            return False
        rows, columns = [i // POINTS for i in points], [i % POINTS for i in points]
        if min(rows) < 6 or max(rows) > SIDE-6 or min(columns) < 6 or max(columns) > SIDE-6:
            return False
        return (max(rows) + 5 < SIDE - max(rows) or min(rows) - 5 > SIDE - min(rows)
                or max(columns) + 5 < SIDE - max(columns) or min(columns) - 5 > SIDE - min(columns))

    def blob(self, row, column, high, wide, noise, closed=None):
        """Irregular ellipse of corners inside the free part of the map."""
        points = set()
        for y in range(max(6, row-2*high), min(SIDE-6, row+2*high) + 1):
            for x in range(max(6, column-2*wide), min(SIDE-6, column+2*wide) + 1):
                i = y*POINTS + x
                away = ((y-row)**2 * wide*wide + (x-column)**2 * high*high) * 256 // (high*high*wide*wide)
                if away < 70 + noise[i] * 3 // 2 and not (closed and closed[i]):
                    points.add(i)
        return _solid(points)

    # Places -------------------------------------------------------------
    def settle(self):
        below = self.below
        # The starts face each other across the shorter axis of the river.
        self.turned = below(2)
        close, wide = 48 + below(13), 66 + below(23)
        self.start = row, column = (close, wide) if self.turned else (wide, close)
        self.sites = []
        taken = [self.start, _opposite(self.start)]
        for attempt in range(6000):
            if len(self.sites) == 2 * SITE_PAIRS:
                return
            if not self.sites:
                # One nearby foundation is the first goal of both players.
                reach = 21 + below(6)
                along = below(2*reach + 1) - reach
                down, side = ((-reach, along), (reach, along), (along, -reach), (along, reach))[below(4)]
                site, gap = (row+down, column+side), 21
            else:
                site, gap = (10 + below(179), 10 + below(179)), max(20, 34 - attempt // 60)
            across = site[0] if self.turned else site[1]
            pair = site, _opposite(site)
            if (min(site) >= 10 and max(site) <= 188 and abs(across - 99) >= 13
                    and all(max(abs(a[0]-b[0]), abs(a[1]-b[1])) >= gap for a in pair for b in taken)):
                self.sites.extend(pair)
                taken.extend(pair)
        raise _Retry

    def desert(self):
        noise = _noise(self.below, (40, 3), (20, 2), (10, 1))
        level = _level(noise, 17)
        for i, value in enumerate(noise):
            if value > level and not self.fixed[i]:
                self.ground[i] = SAND

        def zone(place, before, after, material):
            row, column = place
            points = {y*POINTS + x for y in range(row-before, row+after+1) for x in range(column-before, column+after+1)}
            self.paint(points, material)
            self.keep_off(points, 3)

        def yard(layer, place, before=1, after=2):
            for y in range(place[0]-before, place[0]+after+1):
                for x in range(place[1]-before, place[1]+after+1):
                    layer[y*SIDE + x] = layer[-1 - y*SIDE - x] = 1

        zone(self.start, 5, 7, GRASS)
        yard(self.clear, self.start)
        yard(self.clear, (self.start[0]+3, self.start[1]+1), 0, 0)     # the army outside the ring
        yard(self.bare, self.start, 2, 4)
        for site in self.sites[::2]:
            zone(site, 2, 4, self.ground[(site[0]+1)*POINTS + site[1] + 1])
            yard(self.clear, site)
            yard(self.bare, site)

    def corner(self, along, across):
        return across*POINTS + along if self.turned else along*POINTS + across

    def river(self):
        """Two lakes joined by one winding channel through the centre.

        The channel stops before both map edges, so there is always a way
        around it even if all bridges are lost.
        """
        below, corner = self.below, self.corner
        relief = _noise(below, (20, 1), (8, 2))
        shape = _noise(below, (10, 2), (5, 1))
        closed = bytearray(self.near)
        for i in range(COUNT):
            y, x = divmod(i, POINTS)
            if not (9 <= y <= SIDE-9 and 9 <= x <= SIDE-9):
                closed[i] = 1
        places = []
        for first, spread, swing in ((36, 16, 26), (66, 17, 18)):
            for _ in range(80):
                along, across = first + below(spread), 100 + below(2*swing + 1) - swing
                ford = {corner(along+a, across+b) for a in range(-2, 3) for b in range(-8, 10)}
                if not any(self.near[i] for i in ford):
                    break
            else:
                raise _Retry
            places.append((along, across, ford))
        for _, _, ford in places:
            for i in ford:
                closed[i] = closed[-1-i] = 1

        source = corner(15 + below(5), 100 + below(41) - 20)
        if closed[source]:
            raise _Retry
        y, x = divmod(source, POINTS)
        long, wide = 7 + below(4), 9 + below(6)
        water = self.blob(y, x, *((wide, long) if self.turned else (long, wide)), shape, self.near)
        path, last = [], source
        for along, across, _ in (*places, (100, 100, None)):
            if along == 100:
                path += self.stream(last, corner(100, 100), closed, relief)
                break
            leg = self.stream(last, corner(along-3, across), closed, relief)
            path += leg
            if len(leg) > 24 and below(2):
                pool = divmod(leg[len(leg)//2], POINTS)
                water |= self.blob(*pool, 3 + below(3), 3 + below(3), shape, closed)
            path += [corner(a, across) for a in range(along-3, along+4)]
            last = corner(along+3, across)
        for i in path:
            water.update((i, i+1, i+POINTS, i+POINTS+1))
        water |= {COUNT-1-i for i in water}
        water = _solid(water)
        if corner(100, 100) not in water or source not in water or any(self.near[i] for i in water):
            raise _Retry
        self.paint(_around(water, 2), GRASS)
        self.paint(water, WATER)
        self.keep_off(water)
        for along, across, ford in places:
            self.keep_off(ford, 0)
            # Cells of the crossing in order from the first player's side.
            line = [across*SIDE + along + d*SIDE if self.turned else along*SIDE + across + d for d in range(-2, 3)]
            self.bridges += [line, [CELLS-1-i for i in reversed(line)]]

    def stream(self, source, target, closed, relief):
        """The easiest way through the relief, in steps to all eight sides."""
        steps = ((-POINTS, 5), (-1, 5), (1, 5), (POINTS, 5),
                 (-POINTS-1, 7), (-POINTS+1, 7), (POINTS-1, 7), (POINTS+1, 7))
        best, heap = {source: (0, source)}, [(0, source)]
        while heap:
            cost, i = heappop(heap)
            if i == target:
                break
            if cost > best[i][0]:
                continue
            for step, length in steps:
                k = i + step
                if closed[k]:
                    continue
                total = cost + length * (3 + (relief[k]**2 >> 10))
                if k not in best or total < best[k][0]:
                    best[k] = total, i
                    heappush(heap, (total, k))
        else:
            raise _Retry
        path = [target]
        while path[-1] != source:
            i, k = path[-1], best[path[-1]][1]
            if abs(i-k) not in (1, POINTS):
                path.append(i//POINTS*POINTS + k%POINTS)    # no open diagonal in the channel
            path.append(k)
        return path[::-1]

    def patches(self, material, wanted, least, spread):
        """Lakes keep the ground around them; swamps exist only on grass."""
        below = self.below
        shape = _noise(below, (10, 1), (5, 2))
        for _ in range(wanted * 14):
            if not wanted:
                break
            row, column = 14 + below(SIDE-27), 14 + below(SIDE-27)
            i = row*POINTS + column
            if self.near[i]:
                continue
            points = set()
            y, x = row, column
            for _ in range(1 + below(3)):
                high, wide = least + below(spread), least + below(spread)
                points |= self.blob(y, x, high, wide, shape, self.near)
                y, x = y + below(2*high + 1) - high, x + below(2*wide + 1) - wide
            points = _solid(points)
            if len(points) < 3 * least * least or not self.room(points):
                continue
            base = self.ground[i] if material == WATER else GRASS
            self.paint(_around(points), base)
            self.paint(points, material)
            self.keep_off(points)
            wanted -= 1

    def mountains(self, wanted):
        below = self.below
        self.ridges = []
        for _ in range(wanted * 14):
            if not wanted:
                break
            row, column = 8 + below(SIDE-16), 8 + below(SIDE-16)
            down, side = ((0, 1), (1, 0), (1, 1), (1, -1))[below(4)]
            cells = set()
            for _ in range(4 + below(8)):
                high, wide = 1 + below(3), 3 + below(3)
                if not (6 <= row and row+high <= SIDE-7 and 6 <= column and column+wide <= SIDE-7):
                    break
                cells.update(y*SIDE + x for y in range(row, row+high) for x in range(column, column+wide))
                if down:
                    row += high
                    column += side * (1 + below(2)) if side else below(3) - 1
                else:
                    row += below(3) - 1
                    column += wide - 1
            cells = _compact(cells)
            points = {k for i in cells for k in _cell_corners(i)}
            if len(cells) < 14 or not self.room(points):
                continue
            self.paint(points, self.ground[min(points)])
            self.keep_off(points)
            for i in cells:
                self.rock[i] = self.rock[-1-i] = 1
            self.ridges.append(sorted(cells))
            wanted -= 1

    def hills(self, wanted):
        below = self.below
        shape = _noise(below, (5, 2), (4, 1))
        for _ in range(wanted * 14):
            if not wanted:
                break
            if self.ridges and below(3):
                ridge = self.ridges[below(len(self.ridges))]
                row, column = divmod(ridge[below(len(ridge))], SIDE)
                row, column = row + below(17) - 8, column + below(17) - 8
            else:
                row, column = 8 + below(SIDE-15), 8 + below(SIDE-15)
            if not (8 <= row <= SIDE-8 and 8 <= column <= SIDE-8):
                continue
            points = self.blob(row, column, 2 + below(4), 2 + below(4), shape, self.fixed)
            ring = _around(points)
            if (len(points) < 6 or any(self.fixed[i] for i in ring)
                    or any(COUNT-1-i in ring for i in ring)):
                continue
            self.paint(ring, self.ground[row*POINTS + column])
            self.paint(points, HILL)
            wanted -= 1

    def mend(self):
        """Grass and sand have no tile for two opposite corners."""
        ground, fixed = self.ground, self.fixed
        work = deque(range(COUNT - POINTS))
        while work:
            i = work.popleft()
            if i % POINTS == SIDE:
                continue
            first, second = ground[i], ground[i+1]
            if (first == second or first + second != SAND or ground[i+POINTS+1] != first
                    or ground[i+POINTS] != second):
                continue
            pairs = (i, i+POINTS+1), (i+1, i+POINTS)
            sand, grass = pairs if first == SAND else pairs[::-1]
            change = next((k for k in sand if not fixed[k]), None)
            value = GRASS
            if change is None:
                change, value = next((k for k in grass if not fixed[k]), None), SAND
                if change is None:
                    raise _Retry
                fixed[change] = fixed[-1-change] = 1
            for k in (change, COUNT-1-change):
                ground[k] = value
                work.extend((k-POINTS-1, k-POINTS, k-1, k))

    # Cells --------------------------------------------------------------
    def tiles(self):
        ground, below = self.ground, self.below
        self.terrain, self.overlay = [0] * CELLS, [EMPTY] * CELLS
        for i in range(CELLS):
            a, b, c, d = map(ground.__getitem__, _cell_corners(i))
            if a == b == c == d:
                self.terrain[i] = FULL[a]
                continue
            low, high = min(a, b, c, d), max(a, b, c, d)
            mask = (a == high) | (b == high) << 1 | (c == high) << 2 | (d == high) << 3
            if high == WATER:
                self.terrain[i], self.overlay[i] = FULL[WATER], SHORE[low][mask]
            else:
                self.terrain[i] = MIX[low, high][mask]
        for site in self.sites:
            i = site[0]*SIDE + site[1]
            for k, tile in zip((i, i+1, i+SIDE, i+SIDE+1), FOUNDATION[ground[i + site[0]]]):
                self.terrain[k] = tile
        rock = self.rock
        for i in range(SIDE, CELLS-SIDE):
            if not rock[i]:
                continue
            self.terrain[i] = ROCKS[ground[i + i//SIDE]][_closed(rock, i)]
            if not rock[i-SIDE]:
                last = self.overlay[i-SIDE-1]
                last = last if last in PEAKS else None
                peaks = (PEAKS_FIRST if not rock[i-1] else PEAKS_LAST[last] if not rock[i+1] else PEAKS_NEXT[last])
                self.overlay[i-SIDE] = peaks[below(len(peaks))]
        for i in range(SIDE, CELLS-SIDE):
            group = (i, i+1, i+SIDE, i+SIDE+1)
            if all(self.terrain[k] == 187 for k in group) and not below(3):
                for k, tile in zip(group, TALL):
                    self.terrain[k] = tile

    def pave(self):
        """One road net joins both starts, all foundations and all bridges."""
        below, ground, links = self.below, self.ground, self.links
        relief = _noise(below, (10, 1), (5, 2))
        pure, gate, weight = bytearray(CELLS), bytearray(CELLS), [0] * CELLS
        for y in range(3, SIDE-3):
            for x in range(3, SIDE-3):
                i = y*SIDE + x
                # A peak covers the cell above a rock. Its partner is the cell
                # below the other rock, so both stay free of roads and woods.
                if self.clear[i] or self.rock[i] or self.rock[i+SIDE] or self.rock[i-SIDE]:
                    continue
                a, b, c, d = map(ground.__getitem__, _cell_corners(i))
                weight[i] = 8 + (relief[i+y]**2 >> 10)
                if a == b == c == d:
                    pure[i] = a <= SWAMP
                    if a == SWAMP:
                        weight[i] += 8
                elif a == b and c == d and (a, c, 5) in CROSSINGS:
                    gate[i] = 1
                elif a == d and b == c and (a, b, 10) in CROSSINGS:
                    gate[i] = 2
        steps, network = (-SIDE, 1, SIDE, -1), set()

        def route(sources, targets):
            heap = [(0, i, 4, -1) for i in sources if pure[i]]
            done, best = {}, {}
            while heap:
                cost, i, heading, origin = heappop(heap)
                state = i*5 + heading
                # Another heading can save at most the three-point turn
                # penalty. Reversing the cheapest arrival would revisit
                # its predecessor at a higher cost. Keep ties in heap order.
                if state in done or cost > best.setdefault(i, cost) + 3:
                    continue
                done[state] = origin
                if i in targets:
                    path = [i]
                    while origin >= 0:
                        path.append(origin // 5)
                        origin = done[origin]
                    return path[::-1]
                for turn, step in enumerate(steps):
                    if heading < 4 and turn == heading ^ 2:
                        continue
                    k, total = i+step, cost + (3 if heading not in (turn, 4) else 0)
                    if not pure[k]:
                        if gate[k] != 1 + turn % 2 or not pure[k+step]:
                            continue
                        total += weight[k]
                        k += step
                    heappush(heap, (total + weight[k], k, turn, state))
            raise _Retry

        def link(first, second):
            """Join two cells in one line, with the gate between them."""
            turn = next(t for t, step in enumerate(steps) if (second-first) in (step, 2*step))
            while first != second:
                following = first + steps[turn]
                links[first] |= 1 << turn
                links[following] |= 1 << (turn ^ 2)
                links[-1-first] |= 1 << (turn ^ 2)
                links[-1-following] |= 1 << turn
                first = following

        def join(path):
            for pair in zip(path, path[1:]):
                link(*pair)
            for i in path:
                for k in (i, CELLS-1-i):
                    network.add(k)
                    for step in steps:
                        weight[k+step] += 12

        def doors(place):
            i = place[0]*SIDE + place[1]
            return i - 2*SIDE, i + 3, i + 3*SIDE, i - 2

        ends = {line[0]: line[4] for line in self.bridges}
        path = route(doors(self.start), ends)
        join(path)
        join(route((ends[path[-1]],), {CELLS-1-i for i in path}))
        for line in self.bridges:
            for end in (line[0], line[4]):
                if end not in network:
                    join(route((end,), network))
        for site in self.sites:
            if not any(i in network for i in doors(site)):
                join(route(doors(site), network))
        for line in self.bridges:
            for pair in zip(line, line[1:]):
                link(*pair)

        self.roads = [EMPTY] * CELLS
        spans = {i for line in self.bridges for i in line[1:4]}
        for i, joined in enumerate(links):
            if not joined or i in spans:
                continue
            a, b, c, d = map(ground.__getitem__, _cell_corners(i))
            self.roads[i] = ROADS[a][joined] if a == b == c == d else CROSSINGS[a, c, joined]
        for line in self.bridges:
            joined = 10 if line[1] - line[0] == 1 else 5
            pieces, before, after = BRIDGES[joined]
            step = SIDE if joined == 10 else 1
            for i, piece in zip(line[1:4], pieces):
                if self.terrain[i] != FULL[WATER]:
                    raise _Retry
                self.terrain[i], self.roads[i] = SHALLOW, piece
                self.terrain[i-step], self.terrain[i+step] = before, after

    def plant(self):
        """Woods from rectangles, single trees around them, small details."""
        below, ground, terrain = self.below, self.ground, self.terrain
        noise = _noise(below, (20, 2), (10, 2), (5, 1))
        free, region = bytearray(CELLS), bytearray(CELLS)
        for y in range(1, SIDE-1):
            for x in range(1, SIDE-1):
                i = y*SIDE + x
                free[i] = terrain[i] == 0 and not self.bare[i] and not self.links[i]
        value = [noise[i + i//SIDE] for i in range(CELLS//2)]
        level = _level([value[i] for i in range(CELLS//2) if free[i]], 22)
        for i in range(SIDE, CELLS//2):
            region[i] = region[-1-i] = (free[i] and value[i] > level
                                        and not self.rock[i-SIDE] and not self.rock[i+SIDE])

        def wood(i, high, wide):
            for y in range(high):
                for x in range(wide):
                    mask = ((y > 0 and x > 0) | (y > 0 and x < wide-1) << 1
                            | (y < high-1 and x < wide-1) << 2 | (y < high-1 and x > 0) << 3)
                    k = i + y*SIDE + x
                    terrain[k] = WOODS[mask]
                    region[k] = free[k] = 0
            for y in range(1, high-2):
                for x in range(1, wide-2):
                    k = i + y*SIDE + x
                    group = (k, k+1, k+SIDE, k+SIDE+1)
                    if all(terrain[j] == 49 for j in group) and below(3) == 0:
                        for j, tile in zip(group, CROWN):
                            terrain[j] = tile

        for least in (4, 3, 2):
            for i in range(CELLS//2):
                if not region[i]:
                    continue
                best, limit = (0, 0, 0), 9
                for high in range(1, 10):
                    row = i + (high-1)*SIDE
                    wide = 0
                    while wide < limit and region[row+wide]:
                        wide += 1
                    limit = wide
                    if limit < least:
                        break
                    if high >= least:
                        best = max(best, (high*limit, high, limit))
                area, high, wide = best
                partner = CELLS-1 - (i + (high-1)*SIDE + wide-1)
                y, x = divmod(i, SIDE)
                py, px = divmod(partner, SIDE)
                if area and (abs(py-y) >= high or abs(px-x) >= wide):
                    wood(i, high, wide)
                    wood(partner, high, wide)

        def detail(kinds):
            roll = below(1000)
            for tile, share in kinds:
                roll -= share
                if roll < 0:
                    return tile
            return None

        for i in range(SIDE, CELLS//2):
            tile = None
            if free[i]:
                gap = value[i] - level
                chance = 480 if region[i] else 12 + max(0, 45 + gap) * 4
                tile = SINGLES[below(len(SINGLES))] if below(1000) < chance else detail(GRASS_DETAIL)
            elif terrain[i] == 4 and not self.bare[i] and not self.links[i]:
                tile = detail(SAND_DETAIL)
            elif 8 <= terrain[i] <= 19 and not self.links[i] and not below(9):
                a, b, c, d = (ground[k] == SAND for k in _cell_corners(i))
                mask = a | b << 1 | c << 2 | d << 3
                if mask in EDGE_TREES:
                    terrain[i] = EDGE_TREES[mask]
                    terrain[-1-i] = EDGE_TREES[(mask << 2 | mask >> 2) & 15]
            if tile is not None:
                terrain[i] = terrain[-1-i] = tile

    def draw(self):
        self.settle()
        self.desert()
        self.river()
        self.patches(WATER, 4, 5, 5)
        self.patches(SWAMP, 7, 4, 5)
        self.mountains(20)
        self.hills(15)
        self.mend()
        self.tiles()
        self.pave()
        self.plant()
        costs = movement(self.terrain, self.roads)
        first = (self.start[0]-2)*SIDE + self.start[1]
        reached, work = {first}, [first]
        while work:
            i = work.pop()
            for k in (i-SIDE, i-1 if i % SIDE else -1, i+1 if (i+1) % SIDE else -1, i+SIDE):
                if 0 <= k < CELLS and costs[k] and k not in reached:
                    reached.add(k)
                    work.append(k)
        if len(reached) != sum(cost > 0 for cost in costs):
            raise _Retry


def _cell_corners(i):
    """Corner indexes of a cell in the order of the mask bits."""
    k = i + i//SIDE
    return k, k+1, k+POINTS+1, k+POINTS


def compose(below):
    """Return start, castle sites, terrain, overlay and roads of one map."""
    for _ in range(40):
        plan = _Plan(below)
        try:
            plan.draw()
        except _Retry:
            continue
        return plan.start, tuple(plan.sites), plan.terrain, plan.overlay, plan.roads
    raise ValueError("no balanced landscape fits this seed")


def validate(terrain, overlay, roads):
    """Check the whole map: all borders and the two outer rows.

    The renderer continues the last row below the map only for plain ground.
    """
    edge = slice(SIDE), slice(CELLS-SIDE, CELLS)
    if any(set(terrain[part]) - {FULL[GRASS], FULL[SAND]} or set(overlay[part]) | set(roads[part]) != {EMPTY}
           for part in edge):
        raise ValueError("first and last row must be plain ground")
    borders(terrain, overlay, roads)


def borders(terrain, overlay, roads):
    """Reject every border, tree, rock, shore, bridge or road that does not fit."""
    def fail(message, i):
        raise ValueError(f"{message} at row {i // SIDE}, column {i % SIDE}")

    seen, trees = [None] * COUNT, bytearray(COUNT)
    rock = bytearray(tile in ROCK_TILES for tile in terrain)
    for i, (tile, cover, road) in enumerate(zip(terrain, overlay, roads)):
        points = _cell_corners(i)
        if tile not in LAND or cover != EMPTY and cover not in OVERLAYS or road != EMPTY and road not in ROAD_PIECES:
            fail("unadmitted native selector", i)
        water = tile in CORNERS and CORNERS[tile][0] == WATER
        joined = 0
        if tile in ROCK_TILES:
            if road != EMPTY or cover != EMPTY and cover not in PEAKS:
                fail("covered rock", i)
            closed = _closed(rock, i)
            shown = tile
            if tile in TALL:
                part = TALL.index(tile)
                anchor = i - part // 2 * SIDE - part % 2
                if tuple(terrain[k] for k in (anchor, anchor+1, anchor+SIDE, anchor+SIDE+1)) != TALL:
                    fail("incomplete tall rock", i)
                shown = 187
            grounds = [ground for ground, tiles in ROCKS.items() if tiles.get(closed) == shown]
            if not grounds:
                fail("rock piece does not fit its neighbours", i)
            open_sides = [side for side in range(4) if not closed >> side & 1]
            # A piece that serves both grounds shows none of them.
            ground = grounds[0] if len(grounds) == 1 else None
            corners = [ground if k in open_sides or (k-1) % 4 in open_sides else None for k in range(4)]
            if not rock[i-SIDE]:
                last = overlay[i-SIDE-1]
                last = last if last in PEAKS else None
                peaks = (PEAKS_FIRST if not rock[i-1] else PEAKS_LAST[last] if not rock[i+1] else PEAKS_NEXT[last])
                if overlay[i-SIDE] not in peaks:
                    fail("rock without its peak", i)
        elif road in ROAD_CORNERS:
            corners, joined = ROAD_CORNERS[road]
            if cover != EMPTY or tile in WOOD_CORNERS or water:
                fail("covered road", i)
        elif cover in SHORE_CORNERS:
            if not water:
                fail("shore without water", i)
            corners = SHORE_CORNERS[cover]
        else:
            corners = CORNERS[tile]
        if cover in PEAKS and (not rock[i+SIDE] or rock[i] or water or tile in WOOD_CORNERS):
            fail("peak without its rock", i)
        if road in BRIDGE_LINKS:
            joined = BRIDGE_LINKS[road]
            pieces, before, after = BRIDGES[joined]
            along, step = (1, SIDE) if joined == 10 else (SIDE, 1)
            place = pieces.index(road)
            banks = (6, None, 9) if joined == 10 else (12, None, 3)
            shore = EMPTY if banks[place] is None else SHORE[GRASS][banks[place]]
            if (tile != SHALLOW or terrain[i-step] != before or terrain[i+step] != after
                    or any(overlay[i+d] != shore for d in (-step, 0, step))
                    or place and roads[i-along] != pieces[place-1] or place < 2 and roads[i+along] != pieces[place+1]):
                fail("incomplete bridge", i)
        elif tile == SHALLOW:
            fail("shallow water without a bridge", i)
        for point, ground in zip(points, corners):
            if ground is None:
                continue
            if seen[point] is None:
                seen[point] = ground
            elif seen[point] != ground:
                fail("two grounds meet at one corner", i)
        for bit, point in enumerate(points):
            trees[point] += WOOD_CORNERS.get(tile, 0) >> bit & 1
        if tile in CROWN:
            part = CROWN.index(tile)
            anchor = i - part // 2 * SIDE - part % 2
            if (terrain[anchor], terrain[anchor+1], terrain[anchor+SIDE], terrain[anchor+SIDE+1]) != CROWN:
                fail("incomplete tree crown", i)
        for side, step in enumerate((-SIDE, 1, SIDE, -1)):
            if joined >> side & 1:
                other = roads[i+step]
                back = ROAD_CORNERS[other][1] if other in ROAD_CORNERS else BRIDGE_LINKS.get(other, 0)
                if not back >> (side ^ 2) & 1:
                    fail("road ends at a cell border", i)
    for point, count in enumerate(trees):
        if count not in (0, 4):
            fail("tree is cut at a cell border", min(point - point//POINTS, CELLS-1))


def ways(terrain, roads, start, *, bridges=True):
    """Return the cells reached from the start by corridors of three cells.

    A cell counts when the whole block around it is passable. The search does
    not use bridges if ``bridges`` is false.
    """
    cost = movement(terrain, roads)
    if not bridges:
        cost = [0 if road in BRIDGE_LINKS else value for value, road in zip(cost, roads)]
    # Check each horizontal run of three once, then combine adjacent rows.
    rows = bytearray(CELLS)
    for base in range(0, CELLS, SIDE):
        for i in range(base+1, base+SIDE-1):
            rows[i] = bool(cost[i-1] and cost[i] and cost[i+1])
    wide = bytearray(CELLS)
    for i in range(SIDE, CELLS-SIDE):
        wide[i] = rows[i-SIDE] & rows[i] & rows[i+SIDE]
    first = (start[0]-2)*SIDE + start[1]
    reached, work = {first}, [first]
    while work:
        i = work.pop()
        for k in (i-SIDE, i-1, i+1, i+SIDE):
            if wide[k] and k not in reached:
                reached.add(k)
                work.append(k)
    return reached
