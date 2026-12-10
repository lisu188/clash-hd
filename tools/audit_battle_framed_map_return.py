"""Compare a forced tactical return with same-save Classic and the native Framed art."""

import argparse
import json
import re
from pathlib import Path

import action_bar_surface_audit as buttons
import audit_battle_edge_controls_pixels as battle_buttons
import check_battle_edge_input_hidden as route
import frame_surface_audit as frame
from hd_layout_asset_composition import decode_sprite, resource_member, sprite_pixels
from src.patcher import battle_hd_framed as recipe
from src.patcher.hd_multires_minimap_relocation import PARENT_SHA256
from src.patcher.framed_viewport import FramedViewport


def read_session(directory, digest, key):
    meta = json.loads((directory / "result.json").read_text())
    if (
        meta["candidate_sha256"] != digest
        or meta["resolution"] != "1280x720"
        or meta["proxy_sha256"] != route.PROXY_SHA
        or meta["save_sha256"] != route.SAVE_SHA
        or meta.get("passed") is False
    ):
        raise ValueError("foreign, incomplete or unsupported session")
    raw = (directory / (key + ".indexed8")).read_bytes()
    if len(raw) != 1280 * 720 or buttons.digest(raw) != meta["indexed8"][key]:
        raise ValueError("primary surface capture differs")
    return raw


def audit(old_map, old_return, session, assets, *, layout_only=False):
    digest = recipe.LAYOUT_SHA256 if layout_only else recipe.CANDIDATE_SHA256
    before = read_session(old_map, PARENT_SHA256["classic/1280x720"], "redraw-primary")
    previous = read_session(old_return, recipe.PARENT_SHA256, "map-return-primary")
    current = read_session(session, digest, "map-return-primary")
    e0 = read_session(session, digest, "map-return")
    battle = read_session(session, digest, "battle-primary")
    runtime = json.loads((session / "result.json").read_text())
    if (
        runtime["stage"] != recipe.STAGE
        or runtime["passed"] is not True
        or runtime["commands_sha256"] != route.sha(session / "session.cdb")
        or digest != route.sha(session / "clash95-battle.exe")
    ):
        raise ValueError("retained candidate, session or command identity differs")
    old_battle = read_session(old_return, recipe.PARENT_SHA256, "battle-primary")
    archive = (assets / "DATA/minimum.res").read_bytes()
    actual_frame = frame.load_native_frame((assets / "DATA/GFX3.RES").read_bytes())
    sprites, art_hash = buttons.load_sprites(archive)
    layout = FramedViewport(1280, 720)

    def regions(raw):
        border = frame.audit_surface(raw, layout, actual_frame)
        cells = buttons.compare_cells(raw, 1280, 720, sprites, stage=recipe.STAGE)
        return dict(
            structural_border_exact=border["structural_border_exact"],
            bands=border["bands"],
            footer=border["footer"],
            exact_cells=sum(c["exact_source_match"] for c in cells),
            cells=[
                dict(
                    anchor=c["anchor"],
                    exact=c["exact_source_match"],
                    sprite=c["closest_source_variant"]["sprite"],
                    mismatches=c["closest_source_variant"]["mismatched_pixels"],
                )
                for c in cells
            ],
        )

    cursor = None
    natural = None
    if not layout_only:
        log = route.host._read_log(session / "battle.log")
        observed = re.findall(
            r"^BATTLE_FRAMED_CURSOR sprite=(\d+) xy=\((-?\d+),(-?\d+)\) visible=1$", log, re.M
        )
        if len(observed) != 1:
            raise ValueError("exactly one native cursor observation required")
        index, x, y = map(int, observed[0])
        mouse = resource_member(archive, "MOUSE.S32")
        sprite = decode_sprite(mouse, index)
        if not (0 <= x <= 1280 - sprite.width and 0 <= y <= 720 - sprite.height):
            raise ValueError("observed cursor does not fit physical surface")
        overlay = sprite_pixels(sprite, x, y)
        expected = frame.expected_frame_pixels(actual_frame, layout)
        background_delta = {xy for xy, value in expected.items() if current[xy[1] * 1280 + xy[0]] != value}
        cursor = dict(
            sprite=index,
            origin=[x, y],
            size=[sprite.width, sprite.height],
            mouse_art_sha256=buttons.digest(mouse),
            opaque_pixels=len(overlay),
            matching_opaque_pixels=sum(current[cy * 1280 + cx] == value for (cx, cy), value in overlay.items()),
            raw_frame_mismatches=len(background_delta),
            frame_mismatches_outside_cursor=len(background_delta - overlay.keys()),
            composited_frame_mismatches=sum(
                current[cy * 1280 + cx] != overlay.get((cx, cy), value) for (cx, cy), value in expected.items()
            ),
        )
        natural = regions(read_session(session, digest, "map-return-natural-primary"))
    differences = [divmod(i, 1280) for i, (a, b) in enumerate(zip(before, previous)) if a != b]
    return dict(
        schema="clash95_tactical_framed_return_audit_v1",
        stage=recipe.STAGE,
        resolution="1280x720",
        candidate_sha256=digest,
        diagnostic_build="Framed map layout before the native result epilogue repaint" if layout_only else None,
        native_return_recomposition_published=runtime.get("recomposition_published", False),
        lifecycle_markers=runtime["markers"],
        commands_sha256=runtime["commands_sha256"],
        log_sha256=route.sha(session / "battle.log"),
        save_sha256=route.SAVE_SHA,
        proxy_sha256=route.PROXY_SHA,
        ordinary_classic_vs_previous_tactical_return=dict(
            changed_pixels=len(differences),
            changes_in_right_half=sum(x >= 640 for y, x in differences),
            changes_below_legacy_rows=sum(y >= 480 for y, x in differences),
        ),
        primary=regions(current),
        software=regions(e0),
        primary_before_forced_map_update=natural,
        observed_cursor=cursor,
        action_art_sha256=art_hash,
        frame_art_sha256=actual_frame.member_sha256,
        battle=battle_buttons.audit(battle, archive),
        battle_primary_identical_to_previous=(battle == old_battle),
        sha256={
            k: buttons.digest(v)
            for k, v in (
                ("ordinary_classic", before),
                ("previous_tactical_return", previous),
                ("new_tactical_return_primary", current),
                ("new_tactical_return_software", e0),
                ("new_battle_primary", battle),
            )
        },
        runtime_scope="Forced native battle entry, retreat, results, then forced native map redraw on the private save.",
        manual_input_proof=False,
        visible_wrapper_proof=False,
        promotion_ready=False,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--layout-only", action="store_true", help="inspect the retained first diagnostic image"
    )
    for name in ("classic", "previous", "session", "assets"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    result = audit(args.classic, args.previous, args.session, args.assets, layout_only=args.layout_only)
    print(json.dumps(result, indent=2))
    return (
        0
        if all(
            (
                result["software"]["structural_border_exact"],
                result["observed_cursor"]
                and result["observed_cursor"]["composited_frame_mismatches"] == 0
                and result["observed_cursor"]["matching_opaque_pixels"]
                == result["observed_cursor"]["opaque_pixels"],
                result["primary"]["footer"]["exact"],
                result["primary"]["exact_cells"] == 6,
                result["battle"]["lower_five_exact"],
                result["native_return_recomposition_published"],
            )
        )
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
