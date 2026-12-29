"""Check the pictures of the Complete HD routes against the original game and against each other.

  complete_hd_route_geometry.py --hd <folder> --original <folder> [--out <json>]

A folder holds one subfolder per route, as tools/complete_hd_routes.py writes them: report.json, the *.indexed8
pictures (one byte per pixel) and the palette. Five checks are made: partial_tiles, army_panel, modal_canvas,
centered_native_screens and map_return. Everything fails closed: what is missing, unknown or unexplained is no pass.
The exit code is 0 only when all five pass on recorded routes. Older run folders can be read for diagnosis; they
are marked "diagnostic" and never give exit code 0.

Every difference that a check accepts is a mask with a reason, a place and an upper limit, and the result holds its
real size. The pictures come from memory surfaces on a hidden desktop. They prove nothing about a visible window or
a real mouse.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re
import sys

try:
    import numpy as np
except ImportError:  # Reading and checking the reports works without it, comparing pictures does not.
    np = None

SCHEMA = "complete_hd_route_geometry_v1"
ROUTE_SCHEMA, OLD_SCHEMA = "complete_hd_route_v1", "framed1080_sweep_diagnostic_v1"
CHECKS = ("partial_tiles", "army_panel", "modal_canvas", "centered_native_screens", "map_return")
FACILITIES = ("barracks", "school", "workshop", "smith", "hospital", "peasants")
PALETTE = "ddraw_surfdump_palette.bin"
ORIGINAL = "500055d77d03d514e8d3168506bd10f67cd8569bcc450604ff8192f46cdaf3ae"
# Known builds: recipe, and whether the map behind a castle gets the shade and the carved frame.
# A new build needs a new line here, so that its shade rule is a decision and not a guess.
BUILDS = {
    "de31739e682d732c93d863a338d3e34e998f6e65667777b7d8efe272323831ad": ("complete_hd_tactical_window_1080_v1", True),
    "fa27547b07bd98f6b1758c40764ba93a4a65937ec886819fbf15cd33d7c48852": ("complete_hd_tactical_unit_table_1080_v1", True),
    # Older builds with known faults. They show that the checks find these faults.
    "2735900fe991a6953c479ff5986d89889906bc8103759555ea11f05a68e19880": ("complete_hd_tactical_keep_return_1080_v1", True),
    "d803d70dc02787a7c15f9614af098c301b41633dcd570631b7aed2b9914b522a": ("complete_hd_tactical_castle_click_1080_v1", True),
    "730d9ebccecc7ef629301011ae20697ed0f67dac19ee988e8de5b338870fa81a": ("complete_hd_tactical_trim_1080_v1", True),
    "53e25676ed1489883048b5dd38d23e2d698765fe2b33e17059ff16efbe56e517": ("complete_hd_tactical_controls_1080_v1", False),
    "1e245738759949177d0b7867ab98da1d9e9c214af14b769f8b6815738befaec9":
        ("complete_hd_tactical_entry_footer_1080_v1+input_recovery", False),
    "402832165b99b67caa7af0dc1cdd1790ce696fa35076a78922b9676ddbfc49c2": ("complete_hd_tactical_entry_footer_1080_v1", False),
}

# Places are (left, top, right, bottom) without the right and bottom edge.
FULL, SMALL = (1920, 1080), (640, 480)
TILE, COLUMNS, ROWS, STRIP = 64, 29, 16, 24
VIEW = 32, 16, 1888, 1064
LAST_ROW = 32, 1040, 1888, 1064
BUTTONS = tuple((x, y, x + 64, y + 32) for y in (1000, 1032) for x in (1696, 1760, 1824))
BUTTON_BAR, NATIVE_BUTTON_BAR = (1696, 1000, 1888, 1064), (416, 400, 608, 464)
MINIMAP = 1664, 16, 1888, 240                   # The area that holds the minimap and its edge.
CAPTION, NATIVE_CAPTION = (795, 1065, 1119, 1080), (152, 465, 476, 480)
CANVAS = 640, 300, 1280, 780
PANEL, NATIVE_PANEL = (32, 998, 419, 1064), (29, 400, 416, 466)
KEEP, NATIVE_KEEP = (840, 400, 1100, 652), (200, 100, 460, 352)
REGIONS = (("caption line", CAPTION), ("upper frame band", (0, 0, 1920, 16)), ("lower frame band", (0, 1064, 1920, 1080)),
           ("left frame band", (0, 16, 32, 1064)), ("right frame band", (1888, 16, 1920, 1064)),
           *((f"button {i}", box) for i, box in enumerate(BUTTONS, 1)), ("minimap", MINIMAP),
           ("last map row", LAST_ROW), ("map view", VIEW))

MIN_TEXTURED, MIN_CELLS, MAX_MOVED = 8, 20, 3   # Cells of the strip: with terrain, in all, accepted as moving.
TEXTURED = 8                                    # So many colors make a cell terrain. Unexplored land has one.
MIN_POINTER, POINTER_SIDE = 200, 32             # The pointer over the map has 240 to 264 visible px.
UNIFORM = 0.95                                  # Largest share of one color in a usable picture.
PANEL_CHANGE, KEEP_CHANGE, CANVAS_CHANGE = 12_000, 40_000, 150_000   # A window that opened changes at least this much.
CAPTION_EDGE = 3                                # Columns at the left end, where the original shows another frame.
ARMY = 16, 19                                   # The map cell of the army that the route selects.


class Fault(Exception):
    """The input shows something wrong."""


class Missing(Exception):
    """The input does not hold what the check needs."""


@dataclass(frozen=True)
class Mask:
    name: str
    reason: str
    box: tuple[int, int, int, int]
    limit: int
    pixels: object = None                       # Optional: only these pixels of the whole picture.
    strange: int | None = None                  # Optional: so many px may have a color the original lacks near by.


# Moving parts of the castle overview, relative to the 640x480 canvas. The places are those of 44 different pictures.
# A limit is the size of the figure at two places, because it may stand elsewhere in each of the two pictures.
FIGURES = tuple(Mask("small figure", "it walks about in the castle overview", box, limit) for box, limit in (
    ((297, 106, 306, 113), 40), ((537, 401, 553, 408), 30), ((589, 419, 601, 430), 110)))
# The portrait has many phases. Its parts only move, so nearly every pixel has a color which the original shows a few
# pixels away in its own phase. In 12 pictures, each against each of the original's, at most 60 px had none.
PORTRAIT = (Mask("barracks portrait", "the officer's head moves", (126, 84, 153, 138), 700, strange=80),
            Mask("barracks portrait", "the officer's hand moves", (203, 89, 222, 139), 500, strange=80))
MAP_FIGURE = 954, 1356, 966, 1369               # A moving figure beside the castle, in pixels of the whole world.


@dataclass
class Result:
    name: str
    faults: list = field(default_factory=list)
    missing: list = field(default_factory=list)
    numbers: dict = field(default_factory=dict)
    masks: list = field(default_factory=list)

    @contextmanager
    def part(self, name):
        """One part of a check. A part that cannot finish fails the check, the other parts still run."""
        try:
            yield
        except Fault as error:
            self.faults.append(f"{name}: {error}")
        except Missing as error:
            self.missing.append(f"{name}: {error}")

    def report(self) -> dict:
        passed = not self.faults and not self.missing and bool(self.numbers)
        reason = "; ".join(self.faults + ["missing: " + text for text in self.missing])
        return dict(passed=passed, reason=reason or ("every comparison holds" if passed else "nothing was measured"),
                    faults=self.faults, missing=self.missing, numbers=self.numbers, masks=self.masks)


def need(condition, message, error=Fault):
    if not condition:
        raise error(message)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- pictures ---------------------------------------------------------------------------------------------------

def cut(picture, box):
    left, top, right, bottom = box
    return picture[top:bottom, left:right]


def count(mask) -> int:
    return int(np.count_nonzero(mask))


def bounds(mask):
    ys, xs = np.nonzero(mask)
    return (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1) if len(ys) else None


def describe(mask) -> str:
    """Say how much differs and where, in words of the screen when it is a whole HD picture."""
    text = f"{count(mask)} px in {bounds(mask)}"
    if mask.shape != FULL[::-1]:
        return text
    rest, parts = mask.copy(), []
    for name, box in REGIONS:
        size = count(cut(rest, box))
        if size:
            parts.append(f"{name} {size}")
        cut(rest, box)[...] = False
    return f"{text} ({', '.join(parts)})"


def excuse(mask, masks, result: Result, picture: str):
    """Take the declared masks out of a difference. A mask over its limit excuses nothing."""
    left = mask.copy()
    for item in masks:
        area = np.zeros(mask.shape, bool)
        cut(area, item.box)[...] = True
        if item.pixels is not None:
            area &= item.pixels
        size = count(left & area)
        result.masks.append(dict(picture=picture, name=item.name, reason=item.reason, box=list(item.box),
                                 limit=item.limit, size=size))
        if size > item.limit:
            result.faults.append(f"{picture}: {item.name} covers {size} px, the limit is {item.limit}")
        else:
            left &= ~area
    return left


def strange_pixels(actual, expected, box) -> int:
    """How many pixels have a color that the other picture does not show within 4 px? Wrong content has many."""
    left, top, right, bottom = box
    part, found = cut(actual, box), np.zeros((bottom - top, right - left), bool)
    for y in range(-4, 5):
        for x in range(-4, 5):
            found |= part == cut(expected, (left + x, top + y, right + x, bottom + y))
    return count(~found)


def same(actual, expected, result: Result, picture: str, masks=()):
    need(actual.shape == expected.shape, f"{picture} has another size")
    difference = actual != expected
    result.numbers[f"{picture}: differing px"] = count(difference)
    for item in masks:
        if item.strange is not None:
            size = strange_pixels(actual, expected, item.box)
            result.numbers[f"{picture}: {item.reason}, px without a twin"] = size
            if size > item.strange:
                result.faults.append(f"{picture}: {size} px in the place of the {item.name} {item.box} have colors that the "
                                     f"original does not show there, the limit is {item.strange}")
    left = excuse(difference, masks, result, picture)
    if left.any():
        result.faults.append(f"{picture}: {describe(left)}")


def map_figure(camera) -> tuple[Mask, ...]:
    left, top, right, bottom = MAP_FIGURE
    x, y = VIEW[0] - camera[0] * TILE, VIEW[1] - camera[1] * TILE
    box = max(left + x, VIEW[0]), max(top + y, VIEW[1]), min(right + x, VIEW[2]), min(bottom + y, VIEW[3])
    if box[0] >= box[2] or box[1] >= box[3]:
        return ()
    return Mask("map figure", "it moves beside the castle", box, 100),


def pointer(screen, backing, caption):
    """The pointer is drawn into the screen only. Its pixels are where the screen differs from the backing."""
    pixels = screen != backing
    cut(pixels, caption)[...] = False
    box = bounds(pixels) or (0, 0, 0, 0)
    need(max(box[2] - box[0], box[3] - box[1]) <= POINTER_SIDE and count(pixels) >= MIN_POINTER,
         f"screen and backing differ by something that is no pointer: {describe(pixels)}")
    return pixels


def drawn_as(pixels, screen, other, x: int, y: int) -> bool:
    """Does the other screen show the same colors at the place moved by x and y?"""
    ys, xs = np.nonzero(pixels)
    to_y, to_x = ys + y, xs + x
    inside = min(to_y.min(), to_x.min()) >= 0 and to_y.max() < other.shape[0] and to_x.max() < other.shape[1]
    return bool(inside and (screen[ys, xs] == other[to_y, to_x]).all())


def same_pointer(first, first_screen, second, second_screen) -> bool:
    """Two pointers are the same when each shows the colors of the other. A pixel that has the color of the ground by
    chance is not seen as drawn, so the edges may be a few pixels off."""
    a, b = bounds(first), bounds(second)
    x, y = b[0] - a[0], b[1] - a[1]
    return any(drawn_as(first, first_screen, second_screen, x + dx, y + dy)
               and drawn_as(second, second_screen, first_screen, -x - dx, -y - dy)
               for dx in range(-3, 4) for dy in range(-3, 4))


# --- the shade behind a castle ----------------------------------------------------------------------------------

def nearest(source, target, weights, add, shift):
    """For every index of one palette: the nearest index of the other after a change of the color."""
    color = lambda raw: raw.reshape(256, 4)[:, :3].astype(int)
    wanted = ((color(source) @ np.array(weights).T) >> shift) + np.array(add)
    return ((wanted[:, None] - color(target)[None]) ** 2).sum(2).argmin(1).astype(np.uint8)


def frame_pieces():
    """The carved frame is put together from pieces of the map's own frame: (from x, y, to x, y, width, height)."""
    left, top, right, bottom = 606, 282, 1314, 798
    for source, y in ((0, top), (1064, bottom - 16)):
        yield 0, source, left, y, 351, 16
        yield 283, source, left + 351, y, 325, 16
        yield 1888, source, right - 32, y, 32, 16
    for source, x in ((0, left), (1888, right - 32)):
        yield source, 16, x, top + 16, 32, 139
        yield source, 119, x, top + 155, 32, 345


