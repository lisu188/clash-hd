"""The route verifier on a small made-up world: every check passes on a good scene and fails for every kind of fault."""
from __future__ import annotations

from contextlib import redirect_stdout
from functools import lru_cache
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "src" / "patcher")]
import complete_hd_route_geometry as geometry  # noqa: E402
from complete_hd_routes import PICTURES, PROXIES  # noqa: E402
from framed_viewport import FramedViewport  # noqa: E402
from test_cli_fixture import fixture_directory, run_script  # noqa: E402

BUILD, OTHER = list(geometry.BUILDS)[:2]
LOWER, UPPER, NATIVE_LOWER = (0, 12), (0, 9), (10, 17)
SEED = np.random.default_rng(1080)
noise = lambda height, width: SEED.integers(1, 256, (height, width), np.uint8)
WORLD = noise((12 + 17) * 64, 29 * 64)
WORLD[:, 20 * 64:26 * 64] = 7                               # Unexplored land.
NATIVE, ORNAMENT, MINIMAP = noise(480, 640), noise(16, 576), noise(214, 214)    # Frame and buttons of the original.
NATIVE[464:, 32:155], NATIVE[464:, 479:608] = ORNAMENT[:, :123], ORNAMENT[:, 447:]      # Its plate hides the rest.
EMPTY = noise(15, 324)                                      # The caption line without a text.
POINTER = noise(20, 20)
MAP_PALETTE, CASTLE_PALETTE = SEED.integers(0, 256, (2, 1024), np.uint8)
ROOMS = {route: noise(480, 640) for route in ("overview", *geometry.FACILITIES)}
KEEP, PANEL = noise(252, 260), noise(66, 387)


def put(picture, box, value):
    copy = picture.copy()
    geometry.cut(copy, box)[...] = value
    return copy


def at(x, y, picture):
    return x, y, x + picture.shape[1], y + picture.shape[0]


def text(caption, value=200):
    caption = caption.copy()
    caption[3:10, 130:180] = value
    return caption


LAND, NAMED = text(EMPTY), text(EMPTY, 60)                  # The line with the name of the land, and with that of the army.


def large_frame():
    """The pieces of the original's frame one after the other, and its plate once in the middle."""
    picture = noise(1080, 1920)
    for x in range(32, 1888, 576):
        width = min(576, 1888 - x)
        picture[:16, x:x + width], picture[1064:, x:x + width] = NATIVE[:16, 32:32 + width], ORNAMENT[:, :width]
    for y in range(16, 1064, 448):
        height = min(448, 1064 - y)
        picture[y:y + height, :32], picture[y:y + height, 1888:] = NATIVE[16:16 + height, :32], NATIVE[16:16 + height, 608:]
    for y, top in ((0, 0), (1064, 464)):
        picture[y:y + 16, :32], picture[y:y + 16, 1888:] = NATIVE[top:top + 16, :32], NATIVE[top:top + 16, 608:]
    picture[1064:, 798:1122] = NATIVE[464:, 155:479]
    return put(picture, geometry.BUTTON_BAR, geometry.cut(NATIVE, geometry.NATIVE_BUTTON_BAR))


BASE = large_frame()


def minimap(camera, columns, rows):
    picture, x, y = MINIMAP.copy(), 6 + 2 * camera[0], 6 + 2 * camera[1]
    picture[[y, y + rows - 1], x:x + columns] = picture[y:y + rows, [x, x + columns - 1]] = 76
    return picture


def world_map(camera, caption=EMPTY, figure=0):
    picture = BASE.copy()
    y = camera[1] * 64
    picture[16:1064, 32:1888] = WORLD[y:y + 1048]
    for mask in geometry.castle_flag(camera):
        geometry.cut(picture, mask.box)[2:9, 1 + figure:9 + figure] = 90
    for box in (geometry.MINIMAP, geometry.BUTTON_BAR):
        geometry.cut(picture, box)[...] = geometry.cut(BASE, box)
    picture[16:230, 1674:1888] = minimap(camera, 60, 35)
    return put(picture, geometry.CAPTION, caption)


def native_map(camera, caption=EMPTY):
    """The same world in the original, with another picture of the flag."""
    picture, (x, y) = NATIVE.copy(), camera
    picture[16:464, 32:608] = WORLD[y * 64:y * 64 + 448, x * 64:x * 64 + 576]
    if camera == NATIVE_LOWER:
        picture[286:293, 349:357] = 90
    picture[400:464, 416:608], picture[16:230, 394:608] = NATIVE[400:464, 416:608], minimap(camera, 20, 16)
    return put(picture, geometry.NATIVE_CAPTION, caption)


def pointed(picture, x=960, y=466):
    return put(picture, at(x, y, POINTER), POINTER)


def both(name, screen, backing, native=False):
    return {f"{name}-primary" + "640" * native: screen, f"{name}-backing" + "640" * native: backing}


def original_side():
    def shown(name, picture, backing=None, x=320, y=166):
        return both(name, pointed(picture, x, y), picture if backing is None else backing, True)
    lower, land, castle = native_map(NATIVE_LOWER), native_map(NATIVE_LOWER, LAND), ROOMS["overview"]
    routes = {route: shown(route, room) for route, room in ROOMS.items()} | {"map-upper": shown("map-upper", native_map(UPPER))}
    for name in ("overview-loop2", "overview-loop40"):
        routes["overview"].update(both(name, castle, castle, True))
    before, after = shown("click-map-before", lower), shown("click-map-after", land)
    routes["return"] = {**shown("return-map-before", lower), **shown("return-overview", castle), **both("return-before-render", castle, castle, True),
                        **shown("return-restored", lower), **shown("return-redraw1", land), **shown("return-redraw4", land)}
    routes["castle-click"] = {**before, **shown("click-overview", castle, x=301, y=146), **both("click-loop", castle, castle, True), **after}
    army = put(lower, geometry.NATIVE_PANEL, PANEL)
    screen = army.copy()
    screen[464:], screen[:, :32] = lower[464:], lower[:, :32]                           # The frame covers the edge of the panel.
    named = put(screen, geometry.NATIVE_CAPTION, NAMED)
    routes["army"] = {**shown("army-map-before", lower), **shown("army-portraits", lower, army), **shown("army-after-redraw", screen, army),
                      **shown("army-poll", named, army), **shown("army-later", named, army, 448, 176)}
    window = put(lower, geometry.NATIVE_KEEP, KEEP)
    window[100:104, 200:240] = lower[100:104, 200:240]
    routes["keep-click"] = {**before, **shown("keep-open", window, lower), **shown("keep-loop", window, lower), **shown("keep-repainted", lower), **after}
    return routes


