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
from framed_viewport import FramedViewport  # noqa: E402
from test_cli_fixture import fixture_directory, run_script  # noqa: E402

BUILD, OTHER = list(geometry.BUILDS)[:2]
LOWER, UPPER = (0, 12), (0, 9)
SEED = np.random.default_rng(1080)
noise = lambda height, width: SEED.integers(1, 256, (height, width), np.uint8)
WORLD = noise((12 + 17) * 64, 29 * 64)
WORLD[:, 20 * 64:26 * 64] = 7                               # Unexplored land.
BASE = noise(1080, 1920)                                    # Frame, buttons and minimap.
EMPTY = noise(15, 324)                                      # The caption line without a text.
POINTER = noise(20, 20)
MAP_PALETTE, CASTLE_PALETTE = SEED.integers(0, 256, (2, 1024), np.uint8)
ROOMS = {route: noise(480, 640) for route in ("overview", *geometry.FACILITIES)}
KEEP, PANEL = noise(252, 260), noise(66, 387)
NATIVE_MAP = noise(480, 640)
geometry.cut(NATIVE_MAP, geometry.NATIVE_BUTTON_BAR)[...] = geometry.cut(BASE, geometry.BUTTON_BAR)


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


def native_caption(caption):
    """The original has another frame at the left end of the line."""
    caption = caption.copy()
    caption[:, :3] ^= 1
    return caption


def world_map(camera, caption=None, figure=0):
    picture = BASE.copy()
    y = camera[1] * 64
    picture[16:1064, 32:1888] = WORLD[y:y + 1048]
    for mask in geometry.map_figure(camera):
        geometry.cut(picture, mask.box)[2:9, 1 + figure:9 + figure] = 90
    for box in (geometry.MINIMAP, geometry.BUTTON_BAR):
        geometry.cut(picture, box)[...] = geometry.cut(BASE, box)
    return put(picture, geometry.CAPTION, text(EMPTY) if caption is None else caption)


def pointed(picture, x=960, y=466):
    return put(picture, at(x, y, POINTER), POINTER)


def both(name, screen, backing, native=False):
    return {f"{name}-primary" + "640" * native: screen, f"{name}-backing" + "640" * native: backing}


def original_side():
    routes = {}
    for route, room in ROOMS.items():
        routes[route] = both(route, pointed(room, 320, 166), room, True)
    for name in ("overview-loop2", "overview-loop40"):
        routes["overview"].update(both(name, ROOMS["overview"], ROOMS["overview"], True))
    empty = put(NATIVE_MAP, geometry.NATIVE_CAPTION, native_caption(EMPTY))
    routes["return"] = {**both("return-redraw4", empty, empty, True), **both("return-map-before", NATIVE_MAP, NATIVE_MAP, True)}
    routes["castle-click"] = {**both("click-overview", pointed(ROOMS["overview"], 301, 146), ROOMS["overview"], True),
                              **both("click-loop", ROOMS["overview"], ROOMS["overview"], True)}
    army = put(NATIVE_MAP, geometry.NATIVE_PANEL, PANEL)
    named = put(army, geometry.NATIVE_CAPTION, native_caption(NAMED))
    routes["army"] = {**both("army-later", pointed(named, 100, 420), army, True),
                      **both("army-map-before", pointed(NATIVE_MAP, 320, 166), NATIVE_MAP, True)}
    pointer = lambda picture: pointed(picture, 320, 166)
    window = put(NATIVE_MAP, geometry.NATIVE_KEEP, KEEP)
    window[100:104, 200:240] = NATIVE_MAP[100:104, 200:240]
    routes["keep-click"] = both("click-map-before", pointer(NATIVE_MAP), NATIVE_MAP, True)
    for name in ("keep-open", "keep-loop"):
        routes["keep-click"].update(both(name, pointer(window), NATIVE_MAP, True))
    return routes


NAMED = text(text(EMPTY), 60)                               # The caption line with the name of the army.