def shaded_map(before, map_palette, castle_palette):
    """What the build shows around an open castle: the darker map, a soft shadow and the carved frame."""
    picture = nearest(map_palette, castle_palette, ((4, 3, 1), (2, 5, 1), (2, 3, 3)), (8, 12, 16), 4)[before]
    dim = nearest(castle_palette, castle_palette, ((3, 0, 0), (0, 3, 0), (0, 0, 3)), 0, 2)
    paint = nearest(map_palette, castle_palette, ((1, 0, 0), (0, 1, 0), (0, 0, 1)), 0, 0)
    frame = 606, 282, 1314, 798
    for (left, top, right, bottom), size in ((frame, 6), (frame, 3), (frame, 1), (CANVAS, 2), (CANVAS, 2), (CANVAS, 1)):
        ring = np.zeros(before.shape, bool)
        ring[top - size:bottom + size, left - size:right + size] = True
        ring[top:bottom, left:right] = False
        picture[ring] = dim[picture[ring]]
    for sx, sy, x, y, width, height in frame_pieces():
        picture[y:y + height, x:x + width] = paint[before[sy:sy + height, sx:sx + width]]
    return picture


_shares: dict[str, float] = {}


def largest_share(data: bytes, sha256: str) -> float:
    """The share of the most frequent color. It is kept by the digest, because the checks read some pictures often."""
    if sha256 not in _shares:
        _shares[sha256] = float(np.bincount(np.frombuffer(data, np.uint8), minlength=256).max() / len(data))
    return _shares[sha256]


