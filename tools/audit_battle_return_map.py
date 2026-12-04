"""Verify the naturally returned map and a native redraw after a completed battle or castle visit."""

import argparse
import json
from pathlib import Path
import struct
import action_bar_surface_audit as buttons
import battle_cursor_audit as cursors
import check_battle_completehd_hidden as run
import frame_surface_audit as frame
from hd_layout_asset_composition import decode_sprite, resource_member, sprite_pixels
from src.patcher.framed_viewport import FramedViewport


def original_flag_motion(surfaces, differences, bounds, archive):
    """Find a pair of native successive animation frames explaining every changed map pixel."""
    if not differences:
        return None
    member = resource_member(archive, "FLAG.S32")
    run.recipe.pe._identity(
        member,
        "c31903cbb745526c09637156398f43f9905b9217458e3c82880979ad1230fc31",
        "original adventure flag animations",
    )
    left, top, right, bottom = bounds
    matches = [[], []]
    for frame_index in range(160):
        sprite = decode_sprite(member, frame_index)
        if right - left >= sprite.width or bottom - top >= sprite.height:
            continue
        pixels = sprite_pixels(sprite, 0, 0)
        for y in range(max(0, bottom - sprite.height + 1), min(top, 1080 - sprite.height) + 1):
            for x in range(max(0, right - sprite.width + 1), min(left, 1920 - sprite.width) + 1):
                placed = {(y + dy) * 1920 + x + dx: color for (dx, dy), color in pixels.items()}
                for actual, found in zip(surfaces, matches):
                    if all(actual[i] == color for i, color in placed.items()):
                        found.append((frame_index, (x, y), placed))
    if [len(found) for found in matches] != [1, 1]:
        return None
    (first, origin, before), (second, other_origin, after) = [found[0] for found in matches]
    if origin != other_origin or second != first + 1 or differences - (before.keys() | after.keys()):
        return None
    return dict(
        member="GFX/FLAG.S32",
        origin=list(origin),
        first_frame=first,
        second_frame=second,
        first_opaque_indices=len(before),
        second_opaque_indices=len(after),
        explained_world_differences=len(differences),
    )


