#!/usr/bin/env python3
"""Read-only pixel audit of retained World200 indexed software surfaces."""

import argparse
import io
import json
from pathlib import Path
import struct

import action_bar_surface_audit as buttons
import capture_tear_check as tear
import frame_surface_audit as frame
from hd_layout_asset_composition import decode_sprite, resource_member
import world200_surface as surface
from src.patcher.complete_center_window_places import KEEP
from src.patcher.framed_viewport import FramedViewport
from src.world200.generator import generate_world

LAYOUT = FramedViewport(*surface.SIZE)
# The Complete HD army parent centers the 324x15 footer on its bottom band.
FOOTER = ((LAYOUT.width - 324) // 2, LAYOUT.height - 15)
CAPTION = (FOOTER[0], FOOTER[1], FOOTER[0] + 324, FOOTER[1] + 15)
POINTER = 32  # The pointer pictures fit into a square of this size.
KEEP_SIZE = (260, 252)
EARLY_KEEP = tuple(f"world200_completehd_1080_v{n}" for n in range(1, 5))  # at its 640x480 place
# No moving water in the partial row, and the program closed after a finished game without a word.
BEFORE_PAGES = tuple(f"world200_completehd_1080_v{n}" for n in range(1, 8))
WATER = range(595, 675)  # Tile words in cycles of eight pictures. The game steps the word in the map.
TILE, ROWS = 64, 24


def _south_rows(raw, offset=0):
    """The 24 clipped rows below the last whole tile, left of the action bar."""
    surface.check(len(raw) == surface.PIXELS, "Incomplete World200 frame")
    top = LAYOUT.terrain.top + 16 * 64
    return b"".join(raw[y * LAYOUT.width + LAYOUT.terrain.left:y * LAYOUT.width + LAYOUT.action_bar.left]
                    for y in range(top + offset, LAYOUT.terrain.bottom + offset + 1))


def rows_after_castle(before, after, water=None):
    """Leaving a castle has to paint the revealed ground in the partial row again.

    Water may have moved on in the meantime. Such a cell has to show one of its own
    pictures, which `water` lists by column. All other ground has to be the same.
    """
    ground, returned = _south_rows(before), _south_rows(after)
    seen = len(ground) - ground.count(0) - ground.count(1)
    width = LAYOUT.action_bar.left - LAYOUT.terrain.left
    result = dict(pixels=len(ground), revealed=seen, exact=False)
    result["mismatches"] = lost = sum(a != b and i % width // TILE not in (water or ())
                                      for i, (a, b) in enumerate(zip(ground, returned)))
    right = 0
    for column, pictures in (water or {}).items():
        left = column * TILE
        right += b"".join(returned[y * width + left:y * width + left + TILE] for y in range(ROWS)) in pictures
    if water is not None:
        result.update(water_cells=len(water), water_cells_right=right)
    result["exact"] = seen > 0 and not lost and right == len(water or ())
    return result


def _cell(sheet, words):
    """Draw the upper rows of a map cell: its ground, then what lies on it."""
    cell = bytearray(TILE * ROWS)
    for word in words:
        if word != 0xFFFF:
            picture = decode_sprite(sheet, word)
            for y in range(min(ROWS, picture.height)):
                for x in range(min(TILE, picture.width)):
                    value = picture.pixels[y * picture.width + x]
                    if value is not None:
                        cell[y * TILE + x] = value
    return bytes(cell)


def water_pictures(resource, world, left, top):
    """List the eight pictures that each water cell of the partial last row may show."""
    sheet, cells = resource_member(resource, f"BACKGR{world.theme + 1}.S32"), {}
    for column in range((LAYOUT.action_bar.left - LAYOUT.terrain.left) // TILE):
        at = 2 * ((top + 16) * world.width + left + column)
        tile, *cover = (struct.unpack_from("<H", layer, at)[0] for layer in (world.terrain, world.overlay, world.roads))
        if tile in WATER:
            first = tile - (tile - WATER.start) % 8
            cells[column] = {_cell(sheet, (first + n, *cover)) for n in range(8)}
    return cells


def screen_only(back, primary, window=None):
    """Find what the screen shows and the drawing surface does not have.

    The game puts the pointer, the caption and the small windows on the screen
    only. Behind a window that closed properly, nothing but the pointer stays.
    """
    surface.check(len(back) == len(primary) == surface.PIXELS, "Incomplete World200 frame")
    width, covered, points = LAYOUT.width, 0, []
    for y in range(LAYOUT.height):
        row = slice(y * width, (y + 1) * width)
        if back[row] == primary[row]:
            continue
        for x, (a, b) in enumerate(zip(back[row], primary[row])):
            if a == b or CAPTION[0] <= x < CAPTION[2] and CAPTION[1] <= y < CAPTION[3]:
                continue
            if window and window[0] <= x < window[2] and window[1] <= y < window[3]:
                covered += 1
            else:
                points.append((x, y))
    box = ([min(x for x, _ in points), points[0][1], max(x for x, _ in points) + 1, points[-1][1] + 1]
           if points else None)
    result = dict(pixels=len(points), bounds=box,
                  pointer_only=not box or max(box[2] - box[0], box[3] - box[1]) <= POINTER)
    if window:
        # Hardly any pixel of the drawn window may equal the map below it by chance.
        size = (window[2] - window[0]) * (window[3] - window[1])
        result.update(window=list(window), window_pixels=covered, window_open=covered * 10 > size * 9)
    return result


def acceptable(captures):
    """Grade the map on the drawing surface, and the screen by what it adds to that map."""
    drawn = [c for name, c in captures.items() if not name.endswith("-primary")]
    shown = [c.get("screen_only", {}) for name, c in captures.items() if name.endswith("-primary")]
    return bool(drawn and shown) and all(
        c["all_six_cells_exact"] and c["frame_with_footer_exact"]
        and c.get("rows_after_castle", {}).get("exact", True) for c in drawn) and all(
        c.get("destination_cross", {}).get("exact", True) for c in captures.values()) and all(
        c.get("pointer_only", False) and c.get("window_open", True) for c in shown)


def measure_south_strip(raw):
    """Compare the far view's extra 24 pixels to the last row's ground.

    This is diagnostic only. A unit, terrain overlay or tooltip may change
    the reference pixels, and unseen ground must retain the solid fog fill.
    """
    strip = _south_rows(raw)
    return dict(rect=[LAYOUT.terrain.left, LAYOUT.terrain.top + 16 * 64,
                      LAYOUT.action_bar.left - 1, LAYOUT.terrain.bottom], pixels=len(strip),
                palette_indices=len(set(strip)), index_one_pixels=strip.count(1),
                differences_from_last_row=sum(a != b for a, b in zip(strip, _south_rows(raw, -64))))


def inspect_pixels(raw, sprites, borders):
    edges = frame.audit_surface(raw, LAYOUT, borders, footer_xy=FOOTER)
    # This argument selects the inherited framed coordinates only. The actual
    # producer and candidate identities are independently checked in audit().
    cells = buttons.compare_cells(raw, *surface.SIZE, sprites, stage=buttons.COMPLETE_HD_STAGE)
    return dict(
        structural_border_exact=edges["structural_border_exact"],
        bands={b["name"]: dict(pixels=b["checked_pixels"], mismatches=b["mismatches"],
                               first_mismatches=b["first_mismatches"]) for b in edges["bands"]},
        footer=edges["footer"], frame_with_footer_exact=edges["passed"],
        all_six_cells_exact=all(c["exact_source_match"] for c in cells),
        action_bar=[dict(cell=c["cell"], anchor=c["anchor"], exact=c["exact_source_match"],
                         closest_sprite=c["closest_source_variant"]["sprite"],
                         hovered=c["closest_source_variant"]["hover_overlay"],
                         mismatches=c["closest_source_variant"]["mismatched_pixels"]) for c in cells],
    )


def _read_capture(run, stem, receipt, palette, size=surface.SIZE):
    from PIL import Image

    png_file = surface.plain(run / (stem + ".png"))
    raw = surface.plain(run / (stem + ".indexed8")).read_bytes()
    png = png_file.read_bytes()
    surface.check(surface.digest(raw) == receipt["indexed8_sha256"]
                  and surface.digest(png) == receipt["png_sha256"] and Path(receipt["preview"]) == png_file
                  and len(raw) == size[0] * size[1], f"Changed {stem} capture")
    with Image.open(io.BytesIO(png)) as preview:
        surface.check(preview.format == "PNG" and preview.mode == "P" and preview.size == size
                      and preview.tobytes() == raw and bytes(preview.getpalette()) == palette
                      and "transparency" not in preview.info, f"Unbound {stem} preview")
    return raw


def _tear(raw, palette):
    colors = [tuple(palette[i:i+3]) for i in range(0, 768, 3)]
    rgb = tear.Image(*surface.SIZE, [colors[v] for v in raw])
    return tear.analyze_frame(rgb, (0, 0, LAYOUT.width-1, LAYOUT.height-1))


def edge_counts(raw):
    surface.check(len(raw) == surface.PIXELS, "Expected the full 1920x1080 primary")
    return {key: sum(bool(pixel) for pixel in band)
            for key, band in zip(("top", "bottom", "left", "right"),
                                 (raw[:1920], raw[-1920:], raw[::1920], raw[1919::1920]))}


def castle_metrics(local, primary):
    surface.check(len(local) == 640 * 480, "Unexpected castle drawing surface")
    edges = edge_counts(primary)
    center = b"".join(primary[1920*y+640:1920*y+1280] for y in range(300, 780))
    changed = [i for i, pixel in enumerate(local) if center[i] != pixel]
    outside = (len(primary) - primary.count(0)) - (len(center) - center.count(0))
    return dict(local_size=[640, 480], primary_center=[640, 300, 1280, 780],
                outer_edge_nonzero=edges, outside_nonzero=outside, different_pixels=len(changed),
                difference_bounds=([min(i % 640 for i in changed), min(changed) // 640,
                                    max(i % 640 for i in changed) + 1, max(changed) // 640 + 1]
                                   if changed else None))


def menu_label(empty, typed, listed, slot):
    """Compare the centered name at both reading sites, independent of the CDB text checks."""
    check = surface.check
    check(type(slot) is int and 0 <= slot < 10 and all(
        len(m) == surface.PIXELS for m in (empty, typed, listed)), "Bad menu display")
    changes = []
    for row in range(10):
        top = 437 + 22 * row
        indices = [1920*y+x for y in range(top, top+22) for x in range(884, 1051)]
        counts = [sum(m[i] != empty[i] for i in indices) for m in (typed, listed)]
        check(all(counts) if row == slot else not any(counts), "Unexpected slot text change")
        if row == slot:
            changes = counts
    # Highlighting changes the ink. The outline at palette index 1 must
    # survive, and the two copies of the final digit must agree exactly.
    top = 441 + 22 * slot

    def outlines(raw):
        return [bytes(raw[1920*y+x] == 1 for y in range(top, top+14) for x in range(left, right))
                for left, right in ((951, 961), (961, 972), (972, 983))]

    printed = outlines(listed)
    samples = [sum(mask) for mask in printed]
    check(printed == outlines(typed) and printed[1] == printed[2] and samples == [58, 64, 64],
          "Unexpected saved label outlines")
    return dict(slot=slot, changed_pixels=changes, outline_samples=samples)


def _modal_audit(run, result, minimum, palette, test_tear, sprites, borders):
    evidence = {}
    if result.get("slot_menu"):
        receipts = result["menu_captures"]
        primary = []
        for stem in surface.world200_menu.CAPTURES:
            for name in (stem, stem + "-primary"):
                raw = _read_capture(run, name, receipts[name], palette)
                evidence[name] = inspect_pixels(raw, sprites, borders)
                if name != stem:
                    primary.append(raw)
                    if test_tear:
                        evidence[name]["tear_advisory"] = _tear(raw, palette)
        evidence["label"] = menu_label(*primary, result["save_slot"])
    if result.get("castle") and not result.get("keep"):
        receipts = result["castle_captures"]
        entries = surface.plain(run / "castle-palette.bin").read_bytes()
        surface.check(len(entries) == 1024 and surface.digest(entries) == result["castle_palette_sha256"],
                      "Unbound castle palette")
        colors = b"".join(entries[i:i+3] for i in range(0, 1024, 4))
        local = _read_capture(run, "castle", receipts["castle"], colors, (640, 480))
        primary = _read_capture(run, "castle-primary", receipts["castle-primary"], colors)
        evidence["castle"] = castle_metrics(local, primary)
        if test_tear:
            evidence["castle"]["tear_advisory"] = _tear(primary, colors)
    if result.get("tactical"):
        from hd_layout_asset_composition import decode_sprite, sprite_pixels
        from modal_primary_surface_audit import resource_member as member
        from src.patcher.battle_hd_1080_hud import COMMANDS

        evidence["field"] = surface.arena_size(run)
        surface.check(evidence["field"] == result["arena"], "Changed native field header")
        receipts = result["modal_captures"]
        buttons_art = member(minimum, ("GFX", "BATTLE", "BUTTONS.S32"))
        for stem in ("decision", "arena", "retreat"):
            _read_capture(run, stem, receipts[stem], palette)
            primary = _read_capture(run, stem + "-primary", receipts[stem + "-primary"], palette)
            metrics = {"outer_edge_nonzero": edge_counts(primary)}
            if stem != "decision":
                controls = []
                for (x, y), index in zip(COMMANDS, (7, 1, 3, 5, 9, 12)):
                    points = sprite_pixels(decode_sprite(buttons_art, index), x, y)
                    different = sum(primary[b*1920+a] != c for (a, b), c in points.items())
                    controls.append(dict(x=x, y=y, samples=len(points), mismatches=different))
                metrics["static_control_comparison"] = controls
            if test_tear:
                metrics["tear_advisory"] = _tear(primary, palette)
            evidence[stem] = metrics
    return evidence


def saved_position(snapshot, route):
    """Compare the saved day, camera, fog and scout against independently logged native events."""
    from src.world200.native_routes import QUEUE
    from src.world200.persistence import ARMY_BASE

    check = surface.check
    data, world = snapshot.native_state, snapshot.world
    day, = struct.unpack_from("<H", data, 0x222F6)
    camera = struct.unpack_from("<II", data, 0x222E8)
    check((day, *camera) == tuple(route["frames"][-1]), "Saved day or camera differs from the last frame")
    result = dict(day=day, camera=list(camera),
                  explored=sum(v.bit_count() for v in world.visibility[:world.layout.player_visibility_size]))
    if route.get("scout_orders"):
        x, y, owner = struct.unpack_from("<HHB", data, ARMY_BASE)
        remaining, = struct.unpack_from("<I", data, ARMY_BASE + QUEUE)
        final = route["scout_orders"][-1]
        check([x, y] == final["to"] and owner == 0 and remaining == final.get("remaining", 0),
              "Saved scout differs from the final move")
        if remaining:
            descriptor = next((r for r in snapshot.routes if r["army_id"] == 0), None)
            handoff = list(struct.unpack_from("<BB", data, ARMY_BASE + QUEUE + 4))
            check(handoff == final["after_segment"], "Saved segment endpoint differs")
            if final["after_generation"]:
                check(descriptor and [descriptor["x"], descriptor["y"]] == final["goal"]
                      and descriptor["army_generation"] == final["after_generation"],
                      "Saved return destination differs")
            else:
                check(descriptor is None and handoff == final["goal"], "Saved final segment differs")
            result.update(remaining=remaining, goal=final["goal"], generation=final["after_generation"])
        occupant, = struct.unpack_from("<H", world.occupancy, world.layout.occupancy_offset(x, y))
        check(occupant == 0 and all(world.visible(0, *order[point]) for order in route["scout_orders"]
                                    for point in ("start", "to")), "Saved scout occupancy or visibility differs")
        for order in route["scout_orders"]:
            for sx, sy, _ in order.get("path", ()):
                check(world.visible(0, sx, sy), "A queued step was never revealed")
        result.update(scout=[x, y], orders=len(route["scout_orders"]))
    return result


def _restored_order(run, result, route):
    """Compare the first map clicks to the untouched staged resume slot."""
    from src.world200.live_slots import read_slot
    from src.world200.native_routes import QUEUE
    from src.world200.persistence import ARMY_BASE, BUILDING_BASE

    slot = result["resume_slot"]
    if slot == result.get("save_slot"):
        return None  # The game replaced its local staging copy.
    snapshot = read_slot(run / "world200", slot)
    state = snapshot.native_state
    x, y = struct.unpack_from("<HH", state, ARMY_BASE)
    count, end_x, end_y = struct.unpack_from("<IBB", state, ARMY_BASE + QUEUE)
    first = route["scout_orders"][0]
    surface.check(first["start"] == [x, y] and first["planned"] == (count == 0)
                  and first["goal"] == [state[BUILDING_BASE], state[BUILDING_BASE+1]+2],
                  "Staged home order identity differs")
    if count:
        descriptor = next((r for r in snapshot.routes if r["army_id"] == 0), None)
        goal = [descriptor["x"], descriptor["y"]] if descriptor else [end_x, end_y]
        generation = descriptor["army_generation"] if descriptor else 0
        surface.check(first["goal"] == goal and first["generation"] == generation
                      and first["segment"] == [end_x, end_y] and first["queue"] == count,
                      "Resumed order was replaced")
    return dict(position=[x, y], remaining=count, new_plan=first["planned"])


def _saved_audit(run, result, route, meta):
    from src.world200.live_slots import read_slot
    from src.world200.persistence import load_save

    slot = result["save_slot"]
    path = run / f"{slot}.chdsav"
    receipt = result["saved_turn"]
    surface.check(receipt["slot"] == slot and Path(receipt["path"]) == path, "Unexpected save receipt")
    surface.verify_file(path, receipt["sha256"], receipt["bytes"])
    snapshot = load_save(path)
    revision = meta["generator_revision"] if result["resume_slot"] is None else result.get(
        "generator_revision", meta["generator_revision"])
    surface.check(snapshot.generator_revision == revision
                  and receipt.get("generator_revision", revision) == revision,
                  "Saved generator revision differs from the original session")
    surface.check(snapshot == read_slot(run / "world200", slot) and snapshot.seed == result["seed"]
                  and snapshot.label == surface.slot_label(slot, result.get("slot_menu", False))
                  and len(snapshot.routes) == receipt["route_count"],
                  "Private native slot and collected save disagree")
    return dict(sha256=receipt["sha256"], **saved_position(snapshot, route))


def destination_cross(raw, minimum):
    """The return probe aims at column 14, row 8 of the ordinary map."""
    from hd_layout_asset_composition import decode_sprite, sprite_pixels
    from modal_primary_surface_audit import resource_member as member

    steps = member(minimum, ("GFX", "STEP.S32"))
    matches = {}
    for index in (64, 129):
        points = sprite_pixels(decode_sprite(steps, index), 32 + 14 * 64, 16 + 8 * 64)
        surface.check(len(points) == 281, "Unexpected destination glyph")
        matches[str(index)] = sum(raw[y*1920+x] == c for (x, y), c in points.items())
    return dict(samples=281, matches=matches, exact=281 in matches.values())


def audit(run, test_tear):
    run = surface.plain(run).resolve(strict=True)
    check = surface.check
    record = surface.plain(run / "result.json").read_bytes()
    result = json.loads(record)
    expected = result["candidate_sha256"]
    check(run.parent == surface.ROOT / expected[:12] and run == Path(result["run"])
          and result["resolution"] == "1920x1080" and result["proxy_sha256"] == surface.PROXY_SHA,
          "Unexpected capture origin")
    # A session of an earlier recipe is graded against its own stage and parent.
    image, meta, manifest_sha, ranges = surface.candidate(run.parent, expected, current=False)
    check((result["stage"], result["parent_sha256"]) == (meta["stage"], meta["parent_sha256"]),
          "The session names another recipe than its build")
    check(result["manifest_sha256"] == manifest_sha, "Candidate metadata changed")
    for path, digest in ((surface.EXE, expected), ("ddraw.dll", surface.PROXY_SHA),
                         ("session.cdb", result["command_sha256"]), ("session.log", result["log_sha256"])):
        surface.verify_file(run / path, digest)
    log = (run / "session.log").read_text(encoding="utf-8", errors="replace")
    check(result["loaded"] == surface.loaded_image(run, image, meta, ranges, log),
          "Initial loaded image differs")
    saved = None
    restored = None
    if result["passed"]:
        check(result["exit_code"] == 0 and result["cleanup"] == surface.HEALTHY and not result["errors"]
              and not result["timed_out"] and meta["seed"] == result["seed"]
              and meta["resume_slot"] == result.get("resume_slot"), "Invalid successful session receipt")
        actual = surface.observations(log, result["pan"], result["turns"], save_slot=result.get("save_slot"),
                                      resume_slot=meta["resume_slot"], conquest=result.get("until_conquest", False),
                                      tactical=result.get("tactical", False), navigate=result.get("navigate", False),
                                      castle=result.get("castle", False), scout=result.get("scout", False),
                                      home=result.get("return_home", False),
                                      slot_menu=result.get("slot_menu", False),
                                      autoplay=result.get("autoplay", False),
                                      reveal=result.get("reveal", False), keep=result.get("keep", False),
                                      legacy_scout="generator_revision" not in result and
                                      meta["generator_revision"] == "world200_generator_v2",
                                      silent_end=meta["recipe_revision"] in BEFORE_PAGES)
        # Older receipts predate optional routes. Every recorded field must agree.
        recorded = result["route"]
        verified = json.loads(json.dumps(actual))
        check(all(key in verified and value == verified[key] for key, value in recorded.items())
              and all(key in recorded for key in ("frames", "views", "ai_returns")),
              "Recorded turn and camera state differs from the native log")
        if result.get("scout"):
            check(verified["scout_orders"] and "scout_orders" in recorded, "Missing scout log")
        if result.get("return_home"):
            restored = _restored_order(run, result, verified)
        if result.get("save_slot") is not None:
            saved = _saved_audit(run, result, verified, meta)
        if result.get("until_conquest") and meta["recipe_revision"] not in BEFORE_PAGES:
            check(surface.ending_text(run, verified["human_outcome"]) == result["ending_language"],
                  "Changed end message")
        if result.get("slot_menu"):
            check(surface.menu_state(run, result["save_slot"]) == result["menu_state"],
                  "Changed in-game reload evidence")
    minimum = surface.plain(run / "DATA/minimum.res").read_bytes()
    sprites, _ = buttons.load_sprites(minimum)
    palette = resource_member(minimum, "MAP.PAL")[8:]
    borders = frame.load_native_frame(surface.plain(run / "DATA/GFX3.RES").read_bytes())
    views = surface.requested_views(result["pan"], result["turns"],
                                    result.get("navigate", False), result.get("castle", False),
                                    result.get("scout", False), result.get("slot_menu", False),
                                    result.get("reveal", False), result.get("keep", False))
    captures, pixels = {}, {}
    check(result.get("captures"), "No complete captures")
    for stem, receipt in result["captures"].items():
        check(stem in views or stem in tuple(name + "-primary" for name in views), "Unexpected view")
        raw = pixels[stem] = _read_capture(run, stem, receipt, palette)
        measured = inspect_pixels(raw, sprites, borders)
        if result.get("return_home") and stem in ("ordered", "ordered-primary"):
            measured["destination_cross"] = destination_cross(raw, minimum)
        if stem in ("far", "far-primary"):
            measured["south_strip_advisory"] = measure_south_strip(raw)
        if test_tear:
            measured["tear_advisory"] = _tear(raw, palette)
        captures[stem] = dict(raw_sha256=surface.digest(raw), png_sha256=receipt["png_sha256"], **measured)
    for stem in views:
        if {stem, stem + "-primary"} <= pixels.keys():
            place = (200, 100) if meta["recipe_revision"] in EARLY_KEEP else KEEP
            window = (*place, *(a + b for a, b in zip(place, KEEP_SIZE))) if stem == "keep" else None
            captures[stem + "-primary"]["screen_only"] = screen_only(
                pixels[stem], pixels[stem + "-primary"], window)
    if result.get("reveal"):
        water = None
        if meta["recipe_revision"] not in BEFORE_PAGES:
            water = water_pictures(surface.plain(run / "DATA/normal.res").read_bytes(),
                                   generate_world(meta["seed"], revision=meta["generator_revision"]),
                                   *result["route"]["frames"][-1][1:])
        for suffix in ("", "-primary"):
            check({"revealed" + suffix, "returned" + suffix} <= pixels.keys(), "Missing castle return views")
            captures["returned" + suffix]["rows_after_castle"] = rows_after_castle(
                pixels["revealed" + suffix], pixels["returned" + suffix], water)
    return dict(candidate_sha256=expected, stage=meta["stage"], resolution=result["resolution"],
                run=str(run), receipt_sha256=surface.digest(record), hidden_route_passed=result["passed"],
                all_requested_views=set(views).issubset(captures), captures=captures, saved=saved, restored=restored,
                modal_metrics=(_modal_audit(run, result, minimum, palette, test_tear, sprites, borders)
                               if result["passed"] else {}),
                visible_composition_verified=False, manual_input_verified=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="Private World200 session directory")
    parser.add_argument("--tear", action="store_true", help="Include the advisory tear heuristic")
    args = parser.parse_args()
    result = audit(args.run, args.tear)
    result["acceptable"] = acceptable(result["captures"])
    print(json.dumps(result, indent=2))
    return 0 if result["acceptable"] and result["all_requested_views"] and result["hidden_route_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
