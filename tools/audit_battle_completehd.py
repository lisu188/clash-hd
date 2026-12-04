"""Regrade the Complete HD battle, ordinary map return and centered school using indexed artwork."""

import argparse
import json
from pathlib import Path
import re
import struct
import action_bar_surface_audit as buttons
import frame_surface_audit as frame
import check_battle_completehd_hidden as run
from hd_layout_asset_composition import decode_sprite, sprite_pixels
from modal_primary_surface_audit import resource_member
from src.patcher.battle_hd_1080_hud import COMMANDS, VIEW
from src.patcher.framed_viewport import FramedViewport


def audit(folder, game, reference):
    pe = run.recipe.pe
    meta = json.loads((folder / "result.json").read_bytes())
    parents = {
        run.recipe.STAGE: (run.recipe.CANDIDATE_SHA256, run.recipe.install.PARENT_SHA256),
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

    def raw(name):
        data = (folder / (name + ".indexed8")).read_bytes()
        pe._identity(data, meta["indexed8"][name], "captured software surface")
        pe._require(
            len(data) == (640 * 480 if name == "school-native" else 1920 * 1080), "incorrect surface dimensions"
        )
        return data

    previous = reference.read_bytes()
    pe._identity(
        previous,
        "dec02434ec5172e6a4f7e0db5b8f0007c17b63dc3263899e38ce4ba1fd1799fe",
        "previously source-verified 1080p battle primary",
    )
    primary = raw("battle-primary")
    log = run.battle.route.host._read_log(folder / "battle.log")
    arena = re.findall(r"^BATTLE1080_FIELD columns=(\d+) rows=(\d+) scroll=\((\d+),(\d+)\) primary=\(1920,1080\)$", log,re.M)
    pe._require(len(arena)==1 and arena[0][1:] == ("7","0","0"), "unexpected tactical field or camera")
    columns = int(arena[0][0])
    pe._require(1<=columns<=20, "invalid source arena")
    right=32+columns*64
    strips=[primary[y*1920+right:y*1920+1760] for y in range(16,464)]
    gutter_nonzero=sum(len(s)-s.count(0) for s in strips)
    below=[primary[y*1920+32:y*1920+1760] for y in range(480,1064)]
    lower_nonzero=sum(len(s)-s.count(0) for s in below)
    # Eight pixels on y480 belong to the descenders of the native unit label
    # on this save. Compare the entire lower region, including that row.
    lower_reference=b"".join(previous[y*1920+32:y*1920+1760] for y in range(480,1064))
    lower_mismatches=sum(a!=b for a,b in zip(b"".join(below),lower_reference))
    archive = (game / "DATA/minimum.res").read_bytes()
    pe._identity(archive, buttons.RESOURCE_SHA256, "original button artwork archive")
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
    layout = frame.audit_surface(
        map_data, world, frame.load_native_frame((game / "DATA/GFX3.RES").read_bytes())
    )
    sprites, _ = buttons.load_sprites(archive)
    cells = buttons.compare_cells(map_data, 1920, 1080, sprites, stage=buttons.FRAMED_STAGE)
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
    native = raw("school-native")

    def school(name):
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

    mirror = school("school-physical")
    screen = school("school-primary")
    battle_ok=bool(battle_ok and gutter_nonzero==0 and lower_mismatches==0)
    mirror_ok=mirror["center_mismatches"]==0 and mirror["outside_nonzero"]==0
    screen_ok=screen["center_mismatches"]==0 and screen["outside_nonzero"]==0
    return dict(
        schema="clash95_complete_hd_tactical_natural_return_and_school_v1",
        stage=meta["stage"],
        candidate_sha256=meta["candidate_sha256"],
        parent_sha256=meta["parent_sha256"],
        probe_sha256=meta["probe_sha256"],
        commands_sha256=meta["commands_sha256"],
        proxy_sha256=meta["proxy_sha256"],
        save_sha256=meta["save_sha256"],
        resolution=meta["resolution"],
        indexed8=meta["indexed8"],
        battle_controls=controls,
        battle_edge_mismatches=edges,
        arena_columns=columns,
        arena_rows=7,
        gutter_nonzero=gutter_nonzero,
        below_field_nonzero=lower_nonzero,
        below_field_reference_mismatches=lower_mismatches,
        battle_primary_equals_framed_reference=(primary == previous),
        map_frame=layout["bands"],
        map_footer=layout["footer"],
        map_six_buttons=[c["exact_source_match"] for c in cells],
        repeated_map_primary_identical=(map_data == raw("map-return-primary")),
        school_mirror=mirror,
        school_primary=screen,
        admitted_route=meta["markers"],
        battle_pixels_pass=battle_ok,
        return_map_pixels_pass=map_ok,
        school_mirror_pixels_pass=mirror_ok,
        school_primary_pixels_pass=screen_ok,
        all_screens_pass=bool(battle_ok and map_ok and mirror_ok and screen_ok),
        input="debugger-selected native load, battle, retreat and castle school callbacks",
        cleanup=meta["cleanup"],
        manual_input_proof=False,
        visible_wrapper_proof=False,
        promotion_ready=False,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("session", "game", "framed-reference"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.session, args.game, args.framed_reference)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["all_screens_pass"] else 1)
