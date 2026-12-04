"""Verify the naturally returned map and a native redraw after a completed battle or castle visit."""

import argparse
import json
from pathlib import Path
import struct
import action_bar_surface_audit as buttons
import battle_cursor_audit as cursors
import check_battle_completehd_hidden as run
import frame_surface_audit as frame
from src.patcher.framed_viewport import FramedViewport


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
        stage = (
            run.castle_return.mouse_stage
            if result["stage"] == run.castle_return.mouse_stage.STAGE
            else run.castle_return.stage
        )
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
        map_different_indices=len(changes),
        outside_verified_cursor_differences=len(outside),
        map_pixels_pass=pixels_pass,
        both_surfaces_equal_outside_cursor=not outside
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--session", required=True, type=Path)
    cli.add_argument("--game", required=True, type=Path)
    cli.add_argument("--kind", required=True, choices=("ai", "castle"))
    args = cli.parse_args()
    evidence = audit(args.session, args.game, args.kind)
    print(json.dumps(evidence, indent=2))
    raise SystemExit(
        0 if evidence["map_pixels_pass"] and evidence["both_surfaces_equal_outside_cursor"] else 1
    )