def hd_side():
    lower, moved = world_map(LOWER), world_map(LOWER, figure=1)
    empty = world_map(LOWER, EMPTY, 1)
    upper = world_map(UPPER)
    routes = {"map-upper": both("map-upper", pointed(upper), upper)}
    around = geometry.shaded_map(pointed(lower), MAP_PALETTE, CASTLE_PALETTE)
    for route, room in ROOMS.items():
        routes[route] = {f"{route}-primary": pointed(put(around, geometry.CANVAS, room)), f"{route}-backing640": room}
    figures = ROOMS["overview"].copy()
    figures[402:406, 540:543] = 3
    for name in ("overview-loop2", "overview-loop40"):
        routes["overview"].update({f"{name}-primary": put(around, geometry.CANVAS, figures), f"{name}-backing640": ROOMS["overview"]})
    officer = ROOMS["barracks"].copy()
    officer[90:110, 130:145] = ROOMS["barracks"][92:112, 132:147]     # The head moved a little.
    routes["barracks"] = {"barracks-primary": pointed(put(around, geometry.CANVAS, officer)), "barracks-backing640": officer}
    routes["return"] = {**both("return-map-before", pointed(lower), lower), **both("return-restored", pointed(lower), lower),
                        "return-overview-primary": pointed(put(around, geometry.CANVAS, ROOMS["overview"])), **both("return-redraw1", pointed(empty), moved),
                        **both("return-redraw4", pointed(moved), moved)}
    before = both("click-map-before", pointed(lower), lower)
    after = both("click-map-after", pointed(moved), moved)
    routes["castle-click"] = {
        **before, **after, "click-overview-backing640": ROOMS["overview"], "click-loop-backing640": ROOMS["overview"],
        "click-overview-primary": pointed(put(around, geometry.CANVAS, figures), 941, 446),
        "click-loop-primary": put(around, geometry.CANVAS, figures)}
    window = put(lower, geometry.KEEP, KEEP)
    window[400:404, 840:880] = lower[400:404, 840:880]
    routes["keep-click"] = {**before, **after, **both("keep-open", pointed(window), lower), **both("keep-loop", pointed(window), lower),
                            **both("keep-repainted", pointed(lower), lower)}
    selected = put(lower, geometry.PANEL, PANEL)
    for x, y in ((8, 8), (51, 8), (8, 51), (51, 51)):
        selected[464 + y:464 + y + 5, 1056 + x] = 250
    routes["army"] = both("army-map-before", pointed(lower), lower)
    routes["army"].update(both("army-after-redraw", pointed(selected), selected))
    routes["army"].update(both("army-portraits", selected, selected))   # No comparison uses this one.
    for name in ("army-poll", "army-later"):
        routes["army"].update(both(name, pointed(put(selected, geometry.CAPTION, NAMED), 1100, 500), selected))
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


class Memory(geometry.Run):
    """A route in memory. It goes through the same checks of size, digest and content as one on the disk."""
    pictures: dict

    def raw(self, name, expected):
        data = (CASTLE_PALETTE if self.route in ROOMS else MAP_PALETTE) if name == geometry.PALETTE else self.pictures[name[:-9]]
        return data.tobytes()


def report_of(side, route, pictures):
    palette = CASTLE_PALETTE if route in ROOMS else MAP_PALETTE
    build, stage = (BUILD, "map-haze-validation") if side == "hd" else (geometry.ORIGINAL, "unchanged")
    recipe = geometry.BUILDS[BUILD][0] if side == "hd" else "original_retail"
    camera = (UPPER if route == "map-upper" else LOWER) if side == "hd" else (10, 17)
    rows = {f"{name}.indexed8": dict(width=p.shape[1], height=p.shape[0], sha256=fingerprint(p)) for name, p in pictures.items()}
    return dict(schema=geometry.ROUTE_SCHEMA, route=route, side=side, candidate_sha256=build, stage=stage, recipe_revision=recipe,
                save_sha256="1" * 64, proxy_sha256="2" * 64, command_sha256="3" * 64, producer_sha256="4" * 64,
                palette_sha256=geometry.digest(palette.tobytes()), camera=list(camera), failures=[], pictures=rows)


