"""Verify the hidden Full HD battle chrome and natural map return against native indexed art."""

import argparse
import json
from pathlib import Path
import re
import struct
import action_bar_surface_audit as buttons
import frame_surface_audit as frame
from hd_layout_asset_composition import decode_sprite, sprite_pixels
from modal_primary_surface_audit import resource_member
import check_battle_1080_hidden as runner
from src.patcher.battle_hd_1080_hud import COMMANDS, frame_blits
from src.patcher.framed_battle_viewport import TacticalViewport
from src.patcher.framed_viewport import FramedViewport


def audit(run, game):
    meta = json.loads((run / "result.json").read_text())
    check = runner.recipe.pe._require
    check(
        meta["stage"] == runner.recipe.STAGE
        and meta["resolution"] == "1920x1080"
        and meta["passed"]
        and meta["candidate_sha256"] == runner.route.sha(run / "clash95-battle.exe")
        and meta["commands_sha256"] == runner.route.sha(run / "session.cdb")
        and meta["save_sha256"] == runner.route.SAVE_SHA
        and meta["proxy_sha256"] == runner.route.PROXY_SHA,
        "unbound session",
    )

    def raw(name):
        data = (run / (name + ".indexed8")).read_bytes()
        check(
            len(data) == 1920 * 1080 and buttons.digest(data) == meta["indexed8"][name],
            "surface identity differs",
        )
        return data

    archive = (game / "DATA/minimum.res").read_bytes()
    runner.recipe.pe._identity(archive, buttons.RESOURCE_SHA256, "original UI archive")
    member = resource_member(archive, ("GFX", "BATTLE", "FRAME.S32"))
    src = bytearray(640 * 480)
    for i, (left, top) in enumerate(((0, 0), (335, 0), (0, 243), (335, 243))):
        for (x, y), value in sprite_pixels(decode_sprite(member, i), left, top).items():
            src[y * 640 + x] = value
    bg = bytearray(1920 * 1080)
    for sx, sy, w, h, dx, dy in frame_blits():
        for y in range(h):
            bg[(dy + y) * 1920 + dx : (dy + y) * 1920 + dx + w] = src[
                (sy + y) * 640 + sx : (sy + y) * 640 + sx + w
            ]
    primary = raw("battle-primary")
    art = resource_member(archive, ("GFX", "BATTLE", "BUTTONS.S32"))
    controls = []
    for (x, y), idx in zip(COMMANDS, (7, 1, 3, 5, 9, 12)):
        pixels = sprite_pixels(decode_sprite(art, idx), x, y)
        bad = []
        for (sx, sy), value in pixels.items():
            pos = sy * 1920 + sx
            bg[pos] = value
            if primary[pos] != value:
                bad.append((sx, sy))
        controls.append(
            dict(
                origin=[x, y],
                sprite=idx,
                opaque=len(pixels),
                matching=len(pixels) - len(bad),
                mismatch_bounds=(
                    [
                        min(i[0] for i in bad),
                        min(i[1] for i in bad),
                        max(i[0] for i in bad),
                        max(i[1] for i in bad),
                    ]
                    if bad
                    else None
                ),
            )
        )
    battle_bands = []
    for name, r in zip(("top", "bottom", "left", "right"), TacticalViewport(1920, 1080, 20).frame_bands):
        bad = sum(
            primary[y * 1920 + x] != bg[y * 1920 + x]
            for y in range(r.top, r.bottom + 1)
            for x in range(r.left, r.right + 1)
        )
        battle_bands.append(dict(name=name, pixels=r.width * r.height, mismatches=bad))
    world = FramedViewport(1920, 1080)
    surface = raw("map-return-natural-primary")
    borders = frame.audit_surface(
        surface, world, frame.load_native_frame((game / "DATA/GFX3.RES").read_bytes())
    )
    # This independent stage uses measured Framed coordinates; also check every
    # installed descriptor before comparing through the Framed layout oracle.
    candidate = (run / "clash95-battle.exe").read_bytes()
    v = runner.recipe.pe.inspect_pe(candidate)
    sprites, action_art = buttons.load_sprites(archive)
    cells = buttons.compare_cells(surface, 1920, 1080, sprites, stage=buttons.FRAMED_STAGE)
    for i, cell in enumerate(cells):
        at = v.file_offset(0x511D40 + i * 53 - v.image_base, 8)
        check(list(struct.unpack_from("<ii", candidate, at)) == cell["anchor"], "source command anchor differs")
    log = runner.route.host._read_log(run / "battle.log")
    m = re.findall(
        r"^BATTLE1080_FIELD columns=(\d+) rows=(\d+) scroll=\((\d+),(\d+)\) primary=\(1920,1080\)$", log, re.M
    )
    check(len(m) == 1, "one native field ownership record required")
    same_on_redraw = raw("map-return-primary") == surface
    natural = dict(
        bands=borders["bands"],
        footer=borders["footer"],
        exact_buttons=sum(c["exact_source_match"] for c in cells),
        button_mismatches=[c["closest_source_variant"]["mismatched_pixels"] for c in cells],
        repeated_primary_identical=same_on_redraw,
    )
    qualified = (
        all(c["matching"] == c["opaque"] for c in controls[:5])
        and controls[5]["matching"] == 3892
        and controls[5]["mismatch_bounds"] == [1785, 24, 1812, 29]
        and all(b["mismatches"] == 0 for b in battle_bands)
        and all(b["mismatches"] == 0 for b in natural["bands"])
        and natural["footer"]["exact"]
        and natural["exact_buttons"] == 6
        and same_on_redraw
    )
    return dict(
        schema="clash95_battle_framed_1080_audit_v1",
        stage=meta["stage"],
        candidate_sha256=meta["candidate_sha256"],
        resolution=meta["resolution"],
        probe_sha256=meta["probe_sha256"],
        commands_sha256=meta["commands_sha256"],
        proxy_sha256=meta["proxy_sha256"],
        save_sha256=meta["save_sha256"],
        indexed8=meta["indexed8"],
        terrain=dict(
            arena_columns=int(m[0][0]),
            arena_rows=int(m[0][1]),
            scroll=list(map(int, m[0][2:])),
            capacity=[20, 7],
        ),
        battle_controls=controls,
        battle_frame=battle_bands,
        action_art_sha256=action_art,
        battle_button_art_sha256=buttons.digest(art),
        battle_frame_art_sha256=buttons.digest(member),
        natural_map_return=natural,
        lifecycle_markers=meta["markers"],
        capture_method="hidden x86 CDB, nonpresenting proxy, indexed primary",
        input="debugger-selected native load, battle command, retreat and result callbacks",
        pixel_checks_passed=qualified,
        manual_input_proof=False,
        visible_wrapper_proof=False,
        promotion_ready=False,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--session", required=True, type=Path)
    p.add_argument("--game", required=True, type=Path)
    args = p.parse_args()
    result = audit(args.session, args.game)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["pixel_checks_passed"] else 1)