def hd_side():
    lower, upper, castle = world_map(LOWER), world_map(UPPER), ROOMS["overview"]
    quick, land = world_map(LOWER, figure=1), world_map(LOWER, LAND, 1)                 # Before and after the two seconds.
    routes = {"map-upper": both("map-upper", pointed(upper), upper)}
    around = geometry.shaded_map(pointed(lower), MAP_PALETTE, CASTLE_PALETTE)
    for route, room in ROOMS.items():
        routes[route] = {f"{route}-primary": pointed(put(around, geometry.CANVAS, room)), f"{route}-backing640": room}
    figures = castle.copy()
    figures[402:406, 540:543] = 3
    for name in ("overview-loop2", "overview-loop40"):
        routes["overview"].update({f"{name}-primary": put(around, geometry.CANVAS, figures), f"{name}-backing640": castle})
    cards = ROOMS["barracks"].copy()
    cards[90:110, 130:145] = ROOMS["barracks"][92:112, 132:147]                         # One soldier moved a little.
    routes["barracks"] = {"barracks-primary": pointed(put(around, geometry.CANVAS, cards)), "barracks-backing640": cards}
    routes["return"] = {
        **both("return-map-before", pointed(lower), lower), **both("return-restored", pointed(lower), lower),
        "return-overview-primary": pointed(put(around, geometry.CANVAS, castle)), "return-overview-backing640": castle,
        "return-before-render-primary": put(around, geometry.CANVAS, figures), "return-before-render-backing640": castle,
        **both("return-redraw1", pointed(quick), quick), **both("return-redraw4", pointed(land), land)}
    before, after = both("click-map-before", pointed(lower), lower), both("click-map-after", pointed(land), land)
    routes["castle-click"] = {
        **before, **after, "click-overview-backing640": castle, "click-loop-backing640": castle,
        "click-overview-primary": pointed(put(around, geometry.CANVAS, figures), 941, 446),
        "click-loop-primary": put(around, geometry.CANVAS, figures)}
    window = put(lower, geometry.KEEP, KEEP)
    window[400:404, 840:880] = lower[400:404, 840:880]
    routes["keep-click"] = {**before, **after, **both("keep-open", pointed(window), lower), **both("keep-loop", pointed(window), lower),
                            **both("keep-repainted", pointed(lower), lower)}
    selected = put(lower, geometry.PANEL, PANEL)
    routes["army"] = {**both("army-map-before", pointed(lower), lower), **both("army-portraits", pointed(lower), selected)}
    selected = selected.copy()
    for x, y in ((8, 8), (51, 8), (8, 51), (51, 51)):
        selected[464 + y:464 + y + 5, 1056 + x] = 250
    routes["army"].update(both("army-after-redraw", pointed(selected), selected))
    named = put(selected, geometry.CAPTION, NAMED)
    routes["army"].update({**both("army-poll", pointed(named), selected), **both("army-later", pointed(named, 1088, 496), selected)})
    return routes


@lru_cache(maxsize=1)
def scene():
    return {"hd": hd_side(), "original": original_side()}


@lru_cache(maxsize=1)
def known():
    """The digests of the good pictures, by the identity of the array. They are needed in every test."""
    return {id(p): geometry.digest(p.tobytes()) for routes in scene().values() for pictures in routes.values() for p in pictures.values()}


def fingerprint(picture):
    return known().get(id(picture)) or geometry.digest(picture.tobytes())


def colors(route, name):
    castle = route in ROOMS or name in ("return-overview", "click-overview", "click-loop")
    return (CASTLE_PALETTE if castle else MAP_PALETTE).tobytes()


class Memory(geometry.Run):
    """A route in memory. It goes through the same checks of size, digest and content as one on the disk."""
    pictures: dict
    colors: dict

    def raw(self, name, expected):
        moment = name.removesuffix("-palette.bin")
        return self.colors[moment] if moment in self.colors else self.pictures[name[:-9]].tobytes()


def report_of(side, route, pictures, changed=()):
    palettes = {name: geometry.digest(data) for name, data in ({name: colors(route, name) for name in PICTURES[route]} | dict(changed)).items()}
    build, stage = (BUILD, "map-haze-validation") if side == "hd" else (geometry.ORIGINAL, "unchanged")
    recipe = geometry.BUILDS[BUILD][0] if side == "hd" else "original_retail"
    camera = UPPER if route == "map-upper" else LOWER if side == "hd" else NATIVE_LOWER
    rows = {f"{name}.indexed8": dict(width=p.shape[1], height=p.shape[0], sha256=fingerprint(p)) for name, p in pictures.items()}
    return dict(schema=geometry.ROUTE_SCHEMA, route=route, side=side, candidate_sha256=build, stage=stage, recipe_revision=recipe,
                save_sha256="1" * 64, proxy_sha256=PROXIES[0], command_sha256="3" * 64, producer_sha256="4" * 64,
                camera=list(camera), failures=[], pictures=rows, palettes=palettes, cleanup_verified=True)