def evidence(changes=(), without=(), reports=()):
    """The good scene with some pictures changed, routes or pictures left out, or fields of the reports replaced."""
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
            report = report_of(side, route, pictures)
            for where, key, value in reports:
                if where == (side, route):
                    report[key] = value
            run = Memory(Path(route), report, side, route, tuple(report["camera"]), report["save_sha256"], False)
            run.pictures = pictures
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
        self.assertEqual((numbers["strip cells textured"], numbers["strip cells unexplored"], numbers["strip cells covered"]), (20, 6, 3))

    def test_wrong_strips(self):
        good = hd("map-upper", "map-upper-backing")
        strip = geometry.cut(good, geometry.LAST_ROW)
        below = 32, 1040, 1696, 1064
        self.upper("does not show the upper part", put(good, geometry.LAST_ROW, np.roll(strip, 1, 1)))
        self.upper("does not show the upper part", put(good, geometry.LAST_ROW, np.roll(strip, 1, 0)))
        self.upper("does not show the upper part", put(good, below, 0))
        self.upper("does not show the upper part", put(good, below, geometry.cut(good, (32, 976, 1696, 1000))))
        lower_part = WORLD[25 * 64 + 40:26 * 64, :1664]
        self.upper("does not show the upper part", put(good, below, lower_part))
        self.upper("column 4 1 px", put(good, (300, 1050, 301, 1051), 0))

    def test_moving_water_may_show_another_picture_of_the_same_cell_in_few_cells_only(self):
        for cells, passes in ((3, True), (4, False)):
            wet = hd("army", "army-map-before-backing").copy()
            strip = hd("map-upper", "map-upper-backing").copy()
            for column in range(cells):
                x, y = 32 + column * 64, 16 + 13 * 64
                wet[y + 5, x + 5] ^= 1
                strip[1040 + 5, x + 5] ^= 1
            report = judge(self.check, [("hd", "army", "army-map-before-backing", wet), ("hd", "map-upper", "map-upper-backing", strip),
                                        ("hd", "map-upper", "map-upper-primary", strip)])
            self.assertEqual(report["passed"], passes, report["reason"])
            self.assertEqual(report["numbers"]["strip cells moved"], cells)

    def test_too_few_cells_screen_and_camera(self):
        blank = [("hd", route, f"{stem}-map-before-backing", put(hd(route, f"{stem}-map-before-backing"), (32, 848, 1312, 912), 7))
                 for route, stem in (("return", "return"), ("castle-click", "click"), ("army", "army"), ("keep-click", "click"))]
        strip = put(hd("map-upper", "map-upper-backing"), (32, 1040, 1312, 1064), 7)
        self.bad(self.check, "too few cells", blank + [("hd", "map-upper", f"map-upper-{s}", strip) for s in ("primary", "backing")])
        self.changed(self.check, "strip differs from its backing", "map-upper", "map-upper-primary",
                     put(hd("map-upper", "map-upper-primary"), (40, 1050, 60, 1060), 0))
        self.bad(self.check, "do not show the same row", reports=[(("hd", "map-upper"), "camera", list(LOWER))])
        self.bad(self.check, "whole cells agree", reports=[(("hd", "map-upper"), "camera", [0, 8])])
        self.bad(self.check, "no route map-upper", without=[("hd", "map-upper")])

    def test_one_strip_cell(self):
        good = hd("map-upper", "map-upper-backing")
        here = geometry.cell(4, 16, 24)
        self.upper("column 4", put(good, here, 0))
        self.upper("column 4", put(good, here, geometry.cut(good, geometry.cell(5, 16, 24))))
        self.upper("column 21 1536 px", put(good, geometry.cell(21, 16, 24), 0))      # Unexplored land.

    def test_frame_and_minimap_with_the_upper_camera(self):
        good = hd("map-upper", "map-upper-backing")
        self.upper("button 2 2048", put(good, geometry.BUTTONS[1], 0))
        self.upper("left frame band", put(good, (5, 500, 9, 504), 0))
        self.upper("minimap view covers 400 px, the limit is 300", put(good, (1700, 60, 1720, 80), 0))
        view = put(good, (1700, 60, 1716, 76), 0)                                      # As large as the real one.
        report = judge(self.check, [("hd", "map-upper", f"map-upper-{s}", view) for s in ("primary", "backing")])
        self.assertTrue(report["passed"], report["reason"])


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
        self.changed(self.check, "no pointer", "army", "army-later-primary", put(screen, (300, 300, 400, 320), 0))
        self.changed(self.check, "caption line is not the original's, 200 px", "army", "army-later-primary", put(screen, (930, 1068, 950, 1078), 0))
        self.changed(self.check, "caption line is not the original's", "army", "army-later-primary",
                     put(screen, geometry.CAPTION, text(EMPTY)))                       # The army has no name at the end.

    def test_a_stray_mark_is_no_pointer_and_no_selection_mark(self):
        screen, backing = hd("army", "army-later-primary"), hd("army", "army-later-backing")
        named = put(backing, geometry.CAPTION, NAMED)
        self.changed(self.check, "not the original's pointer", "army", "army-later-primary", put(screen, (1100, 505, 1120, 515), 0))
        self.changed(self.check, "not the original's pointer", "army", "army-later-primary", put(named, (1100, 500, 1120, 520), 0))
        self.changed(self.check, "no pointer", "army", "army-later-primary", named)
        self.later("the map around the panel changed", lambda picture: put(picture, (300, 300, 308, 305), 0))

    def test_no_panel_open_and_missing_routes(self):
        native = scene()["original"]["army"]["army-later-backing640"]
        same = put(native, geometry.NATIVE_PANEL, geometry.cut(hd("army", "army-map-before-backing"), geometry.PANEL))
        self.bad(self.check, "no panel was open", [("original", "army", "army-later-backing640", same)])
        self.bad(self.check, "no route army on the side original", without=[("original", "army")])
        self.bad(self.check, "no picture army/army-poll-primary", without=[("hd", "army", "army-poll-primary")])


