"""Regrade the Complete HD battle, ordinary map return and centered school using indexed artwork."""

import argparse
import json
from pathlib import Path
import re
import struct
import action_bar_surface_audit as buttons
import battle_cursor_audit as cursors
import castle_facility_artwork as castle
import frame_surface_audit as frame
import check_battle_completehd_hidden as run
from hd_layout_asset_composition import decode_sprite, sprite_pixels
from modal_primary_surface_audit import resource_member
from src.patcher.battle_hd_1080_hud import COMMANDS, VIEW
from src.patcher.framed_viewport import FramedViewport


def audit(folder, game, reference, cursor_reference=None, retail_before=None):
    pe = run.recipe.pe
    meta = json.loads((folder / "result.json").read_bytes())
    parents = {
        run.castle_return.panel_stage.STAGE: (
            run.castle_return.panel_stage.CANDIDATE_SHA256,
            run.castle_return.panel_stage.PARENT_SHA256,
        ),
        run.recipe.STAGE: (run.recipe.CANDIDATE_SHA256, run.recipe.install.PARENT_SHA256),
        run.castle_return.mouse_stage.STAGE: (
            run.castle_return.mouse_stage.CANDIDATE_SHA256,
            run.castle_return.mouse_stage.PARENT_SHA256,
        ),
        run.castle_return.stage.STAGE: (
            run.castle_return.stage.CANDIDATE_SHA256,
            run.castle_return.stage.PARENT_SHA256,
        ),
        run.combined_list.STAGE: (run.combined_list.CANDIDATE_SHA256, run.combined_list.PARENT_SHA256),
        run.combined.STAGE: (run.combined.CANDIDATE_SHA256, run.recipe.install.FACILITY_PARENT_SHA256),
        run.native_present.STAGE: (run.native_present.CANDIDATE_SHA256, run.recipe.CANDIDATE_SHA256),
    }
    pe._require(
        meta["passed"]
        and parents.get(meta["stage"]) == (meta["candidate_sha256"], meta["parent_sha256"])
        and meta["resolution"] == "1920x1080"
        and meta["proxy_sha256"] == run.battle.route.PROXY_SHA
        and meta["save_sha256"] == run.battle.route.SAVE_SHA,
        "unknown Complete HD tactical runtime",
    )
    candidate = (folder / "clash95-battle.exe").read_bytes()
    pe._identity(candidate, meta["candidate_sha256"], "captured candidate")
    pe._identity((folder / "session.cdb").read_bytes(), meta["commands_sha256"], "runtime route")

    facility = meta.get("facility", "school")
    pe._require(facility in ("school", "peasants"), "unknown facility")

    def raw(name):
        data = (folder / (name + ".indexed8")).read_bytes()
        pe._identity(data, meta["indexed8"][name], "captured software surface")
        pe._require(
            len(data) == (640 * 480 if name == facility + "-native" else 1920 * 1080),
            "incorrect surface dimensions",
        )
        return data

    previous = reference.read_bytes()
    pe._identity(
        previous,
        "dec02434ec5172e6a4f7e0db5b8f0007c17b63dc3263899e38ce4ba1fd1799fe",
        "previously source-verified 1080p battle primary",
    )
    presented = raw("battle-primary")
    archive = (game / "DATA/minimum.res").read_bytes()
    pe._identity(archive, buttons.RESOURCE_SHA256, "original button and cursor artwork")
    cursor_shape = cursors.original_cursor(archive)
    battle_cursor, battle_overlay = cursors.find_cursor(presented, cursor_shape)
    # The game's own simultaneous offscreen surface supplies the actual pixels under the cursor.
    # All other comparisons use the unmodified primary indices.
    primary = bytearray(presented)
    background = raw("battle")
    for offset in battle_overlay:
        primary[offset] = background[offset]
    log = run.battle.route.host._read_log(folder / "battle.log")
    arena = re.findall(
        r"^BATTLE1080_FIELD columns=(\d+) rows=(\d+) scroll=\((\d+),(\d+)\) primary=\(1920,1080\)$", log, re.M
    )
    pe._require(len(arena) == 1 and arena[0][1:] == ("7", "0", "0"), "unexpected tactical field or camera")
    columns = int(arena[0][0])
    pe._require(1 <= columns <= 20, "invalid source arena")
    right = 32 + columns * 64
    strips = [primary[y * 1920 + right : y * 1920 + 1760] for y in range(16, 464)]
    gutter_nonzero = sum(len(s) - s.count(0) for s in strips)
    below = [primary[y * 1920 + 32 : y * 1920 + 1760] for y in range(480, 1064)]
    lower_nonzero = sum(len(s) - s.count(0) for s in below)
    # Eight pixels on y480 belong to the descenders of the native unit label
    # on this save. Compare the entire lower region, including that row.
    lower_reference = b"".join(previous[y * 1920 + 32 : y * 1920 + 1760] for y in range(480, 1064))
    lower_mismatches = sum(a != b for a, b in zip(b"".join(below), lower_reference))
    battle_art = resource_member(archive, ("GFX", "BATTLE", "BUTTONS.S32"))
    controls = []
    for (x, y), sprite in zip(COMMANDS, (7, 1, 3, 5, 9, 12)):
        pixels = sprite_pixels(decode_sprite(battle_art, sprite), x, y)
        bad = [(a, b) for (a, b), c in pixels.items() if primary[b * 1920 + a] != c]
        controls.append(
            dict(
                sprite=sprite,
                anchor=[x, y],
                opaque=len(pixels),
                mismatches=len(bad),
                mismatch_bounds=(
                    [
                        min(a for a, b in bad),
                        min(b for a, b in bad),
                        max(a for a, b in bad),
                        max(b for a, b in bad),
                    ]
                    if bad
                    else None
                ),
            )
        )
    edges = {}
    for key, band in zip(("top", "bottom", "left", "right"), VIEW.frame_bands):
        edges[key] = sum(
            primary[y * 1920 + x] != previous[y * 1920 + x]
            for y in range(band.top, band.bottom + 1)
            for x in range(band.left, band.right + 1)
        )
    world = FramedViewport(1920, 1080)
    map_data = raw("map-return-natural-primary")
    first_location, first_overlay = cursors.find_cursor(map_data, cursor_shape)
    map_artwork = bytearray(map_data)
    map_backing = raw("map-return")
    for offset in first_overlay:
        map_artwork[offset] = map_backing[offset]
    layout = frame.audit_surface(
        map_artwork, world, frame.load_native_frame((game / "DATA/GFX3.RES").read_bytes())
    )
    sprites, _ = buttons.load_sprites(archive)
    cells = buttons.compare_cells(map_artwork, 1920, 1080, sprites, stage=buttons.FRAMED_STAGE)
    v = pe.inspect_pe(candidate)
    for i, cell in enumerate(cells):
        at = v.file_offset(0x511D40 + i * 53 - v.image_base, 8)
        pe._require(
            list(struct.unpack_from("<ii", candidate, at)) == cell["anchor"],
            "different Complete HD action anchor",
        )
    battle_ok = (
        not any(edges.values())
        and not any(r["mismatches"] for r in controls[:5])
        and controls[5]["mismatches"] == 158
        and controls[5]["mismatch_bounds"] == [1785, 24, 1812, 29]
    )
    map_ok = (
        all(not band["mismatches"] for band in layout["bands"])
        and layout["footer"]["exact"]
        and all(c["exact_source_match"] for c in cells)
    )
    native = raw(facility + "-native")

    def compare_centered(name):
        surface = raw(name)
        rows = [surface[y * 1920 : (y + 1) * 1920] for y in range(1080)]
        center = b"".join(row[640:1280] for row in rows[300:780])
        outer = [*rows[:300], *rows[780:]]
        outer.extend(part for row in rows[300:780] for part in (row[:640], row[1280:]))
        return dict(
            center_mismatches=sum(a != b for a, b in zip(center, native)),
            outside_nonzero=sum(len(x) - x.count(0) for x in outer),
            edge_nonzero=[
                sum(bool(x) for x in rows[0]),
                sum(bool(x) for x in rows[-1]),
                sum(bool(row[0]) for row in rows),
                sum(bool(row[-1]) for row in rows),
            ],
        )

    mirror = compare_centered(facility + "-physical")
    screen = compare_centered(facility + "-primary")
    battle_ok = bool(battle_ok and gutter_nonzero == 0 and lower_mismatches == 0)
    mirror_ok = mirror["center_mismatches"] == 0 and mirror["outside_nonzero"] == 0
    primary_layer = raw(facility + "-primary")
    expected = raw(facility + "-physical")
    reference_sha = None
    peasants_artwork = None
    if facility == "peasants":
        pe._require(retail_before is not None, "explicit pre-cursor retail Peasants primary required")
        reference = retail_before.read_bytes()
        pe._identity(reference, cursors.RETAIL_PEASANTS, "same-slot native retail Peasants primary")
        reference_sha = cursors.RETAIL_PEASANTS
        expected = bytearray(1920 * 1080)
        for row in range(480):
            start = (300 + row) * 1920 + 640
            expected[start : start + 640] = reference[row * 640 : (row + 1) * 640]
        retail_report = (retail_before.parent / "report.json").read_bytes()
        pe._identity(
            retail_report,
            "9991836940778e31b646823d20d8e4e9c82b051672777a11971d51a22bd8f8a9",
            "retail Peasants first-present descriptor and quantity observations",
        )
        center = b"".join(primary_layer[y * 1920 + 640 : y * 1920 + 1280] for y in range(300, 780))
        art = castle.audit(
            center,
            (game / "DATA/maximum.res").read_bytes(),
            "peasants",
            "CHR",
            original=(game / "clash95.exe").read_bytes(),
        )
        quantities = []
        for left, right, y, alignment, fmt, first, second in json.loads(retail_report)["observed_quantities"]:
            mismatch = sum(
                center[row * 640 + x] != reference[row * 640 + x]
                for row in range(int(y), min(480, int(y) + 24))
                for x in range(int(left), int(right) + 1)
            )
            quantities.append(
                dict(
                    bounds=[int(left), int(y), int(right), min(480, int(y) + 24) - 1],
                    retail_value=int(first),
                    retail_second=int(second) if fmt == "004ef0ee" else None,
                    glyph_region_mismatches=mismatch,
                )
            )
        peasants_artwork = dict(
            controls=art["descriptor_controls"],
            native_edges=art["native_source_edge_mismatches"],
            quantities=quantities,
            complete_center_mismatches=sum(a != b for a, b in zip(center, reference)),
        )
    facility_cursor, facility_overlay = None, {}
    if cursor_reference is not None:
        palette_file = folder / "ddraw_surfdump_palette.bin"
        if "facility_palette_sha256" in meta:
            palette_file = folder / (facility + "-palette.bin")
            pe._identity(palette_file.read_bytes(), meta["facility_palette_sha256"], "live facility palette")
        cursor_colors = cursors.castle_cursor(
            cursor_shape, cursor_reference.read_bytes(), palette_file.read_bytes()
        )
        facility_cursor, facility_overlay = cursors.find_cursor(primary_layer, cursor_colors)
    composed = bytearray(expected)
    for offset, color in facility_overlay.items():
        composed[offset] = color
    display_mismatches = sum(a != b for a, b in zip(primary_layer, composed))
    screen_ok = display_mismatches == 0
    repeated = raw("map-return-primary")
    repeated_map_identical = map_data == repeated
    next_location, next_overlay = cursors.find_cursor(repeated, cursor_shape)
    map_differences = {i for i, (a, b) in enumerate(zip(map_data, repeated)) if a != b}
    unexpected_changes = map_differences - first_overlay.keys() - next_overlay.keys()
    map_cursor_only = not unexpected_changes
    return dict(
        schema="clash95_complete_hd_tactical_natural_return_and_" + facility + "_v1",
        facility=facility,
        stage=meta["stage"],
        candidate_sha256=meta["candidate_sha256"],
        parent_sha256=meta["parent_sha256"],
        probe_sha256=meta["probe_sha256"],
        commands_sha256=meta["commands_sha256"],
        proxy_sha256=meta["proxy_sha256"],
        save_sha256=meta["save_sha256"],
        resolution=meta["resolution"],
        indexed8=meta["indexed8"],
        battle_cursor=dict(
            origin=battle_cursor,
            original_art_indices=len(battle_overlay),
            underlying_source="simultaneous native offscreen battle surface",
        ),
        battle_controls=controls,
        battle_edge_mismatches=edges,
        arena_columns=columns,
        arena_rows=7,
        gutter_nonzero=gutter_nonzero,
        below_field_nonzero=lower_nonzero,
        below_field_reference_mismatches=lower_mismatches,
        battle_primary_equals_framed_reference=(presented == previous),
        map_frame=layout["bands"],
        map_footer=layout["footer"],
        map_six_buttons=[c["exact_source_match"] for c in cells],
        repeated_map_primary_identical=repeated_map_identical,
        repeated_map_cursor=dict(
            first=first_location,
            second=next_location,
            different_indices=len(map_differences),
            differing_outside_verified_cursor_art=len(unexpected_changes),
        ),
        facility_composition=dict(
            external_reference_sha256=reference_sha,
            verified_cursor_origin=facility_cursor,
            verified_opaque_cursor_indices=len(facility_overlay),
            full_primary_mismatches=display_mismatches,
        ),
        **({"peasants_artwork": peasants_artwork} if peasants_artwork is not None else {}),
        **{facility + "_mirror": mirror, facility + "_primary": screen},
        admitted_route=meta["markers"],
        battle_pixels_pass=battle_ok,
        return_map_pixels_pass=map_ok,
        **{facility + "_mirror_pixels_pass": mirror_ok, facility + "_primary_pixels_pass": screen_ok},
        all_screens_pass=bool(battle_ok and map_ok and map_cursor_only and mirror_ok and screen_ok),
        input=f"debugger-selected native load, battle, retreat and castle {facility} callbacks",
        cleanup=meta["cleanup"],
        manual_input_proof=False,
        visible_wrapper_proof=False,
        promotion_ready=False,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("session", "game", "framed-reference"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--castle-cursor-reference", type=Path)
    parser.add_argument("--retail-before-cursor", type=Path)
    args = parser.parse_args()
    result = audit(
        args.session,
        args.game,
        args.framed_reference,
        args.castle_cursor_reference,
        args.retail_before_cursor,
    )
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["all_screens_pass"] else 1)