def evidence(changes=(), without=(), reports=(), palettes=()):
    """The good scene with some pictures or colors changed, routes or pictures left out, or fields of the reports replaced."""
    result = geometry.Evidence.__new__(geometry.Evidence)
    result.sides = {"hd": {}, "original": {}}
    changed = {}
    for side, route, name, picture in changes:
        changed.setdefault((side, route), {})[name] = picture
    for side, routes in scene().items():
        for route, pictures in routes.items():
            if (side, route) in without:
                continue
            pictures = {k: v for k, v in (pictures | changed.get((side, route), {})).items() if (side, route, k) not in without}
            own = {name: data for *where, name, data in palettes if where == [side, route]}
            report = report_of(side, route, pictures, own)
            for where, key, value in reports:
                if where == (side, route):
                    report[key] = value
            run = Memory(Path(route), report, side, route, tuple(report["camera"]), report["save_sha256"], False)
            run.pictures = pictures
            run.colors = {name: colors(route, name) for name in PICTURES[route]} | own
            result.sides[side][route] = run
    result.faults = geometry.input_faults(result.sides["hd"], result.sides["original"])
    result.runs, result.diagnostic = [run for runs in result.sides.values() for run in runs.values()], False
    return result


def judge(check, *args, **kwargs):
    result = geometry.Result(check)
    getattr(geometry, check)(evidence(*args, **kwargs), result)
    return result.report()


def hd(route, name):
    return scene()["hd"][route][name]


class RouteTests(unittest.TestCase):
    def good(self, check):
        report = judge(check)
        self.assertTrue(report["passed"], report["reason"])
        for mask in report["masks"]:
            self.assertTrue(mask["reason"] and len(mask["box"]) == 4 and mask["size"] <= mask["limit"], mask)
        return report

    def bad(self, check, reason, *args, **kwargs):
        report = judge(check, *args, **kwargs)
        self.assertFalse(report["passed"])
        self.assertIn(reason, report["reason"])
        return report

    def changed(self, check, reason, route, name, picture):
        return self.bad(check, reason, [("hd", route, name, picture)])


class PartialTilesTests(RouteTests):
    check = "partial_tiles"

    def upper(self, reason, picture):
        self.bad(self.check, reason, [("hd", "map-upper", "map-upper-primary", pointed(picture)),
                                      ("hd", "map-upper", "map-upper-backing", picture)])

    def test_good_strip_and_its_numbers(self):
        numbers = self.good(self.check)["numbers"]
        self.assertEqual((numbers["strip cells with terrain"], numbers["strip cells of unexplored land"]), (20, 6))

    def test_wrong_strips(self):
        good = hd("map-upper", "map-upper-backing")
        strip, below, wrong = geometry.cut(good, geometry.LAST_ROW), (32, 1040, 1696, 1064), "land that both cameras show"
        for picture in (put(good, geometry.LAST_ROW, np.roll(strip, 1, 1)), put(good, geometry.LAST_ROW, np.roll(strip, 1, 0)), put(good, below, 0),
                        put(good, below, geometry.cut(good, (32, 976, 1696, 1000))), put(good, below, WORLD[25 * 64 + 40:26 * 64, :1664])):
            self.upper(wrong, picture)
        self.upper(f"{wrong}: 1 px in (300, 1050, 301, 1051) (last map row 1)", put(good, (300, 1050, 301, 1051), 0))
        fourth, other, dark = geometry.cell(4, 16, 24), geometry.cell(5, 16, 24), geometry.cell(21, 16, 24)
        self.upper("(last map row 1536)", put(good, fourth, 0))
        self.upper(wrong, put(good, fourth, geometry.cut(good, other)))
        self.upper("(last map row 1536)", put(good, dark, 0))                           # Unexplored land is not black.

    def test_one_wrong_cell_in_the_rows_of_both_cameras(self):
        good = hd("map-upper", "map-upper-backing")
        self.upper("land that both cameras show: 4096 px in (800, 720, 864, 784)", put(good, geometry.cell(12, 11), 0))
        maps = [("hd", "return", f"return-map-before-{end}", put(hd("return", f"return-map-before-{end}"), geometry.cell(12, 1), 0)) for end in ("primary", "backing")]
        self.bad(self.check, "land that both cameras show: 4096 px in (800, 272, 864, 336)", maps)

    def test_too_few_cells_screen_and_camera(self):
        self.upper("only 6 cells of the strip show terrain", put(hd("map-upper", "map-upper-backing"), (32, 1040, 928, 1064), 7))
        self.changed(self.check, "map-upper: the screen is not its backing surface", "map-upper", "map-upper-primary",
                     put(hd("map-upper", "map-upper-primary"), (40, 1050, 60, 1060), 0))
        self.bad(self.check, "do not show the same row", reports=[(("hd", "map-upper"), "camera", list(LOWER))])
        self.bad(self.check, "land that both cameras show", reports=[(("hd", "map-upper"), "camera", [0, 8])])
        self.bad(self.check, "not stand in the same column", reports=[(("hd", "return"), "camera", [1, 12])])
        self.bad(self.check, "no route map-upper", without=[("hd", "map-upper")])

    def test_the_upper_map_against_the_original(self):
        good = hd("map-upper", "map-upper-backing")
        self.upper("button 2 2048", put(good, geometry.BUTTONS[1], 0))
        for name, box in (("left frame band", (5, 500, 6, 501)), ("minimap", (1700, 60, 1701, 61)), ("map view", (300, 300, 301, 301))):
            self.upper(f"map-upper against the original: 1 px in {box} ({name} 1)", put(good, box, 0))
        self.upper("minimap", put(good, (1674, 16, 1888, 230), minimap((1, 9), 60, 35)))   # The outline of another camera.
        for screen in (good, pointed(good, 961, 466), pointed(good, 960, 467)):
            self.changed(self.check, "map-upper: the screen is not its backing surface with the original's pointer", "map-upper", "map-upper-primary", screen)