# --- input ------------------------------------------------------------------------------------------------------

@dataclass
class Run:
    folder: Path
    report: dict
    side: str
    route: str
    camera: tuple | None
    save: str
    diagnostic: bool
    locate: object = None                       # Diagnosis only: finds a picture by its digest.

    def raw(self, name: str, expected) -> bytes:
        path = self.folder / name
        if not path.is_file() and self.diagnostic and self.locate:
            path = Path(self.locate(expected) or path)
        need(path.is_file(), f"no file {self.route}/{name}", Missing)
        return path.read_bytes()

    def data(self, name: str, expected) -> bytes:
        """The bytes of a file after its size and digest were checked."""
        data = self.raw(name, expected)
        width, height = SMALL if name.endswith("640.indexed8") else FULL
        size = 1024 if name == PALETTE else width * height
        need(len(data) == size, f"{self.route}/{name} is cut off or too long, {len(data)} bytes and not {size}")
        if name != PALETTE or not self.diagnostic:      # The older reports have no digest of the palette.
            need(digest(data) == expected, f"{self.route}/{name} is not the picture of its report, the digest differs")
        return data

    def picture(self, name: str):
        """A picture by its name without the ending, after its size, digest and content were checked."""
        need(not self.report.get("failures") and self.report.get("done", True), f"route {self.route} of the side {self.side} did not end well")
        name += ".indexed8"
        row = self.report["pictures"].get(name)
        need(row, f"no picture {self.route}/{name}", Missing)
        width, height = SMALL if name.endswith("640.indexed8") else FULL
        data = self.data(name, row.get("sha256"))
        need((row.get("width", width), row.get("height", height)) == (width, height), f"{self.route}/{name} has a wrong size")
        picture = np.frombuffer(data, np.uint8).reshape(height, width)
        share = largest_share(data, row["sha256"])
        need(share <= UNIFORM, f"{self.route}/{name} is nearly uniform, one color covers {share:.1%}")
        return picture

    def screen(self, name: str):
        return self.picture(f"{name}-primary" + ("" if self.side == "hd" else "640"))

    def backing(self, name: str, small=False):
        return self.picture(f"{name}-backing" + ("640" if small or self.side == "original" else ""))

    def palette(self):
        data = self.data(PALETTE, self.report.get("palette_sha256"))
        return np.frombuffer(data, np.uint8)


