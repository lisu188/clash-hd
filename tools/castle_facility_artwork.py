#!/usr/bin/env python3
"""Compare a native castle facility canvas with its original indexed background and sprites."""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
from itertools import groupby
from pathlib import Path

import numpy as np

from frame_image import crop, difference_bounds

from hd_layout_asset_composition import Sprite, decode_sprite
from modal_primary_surface_audit import MAXIMUM_SHA256, resource_member
from src.patcher import pe_extension


BACKGROUNDS = dict(hospital="DW_20", school="DW_20", workshop="DW_20", smith="DW_20", peasants="DW_15")
CONTROL_TABLES = dict(hospital=0x515B90, school=0x515A90, workshop=0x515C10, smith=0x515B10, peasants=0x514840)
ORIGINAL_SHA256 = "500055d77d03d514e8d3168506bd10f67cd8569bcc450604ff8192f46cdaf3ae"


def button_descriptors(original: bytes, facility: str) -> list[dict]:
    if hashlib.sha256(original).hexdigest() != ORIGINAL_SHA256 or facility not in CONTROL_TABLES:
        raise ValueError("supported original executable and known facility required")
    pe = pe_extension.inspect_pe(original)
    rva = CONTROL_TABLES[facility] - pe.image_base
    result = []
    for i in range(11):
        offset = pe.file_offset(rva + i * 53, 32)
        x, y, active, resource, first, second, _, draw = struct.unpack_from("<8i", original, offset)
        if x == -1:
            return result
        if not (0 <= x < 640 and 0 <= y < 480 and active == 1 and resource > 0
                and first >= 0 and second >= 0 and draw in (0x419770, 0x419780)):
            raise ValueError("unexpected castle facility control descriptor")
        result.append(dict(origin=[x, y], sprite_indices=[first, second]))
    raise ValueError("castle facility control descriptor table has no sentinel")


def control_pixels(raw: bytes, width: int, height: int, origin: tuple[int, int],
                   controls: list[dict], sprites: dict[int, Sprite]) -> list[dict]:
    if len(raw) != width * height:
        raise ValueError("invalid indexed surface")
    results = []
    for control in controls:
        native_x, native_y = control["origin"]
        x, y = native_x + origin[0], native_y + origin[1]
        variants = []
        for index in control["sprite_indices"]:
            sprite = sprites[index]
            if x < 0 or y < 0 or x + sprite.width > width or y + sprite.height > height:
                raise ValueError("castle control lies outside the supplied surface")
            opaque = differences = 0
            for i, pixel in enumerate(sprite.pixels):
                if pixel is not None:
                    dy, dx = divmod(i, sprite.width)
                    differences += raw[(y + dy) * width + x + dx] != pixel
                    opaque += 1
            variants.append(dict(index=index, mismatches=differences, opaque_indices=opaque))
        results.append(dict(origin=[x, y], closest=min(variants, key=lambda variant: variant["mismatches"])))
    return results


def sprite_matches(raw: bytes, width: int, height: int, sprite: Sprite) -> list[dict]:
    """Find all exact in-bounds placements, comparing every opaque pixel and skipping transparent runs."""
    if min(width, height, sprite.width, sprite.height) <= 0 or len(raw) != width * height:
        raise ValueError("invalid indexed surface dimensions")
    if len(sprite.pixels) != sprite.width * sprite.height:
        raise ValueError("sprite dimensions differ from its pixel data")
    segments = []
    for y in range(sprite.height):
        x = 0
        row = sprite.pixels[y * sprite.width:(y + 1) * sprite.width]
        for opaque, group in groupby(row, key=lambda pixel: pixel is not None):
            run = tuple(group)
            if opaque:
                segments.append((bytes(run), x, y))
            x += len(run)
    if not segments:
        return []
    # Find candidate origins using a varied source run. Literal runs on every
    # other row, including those separated by transparency, must still agree.
    needle, dx, dy = max(segments, key=lambda item: (len(set(item[0])), len(item[0])))
    opaque_indices = sum(len(run) for run, _, _ in segments)
    start = 0
    matches = []
    while True:
        position = raw.find(needle, start)
        if position < 0:
            return matches
        start = position + 1
        y, x = divmod(position, width)
        x -= dx
        y -= dy
        if x < 0 or y < 0 or x + sprite.width > width or y + sprite.height > height:
            continue
        origin = y * width + x
        if all(raw.startswith(run, origin + sy * width + sx) for run, sx, sy in segments):
            matches.append(dict(origin=[x, y], size=[sprite.width, sprite.height], opaque_indices=opaque_indices))