class ArmyPanelTests(RouteTests):
    check = "army_panel"

    def later(self, reason, change):
        self.bad(self.check, reason, [("hd", "army", f"army-later-{s}", change(hd("army", f"army-later-{s}"))) for s in ("primary", "backing")])

    def test_good_panel(self):
        self.good(self.check)

    def test_faults(self):
        shift = lambda picture: put(picture, geometry.PANEL, np.roll(geometry.cut(picture, geometry.PANEL), 1, 1))
        self.later("army-later panel", shift)
        self.later("button 3 1024", lambda picture: put(picture, (1824, 1000, 1856, 1032), 0))
        self.later("lower frame band", lambda picture: put(picture, (100, 1070, 140, 1074), 0))
        self.later("last map row", lambda picture: put(picture, (500, 1040, 900, 1064), 0))
        self.later("the map around the panel changed", lambda picture: put(picture, (1068, 476, 1088, 496), 0))
        screen = hd("army", "army-later-primary")
        self.changed(self.check, "original's pointer on it, 2000 px", "army", "army-later-primary", put(screen, (300, 300, 400, 320), 0))
        self.changed(self.check, "caption line is not the original's, 200 px", "army", "army-later-primary", put(screen, (930, 1068, 950, 1078), 0))
        self.changed(self.check, "caption line is not the original's", "army", "army-later-primary",
                     put(screen, geometry.CAPTION, text(EMPTY)))                       # The army has no name at the end.

    def test_a_stray_mark_is_no_pointer_and_no_selection_mark(self):
        screen, backing = hd("army", "army-later-primary"), hd("army", "army-later-backing")
        named = put(backing, geometry.CAPTION, NAMED)
        for wrong in (put(screen, (1088, 500, 1108, 510), 0), put(named, (1088, 496, 1108, 516), 0), named, pointed(named), pointed(screen)):
            self.changed(self.check, "army-later: the screen is not its backing surface with the original's pointer", "army", "army-later-primary", wrong)
        self.later("the map around the panel changed", lambda picture: put(picture, (300, 300, 308, 305), 0))

    def test_no_panel_open_and_missing_routes(self):
        native = scene()["original"]["army"]["army-later-backing640"]
        closed = [("original", "army", f"army-later-{end}640", put(scene()["original"]["army"][f"army-later-{end}640"], geometry.NATIVE_PANEL,
                                                                  geometry.cut(hd("army", "army-map-before-backing"), geometry.PANEL))) for end in ("primary", "backing")]
        self.bad(self.check, "no panel was open", closed)
        self.bad(self.check, "another panel on its screen", [("original", "army", "army-later-backing640", np.roll(native, 1, 0))])
        self.bad(self.check, "no route army on the side original", without=[("original", "army")])
        self.bad(self.check, "no picture army/army-poll-primary", without=[("hd", "army", "army-poll-primary")])

    def test_the_map_before_and_the_first_moment(self):
        before, ready = hd("army", "army-map-before-backing"), hd("army", "army-portraits-backing")
        self.changed(self.check, "army-portraits panel in the backing", "army", "army-portraits-backing", before)
        self.changed(self.check, "army-portraits: the map around the panel changed", "army", "army-portraits-backing", put(ready, geometry.LAST_ROW, 0))
        self.changed(self.check, "army-portraits: the screen of the side hd is not the map before", "army", "army-portraits-primary", pointed(ready))
        self.changed(self.check, "map before the selection, backing: 25 px", "army", "army-map-before-backing", put(before, (300, 300, 305, 305), 0))


class ModalCanvasTests(RouteTests):
    check = "modal_canvas"
    behind = (("return", "return-overview"), ("return", "return-before-render"), ("overview", "overview-loop2"),
              ("overview", "overview-loop40"), *((room, room) for room in ROOMS))

    def test_good_windows(self):
        self.good(self.check)

    def test_shade_of_a_grey_palette_by_hand(self):
        grey = np.repeat(np.arange(256, dtype=np.uint8), 4)
        shaded = geometry.shaded_map(np.full((1080, 1920), 100, np.uint8), grey, grey)
        self.assertEqual(int(shaded[0, 0]), 62)             # Half of 100, plus the middle of 8, 12 and 16.
        self.assertEqual(int(shaded[400, 602]), 46)         # One step of shadow, three quarters of 62.
        self.assertEqual(int(shaded[400, 605]), 25)         # Three steps.
        self.assertEqual(int(shaded[400, 610]), 100)        # The frame keeps the colors of the map's frame.

    def test_castle_faults(self):
        good, before = hd("castle-click", "click-loop-primary"), hd("castle-click", "click-map-before-primary")
        room = geometry.cut(good, geometry.CANVAS)
        fault = lambda reason, picture: self.changed(self.check, reason, "castle-click", "click-loop-primary", picture)
        fault("outside the window", put(good, (5, 5, 40, 40), 0))                                       # Garbage.
        fault("last map row", put(good, geometry.LAST_ROW, geometry.cut(before, geometry.LAST_ROW)))    # A stale strip.
        fault("outside the window", put(before, geometry.CANVAS, room))                                 # No shade.
        other = geometry.shaded_map(before, CASTLE_PALETTE, CASTLE_PALETTE)
        fault("outside the window", put(other, geometry.CANVAS, room))                                  # A wrong shade.
        black = put(np.zeros_like(good), geometry.CANVAS, room)
        fault("of them black", black)
        fault("outside the window", np.roll(good, 1, 1))
        fault("outside the window 2048 px", put(good, (0, 0, 64, 32), good[0:32, 0:64] ^ 255))
        fault("px were drawn in the canvas", geometry.shaded_map(before, MAP_PALETTE, CASTLE_PALETTE))

    def test_a_build_without_shade_must_leave_the_map_unchanged(self):
        name = next(sha for sha, (_, shades) in geometry.BUILDS.items() if not shades)
        before = hd("castle-click", "click-map-before-primary")
        window = put(before, geometry.CANVAS, ROOMS["overview"])
        changes = [("hd", "castle-click", f"click-{n}-primary", window) for n in ("overview", "loop")]
        changes += [("hd", route, f"{name}-primary", window) for route, name in self.behind]
        fields = [(("hd", route), key, value) for route in scene()["hd"] for key, value in (
            ("candidate_sha256", name), ("recipe_revision", geometry.BUILDS[name][0]), ("stage", "map-validation"))]
        report = judge(self.check, changes, reports=fields)
        self.assertTrue(report["passed"], report["reason"])
        self.bad(self.check, "outside the window", reports=fields)

    def test_keep_faults(self):
        before, window = hd("keep-click", "click-map-before-primary"), hd("keep-click", "keep-loop-primary")
        self.changed(self.check, "outside the window", "keep-click", "keep-loop-primary", put(before, (200, 100, 460, 352), KEEP))
        self.changed(self.check, "minimap", "keep-click", "keep-loop-primary", put(window, (1700, 50, 1720, 60), 0))
        self.changed(self.check, "backing against the map before", "keep-click", "keep-loop-backing", window)
        self.changed(self.check, "only 0 px were drawn", "keep-click", "keep-open-primary", before)
        self.bad(self.check, "no route keep-click", without=[("hd", "keep-click")])

    def test_the_map_behind_every_room(self):
        for route, name in self.behind:
            good = hd(route, f"{name}-primary")
            self.changed(self.check, f"{name}: outside the window", route, f"{name}-primary", put(good, geometry.BUTTONS[1], 0))


