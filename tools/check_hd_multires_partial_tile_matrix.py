#!/usr/bin/env python3
"""Verify moved minimap operands and compare clipped terrain on freshly issued repair images.

The original executable, retained v1 index and terrain resource are local inputs.
No Windows game is run. Only compact numeric evidence is emitted to stdout.
"""
from __future__ import annotations

import argparse
import gc
import json
from pathlib import Path
import sys

import check_hd_multires_partial_tile_pixels as pixels
from src.patcher import hd_multires_repairs as repairs
from test_hd_multires_minimap_relocation import MinimapRelocationTests
from test_pe_extension import independent_image, rebase


def check_cell(profile, resolution, original, index, texture):
    cell = f"{profile}/{resolution}"
    image, metadata, probe = repairs.build_candidate(original, resolution, profile=profile)
    inherited = metadata["predecessor"]
    old = pixels.qualification.read_file(index / cell / "candidate.exe", 4 * 1024 * 1024)
    sha = pixels.qualification.sha
    pixels.require(metadata["recipe_revision"] == repairs.REVISION and
                   pixels.repair.PARENT_SHA256[cell] == sha(old) == inherited["candidate_sha256"] ==
                   metadata["predecessor_candidate_sha256"] and sha(image) == metadata["candidate_sha256"] and
                   sha(probe.encode()) == metadata["probe_sha256"], "candidate identity differs")
    memory, _, fixups, _ = independent_image(image)
    native = MinimapRelocationTests()
    bases = []
    for delta in (0, 0x30000):
        native.check_minimap_native_return(rebase(memory, fixups, delta), delta)
        bases.append(0x400000+delta)
    shapes, before, after = [], [], []
    if profile != "classic":
        layout = pixels.framed_layout(inherited)
        for col, row in pixels.shape_examples(layout):
            rect = layout.cell_rect(col, row)
            cropped = b"".join(texture.pixels[y*64:y*64+rect.width] for y in range(rect.height))
            pixels.require(len(set(cropped)) > 1, "terrain crop must distinguish source pixels")
            shapes.append(dict(width=rect.width, height=rect.height, indices=len(set(cropped))))
        before = pixels.run_cpu(old, inherited, layout, texture)
        after = pixels.run_cpu(image, metadata, layout, texture)
    return dict(cell=cell, parent_sha256=sha(old), candidate_sha256=sha(image),
                source_closure_sha256=sha(pixels.qualification.canonical(metadata["source_hashes"])),
                minimap_passed_bases=bases,
                clipped_shapes=shapes, predecessor=pixels.summarize(before), repairs=pixels.summarize(after),
                passed=all(row["passed"] for row in after))


def compact(rows):
    """Keep candidate hashes and measured counts; retain individual failures if any."""
    inventory, shapes, failures, sources = {}, {}, {}, {}
    totals = {}
    minimaps = 0
    for row in rows:
        profile, resolution = row["cell"].split("/")
        known = inventory.setdefault(profile, {})
        pixels.require(resolution not in known, "duplicate CPU cell")
        known[resolution] = row["candidate_sha256"]
        sources.setdefault(profile, row["source_closure_sha256"])
        pixels.require(sources[profile] == row["source_closure_sha256"], "producer sources changed within profile")
        minimaps += len(row["minimap_passed_bases"])
        if profile != "classic":
            shapes.setdefault(resolution, row["clipped_shapes"])
            pixels.require(shapes[resolution] == row["clipped_shapes"], "framed-family geometry differs")
        for variant in ("predecessor", "repairs"):
            for base in row[variant]:
                counters = totals.setdefault(variant, {}).setdefault(hex(base["image_base"]),
                    dict(cases=0, fog=0, outside=0, terrain=0, failures_at={}))
                counters["cases"] += base["cases"]
                for case, n in base["passed_by_case"].items():
                    counters[case] += n
                if base["failure_pcs"]:
                    signature = ",".join(hex(pc) for pc in base["failure_pcs"])
                    failed = base["cases"] - sum(base["passed_by_case"].values())
                    counters["failures_at"][signature] = counters["failures_at"].get(signature, 0) + failed
        if not row["passed"]:
            failures[row["cell"]] = row["repairs"]
    return dict(schema="hd_multires_repairs_partial_tile_cpu_summary_v1", revision=repairs.REVISION,
        original_sha256=repairs.ORIGINAL_SHA256, normal_sha256=pixels.NORMAL_SHA,
        terrain=dict(member="GFX/BACKGR3.S32", sha256=pixels.TERRAIN_SHA, index=0, dimensions=[64, 64]),
        minimap=dict(native_calls_passed=minimaps, image_bases=["0x400000", "0x430000"],
                    checks=["all three relocated data reads", "native return", "ESP", "ESI", "EBP"]),
        partial_cell=dict(shapes_by_resolution=shapes, totals=totals, repair_failures=failures),
        candidates=inventory, source_closure_sha256=sources,
        command="python -B tools/check_hd_multires_partial_tile_matrix.py --original <clash95.exe> "
                "--terrain-resource <normal.res> --index-root <v1-index-root> --compact",
        predecessor_inventory="reports/hd-multires-standalone-restart-20261103.json",
        limits="Classic contributes minimap calls only. Framed-family cells contribute one controlled call "
               "per nonempty partial shape, mode and base. Cases exercise fog fill, outside-world clear and "
               "a native textured Tile against an independently decoded opaque retail sprite. The fixture "
               "sets a 100x100 visibility/occupancy map for in-world calls, disables the minimap and models "
               "the sprite descriptor and temporary allocator. The neighboring framebuffer remains sentinel-filled.",
        game_executed=False, geometry_lane_accepted=False, promotion_ready=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", required=True, type=Path)
    parser.add_argument("--terrain-resource", required=True, type=Path)
    parser.add_argument("--index-root", required=True, type=Path)
    parser.add_argument("--profile", choices=repairs.PROFILES, action="append")
    parser.add_argument("--compact", action="store_true", help="emit aggregate counts and candidate hashes")
    args = parser.parse_args(argv)
    profiles = list(dict.fromkeys(args.profile or repairs.PROFILES))
    try:
        original = pixels.qualification.read_file(args.original, 4 * 1024 * 1024)
        pixels.require(pixels.qualification.sha(original) == repairs.ORIGINAL_SHA256, "unsupported original executable")
        texture = pixels.read_texture(args.terrain_resource)
        rows = []
        for profile in profiles:
            for resolution in repairs.RESOLUTIONS:
                row = check_cell(profile, resolution, original, args.index_root, texture)
                print(f"{row['cell']} minimap={len(row['minimap_passed_bases'])} shapes={len(row['clipped_shapes'])} "
                      f"passed={row['passed']}", file=sys.stderr, flush=True)
                rows.append(row)
                gc.collect()
        data = dict(schema="hd_multires_repairs_partial_tile_cpu_v1", revision=repairs.REVISION,
              original_sha256=repairs.ORIGINAL_SHA256, normal_sha256=pixels.NORMAL_SHA,
              terrain_member_sha256=pixels.TERRAIN_SHA, terrain_resource="GFX/BACKGR3.S32", sprite_index=0,
              cells=rows, game_executed=False, geometry_lane_accepted=False)
        print(json.dumps(compact(rows) if args.compact else data, indent=2))
        return int(not all(row["passed"] for row in rows))
    except (AssertionError, KeyError, TypeError, ImportError, OSError, ValueError) as err:
        print(f"Partial-cell matrix failed: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