def read_old(folder: Path, report: dict, side: str, locate) -> Run:
    """A folder of the earlier sweep, for diagnosis."""
    marks = "\n".join(report.get("markers", ()))
    camera = (re.findall(r"^SWEEP_FORCED_SCROLL .*to=\((\d+),(\d+)\)", marks, re.M)
              or re.findall(r"^SOAK_ROUTE_START .*scroll=\((\d+),(\d+)\)", marks, re.M))
    camera = tuple(map(int, camera[-1])) if camera else None
    pictures = {name: dict(sha256=row["sha256"]) for name, row in (report.get("captures") or {}).items()}
    route = report["route"]
    if route == "click":
        route = "keep-click" if any(name.startswith("keep-") for name in pictures) else "castle-click"
    if side == "hd" and camera == (0, 9):
        route = "map-upper"
    identity = report["identity"]
    own = dict(report, pictures=pictures, stage=identity["stage"], recipe_revision=identity["recipe_revision"])
    return Run(folder, own, side, route, camera, report["save0_sha256"], True, locate)


def read_run(folder: Path, side: str, locate=None) -> Run:
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    if report.get("schema") == OLD_SCHEMA:
        return read_old(folder, report, side, locate)
    need(report.get("schema") == ROUTE_SCHEMA, f"{folder.name}: unknown report format")
    need(report.get("side") == side and report.get("route") == folder.name,
         f"{folder.name}: the report belongs to the route {report.get('route')} of the side {report.get('side')}, "
         f"not to {folder.name} of the side {side}")
    need(not any(report.get(key) for key in ("visible_runtime", "physical_input", "promotion_ready")),
         f"{folder.name}: the report claims more than a hidden run can show")
    need(isinstance(report.get("failures"), list) and isinstance(report.get("pictures"), dict), f"{folder.name}: incomplete report")
    for key in ("candidate_sha256", "save_sha256", "proxy_sha256", "command_sha256", "producer_sha256", "palette_sha256"):
        need(re.fullmatch("[0-9a-f]{64}", str(report.get(key))), f"{folder.name}: no valid {key}")
    camera = report.get("camera")
    need(isinstance(camera, list) and len(camera) == 2 and all(type(v) is int for v in camera), f"{folder.name}: no camera")
    return Run(folder, report, side, folder.name, tuple(camera), report["save_sha256"], False)


def read_side(folders, side: str, locate=None) -> dict[str, Run]:
    runs, paths = {}, []
    for folder in map(Path, [folders] if isinstance(folders, (str, Path)) else folders):
        paths += [folder] if (folder / "report.json").is_file() else sorted(p.parent for p in folder.glob("*/report.json"))
    need(paths, f"no routes of the side {side}")
    for path in paths:
        try:
            run = read_run(path, side, locate)
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise Fault(f"{path.name}: unreadable report, {type(error).__name__}") from None
        if run.diagnostic and (run.report["failures"] or not run.report.get("done")):
            continue
        if run.diagnostic and run.route == "map-upper" and run.route in runs:
            continue                            # Any plain map with the upper camera will do.
        need(run.route not in runs, f"two runs of the route {run.route}")
        runs[run.route] = run
    return runs