class CenteredScreensTests(RouteTests):
    check = "centered_native_screens"

    def test_good_screens_name_their_masks(self):
        report = self.good(self.check)
        sizes = {mask["name"]: mask["size"] for mask in report["masks"] if mask["size"]}
        self.assertEqual(set(sizes), {"small figure", "unit card", "upper edge of the Keep"})

    def test_a_figure_stays_inside_the_frames_of_its_animation(self):
        """The second figure reaches x 553 in one frame of the original's animation, and never x 554."""
        screen = hd("overview", "overview-loop40-primary")
        for x, passed in ((553, True), (554, False)):
            box = tuple(a + b for a, b in zip((x, 404, x + 1, 405), geometry.CANVAS[:2] * 2))
            changed = [("hd", "overview", "overview-loop40-primary", put(screen, box, geometry.cut(screen, box) ^ 1))]
            self.assertEqual(judge(self.check, changed)["passed"], passed, x)

    def test_every_room_is_compared_on_both_surfaces(self):
        for route, name in ModalCanvasTests.behind:
            screen, backing = hd(route, f"{name}-primary"), hd(route, f"{name}-backing640")
            self.changed(self.check, f"{name} screen", route, f"{name}-primary", put(screen, (700, 700, 701, 701), screen[700, 700] ^ 1))
            self.changed(self.check, f"{name} backing", route, f"{name}-backing640", put(backing, (9, 9, 10, 10), backing[9, 9] ^ 1))
        self.changed(self.check, "school screen", "school", "school-primary", np.roll(hd("school", "school-primary"), 1, 0))
        self.bad(self.check, "no route smith on the side original", without=[("original", "smith")])

    def test_a_mask_over_its_limit_excuses_nothing(self):
        backing = put(hd("barracks", "barracks-backing640"), (126, 84, 153, 138), 0)
        self.changed(self.check, "the limit is 700", "barracks", "barracks-backing640", backing)
        self.assertEqual(geometry.CARDS[0].limit, 700)

    def test_wrong_content_on_a_unit_card_below_its_limit(self):
        good, other = hd("barracks", "barracks-backing640"), ROOMS["school"]
        for piece in (0, other[95:105, 130:150]):
            self.changed(self.check, "have colors that the original does not show there, the limit is 80", "barracks",
                         "barracks-backing640", put(good, (130, 112, 150, 122), piece))

    def test_rooms_may_not_be_swapped(self):
        swapped = [("hd", a, f"{a}-{end}", hd(b, f"{b}-{end}")) for a, b in (("school", "smith"), ("smith", "school")) for end in ("primary", "backing640")]
        self.bad(self.check, "smith screen", swapped)

    def test_clicked_castle(self):
        screen = hd("castle-click", "click-loop-primary")
        self.changed(self.check, "click-loop screen", "castle-click", "click-loop-primary",
                     put(screen, (1200, 320, 1204, 324), geometry.cut(screen, (1200, 320, 1204, 324)) ^ 1))
        label = 640 + 310, 300 + 456, 640 + 320, 300 + 460
        self.changed(self.check, "click-loop screen", "castle-click", "click-loop-primary", put(screen, label, geometry.cut(screen, label) ^ 1))
        self.changed(self.check, "click-overview screen", "castle-click", "click-overview-primary",
                     put(screen, (941, 446, 961, 466), 0))                             # A mark in the pointer's place.
        self.changed(self.check, "click-overview screen", "castle-click", "click-overview-primary",
                     put(hd("castle-click", "click-overview-primary"), geometry.CANVAS, noise(480, 640)))
        whole = [("hd", "castle-click", "click-overview-backing", screen)]
        self.bad(self.check, "no route castle-click on the side original", without=[("original", "castle-click")])
        self.bad(self.check, "not on its own 640x480 canvas", whole, without=[("hd", "castle-click", "click-overview-backing640")])

    def test_keep(self):
        good = hd("keep-click", "keep-open-primary")
        self.changed(self.check, "keep-open window", "keep-click", "keep-open-primary", put(good, (900, 500, 901, 501), good[500, 900] ^ 1))
        self.changed(self.check, "keep-open window", "keep-click", "keep-open-primary", put(good, (1000, 402, 1003, 404), 0))
        moved = put(hd("keep-click", "click-map-before-primary"), (841, 400, 1101, 652), KEEP)
        self.changed(self.check, "keep-open window", "keep-click", "keep-open-primary", moved)
        self.bad(self.check, "no route keep-click on the side original", without=[("original", "keep-click")])