class ModalCanvasTests(RouteTests):
    check = "modal_canvas"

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
        changes += [("hd", route, f"{name}-primary", window) for route, name in (("return", "return-overview"), *((r, r) for r in ROOMS))]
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
        for route, name in (("return", "return-overview"), *((room, room) for room in ROOMS)):
            good = hd(route, f"{name}-primary")
            self.changed(self.check, f"{name}: outside the window", route, f"{name}-primary", put(good, geometry.BUTTONS[1], 0))


class CenteredScreensTests(RouteTests):
    check = "centered_native_screens"

    def test_good_screens_name_their_masks(self):
        report = self.good(self.check)
        sizes = {mask["name"]: mask["size"] for mask in report["masks"] if mask["size"]}
        self.assertEqual(set(sizes), {"small figure", "barracks portrait", "upper edge of the Keep"})

    def test_every_room_is_compared_on_both_surfaces(self):
        for route in ROOMS:
            screen, backing = hd(route, f"{route}-primary"), hd(route, f"{route}-backing640")
            self.changed(self.check, f"{route} screen", route, f"{route}-primary", put(screen, (700, 700, 701, 701), screen[700, 700] ^ 1))
            self.changed(self.check, f"{route} backing", route, f"{route}-backing640", put(backing, (9, 9, 10, 10), backing[9, 9] ^ 1))
        self.changed(self.check, "school screen", "school", "school-primary", np.roll(hd("school", "school-primary"), 1, 0))
        self.bad(self.check, "no route smith on the side original", without=[("original", "smith")])

    def test_a_mask_over_its_limit_excuses_nothing(self):
        backing = put(hd("barracks", "barracks-backing640"), (126, 84, 153, 138), 0)
        self.changed(self.check, "the limit is 700", "barracks", "barracks-backing640", backing)
        self.assertEqual(geometry.PORTRAIT[0].limit, 700)

    def test_wrong_content_in_the_portrait_below_its_limit(self):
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

    def test_good_returns_say_what_the_caption_was(self):
        numbers = self.good(self.check)["numbers"]
        self.assertEqual(numbers["return-redraw1 screen (return): caption line"], "empty")
        self.assertEqual(numbers["return-redraw4 screen (return): caption line"], "same")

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
                        ("neither the earlier one nor empty", put(good, (900, 1067, 990, 1075), 0))):
                    with self.subTest(route=route, name=name, surface=surface, reason=reason):
                        self.changed(self.check, reason, route, f"{name}-{surface}", picture)

    def test_shift_figure_limit_and_black_before(self):
        self.changed(self.check, "not as before", "castle-click", "click-map-after-primary",
                     np.roll(hd("castle-click", "click-map-after-primary"), 1, 1))
        x, y, right, bottom = geometry.map_figure(LOWER)[0].box
        self.changed(self.check, "the limit is 100", "return", "return-redraw4-backing",
                     put(hd("return", "return-redraw4-backing"), (x, y, right, bottom), 0))
        black = [("hd", "castle-click", f"click-map-{moment}-backing", put(hd("castle-click", f"click-map-{moment}-backing"), geometry.LAST_ROW, 0))
                 for moment in ("before", "after")]
        self.bad(self.check, "was black before", black)

    def test_the_map_before_is_checked_too(self):
        """A fault that stands before and after a visit does not show in the comparison of the two."""
        maps = [(route, name[:-8]) for route in ("return", "castle-click", "keep-click") for name in scene()["hd"][route] if name.endswith("-backing")]
        spoil = lambda box, routes: [("hd", route, f"{name}-{s}", put(hd(route, f"{name}-{s}"), box, 0))
                                     for route, name in maps if route in routes and not name.startswith("keep-") for s in ("primary", "backing")]
        every = ("return", "castle-click", "keep-click")
        self.bad(self.check, "six buttons against the original", spoil(geometry.BUTTONS[1], every))
        self.bad(self.check, "was black before the castle was opened, columns [5]", spoil(geometry.cell(5, 16, 24), every))
        self.bad(self.check, "map before castle-click, backing: 25 px", spoil((300, 300, 305, 305), ("castle-click",)))
        self.changed(self.check, "return-restored", "return", "return-restored-backing", put(hd("return", "return-restored-backing"), geometry.LAST_ROW, 0))

    def test_an_empty_caption_needs_the_original(self):
        self.bad(self.check, "no empty one of the original", without=[("original", "return")])
        self.bad(self.check, "no route castle-click", without=[("hd", "castle-click")])


