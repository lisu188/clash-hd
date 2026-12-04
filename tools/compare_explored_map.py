"""Compare retained retail and framed HD map captures at the same save and scroll position."""

import argparse
from collections import Counter
import json
from pathlib import Path

import hd_multires_map_art as art
from src.display_plan import latest_repair_stage, multires_repair_stage, multires_stage
from src.patcher import (
    hd_multires_candidate,
    hd_multires_minimap_bounds,
    hd_multires_modal_widgets_v2,
    hd_multires_repairs,
)


def require(value, message):
    if not value:
        raise ValueError(message)


def read_capture(directory, *, retail):
    q = art.qualification
    result = q.read_json(directory / "report.json")
    ident = result["identity"]
    profile, resolution, stage = (ident[key] for key in ("profile", "resolution", "stage"))
    require(
        result["passed"] is True
        and result["failures"] == []
        and result["initial_image_bytes_verified"] is True
        and result["cleanup"]["cleanup_verified"] is True
        and result["live_saves_unchanged"] is True
        and result["environment"] == "hidden_cdb_host",
        "expected a completed hidden map capture",
    )
    require(ident["base_sha256"] == hd_multires_candidate.ORIGINAL_SHA256, "unsupported original executable")
    if retail:
        require((profile, resolution, stage, ident["candidate_sha256"]) ==
                ("retail", "640x480", "unchanged-retail-reference", ident["base_sha256"]), "unsupported retail reference")
    else:
        require(profile in ("framed", "completehd", "modalwidgets") and resolution in hd_multires_candidate.RESOLUTIONS
                and stage in (multires_stage(profile), multires_repair_stage(profile), latest_repair_stage(profile)),
                "expected a supported framed HD map")
    width, height = map(int, resolution.split("x"))
    layout = art.FramedViewport(width, height)
    pixels = q.read_file(directory / "map.indexed8", width * height)
    palette = q.read_file(directory / "ddraw_surfdump_palette.bin", 1024)
    executable = q.read_file(directory / "clash95_hd.exe", 16 << 20)
    require(len(pixels) == width * height and q.sha(pixels) == result["frame_sha256"], "indexed frame differs")
    require(len(palette) == 1024 and q.sha(palette) == result["palette_sha256"], "palette differs")
    require(q.sha(executable) == ident["candidate_sha256"], "capture executable differs")
    slot = result["source_slot"]
    require(type(slot) is int and 0 <= slot <= 9, "invalid source slot")
    save_dir = directory / "assets" / "save"
    saves = [q.sha(q.read_file(save_dir / f"{slot}.{ext}", 16 << 20)) for ext in ("dat", "fac")]
    world, scroll = result["map"], result["scroll"]
    outline = art.minimap_outline(pixels, layout, world, scroll)
    require(outline["matched"], "minimap outline differs from the native geometry")
    return dict(identity=ident, layout=layout, pixels=pixels, palette=palette, executable=executable, saves=saves,
                world=world, scroll=scroll, outline=outline["rect"])


def compare(retail_dir, hd_dir):
    retail = read_capture(retail_dir, retail=True)
    hd = read_capture(hd_dir, retail=False)
    for key in ("saves", "world", "scroll", "palette"):
        require(retail[key] == hd[key], f"{key} differs between the two captures")
    ident = hd["identity"]
    profile, stage, resolution = (ident[key] for key in ("profile", "stage", "resolution"))
    latest = hd_multires_modal_widgets_v2 if profile == "modalwidgets" else hd_multires_minimap_bounds
    producers = {
        multires_stage(profile): hd_multires_candidate,
        multires_repair_stage(profile): hd_multires_repairs,
        latest_repair_stage(profile): latest,
    }
    image, metadata, probe = producers[stage].build_candidate(retail["executable"], resolution, profile=profile)
    require(image == hd["executable"] and metadata["recipe_revision"] == ident["recipe_revision"]
            and art.qualification.sha(probe.encode("ascii")) == ident["probe_sha256"], "HD recipe reconstruction differs")

    map_width, map_height = retail["world"]
    scroll_x, scroll_y = retail["scroll"]
    scale = 4 if map_width * map_height <= 2500 else 2
    box_width, box_height = map_width * scale + 14, map_height * scale + 14
    bounds = [capture["layout"].minimap_box(box_width, box_height) for capture in (retail, hd)]
    outlines = set()
    for capture, box in zip((retail, hd), bounds):
        for x, y in art.minimap.perimeter(capture["outline"]):
            outlines.add((x - box.left, y - box.top))
    narrow, wide = retail["layout"], hd["layout"]
    original, expanded = retail["pixels"], hd["pixels"]
    minimap_differences = 0
    original_box, expanded_box = bounds
    for y in range(box_height):
        retail_row = (original_box.top + y) * narrow.width + original_box.left
        hd_row = (expanded_box.top + y) * wide.width + expanded_box.left
        for x in range(box_width):
            if (x, y) not in outlines:
                minimap_differences += original[retail_row + x] != expanded[hd_row + x]

    compared, differences = 0, Counter()
    terrain = narrow.terrain
    masks = [*bounds, narrow.action_bar, wide.action_bar]
    stop_y = min(terrain.bottom + 1, terrain.top + (map_height - scroll_y) * 64)
    stop_x = min(terrain.right + 1, terrain.left + (map_width - scroll_x) * 64)
    for y in range(terrain.top, stop_y):
        bands = [box for box in masks if box.top <= y <= box.bottom]
        for x in range(terrain.left, stop_x):
            if any(box.left <= x <= box.right for box in bands):
                continue
            compared += 1
            if original[y * narrow.width + x] != expanded[y * wide.width + x]:
                cell = (scroll_x + (x - terrain.left) // 64, scroll_y + (y - terrain.top) // 64)
                differences[cell] += 1
    require(compared > 0, "captures have no shared terrain")
    return {
        "retail_sha256": retail["identity"]["candidate_sha256"],
        "hd_sha256": ident["candidate_sha256"],
        "resolution": resolution,
        "stage": stage,
        "map_size": retail["world"],
        "scroll": retail["scroll"],
        "terrain_compared": compared,
        "terrain_differences": sum(differences.values()),
        "differing_cells": [
            {"world": list(cell), "different_pixels": count} for cell, count in sorted(differences.items())
        ],
        "minimap_compared": box_width * box_height - len(outlines),
        "minimap_differences": minimap_differences,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("retail_capture", type=Path)
    parser.add_argument("hd_capture", type=Path)
    args = parser.parse_args()
    result = compare(args.retail_capture, args.hd_capture)
    print(json.dumps(result, indent=2))
    return int(bool(result["terrain_differences"] or result["minimap_differences"]))


if __name__ == "__main__":
    raise SystemExit(main())