class MapReturnTests(RouteTests):
    check = "map_return"

    def test_a_quick_and_a_slow_recording_show_one_of_the_two_lines(self):
        numbers = self.good(self.check)["numbers"]
        self.assertEqual({name: numbers[f"{name} screen (return): caption line"] for name in ("return-redraw1", "return-redraw4")},
                         {"return-redraw1": "empty", "return-redraw4": "name of the land"})

    def test_faults_in_every_route(self):
        for route, name in (("return", "return-redraw4"), ("castle-click", "click-map-after"),
                            ("keep-click", "click-map-after"), ("keep-click", "keep-repainted")):
            for surface in ("primary", "backing"):
                good = hd(route, f"{name}-{surface}")
                black = "last map row 39936), 39936 of them black", put(good, (32, 1040, 1696, 1064), 0)
                self.changed(self.check, black[0], route, f"{name}-{surface}", black[1])
                if (name, surface) != ("click-map-after", "primary") or route != "castle-click":
                    continue                            # The other faults go through the same comparison.
                for reason, picture in (
                        ("upper frame band", put(good, (0, 0, 64, 16), 1)), ("right frame band", put(good, (1890, 500, 1900, 510), 1)),
                        ("button 6 1024", put(good, (1824, 1032, 1856, 1064), 0)),
                        ("minimap", put(good, (1800, 30, 1810, 40), 1)), ("map view", put(good, (300, 300, 301, 301), 0)),
                        ("the caption line is not the original's", put(good, (900, 1067, 990, 1075), 0)),
                        ("the caption line is not the original's", put(good, geometry.CAPTION, NAMED)),
                        (f"{name}: the screen is not its backing surface with the original's pointer on it", hd(route, f"{name}-backing")),
                        ("the original's pointer on it, 25 px", put(good, (965, 470, 970, 475), 0))):
                    with self.subTest(route=route, name=name, surface=surface, reason=reason):
                        self.changed(self.check, reason, route, f"{name}-{surface}", picture)

    def test_shift_figure_limit_and_black_before(self):
        self.changed(self.check, "not as before", "castle-click", "click-map-after-primary",
                     np.roll(hd("castle-click", "click-map-after-primary"), 1, 1))
        x, y, right, bottom = geometry.castle_flag(LOWER)[0].box
        self.changed(self.check, "the limit is 95", "return", "return-redraw4-backing",
                     put(hd("return", "return-redraw4-backing"), (x, y, right, bottom), 0))
        black = [("hd", "castle-click", f"click-map-{moment}-backing", put(hd("castle-click", f"click-map-{moment}-backing"), geometry.LAST_ROW, 0))
                 for moment in ("before", "after")]
        self.bad(self.check, "26 cells of the map were black before the castle was opened, the first [(32, 1040, 96, 1064)]", black)

    def test_the_map_before_is_checked_too(self):
        """A fault that stands before and after a visit does not show in the comparison of the two."""
        maps = [(route, name[:-8]) for route in ("return", "castle-click", "keep-click") for name in scene()["hd"][route] if name.endswith("-backing")]
        spoil = lambda box, routes: [("hd", route, f"{name}-{s}", put(hd(route, f"{name}-{s}"), box, 0))
                                     for route, name in maps if route in routes and not name.startswith("keep-") for s in ("primary", "backing")]
        every = ("return", "castle-click", "keep-click")
        for name, box in (("upper frame band 60", (600, 3, 610, 9)), ("right frame band 25", (1900, 700, 1905, 705)), ("button 5 2048", geometry.BUTTONS[4]),
                          ("lower frame band 25", (640, 1070, 645, 1075)), ("lower frame band 16", (1400, 1070, 1404, 1074)),     # Ornament and,
                          ("caption line 250", (900, 1070, 950, 1075)), ("minimap 3600", (1700, 100, 1760, 160)),             # under the plate, too.
                          ("map view 800", (700, 500, 740, 520))):
            with self.subTest(name=name):
                self.bad(self.check, f"return-map-before against the original: {(box[2] - box[0]) * (box[3] - box[1])} px in {box} ({name})", spoil(box, every))
        for cell in (geometry.cell(5, 16, 24), geometry.cell(2, 3)):                    # The original shows neither of them.
            self.bad(self.check, f"1 cells of the map were black before the castle was opened, the first [{cell}]", spoil(cell, every))
        self.bad(self.check, "map before castle-click, backing: 25 px", spoil((300, 300, 305, 305), ("castle-click",)))
        self.changed(self.check, "return-restored", "return", "return-restored-backing", put(hd("return", "return-restored-backing"), geometry.LAST_ROW, 0))

    def test_the_pointer_and_the_original_are_needed(self):
        gone = [("hd", route, f"{name}-primary", hd(route, f"{name}-backing")) for route, name in
                (("return", "return-map-before"), ("castle-click", "click-map-before"), ("keep-click", "click-map-before"))]
        self.bad(self.check, "return-map-before: the screen is not its backing surface with the original's pointer on it", gone)
        plain = [("original", route, f"{route}{end}-primary640", scene()["original"][route][f"{route}{end}-backing640"])
                 for route, end in (("return", "-map-before"), ("map-upper", ""))]
        self.bad(self.check, "the original's screen shows no pointer", plain)
        self.bad(self.check, "no route return on the side original", without=[("original", "return")])
        self.bad(self.check, "no route castle-click", without=[("hd", "castle-click")])
        self.bad(self.check, "another part of the land", reports=[(("original", "return"), "camera", [0, 10])])


