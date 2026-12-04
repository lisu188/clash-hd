"""Recheck indexed map artwork in the 32 retained successor map-idle captures."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

import action_bar_surface_audit as buttons
import frame_surface_audit as borders
import hd_multires_qualification as qualification
import minimap_viewport_audit as minimap
from src.patcher import hd_multires_candidate as recipe
from src.patcher.framed_viewport import FramedViewport


INVENTORY = qualification.ROOT / "reports/hd-multires-hidden-map-20261103.json"


def minimap_outline(raw, layout, world, scroll):
    """Measure the predicted outline in the pixels. No native draw callback is observed."""
    mw, mh = world
    scale = 4 if mw * mh <= 2500 else 2
    bw, bh = mw * scale + 14, mh * scale + 14
    geometry = minimap.expected_outline(layout.width, layout.height, scale=scale,
        world=world, scroll=scroll, minimap_origin=(layout.width - 32 - bw, 16), minimap_size=(bw, bh))
    left, top, right, bottom = geometry["rect"]
    pixels = minimap.perimeter(geometry["rect"])
    mismatches = sum(raw[y * layout.width + x] != minimap.COLOR for x, y in pixels)
    # A solid block in the outline color also has a matching perimeter. Check
    # for contrast on both sides of each straight edge, excluding the corners.
    def contrasted(points):
        return any(raw[y * layout.width + x] != minimap.COLOR for x, y in points)

    edges = [contrasted((x, y) for x in range(left + 1, right))
             for y in (top - 1, top + 1, bottom - 1, bottom + 1)]
    edges.extend(contrasted((x, y) for y in range(top + 1, bottom))
                 for x in (left - 1, left + 1, right - 1, right + 1))
    return dict(rect=geometry["rect"], pixels=len(pixels), mismatches=mismatches,
                distinguishable_edges=all(edges), matched=mismatches == 0 and all(edges))


def audit_run(root, row, artwork, sprites):
    cell = row["cell_id"]
    if cell not in qualification.SELECTED_IDS or not re.fullmatch(r"session-\d{8}-\d{6}-[0-9a-f]{8}", row["session"]):
        raise ValueError("unrecognized successor cell or run directory")
    profile, resolution = cell.split("/")
    width, height = map(int, resolution.split("x"))
    directory = root / row["session"]
    session = qualification.read_json(directory / "session-report.json")
    identity = session["identity"]
    if (session["schema"] != "hd_multires_hidden_session_v1" or session["environment"] != "hidden_cdb_host"
            or session["route"] != "map-idle" or session["input_or_callback_forced"] is not True
            or session["map_route_completed"] is not True or identity["cell_id"] != cell
            or identity["profile"] != profile or identity["resolution"] != resolution
            or identity["stage"] != recipe.stage(profile) or identity["recipe_revision"] != recipe.REVISION
            or identity["candidate_sha256"] != row["candidate_sha256"] or identity["probe_sha256"] != row["probe_sha256"]):
        raise ValueError("retained session differs from the inventoried map route or candidate")
    for name, field, limit in (("clash95_hd_session.exe", "candidate_sha256", 16 << 20),
                               ("candidate.cdb", "probe_sha256", 64 << 20)):
        if qualification.sha(qualification.read_file(directory / name, limit)) != row[field]:
            raise ValueError(f"{name} differs from the inventoried {field}")
    recorded = row["frames"][-1]
    captured = session["frames"][-1]
    if (not re.fullmatch(r"map-frame-\d{4}\.indexed8", captured["path"])
            or captured["sha256"] != recorded["sha256"] or captured["bytes"] != width * height
            or recorded["bytes"] != width * height or (captured["width"], captured["height"]) != (width, height)):
        raise ValueError("final frame reference differs from the inventoried surface")
    raw = qualification.read_file(directory / captured["path"], width * height)
    if len(raw) != width * height or qualification.sha(raw) != recorded["sha256"]:
        raise ValueError("final frame bytes differ from the inventoried surface")

    cells = buttons.compare_cells(raw, width, height, sprites, stage=identity["stage"])
    result = dict(cell_id=cell, session=row["session"], candidate_sha256=row["candidate_sha256"],
                  frame_sha256=recorded["sha256"], six_cells=[c["exact_source_match"] for c in cells])
    if profile == "classic":
        native = buttons.compare_cells(raw, width, height, sprites, legacy=True)
        result["six_cells_at_native_anchor"] = [c["exact_source_match"] for c in native]
        return result
    layout = FramedViewport(width, height)
    frame = borders.audit_surface(raw, layout, artwork)
    result["edge_mismatches"] = {band["name"]: band["mismatches"] for band in frame["bands"]}
    result["footer_mismatches"] = frame["footer"]["checked_pixels"] - frame["footer"]["exact_matches"]
    world, scroll = row["map_entry"]["map"], row["map_entry"]["scroll"]
    if (session["map_entry"]["map"] != world or session["map_entry"]["scroll"] != scroll
            or session["soak_route"]["final_scroll"] != scroll or session["soak_route"]["pan_events"] != 0):
        raise ValueError("map-idle world or final scroll differs from the inventory")
    result["minimap_outline"] = minimap_outline(raw, layout, world, scroll)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-root", type=Path, required=True)
    parser.add_argument("--game-data", type=Path, required=True)
    parser.add_argument("--cell", choices=qualification.SELECTED_IDS, action="append")
    parser.add_argument("--write-json", type=Path)
    args = parser.parse_args(argv)
    inventory = qualification.read_json(INVENTORY)
    rows = {r["cell_id"]: r for r in inventory["runs"]}
    if len(inventory["runs"]) != len(rows) or set(rows) != set(qualification.SELECTED_IDS):
        raise ValueError("the tracked map inventory must cover all 32 distinct successor cells")
    frame = borders.load_native_frame(qualification.read_file(args.game_data / "GFX3.RES", 8 << 20))
    sprites, button_member_sha = buttons.load_sprites(qualification.read_file(args.game_data / "minimum.res", 32 << 20))
    results = [audit_run(args.session_root, rows[cell], frame, sprites)
               for cell in dict.fromkeys(args.cell or rows)]
    framed = [r for r in results if "edge_mismatches" in r]
    summary = dict(audited=len(results), four_sided_profiles=len(framed),
                   exact_four_edges=sum(not any(r["edge_mismatches"].values()) for r in framed),
                   exact_footer=sum(r["footer_mismatches"] == 0 for r in framed),
                   exact_six_buttons=sum(all(r["six_cells"]) for r in results),
                   matched_minimap_outlines=sum(r["minimap_outline"]["matched"] for r in framed))
    report = dict(schema="hd_multires_retained_map_art_v1", inventory_sha256=qualification.sha(INVENTORY.read_bytes()),
                  frame_member_sha256=frame.member_sha256, buttons_member_sha256=button_member_sha,
                  scope="Final indexed software surface from each selected retained map-idle run. "
                        "The perimeter comparison observes pixels, without observing the native minimap draw call.",
                  geometry_lane_accepted=False, visible_composition_verified=False, manual_input_verified=False,
                  summary=summary, cells=results)
    if args.write_json:
        with args.write_json.open("x", encoding="utf-8", newline="\n") as out:
            json.dump(report, out, indent=2)
            out.write("\n")
    print(json.dumps(report if not args.write_json else summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
