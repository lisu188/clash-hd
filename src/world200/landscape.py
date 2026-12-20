"""Seeded, passable scenery for the second 200x200 skirmish layout.

All numeric references are native terrain selectors. Assets are read by
the game from its own installation. Arrays here use row-major cells.
"""
from __future__ import annotations

from collections import deque


REVISION = "world200_generator_v3"
SIDE = 200
POINTS = SIDE + 1
# One material per shared vertex. Clockwise bits are NW, NE, SE and SW.
# The two diagonal saddles have no matching transition in the native set.
SAND = {0: 0, 1: 19, 2: 18, 3: 9, 4: 16, 6: 12, 7: 10,
        8: 17, 9: 11, 11: 8, 12: 14, 13: 13, 14: 15, 15: 4}
TREES = (58, 79, 80, 81, 82)
WOODS = frozenset(range(45, 58))
LAND = frozenset((*SAND.values(), 1, 3, 5, 6, *TREES, *WOODS))
CORNERS = {tile: mask for mask, tile in SAND.items()}
CORNERS.update({i: 15 for i in (5, 6, 711, 712, 713, 714)})
ROTATE = {tile: SAND[((bits << 2) | (bits >> 2)) & 15] for bits, tile in SAND.items()}
ROTATE.update({i: 98 - i for i in range(45, 54)})
ROTATE.update({i: 111 - i for i in range(54, 58)})


def _warp(below):
    """Integer interpolation on a coarse grid keeps nearby boundaries coherent."""
    shifts = [below(7) - 3 for _ in range(220)]
    shifts += [0] + [-v for v in reversed(shifts)]

    def sample(y, x):
        row, dy = divmod(y, 10)
        col, dx = divmod(x, 10)
        i = row * 21 + col
        # The last vertex coincides with its grid node.
        j = i + int(dx != 0)
        down = 21 if dy else 0
        top = shifts[i] * (10-dx) + shifts[j] * dx
        bottom = shifts[i+down] * (10-dx) + shifts[j+down] * dx
        return (top * (10-dy) + bottom * dy + 50) // 100
    return sample


def _mask(vertices, i):
    return (vertices[i] | vertices[i+1] << 1
            | vertices[i+POINTS+1] << 2 | vertices[i+POINTS] << 3)