def input_faults(hd: dict[str, Run], original: dict[str, Run]) -> list[str]:
    """Pictures may only be compared when they are from one known build, one save and one set of tools."""
    faults = []
    def one(what, runs, value):
        values = {value(run) for run in runs}
        if len(values) != 1 or None in values:
            faults.append(f"the routes have different or no values of {what}")
            return None
        return values.pop()
    for name, runs in (("HD side", hd.values()), ("original side", original.values())):
        build = one(f"candidate_sha256 on the {name}", runs, lambda run: run.report.get("candidate_sha256"))
        if not all(run.diagnostic for run in runs):     # One older build was recorded under two stage names.
            one(f"stage on the {name}", runs, lambda run: run.report.get("stage"))
        if build is None:
            continue
        if name == "original side":
            if build != ORIGINAL:
                faults.append("the original side is not the original game")
        elif build not in BUILDS:
            faults.append(f"unknown build {build[:8]}")
        elif any((run.report.get("recipe_revision"), "-haze" in str(run.report.get("stage"))) != BUILDS[build] for run in runs):
            faults.append(f"build {build[:8]} has another recipe or stage than expected")
    both = [*hd.values(), *original.values()]
    one("the save", both, lambda run: run.save)
    one("proxy_sha256", both, lambda run: run.report.get("proxy_sha256"))
    if not any(run.diagnostic for run in both):         # One older route makes the whole input diagnostic.
        one("producer_sha256", both, lambda run: run.report["producer_sha256"])
    for name, runs in (("HD side", hd), ("original side", original)):
        lower = [run for route, run in runs.items() if route != "map-upper"]
        if lower and not (name == "original side" and any(run.diagnostic for run in lower)):
            one(f"the camera on the {name}", lower, lambda run: run.camera)
    return faults


class Evidence:
    def __init__(self, hd, original, locate=None):
        self.sides = {"hd": read_side(hd, "hd", locate), "original": read_side(original, "original", locate)}
        self.faults = input_faults(self.sides["hd"], self.sides["original"])
        self.runs = [run for side in self.sides.values() for run in side.values()]
        self.diagnostic = any(run.diagnostic for run in self.runs)

    def run(self, side: str, route: str) -> Run:
        need(route in self.sides[side], f"no route {route} on the side {side}", Missing)
        return self.sides[side][route]

    def hd(self, route):
        return self.run("hd", route)

    def original(self, route):
        return self.run("original", route)

    @property
    def shades(self) -> bool:
        return BUILDS[next(iter(self.sides["hd"].values())).report["candidate_sha256"]][1]


# --- the five checks --------------------------------------------------------------------------------------------