def audit(folder, game, kind):
    pe = run.recipe.pe
    result = json.loads((folder / "result.json").read_bytes())
    if kind == "ai":
        stage = next(
            (
                module
                for module, _, _, _ in run.ISSUED_COMBINATIONS.values()
                if module.STAGE == result["stage"]
            ),
            None,
        )
        pe._require(stage is not None, "unknown AI stage")
        executable = "battle-ai.exe"
        stems = ("map-return-natural-primary", "map-return-primary")
        pe._require(
            result["passed"] and result["groups_at_results"][2] == 0, "AI victory and next turn required"
        )
    else:
        stage = next((item for item in run.castle_return.STAGES if result["stage"] == item.STAGE), None)
        pe._require(stage is not None, "unknown castle-return stage")
        executable = "clash95-battle.exe"
        stems = run.castle_return.STEMS
        pe._require(result["passed"] and result["returned_from_facility"], "completed castle return required")
    pe._require(
        result["stage"] == stage.STAGE
        and result["candidate_sha256"] == stage.CANDIDATE_SHA256
        and result["resolution"] == "1920x1080"
        and result["live_saves_unchanged"]
        and result["cleanup"]["job_empty"]
        and result["cleanup"]["handles_closed"],
        "unexpected native run",
    )
    image = (folder / executable).read_bytes()
    pe._identity(image, stage.CANDIDATE_SHA256, "running executable")
    pe._identity((folder / "session.cdb").read_bytes(), result["commands_sha256"], "controlled route")
    world = FramedViewport(1920, 1080)
    border = frame.load_native_frame((game / "DATA/GFX3.RES").read_bytes())
    art = (game / "DATA/minimum.res").read_bytes()
    sprites, _ = buttons.load_sprites(art)
    cursor = cursors.original_cursor(art)
    view = pe.inspect_pe(image)
    background_stem = "map-return" if kind == "ai" else run.castle_return.OFFSCREEN
    background = (folder / (background_stem + ".indexed8")).read_bytes()
    pe._identity(background, result["indexed8"][background_stem], "simultaneous native map backing surface")
    backing_cells = buttons.compare_cells(background, 1920, 1080, sprites, stage=buttons.FRAMED_STAGE)
    surfaces, observations, visible = [], [], []
    for stem in stems:
        raw = (folder / (stem + ".indexed8")).read_bytes()
        pe._identity(raw, result["indexed8"][stem], "captured map")
        pe._require(len(raw) == 1920 * 1080, "map dimensions differ")
        position, pixels = cursors.find_cursor(raw, cursor)
        surfaces.append(raw)
        visible.append(pixels)
        raw_bands = frame.audit_surface(raw, world, border)["bands"]
        ungarnished = bytearray(raw)
        for index in pixels:
            ungarnished[index] = background[index]
        layout = frame.audit_surface(ungarnished, world, border)
        cells = buttons.compare_cells(ungarnished, 1920, 1080, sprites, stage=buttons.FRAMED_STAGE)
        for i, cell in enumerate(cells):
            at = view.file_offset(0x511D40 + i * 53 - view.image_base, 8)
            pe._require(
                list(struct.unpack_from("<ii", image, at)) == cell["anchor"],
                "runtime descriptor table differs",
            )
        observations.append(
            dict(
                stem=stem,
                raw_sha256=pe._sha(raw),
                cursor_origin=position,
                visible_cursor_indices=len(pixels),
                raw_band_mismatches={band["name"]: band["mismatches"] for band in raw_bands},
                bands=layout["bands"],
                footer=layout["footer"],
                action_cells=[cell["exact_source_match"] for cell in cells],
            )
        )
    changes = {i for i, (a, b) in enumerate(zip(*surfaces)) if a != b}
    outside = changes - visible[0].keys() - visible[1].keys()
    outside_bounds = None
    if outside:
        xs = [i % 1920 for i in outside]
        ys = [i // 1920 for i in outside]
        outside_bounds = [min(xs), min(ys), max(xs), max(ys)]
    flag = original_flag_motion(surfaces, outside, outside_bounds, art)
    castle_repaint = None
    if kind == "castle" and stage == run.castle_return.panel_stage:
        log_file = folder / "battle.log"
        trace = run.battle.route.host._read_log(log_file).splitlines()
        markers = (
            "BATTLE_CASTLE_MAP_RESTORED",
            "BATTLE_CASTLE_REPAINT_ENTER",
            "BATTLE1080_RETURN_AFTER_GUARD eax=1",
            "BATTLE1080_RETURN_AFTER_FRAME eax=1",
            "BATTLE1080_RETURN_AFTER_PANEL eax=1",
            "BATTLE1080_RETURN_PUBLISHED eax=1",
            "BATTLE_CASTLE_REPAINT_RETURN",
            "BATTLE_CASTLE_MAP_LOOP",
        )
        start = 0
        for marker in markers:
            start = trace.index(marker, start) + 1
        layers = {}
        for layer in ("backing", "primary"):
            pixels = (folder / f"castle-repaint-{layer}.indexed8").read_bytes()
            cells = buttons.compare_cells(pixels, 1920, 1080, sprites, stage=buttons.FRAMED_STAGE)
            layers[layer] = dict(
                sha256=pe._sha(pixels), action_cells=[cell["exact_source_match"] for cell in cells]
            )
        castle_repaint = dict(log_sha256=run.battle.route.sha(log_file), markers=list(markers), layers=layers)
    pixels_pass = all(
        not any(b["mismatches"] for b in o["bands"])
        and o["footer"]["exact"]
        and len(o["action_cells"]) == 6
        and all(o["action_cells"])
        for o in observations
    )
    return dict(
        **result,
        map_frames=observations,
        backing_action_cells=[cell["exact_source_match"] for cell in backing_cells],
        map_different_indices=len(changes),
        outside_verified_cursor_differences=len(outside),
        outside_cursor_change_bounds_inclusive=outside_bounds,
        original_flag_animation=flag,
        castle_repaint=castle_repaint,
        map_pixels_pass=pixels_pass,
        both_surfaces_equal_outside_cursor=not outside,
        equal_outside_cursor_and_source_animation=not outside or flag is not None,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--session", required=True, type=Path)
    cli.add_argument("--game", required=True, type=Path)
    cli.add_argument("--kind", required=True, choices=("ai", "castle"))
    cli.add_argument(
        "--require-identical", action="store_true", help="require static pixels outside the cursor"
    )
    args = cli.parse_args()
    evidence = audit(args.session, args.game, args.kind)
    print(json.dumps(evidence, indent=2))
    stability = (
        "both_surfaces_equal_outside_cursor"
        if args.require_identical
        else "equal_outside_cursor_and_source_animation"
    )
    raise SystemExit(0 if evidence["map_pixels_pass"] and evidence[stability] else 1)