def _coast(tiles, start, sites, below):
    vertices = bytearray(POINTS * POINTS)
    shift_x, shift_y = _warp(below), _warp(below)
    for i in range(len(vertices) // 2 + 1):
        y, x = divmod(i, POINTS)
        row = min(199, max(0, y + shift_y(y, x)))
        col = min(199, max(0, x + shift_x(y, x)))
        vertices[i] = vertices[-i-1] = tiles[row * SIDE + col] in (4, 711, 712, 713, 714)

    # Keep both starts dry and leave one full cell of level ground around
    # every foundation. Neither a shoreline nor a tree can split a footprint.
    def stamp(row, col, margin, value):
        for y in range(row-margin, row+3+margin):
            for x in range(col-margin, col+3+margin):
                k = y * POINTS + x
                vertices[k] = vertices[-k-1] = value

    stamp(*start, 5, 0)
    for y, x in sites:
        stamp(y, x, 1, int(tiles[y * SIDE + x] == 711))

    # Resolve each diagonal by filling its two missing corners. Each change
    # is monotone. Only cells sharing a changed vertex need reconsideration.
    work = deque(y * POINTS + x for y in range(SIDE) for x in range(SIDE))
    while work:
        i = work.popleft()
        if _mask(vertices, i) in SAND:
            continue
        for k in (i, i+1, i+POINTS, i+POINTS+1):
            if vertices[k]:
                continue
            for vertex in (k, len(vertices) - 1 - k):
                vertices[vertex] = 1
                y, x = divmod(vertex, POINTS)
                for cy in range(max(y-1, 0), min(y+1, SIDE)):
                    for cx in range(max(x-1, 0), min(x+1, SIDE)):
                        work.append(cy * POINTS + cx)

    return [tile if tile >= 707 else SAND[_mask(vertices, i + i // SIDE)]
            for i, tile in enumerate(tiles)]


def decorate(tiles, start, sites, below):
    """Preserve both rosters and all 12 sites while varying the approach costs."""
    cells = _coast(tiles, start, sites, below)
    protected = set()

    def reserve(row, col, height, width):
        for y in range(row, row+height):
            for x in range(col, col+width):
                i = y * SIDE + x
                protected.update((i, len(cells)-1-i))

    row, col = start
    reserve(row-2, col-2, 7, 6)
    for y, x in sites:
        reserve(y-1, x-1, 4, 4)

    woods = bytearray(len(cells))

    def grove(y, x):
        # Union of 2x2 groups. Every woodland tile has both a horizontal
        # and a vertical neighbour, so one of nine native edge pieces fits.
        if not (1 <= y <= 197 and 1 <= x <= 197):
            return
        i = y * SIDE + x
        group = (i, i+1, i+SIDE, i+SIDE+1)
        if all(cells[k] == 0 and k not in protected for k in group):
            for k in group:
                woods[k] = woods[-k-1] = 1

    # Asymmetric silhouettes around each castle, mirrored for its opponent.
    grove(row-4, col-4)
    grove(row-3, col-4)
    grove(row+2, col+4)
    for _ in range(124):
        y, x = below(100), below(200)
        for _ in range(5 + below(14)):
            grove(y, x)
            y += below(3) - 1
            x += below(3) - 1
    for i, present in enumerate(woods):
        if present:
            cells[i] = 49 + 3 * (woods[i-SIDE] - woods[i+SIDE]) + woods[i-1] - woods[i+1]

    # Large tree crowns are oriented four-cell objects in the interior.
    for i in range(len(cells)//2 - SIDE):
        if cells[i] != 49 or below(4):
            continue
        group = (i, i+1, i+SIDE, i+SIDE+1)
        if all(cells[k] == 49 for k in group):
            for piece, k in enumerate(group, 54):
                cells[k], cells[-k-1] = piece, ROTATE[piece]

    for i in range(len(cells)//2):
        tile = cells[i]
        if i in protected or tile not in (0, 4):
            continue
        roll = below(1000)
        if tile == 4:
            variant = 5 if roll < 28 else 6 if roll < 40 else 4
        elif roll < 59:
            variant = TREES[below(len(TREES))]
        else:
            variant = 1 if roll < 88 else 3 if roll < 100 else 0
        cells[i] = cells[-i-1] = variant
    return cells


def validate(tiles):
    """Reject open seams, stray canopy pieces and mismatched woodland edges."""
    corners = [CORNERS.get(tile, 0) for tile in tiles]
    for i, tile in enumerate(tiles):
        y, x = divmod(i, SIDE)
        mask = corners[i]
        if x and (corners[i-1] & 6) != ((mask & 1) << 1 | (mask & 8) >> 1):
            raise ValueError("unmatched horizontal sand boundary")
        if y and (corners[i-SIDE] & 12) != ((mask & 1) << 3 | (mask & 2) << 1):
            raise ValueError("unmatched vertical sand boundary")
        if tile not in WOODS:
            continue
        if not (0 < x < 199 and 0 < y < 199):
            raise ValueError("woodland at the map border")
        north, south, west, east = (tiles[j] in WOODS for j in (i-SIDE, i+SIDE, i-1, i+1))
        expected = 49 + 3 * (north - south) + west - east
        if not ((north or south) and (west or east)) or expected != (tile if tile <= 53 else 49):
            raise ValueError("incorrect woodland edge")
        if tile >= 54:
            dy, dx = divmod(tile - 54, 2)
            anchor = i - dy * SIDE - dx
            if (tiles[anchor], tiles[anchor+1], tiles[anchor+SIDE], tiles[anchor+SIDE+1]) != (54, 55, 56, 57):
                raise ValueError("incomplete tree crown")