def background_indices(data: bytes) -> np.ndarray:
    """Decode only the 640x480 single-plane, 8-bit PCX stored in verified castle archives."""
    if (len(data) < 128 + 769 or data[-769] != 12
            or struct.unpack_from("<4B4H", data) != (10, 5, 1, 8, 0, 0, 639, 479)
            or struct.unpack_from("<BH", data, 65) != (1, 640)):
        raise ValueError("unsupported source background format")
    encoded = iter(memoryview(data)[128:-769])
    result = bytearray()
    for value in encoded:
        count = 1
        if value >= 192:
            count, value = value & 63, next(encoded, None)
        if not count or value is None or len(result) + count > 640 * 480:
            raise ValueError("invalid PCX run")
        result.extend(bytes([value]) * count)
    if len(result) != 640 * 480:
        raise ValueError("incomplete PCX background")
    return np.frombuffer(result, np.uint8).reshape(480, 640)


def audit(native: bytes, archive: bytes, facility: str, culture: str, *, original: bytes | None = None) -> dict:
    if facility not in BACKGROUNDS or culture not in ("CHR", "POG"):
        raise ValueError("unsupported castle facility or culture")
    if len(native) != 640 * 480 or hashlib.sha256(archive).hexdigest() != MAXIMUM_SHA256:
        raise ValueError("expected the native 640x480 indexed canvas and supported maximum.res")
    stem = BACKGROUNDS[facility]
    directory = ("GFX", "CASTLE." + culture)
    pcx = resource_member(archive, (*directory, stem + ".GFX"))
    sprites = resource_member(archive, (*directory, stem + ".S32"))
    difference = np.frombuffer(native, np.uint8).reshape(480, 640) != background_indices(pcx)
    edges = {"top": (0, 0, 640, 1), "bottom": (0, 479, 640, 480),
             "left": (0, 0, 1, 480), "right": (639, 0, 640, 480)}
    differences = {}
    for name, box in edges.items():
        differences[name] = int(crop(difference, box).sum())
    offsets = struct.unpack_from("<1024I", sprites)
    count = next((i for i, offset in enumerate(offsets) if offset == 0), len(offsets))
    catalog = {index: decode_sprite(sprites, index) for index in range(count)}
    matches = []
    for index, sprite in catalog.items():
        for placement in sprite_matches(native, 640, 480, sprite):
            matches.append(dict(index=index, **placement))
    result = dict(facility=facility, culture=culture, source_background=stem + ".GFX",
        source_background_sha256=hashlib.sha256(pcx).hexdigest(), source_sprite_sha256=hashlib.sha256(sprites).hexdigest(),
        source_background_indices=640 * 480, native_background_difference_indices=int(difference.sum()),
        native_background_difference_rect_exclusive=difference_bounds(difference), native_source_edge_mismatches=differences,
        native_sprite_matches=matches)
    if original is not None:
        result["descriptor_controls"] = control_pixels(native, 640, 480, (0, 0), button_descriptors(original, facility), catalog)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native-indexed", type=Path, required=True)
    parser.add_argument("--maximum-res", type=Path, required=True)
    parser.add_argument("--facility", choices=BACKGROUNDS, required=True)
    parser.add_argument("--culture", choices=("CHR", "POG"), required=True)
    parser.add_argument("--original", type=Path, help="check the original control list and both sprite states at every anchor")
    args = parser.parse_args()
    print(json.dumps(audit(args.native_indexed.read_bytes(), args.maximum_res.read_bytes(), args.facility, args.culture,
        original=args.original.read_bytes() if args.original else None), indent=2))