class InputTests(unittest.TestCase):
    def test_constants_match_the_layout_of_the_patches(self):
        view = FramedViewport(1920, 1080)
        box = lambda rect: (rect.left, rect.top, rect.right + 1, rect.bottom + 1)
        self.assertEqual(geometry.BUTTONS, tuple(map(box, view.action_cells)))
        self.assertEqual(geometry.BUTTON_BAR, box(view.action_bar))
        self.assertEqual({name: b for name, b in geometry.REGIONS if "band" in name}, dict(zip(
            ("upper frame band", "lower frame band", "left frame band", "right frame band"), map(box, view.frame_bands))))
        left, top, right, bottom = geometry.CAPTION                                     # The plate stands in the middle.
        self.assertEqual((left + right, right - left, bottom - top, bottom), (1920, 324, 15, 1080))

    def test_pictures_must_belong_together(self):
        every = [("hd", route) for route in scene()["hd"]]
        for reason, fields in (
                ("different or no values of candidate_sha256", [(("hd", "army"), "candidate_sha256", OTHER)]),
                ("different or no values of stage", [(("hd", "army"), "stage", "other-haze-validation")]),
                ("another recipe or stage", [(where, "stage", "map-validation") for where in every]),
                ("another recipe or stage", [(where, "recipe_revision", "x") for where in every]),
                ("unknown build", [(where, "candidate_sha256", "f" * 64) for where in every]),
                ("different or no values of the save", [(("original", "army"), "save_sha256", "9" * 64)]),
                ("different or no values of proxy_sha256", [(("original", "army"), "proxy_sha256", "9" * 64)]),
                ("different or no values of producer_sha256", [(("hd", "school"), "producer_sha256", "9" * 64)]),
                ("different or no values of the camera", [(("hd", "return"), "camera", [0, 11])]),
                ("not the original game", [(("original", route), "candidate_sha256", BUILD) for route in scene()["original"]])):
            with self.subTest(reason=reason):
                self.assertIn(reason, "; ".join(evidence(reports=fields).faults))
        self.assertEqual(evidence().faults, [])

    def test_unusable_pictures(self):
        good = hd("school", "school-primary")
        rows = lambda **row: {"school-primary.indexed8": dict(width=1920, height=1080, sha256=geometry.digest(good.tobytes())) | row}
        for reason, kwargs in (
                ("nearly uniform", dict(changes=[("hd", "school", "school-primary", np.zeros_like(good))])),
                ("nearly uniform", dict(changes=[("hd", "school", "school-primary", put(np.full_like(good, 9), (0, 0, 200, 200), 1))])),
                ("is not the picture of its report", dict(changes=[("hd", "school", "school-primary", hd("smith", "smith-primary"))],
                                                   reports=[(("hd", "school"), "pictures", rows())])),
                ("cut off or too long, 2071680 bytes", dict(changes=[("hd", "school", "school-primary", good[:-1])])),
                ("wrong size", dict(reports=[(("hd", "school"), "pictures", rows(width=1919))])),
                ("did not end well", dict(reports=[(("hd", "school"), "failures", ["timeout"])]))):
            with self.subTest(reason=reason):
                report = judge("centered_native_screens", **kwargs)
                self.assertFalse(report["passed"])
                self.assertIn(reason, report["reason"])


class ColorTests(RouteTests):
    def faults(self, **kwargs):
        results = {name: geometry.Result(name) for name in geometry.CHECKS}
        self.equal = geometry.same_colors(evidence(**kwargs), results)
        return {name: result.faults + result.missing for name, result in results.items() if result.faults or result.missing}

    def test_every_moment_has_the_colors_of_the_original(self):
        self.assertEqual(self.faults(), {})
        self.assertEqual(self.equal, sum(map(len, PICTURES.values())))
        castle, land = CASTLE_PALETTE.tobytes(), MAP_PALETTE.tobytes()
        one = bytes([land[0] ^ 1]) + land[1:]
        for route, name, data, check, number in (
                ("castle-click", "click-overview", land, "modal_canvas", 256), ("castle-click", "click-loop", land, "modal_canvas", 256),
                ("castle-click", "click-map-after", castle, "modal_canvas", 256), ("keep-click", "keep-open", castle, "modal_canvas", 256),
                ("return", "return-redraw1", one, "map_return", 1), ("army", "army-poll", one, "army_panel", 1),
                ("map-upper", "map-upper", one, "partial_tiles", 1), ("school", "school", land, "centered_native_screens", 256),
                ("overview", "overview-loop40", land, "centered_native_screens", 256)):
            for side in ("hd", "original"):
                with self.subTest(side=side, name=name):
                    self.assertEqual(self.faults(palettes=[(side, route, name, data)]),
                                     {check: [f"colors of {route}/{name}: {number} of the 256 colors are not the original's"]})

    def test_missing_and_damaged_colors(self):
        for side in ("hd", "original"):
            faults = self.faults(reports=[((side, "keep-click"), "palettes", {})])
            self.assertEqual(set(faults), {"modal_canvas"})
            self.assertIn("colors of keep-click/keep-open: no colors of keep-click/keep-open", faults["modal_canvas"])
        faults = self.faults(reports=[(("hd", "school"), "palettes", {"school": "0" * 64})])
        self.assertIn("school/school-palette.bin is not the picture of its report", faults["centered_native_screens"][0])
        self.assertIn("no route school on the side original", self.faults(without=[("original", "school")])["centered_native_screens"][0])

    def test_the_shade_uses_the_colors_of_the_clicked_castle(self):
        self.bad("modal_canvas", "outside the window", palettes=[("hd", "castle-click", "click-overview", MAP_PALETTE.tobytes())])


