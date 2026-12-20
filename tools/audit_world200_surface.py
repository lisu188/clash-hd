#!/usr/bin/env python3
"""Read-only pixel audit of retained World200 indexed software surfaces."""

import argparse
import io
import json
from pathlib import Path

import action_bar_surface_audit as buttons
import capture_tear_check as tear
import frame_surface_audit as frame
from hd_layout_asset_composition import resource_member
import world200_surface as surface
from src.patcher.framed_viewport import FramedViewport

LAYOUT = FramedViewport(*surface.SIZE)
# The Complete HD army parent centers the 324x15 footer on its bottom band.
FOOTER = ((LAYOUT.width - 324) // 2, LAYOUT.height - 15)


def measure_south_strip(raw):
    """Compare the far view's extra 24 pixels to the last row's ground.

    This is diagnostic only. A unit, terrain overlay or tooltip may change
    the reference pixels, and unseen ground must retain the solid fog fill.
    """
    surface.check(len(raw) == surface.PIXELS, "Incomplete World200 frame")
    left = LAYOUT.terrain.left
    stop = LAYOUT.action_bar.left
    bottom = LAYOUT.terrain.bottom
    top = LAYOUT.terrain.top + 16 * 64

    def samples(offset):
        return b"".join(raw[y * LAYOUT.width + left:y * LAYOUT.width + stop]
                        for y in range(top + offset, bottom + offset + 1))

    strip = samples(0)
    return dict(rect=[left, top, stop - 1, bottom], pixels=len(strip),
                palette_indices=len(set(strip)), index_one_pixels=strip.count(1),
                differences_from_last_row=sum(a != b for a, b in zip(strip, samples(-64))))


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


def audit(run, test_tear):
    from PIL import Image

    run = surface.plain(run).resolve(strict=True)
    check = surface.check
    record = surface.plain(run / "result.json").read_bytes()
    result = json.loads(record)
    expected = result["candidate_sha256"]
    check(run.parent == surface.ROOT / expected[:12] and run == Path(result["run"])
          and result["stage"] == surface.STAGE and result["parent_sha256"] == surface.PARENT_SHA256
          and result["resolution"] == "1920x1080" and result["proxy_sha256"] == surface.PROXY_SHA,
          "Unexpected capture origin")
    image, meta, manifest_sha, ranges = surface.candidate(run.parent, expected)
    check(result["manifest_sha256"] == manifest_sha, "Candidate metadata changed")
    for path, digest in ((surface.EXE, expected), ("ddraw.dll", surface.PROXY_SHA),
                         ("session.cdb", result["command_sha256"]), ("session.log", result["log_sha256"])):
        surface.verify_file(run / path, digest)
    log = (run / "session.log").read_text(encoding="utf-8", errors="replace")
    check(result["loaded"] == surface.loaded_image(run, image, meta, ranges, log),
          "Initial loaded image differs")
    minimum = surface.plain(run / "DATA/minimum.res").read_bytes()
    sprites, _ = buttons.load_sprites(minimum)
    palette = resource_member(minimum, "MAP.PAL")[8:]
    borders = frame.load_native_frame(surface.plain(run / "DATA/GFX3.RES").read_bytes())
    views = surface.requested_views(result["pan"], result["turns"])
    captures = {}
    check(result.get("captures"), "No complete captures")
    for stem, receipt in result["captures"].items():
        check(stem in views or stem in tuple(name + "-primary" for name in views), "Unexpected view")
        png_file = surface.plain(run / (stem + ".png"))
        raw = surface.plain(run / (stem + ".indexed8")).read_bytes()
        png = png_file.read_bytes()
        check(surface.digest(raw) == receipt["indexed8_sha256"] and surface.digest(png) == receipt["png_sha256"]
              and Path(receipt["preview"]) == png_file and len(raw) == surface.PIXELS,
              f"Changed {stem} capture")
        with Image.open(io.BytesIO(png)) as preview:
            check(preview.format == "PNG" and preview.mode == "P" and preview.size == surface.SIZE
                  and preview.tobytes() == raw and bytes(preview.getpalette()) == palette
                  and "transparency" not in preview.info, f"Unbound {stem} preview")
        measured = inspect_pixels(raw, sprites, borders)
        if stem in ("far", "far-primary"):
            measured["south_strip_advisory"] = measure_south_strip(raw)
        if test_tear:
            colors = [tuple(palette[i:i+3]) for i in range(0, 768, 3)]
            rgb = tear.Image(*surface.SIZE, [colors[v] for v in raw])
            measured["tear_advisory"] = tear.analyze_frame(rgb, (0, 0, LAYOUT.width-1, LAYOUT.height-1))
        captures[stem] = dict(raw_sha256=surface.digest(raw), png_sha256=surface.digest(png), **measured)
    return dict(candidate_sha256=expected, stage=surface.STAGE, resolution=result["resolution"],
                run=str(run), receipt_sha256=surface.digest(record), hidden_route_passed=result["passed"],
                all_requested_views=set(views).issubset(captures), captures=captures,
                visible_composition_verified=False, manual_input_verified=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="Private World200 session directory")
    parser.add_argument("--tear", action="store_true", help="Include the advisory tear heuristic")
    args = parser.parse_args()
    result = audit(args.run, args.tear)
    print(json.dumps(result, indent=2))
    exact = all(c["all_six_cells_exact"] and c["frame_with_footer_exact"]
                for c in result["captures"].values())
    return 0 if exact and result["all_requested_views"] and result["hidden_route_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