class InputTests(unittest.TestCase):
    def test_constants_match_the_layout_of_the_patches(self):
        view = FramedViewport(1920, 1080)
        box = lambda rect: (rect.left, rect.top, rect.right + 1, rect.bottom + 1)
        self.assertEqual(geometry.BUTTONS, tuple(map(box, view.action_cells)))
        self.assertEqual(geometry.BUTTON_BAR, box(view.action_bar))
        self.assertEqual({name: b for name, b in geometry.REGIONS if "band" in name}, dict(zip(
            ("upper frame band", "lower frame band", "left frame band", "right frame band"), map(box, view.frame_bands))))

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
                    (folder / geometry.PALETTE).write_bytes((CASTLE_PALETTE if route in ROOMS else MAP_PALETTE).tobytes())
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
            def fails(reason):                          # In this process, a new one for each fault takes too long.
                printed = io.StringIO()
                with redirect_stdout(printed):
                    self.assertEqual(geometry.main(["--hd", str(root / "hd"), "--original", str(root / "original")]), 1)
                self.assertIn(reason, printed.getvalue())

            for name, data, reason in (
                    ("report.json", b"{", "unreadable report"), ("report.json", b"{}", "unknown report format"),
                    ("report.json", json.dumps(report_of("hd", "return", {})).encode(), "army: the report belongs to the route return"),
                    ("report.json", json.dumps(report_of("hd", "army", {}) | {"palette_sha256": None}).encode(), "no valid palette_sha256"),
                    ("report.json", json.dumps(report_of("hd", "army", {}) | {"camera": None}).encode(), "no camera"),
                    ("army-later-primary.indexed8", b"\1" * 2073600, "is not the picture of its report"),
                    ("army-later-primary.indexed8", b"\1" * 99, "is cut off or too long, 99 bytes"),
                    ("report.json", json.dumps(report_of("hd", "army", {}) | {"promotion_ready": True}).encode(), "claims more than"),
                    (geometry.PALETTE, bytes(1024), "is not the picture of its report")):
                with self.subTest(reason=reason):
                    good = (army / name).read_bytes()
                    (army / name).write_bytes(data)
                    fails(reason)
                    (army / name).write_bytes(good)
            (army / "army-later-primary.indexed8").unlink()
            fails("no file army/army-later-primary.indexed8")
            (army / "army-later-primary.indexed8").write_bytes(hd("army", "army-later-primary").tobytes())
            (army / "army-portraits-primary.indexed8").unlink()
            fails("FAIL army_panel: side hd: no file army/army-portraits-primary.indexed8")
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