class CommandLineTests(unittest.TestCase):
    def test_folders_on_disk(self):
        """One whole set of folders, then one fault after another in it."""
        with fixture_directory() as root:
            for side, routes in scene().items():
                for route, pictures in routes.items():
                    folder = root / side / route
                    folder.mkdir(parents=True)
                    for name, picture in pictures.items():
                        (folder / f"{name}.indexed8").write_bytes(picture.tobytes())
                    for name in PICTURES[route]:
                        (folder / f"{name}-palette.bin").write_bytes(colors(route, name))
                    (folder / "report.json").write_text(json.dumps(report_of(side, route, pictures)), encoding="utf-8")
            script = Path(geometry.__file__).resolve()
            out = root / "result.json"
            done = run_script(script, "--hd", str(root / "hd"), "--original", str(root / "original"), "--out", str(out))
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertTrue(report["passed"] and report["evidence"] == "recorded" and tuple(report["checks"]) == geometry.CHECKS)
            self.assertNotIn(str(root), out.read_text(encoding="utf-8"))
            self.assertNotIn(b"\r", out.read_bytes())

            army = root / "hd" / "army"
            def altered(without=None, **fields):        # The good report without the pictures and colors of a moment.
                report = json.loads((army / "report.json").read_text(encoding="utf-8")) | fields
                for key in ("pictures", "palettes"):
                    report[key] = {name: row for name, row in report[key].items() if not without or not name.startswith(without)}
                return json.dumps(report).encode()
            def fails(reason):                          # In this process, a new one for each fault takes too long.
                printed = io.StringIO()
                with redirect_stdout(printed):
                    self.assertEqual(geometry.main(["--hd", str(root / "hd"), "--original", str(root / "original")]), 1)
                self.assertIn(reason, printed.getvalue())

            for name, data, reason in (
                    ("report.json", b"{", "unreadable report"), ("report.json", b"{}", "unknown report format"),
                    ("report.json", json.dumps(report_of("hd", "return", {})).encode(), "army: the report belongs to the route return"),
                    ("report.json", json.dumps(report_of("hd", "army", {}) | {"palettes": None}).encode(), "army: incomplete report"),
                    ("report.json", json.dumps(report_of("hd", "army", {}) | {"camera": None}).encode(), "no camera"),
                    ("army-later-primary.indexed8", b"\1" * 2073600, "is not the picture of its report"),
                    ("army-later-primary.indexed8", b"\1" * 99, "is cut off or too long, 99 bytes"),
                    ("report.json", json.dumps(report_of("hd", "army", {}) | {"promotion_ready": True}).encode(), "claims more than"),
                    ("report.json", altered(proxy_sha256="2" * 64), "army: not recorded with the reviewed ddraw.dll"),
                    ("report.json", altered(cleanup_verified=1), "army: nobody checked that the game had ended"),
                    ("report.json", altered("army-poll"), "army: the report does not hold every moment of its route"),
                    ("report.json", altered("army-poll-backing"), "army: the report does not hold every moment of its route"),
                    ("army-later-palette.bin", bytes(1024), "is not the picture of its report"),
                    ("army-portraits-palette.bin", bytes(9), "army/army-portraits-palette.bin is cut off or too long, 9 bytes")):
                with self.subTest(reason=reason):
                    good = (army / name).read_bytes()
                    (army / name).write_bytes(data)
                    fails(reason)
                    (army / name).write_bytes(good)
            (army / "army-later-primary.indexed8").unlink()
            fails("no file army/army-later-primary.indexed8")
            (army / "army-later-primary.indexed8").write_bytes(hd("army", "army-later-primary").tobytes())
            (army / "army-portraits-primary.indexed8").unlink()
            fails("no file army/army-portraits-primary.indexed8")
            (army / "army-portraits-primary.indexed8").write_bytes(hd("army", "army-portraits-primary").tobytes())
            (root / "original" / "return" / "return-restored-primary640.indexed8").unlink()      # No comparison needs this one.
            fails("FAIL map_return: side original: no file return/return-restored-primary640.indexed8")
            for side in ("hd", "original"):
                twice = geometry.verify(root / side, root / side)
                self.assertFalse(twice["passed"])
                self.assertIn(f"belongs to the route army of the side {side}, not to army", twice["checks"]["army_panel"]["reason"])

    def test_a_check_that_breaks_off_is_no_pass_and_leaves_no_old_result(self):
        with fixture_directory() as root:
            out = root / "result.json"
            out.write_text('{"passed": true}', encoding="utf-8")
            with patch.object(geometry, "verify", side_effect=MemoryError), self.assertRaises(MemoryError):
                geometry.main(["--hd", "x", "--original", "x", "--out", str(out)])
            self.assertFalse(out.exists())
        with patch.object(geometry, "Evidence", return_value=evidence()), patch.object(geometry, "army_panel", side_effect=IndexError):
            report = geometry.verify("x", "x")
        self.assertFalse(report["passed"])
        self.assertEqual(report["checks"]["army_panel"]["reason"], "the check stopped with IndexError")

    def test_every_picture_of_the_build_must_be_compared(self):
        with patch.object(geometry, "Evidence", side_effect=[evidence(), evidence()]):
            self.assertTrue(geometry.verify("x", "x")["passed"])
            with patch.object(geometry, "small_screen"):
                report = geometry.verify("x", "x")
        self.assertFalse(report["passed"])
        self.assertIn("no comparison reads school/school-backing640.indexed8", report["checks"]["centered_native_screens"]["faults"])

    def test_no_folder_and_no_arguments(self):
        with fixture_directory() as root:
            done = run_script(Path(geometry.__file__).resolve(), "--hd", str(root), "--original", str(root))
            self.assertEqual(done.returncode, 1)
            self.assertEqual(done.stdout.count("FAIL"), 5)
        self.assertEqual(run_script(Path(geometry.__file__).resolve()).returncode, 2)

    def test_older_folders_are_diagnostic_and_never_a_pass(self):
        with fixture_directory() as root:
            for side, build in (("hd", BUILD), ("original", geometry.ORIGINAL)):
                folder = root / side / "return-0"
                folder.mkdir(parents=True)
                old = dict(schema=geometry.OLD_SCHEMA, route="return", candidate_sha256=build, proxy_sha256="2" * 64, save0_sha256="1" * 64,
                           identity=dict(stage="x-haze-validation" if side == "hd" else "x", recipe_revision=geometry.BUILDS[BUILD][0]),
                           markers=["SOAK_ROUTE_START route_ticks=1 scroll=(0,12)"], failures=[], done=True, captures={})
                (folder / "report.json").write_text(json.dumps(old), encoding="utf-8")
            report = geometry.verify(root / "hd", root / "original")
            self.assertEqual((report["evidence"], report["passed"]), ("diagnostic", False))
            self.assertEqual(report["routes"]["hd"], {"return": [0, 12]})


if __name__ == "__main__":
    unittest.main()
