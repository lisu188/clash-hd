#!/usr/bin/env python3
"""Check castle screen placement against a native reference, or run the legacy 800x600 heuristic."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from capture_geometry import Image, read_png


def region_stats(
    image: Image,
    rect: tuple[int, int, int, int],
    threshold: int,
) -> dict[str, Any]:
    left, top, right, bottom = rect
    clipped = (
        max(0, left),
        max(0, top),
        min(image.width - 1, right),
        min(image.height - 1, bottom),
    )
    total = 0
    nonblack = 0
    xs: list[int] = []
    ys: list[int] = []
    if clipped[0] > clipped[2] or clipped[1] > clipped[3]:
        return {
            "rect": list(rect),
            "clipped_rect": list(clipped),
            "pixels": 0,
            "nonblack_pixels": 0,
            "nonblack_percent": 0.0,
            "nonblack_bounds": None,
        }
    left, top, right, bottom = clipped
    for y in range(top, bottom + 1):
        for x in range(left, right + 1):
            total += 1
            if max(image.rgb_at(x, y)) > threshold:
                nonblack += 1
                xs.append(x)
                ys.append(y)
    bounds = None
    if xs and ys:
        bounds = {
            "x": min(xs),
            "y": min(ys),
            "right": max(xs),
            "bottom": max(ys),
            "width": max(xs) - min(xs) + 1,
            "height": max(ys) - min(ys) + 1,
        }
    return {
        "rect": list(rect),
        "clipped_rect": list(clipped),
        "pixels": total,
        "nonblack_pixels": nonblack,
        "nonblack_percent": round(nonblack * 100.0 / max(1, total), 3),
        "nonblack_bounds": bounds,
    }


def analyze(path: Path, threshold: int, max_echo_percent: float) -> dict[str, Any]:
    image = read_png(path)
    regions = {
        "full": region_stats(image, (0, 0, image.width - 1, image.height - 1), threshold),
        "centered_640x480": region_stats(image, (80, 60, 719, 539), threshold),
        "native_top_left_640x480": region_stats(image, (0, 0, 639, 479), threshold),
        "top_left_margin_80x60": region_stats(image, (0, 0, 79, 59), threshold),
        "left_margin_80x480": region_stats(image, (0, 60, 79, 539), threshold),
        "top_margin_640x60": region_stats(image, (80, 0, 719, 59), threshold),
    }
    centered = regions["centered_640x480"]["nonblack_percent"]
    top_left = regions["top_left_margin_80x60"]["nonblack_percent"]
    left = regions["left_margin_80x480"]["nonblack_percent"]
    top = regions["top_margin_640x60"]["nonblack_percent"]
    margin_max = max(top_left, left, top)
    gate = {
        "passed": image.width == 800
        and image.height == 600
        and centered >= 10.0
        and centered >= margin_max + 15.0
        and margin_max <= max_echo_percent,
        "checks": {
            "image_size_800x600": [image.width, image.height] == [800, 600],
            "centered_region_has_content": centered >= 10.0,
            "centered_region_dominates_margins": centered >= margin_max + 15.0,
            "native_origin_echo_absent": margin_max <= max_echo_percent,
        },
        "centered_nonblack_percent": centered,
        "max_margin_nonblack_percent": margin_max,
        "max_allowed_echo_percent": max_echo_percent,
    }
    return {
        "path": str(path),
        "image": {"width": image.width, "height": image.height},
        "threshold": threshold,
        "regions": regions,
        "gate": gate,
    }


def compare_native_screen(path: Path, native_path: Path, resolution: str, *, rgb_only: bool = False) -> dict[str, Any]:
    """Compare the centered native canvas and its four margins at one matrix preset.

    The native reference and physical frame must come from the same screen and
    phase. Their provenance belongs to the caller. A primary-only overlay is
    outside the private native-canvas mirror contract.
    """
    from PIL import Image as PngImage, ImageChops
    from resolution_release_matrix import PRESETS

    if resolution not in PRESETS:
        raise ValueError(f"unknown matrix resolution {resolution!r}")
    width, height = map(int, resolution.split("x"))
    left, top = (width - 640) // 2, (height - 480) // 2
    right, bottom = left + 640, top + 480

    def read_frame(source: Path, size: tuple[int, int]):
        with PngImage.open(source, formats=("PNG",)) as png:
            if png.size != size or png.n_frames != 1:
                raise ValueError(f"{source} must contain one PNG frame of size {size[0]}x{size[1]}")
            if png.mode not in ("L", "P", "RGB", "RGBA"):
                raise ValueError(f"{source} must have 8-bit grayscale, palette or RGB samples")
            if "transparency" in png.info or png.mode == "RGBA":
                if png.convert("RGBA").getchannel("A").getextrema() != (255, 255):
                    raise ValueError(f"{source} contains transparent pixels")
            return png.copy() if png.mode == "P" and not rgb_only else png.convert("RGB")

    def nonzero_pixels(frame) -> int:
        if frame.mode == "RGB":
            # A channel count would count a white mismatch three times.
            red, green, blue = frame.split()
            frame = ImageChops.lighter(ImageChops.lighter(red, green), blue)
        return frame.width * frame.height - frame.histogram()[0]

    physical = read_frame(path, (width, height))
    native = read_frame(native_path, (640, 480))
    if physical.mode != native.mode:
        raise ValueError("use an indexed pair with matching palettes or two RGB/grayscale frames")
    varied = any(low != high for low, high in native.convert("RGB").getextrema())
    indexed = physical.mode == "P"
    if indexed:
        palette = native.getpalette("RGB")
        if not palette or physical.getpalette("RGB") != palette:
            raise ValueError("native and physical PNG palettes differ")
        # Preserve the actual indices, including those sharing a palette color.
        # Converting P to L computes brightness and loses index identity.
        physical = PngImage.frombytes("L", physical.size, physical.tobytes())
        native = PngImage.frombytes("L", native.size, native.tobytes())
    center = (left, top, right, bottom)
    mismatches = nonzero_pixels(ImageChops.difference(physical.crop(center), native))
    # These four nonoverlapping strips include every corner and every exterior pixel.
    margins = {
        "top": (0, 0, width, top), "bottom": (0, bottom, width, height),
        "left": (0, top, left, bottom), "right": (right, top, width, bottom),
    }
    margin_counts = {name: nonzero_pixels(physical.crop(box)) for name, box in margins.items()}
    checks = {
        "native_reference_has_variation": varied,
        "center_matches_native_reference": mismatches == 0,
        "surround_matches_background": not any(margin_counts.values()),
    }
    return {
        "path": str(path), "native_reference": str(native_path), "resolution": resolution,
        "image": {"width": width, "height": height}, "center_rect_exclusive": list(center),
        "pixel_comparison": "palette_indices" if indexed else "decoded_rgb",
        "expected_margin_rgb": palette[:3] if indexed else [0, 0, 0],
        "expected_margin_index": 0 if indexed else None,
        "center_pixel_mismatches": mismatches, "margin_pixel_mismatches": margin_counts,
        "gate": {"passed": all(checks.values()), "checks": checks},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("png", type=Path)
    parser.add_argument("--threshold", type=int, help="legacy nonblack threshold (default 12)")
    parser.add_argument("--max-echo-percent", type=float, help="legacy margin allowance (default 5)")
    parser.add_argument("--resolution", help="expected matrix preset for an exact native-reference comparison")
    parser.add_argument("--native-reference", type=Path, help="matching opaque 640x480 native canvas PNG")
    parser.add_argument("--rgb-only", action="store_true", help="compare decoded RGB and require literal black margins")
    parser.add_argument("--write-json", type=Path)
    parser.add_argument("--require-centered", action="store_true")
    args = parser.parse_args()

    if (args.native_reference is None) != (args.resolution is None):
        parser.error("--native-reference and --resolution must be supplied together")
    if args.rgb_only and not args.native_reference:
        parser.error("--rgb-only requires --native-reference and --resolution")
    if args.native_reference:
        if args.threshold is not None or args.max_echo_percent is not None:
            parser.error("thresholds apply only to the legacy 800x600 heuristic")
        try:
            report = compare_native_screen(args.png, args.native_reference, args.resolution, rgb_only=args.rgb_only)
        except (ValueError, OSError, ImportError) as error:
            parser.exit(2, f"cannot compare native screen: {error}\n")
    else:
        report = analyze(args.png, args.threshold if args.threshold is not None else 12,
                         args.max_echo_percent if args.max_echo_percent is not None else 5.0)
    if args.write_json:
        args.write_json.parent.mkdir(parents=True, exist_ok=True)
        args.write_json.write_text(json.dumps(report, indent=2), encoding="ascii")

    gate = report["gate"]
    verdict = "PASS" if gate["passed"] else "FAIL"
    if args.native_reference:
        print(f"centered_gate={verdict} image={args.resolution} "
              f"center_pixel_mismatches={report['center_pixel_mismatches']} "
              f"margin_pixel_mismatches={sum(report['margin_pixel_mismatches'].values())}")
    else:
        print(f"centered_gate={verdict} image={report['image']['width']}x{report['image']['height']} "
              f"centered_nonblack={gate['centered_nonblack_percent']}% "
              f"max_margin_nonblack={gate['max_margin_nonblack_percent']}%")
    for name, value in gate["checks"].items():
        print(f"- {name}: {value}")

    if args.require_centered and not gate["passed"]:
        print("required centered castle UI gate failed", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