def overlaps(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def cell(column: int, row: int, height=TILE):
    x, y = VIEW[0] + column * TILE, VIEW[1] + row * TILE
    return x, y, x + TILE, y + height


def covered(box) -> bool:
    return overlaps(box, MINIMAP) or overlaps(box, BUTTON_BAR)


def compare_strip(upper, lower, others, up: int, low: int, result: Result):
    """The strip of the upper camera against the same map row, seen whole with the lower camera."""
    row, sizes = up + ROWS - low, dict(textured=0, unexplored=0, moved=0, covered=0)
    bad = []
    for column in range(COLUMNS):
        here, there = cell(column, ROWS, STRIP), cell(column, row, STRIP)
        if covered(here) or covered(there):
            sizes["covered"] += 1
            continue
        piece, whole = cut(upper, here), cut(lower, there)
        if not (piece == whole).all():
            if any((piece == cut(other, there)).all() for other in others):
                sizes["moved"] += 1
            else:
                bad.append(f"column {column} {count(piece != whole)} px")
            continue
        sizes["textured" if len(np.unique(whole)) >= TEXTURED else "unexplored"] += 1
    result.numbers.update({f"strip cells {name}": size for name, size in sizes.items()}, **{"strip cells wrong": len(bad)})
    result.masks.append(dict(picture="strip", name="moving water", reason="the cell shows another picture of the same place",
                             box=list(LAST_ROW), limit=MAX_MOVED, size=sizes["moved"], unit="cells"))
    need(not bad, "the strip does not show the upper part of its map row: " + ", ".join(bad))
    need(sizes["moved"] <= MAX_MOVED, f"{sizes['moved']} cells count as moving, the limit is {MAX_MOVED}")
    need(sizes["textured"] >= MIN_TEXTURED and sizes["textured"] + sizes["unexplored"] + sizes["moved"] >= MIN_CELLS,
         f"too few cells were compared, {sizes['textured']} with terrain, at least {MIN_TEXTURED} are needed")


def compare_frame(upper, lower, result: Result):
    """The camera moves the map only. Frame, buttons and minimap stay, except for the rectangle in the minimap."""
    moved = np.zeros(upper.shape, bool)
    for box in [MINIMAP] + [box for text, box in REGIONS if "band" in text or "button" in text]:
        cut(moved, box)[...] = cut(upper, box) != cut(lower, box)
    cut(moved, CAPTION)[...] = False
    result.numbers["frame, buttons and minimap with the upper camera: differing px"] = count(moved)
    view = Mask("minimap view", "the rectangle in the minimap follows the camera", MINIMAP, 300)
    left = excuse(moved, (view,), result, "upper camera")
    need(not left.any(), f"frame, buttons or minimap differ between the two cameras, {describe(left)}")


def compare_overlap(upper, lower, step: int, result: Result):
    """The whole rows that both cameras show prove that the two pictures are what their cameras say."""
    equal = total = 0
    for row in range(step, ROWS):
        for column in range(COLUMNS):
            here, there = cell(column, row), cell(column, row - step)
            if covered(here) or covered(there) or len(np.unique(cut(lower, there))) < TEXTURED:
                continue
            total += 1
            equal += bool((cut(upper, here) == cut(lower, there)).all())
    result.numbers.update({"whole cells in both cameras": total, "of them equal": equal})
    need(total >= MIN_CELLS and equal >= 0.9 * total, f"only {equal} of {total} whole cells agree between the two cameras")


def partial_tiles(evidence: Evidence, result: Result):
    with result.part("strip"):
        run = evidence.hd("map-upper")
        name = next((n for n in ("map-upper", "click-map-before", "return-map-before", "army-map-before")
                     if f"{n}-backing.indexed8" in run.report["pictures"]), "map-upper")
        upper, lower = run.backing(name), []
        cut_strip = cut(run.screen(name), LAST_ROW) != cut(upper, LAST_ROW)
        need(not cut_strip.any(), f"the screen's strip differs from its backing in {count(cut_strip)} px")
        for route, stem in (("return", "return"), ("castle-click", "click"), ("army", "army"), ("keep-click", "click")):
            if route in evidence.sides["hd"]:
                lower.append((evidence.hd(route).camera, evidence.hd(route).backing(f"{stem}-map-before")))
        need(lower, "no map picture with the lower camera", Missing)
        camera, pictures = lower[0][0], [picture for _, picture in lower]
        need(run.camera and camera and run.camera[0] == camera[0], "the two cameras do not stand in the same column")
        result.numbers["cameras"] = [list(run.camera), list(camera)]
        need(0 < camera[1] - run.camera[1] <= ROWS, "the two cameras do not show the same row once cut and once whole")
        with result.part("upper camera"):
            compare_frame(upper, pictures[0], result)
        compare_overlap(upper, pictures[0], camera[1] - run.camera[1], result)
        compare_strip(upper, pictures[0], pictures[1:], run.camera[1], camera[1], result)


def selection_marks(camera) -> tuple[Mask, ...]:
    left, top, right, bottom = cell(ARMY[0] - camera[0], ARMY[1] - camera[1])
    return Mask("selection marks", "four corners around the selected army", (left + 8, top + 8, right - 8, bottom - 8), 64),


def army_caption(run: Run, native: Run, name: str) -> str:
    """The caption line names the army as in the original. Before that it may still be the earlier one."""
    actual, before = cut(run.screen(name), CAPTION), cut(run.screen("army-map-before"), CAPTION)
    named = cut(native.screen("army-later"), NATIVE_CAPTION).copy()
    named[:, :CAPTION_EDGE] = before[:, :CAPTION_EDGE]
    if name != "army-later" and (actual == before).all():
        return "the earlier one"
    need((actual == named).all(), f"the caption line is not the original's, {count(actual != named)} px differ")
    return "the original's"


def army_panel(evidence: Evidence, result: Result):
    with result.part("army"):
        run, native = evidence.hd("army"), evidence.original("army")
        panel = cut(native.backing("army-later"), NATIVE_PANEL)
        before = run.backing("army-map-before")
        opened = count(cut(before, PANEL) != panel)
        result.numbers["panel px changed by the selection"] = opened
        need(opened >= PANEL_CHANGE, f"the selection changes only {opened} px in the panel's place, no panel was open")
        need((run.palette() == native.palette()).all(), "the palette is not the original's")
        ground = native.screen("army-map-before")
        arrow = pointer(ground, native.backing("army-map-before"), NATIVE_CAPTION), ground
        for name in ("army-after-redraw", "army-poll", "army-later"):
            screen, backing = run.screen(name), run.backing(name)
            same(cut(screen, PANEL), panel, result, f"{name} panel on the screen")
            same(cut(backing, PANEL), panel, result, f"{name} panel in the backing")
            changed = backing != before
            cut(changed, PANEL)[...] = False
            result.numbers[f"{name} frame and buttons: differing px"] = sum(
                count(cut(changed, box)) for text, box in REGIONS if "band" in text or "button" in text)
            left = excuse(changed, map_figure(run.camera), result, name)
            left = excuse(left, selection_marks(run.camera), result, name)
            if left.any():
                result.faults.append(f"{name}: the map around the panel changed, {describe(left)}")
            result.numbers[f"{name}: caption line"] = army_caption(run, native, name)
            need(same_pointer(pointer(screen, backing, CAPTION), screen, *arrow),
                 f"{name}: what the screen shows over its backing is not the original's pointer")


def around(name: str, screen, expected, box, result: Result, masks=()):
    """Compare everything outside a window."""
    outside = screen != expected
    cut(outside, box)[...] = False
    result.numbers[f"{name} outside the window: differing px"] = count(outside)
    left = excuse(outside, masks, result, name)
    if left.any():
        black = count(left & (screen == 0))
        result.faults.append(f"{name}: outside the window {describe(left)}, {black} of them black")


def modal_canvas(evidence: Evidence, result: Result):
    with result.part("castle"):
        run = evidence.hd("castle-click")
        before = expected = run.screen("click-map-before")
        if evidence.shades:
            expected = shaded_map(before, run.palette(), evidence.hd("overview").palette())
        result.numbers["shade and carved frame"] = "expected" if evidence.shades else "the build has none"
        for name in ("click-overview", "click-loop"):
            screen = run.screen(name)
            drawn = count(cut(screen, CANVAS) != cut(expected, CANVAS))
            result.numbers[f"{name} px drawn in the canvas"] = drawn
            need(drawn >= CANVAS_CHANGE, f"{name}: only {drawn} px were drawn in the canvas")
            around(name, screen, expected, CANVAS, result)
    for route, name in (("return", "return-overview"), ("overview", "overview"), *((room, room) for room in FACILITIES)):
        with result.part(f"{route} opened directly"):   # These routes start from the same map, but do not click it.
            plain, run = evidence.hd("return"), evidence.hd(route)
            expected = plain.screen("return-map-before")
            if evidence.shades:
                room = evidence.hd("overview") if route == "return" else run
                expected = shaded_map(expected, plain.palette(), room.palette())
            around(name, run.screen(name), expected, CANVAS, result, map_figure(run.camera))
    for name in ("keep-open", "keep-loop"):
        with result.part("keep"):
            run = evidence.hd("keep-click")
            before, behind, masks = run.screen("click-map-before"), run.backing("click-map-before"), map_figure(run.camera)
            screen = run.screen(name)
            around(name, screen, before, KEEP, result, masks)
            drawn = count(cut(screen, KEEP) != cut(before, KEEP))
            result.numbers[f"{name} px drawn in the window"] = drawn
            need(drawn >= KEEP_CHANGE, f"{name}: only {drawn} px were drawn in the window's place")
            same(run.backing(name), behind, result, f"{name} backing against the map before", masks)


def small_screen(evidence: Evidence, route: str, name: str, result: Result, masks=(), backing_masks=()):
    run, native = evidence.hd(route), evidence.original(route)
    same(cut(run.screen(name), CANVAS), native.screen(name), result, f"{name} screen", masks)
    same(run.backing(name, small=True), native.backing(name), result, f"{name} backing", backing_masks)


def clicked_overview(evidence: Evidence, result: Result):
    run, native = evidence.hd("castle-click"), evidence.original("castle-click")
    for name in ("click-overview", "click-loop"):
        need(f"{name}-backing.indexed8" not in run.report["pictures"],
             f"{name}: the castle was drawn on the map's surface, not on its own 640x480 canvas, "
             f"{count(cut(run.screen(name), CANVAS) != native.screen(name))} px of the canvas differ from the original")
        small_screen(evidence, "castle-click", name, result, FIGURES)


def keep_window(evidence: Evidence, result: Result):
    run, native = evidence.hd("keep-click"), evidence.original("keep-click")
    sides = (run, KEEP), (native, NATIVE_KEEP)
    behind = [cut(side.screen("click-map-before"), box) for side, box in sides]
    for name in ("keep-open", "keep-loop"):
        window = [cut(side.screen(name), box) for side, box in sides]
        for picture, back in zip(window, behind):
            drawn = count(picture != back)
            need(drawn >= KEEP_CHANGE, f"{name}: only {drawn} px were drawn in the window's place")
        still = [picture == back for picture, back in zip(window, behind)]
        clear = still[0] & still[1]
        masks = Mask("upper edge of the Keep", "the edge is open there and shows the map of each side", (0, 0, 260, 7), 900, clear),
        same(*window, result, f"{name} window", masks)


def centered_native_screens(evidence: Evidence, result: Result):
    for route in ("overview", *FACILITIES):
        with result.part(route):
            run, native = evidence.hd(route), evidence.original(route)
            need((run.palette() == native.palette()).all(), "the palette is not the original's")
            masks = {"overview": FIGURES, "barracks": PORTRAIT}.get(route, ())
            small_screen(evidence, route, route, result, masks, PORTRAIT if route == "barracks" else ())
            if route == "overview":
                for name in ("overview-loop2", "overview-loop40"):
                    small_screen(evidence, route, name, result, FIGURES)
    with result.part("clicked castle"):
        clicked_overview(evidence, result)
    with result.part("keep"):
        keep_window(evidence, result)


def caption_state(before, after, empty) -> str:
    """The caption line fills in a moment after a castle closes: it may equal the earlier one or still be empty."""
    changed = before != after
    if not changed.any():
        return "same"
    need(empty is not None, "the caption line changed, and no empty one of the original is there to compare", Missing)
    need(count(changed) <= 700 and (after == empty)[:, CAPTION_EDGE:].all() and not changed[:, :CAPTION_EDGE].any(),
         f"the caption line is neither the earlier one nor empty, {count(changed)} px changed")
    return "empty"


def compare_return(name: str, before, after, empty, camera, result: Result):
    changed = before != after
    size = count(cut(changed, CAPTION))
    with result.part(name):
        result.numbers[f"{name}: caption line"] = caption_state(cut(before, CAPTION), cut(after, CAPTION), empty)
    result.masks.append(dict(picture=name, name="caption line", box=list(CAPTION), limit=700, size=size,
                             reason="it fills in a moment after the castle closes, until then it is empty"))
    cut(changed, CAPTION)[...] = False
    result.numbers[f"{name}: differing px"] = count(changed)
    left = excuse(changed, map_figure(camera), result, name)
    need(not left.any(), f"the map is not as before, {describe(left)}, {count(left & (after == 0))} of them black")


def map_return(evidence: Evidence, result: Result):
    for surface in ("screen", "backing"):       # Three starts of the game with the same save show the same map.
        for route in ("castle-click", "keep-click"):
            with result.part(f"map before {route}, {surface}"):
                first, second = evidence.hd("return"), evidence.hd(route)
                same(getattr(second, surface)("click-map-before"), getattr(first, surface)("return-map-before"), result,
                     f"map before {route}, {surface}", map_figure(second.camera))
    with result.part("buttons"):                # Equal pictures before and after could still show the same wrong buttons.
        for surface in ("screen", "backing"):
            shown, native = (getattr(evidence.run(side, "return"), surface)("return-map-before") for side in ("hd", "original"))
            same(cut(shown, BUTTON_BAR), cut(native, NATIVE_BUTTON_BAR), result, f"six buttons against the original, {surface}")
    empty = None
    with result.part("empty caption line of the original"):
        empty = cut(evidence.original("return").screen("return-redraw4"), NATIVE_CAPTION)
    for route, first, later in (("return", "return-map-before", ("return-restored", "return-redraw1", "return-redraw4")),
                                ("castle-click", "click-map-before", ("click-map-after",)),
                                ("keep-click", "click-map-before", ("keep-repainted", "click-map-after"))):
        for surface in ("screen", "backing"):
            with result.part(f"{route} {surface}"):
                run = evidence.hd(route)
                before = getattr(run, surface)(first)
                black = [column for column in range(COLUMNS) if not covered(cell(column, ROWS, STRIP))
                         and count(cut(before, cell(column, ROWS, STRIP)) == 0) > TILE * STRIP // 2]
                need(not black, f"the last map row was black before the castle was opened, columns {black}")
                for name in later:
                    with result.part(f"{route} {surface} {name}"):
                        compare_return(f"{name} {surface} ({route})", before, getattr(run, surface)(name), empty, run.camera, result)


# --- result -----------------------------------------------------------------------------------------------------

def unused_pictures(evidence: Evidence, results: dict):
    """Pictures that no comparison reads must be whole too. A fault goes to the check that the route belongs to."""
    home = {"map-upper": "partial_tiles", "army": "army_panel", "castle-click": "modal_canvas", "return": "map_return", "keep-click": "modal_canvas"}
    for run in evidence.runs:
        result = results[home.get(run.route, "centered_native_screens")]
        for name in run.report["pictures"]:
            try:
                run.picture(name.removesuffix(".indexed8"))
            except (Fault, Missing) as error:
                if not any(str(error) in text for text in result.faults + result.missing):
                    result.faults.append(f"side {run.side}: {error}")


def verify(hd, original, locate=None) -> dict:
    results = {name: Result(name) for name in CHECKS}
    report = dict(schema=SCHEMA, evidence="none", build=None, routes={}, passed=False,
                  limits="memory surfaces on a hidden desktop; no proof of a visible window or a real mouse")
    try:
        need(np is not None, "numpy is not installed", Missing)
        evidence = Evidence(hd, original, locate)
    except (Fault, Missing) as error:
        for result in results.values():
            result.faults.append(f"input: {error}")
    else:
        first = next(iter(evidence.sides["hd"].values()), None)
        report.update(evidence="diagnostic" if evidence.diagnostic else "recorded",
                      routes={side: {name: list(run.camera or ()) for name, run in runs.items()} for side, runs in evidence.sides.items()})
        if first:
            report["build"] = {key: first.report.get(key) for key in
                               ("candidate_sha256", "recipe_revision", "stage", "proxy_sha256", "producer_sha256")} | {"save_sha256": first.save}
        for name, result in results.items():
            result.faults += [f"input: {text}" for text in evidence.faults]
            if not evidence.faults:             # Pictures that do not belong together are not compared at all.
                try:
                    globals()[name](evidence, result)
                except Exception as error:      # Damaged input must end in a failed check, never without a result.
                    result.faults.append(f"the check stopped with {type(error).__name__}")
        if not evidence.diagnostic:
            unused_pictures(evidence, results)
    report["checks"] = {name: result.report() for name, result in results.items()}
    report["passed"] = report["evidence"] == "recorded" and all(row["passed"] for row in report["checks"].values())
    return report


def main(arguments=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--hd", type=Path, required=True, action="append", help="routes of the 1920x1080 build")
    parser.add_argument("--original", type=Path, required=True, action="append", help="routes of the original game")
    parser.add_argument("--out", type=Path, help="write the whole result as JSON")
    args = parser.parse_args(arguments)
    if args.out:                                # An earlier result must not survive a run that breaks off.
        args.out.unlink(missing_ok=True)
    report = verify(args.hd, args.original)
    if args.out:
        args.out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    for name, row in report["checks"].items():
        print(f"{'pass' if row['passed'] else 'FAIL'} {name}: {row['reason'][:400]}")
    print(f"{report['evidence']} input, " + ("all five checks pass" if report["passed"] else "no pass"))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
