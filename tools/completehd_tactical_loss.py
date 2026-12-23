#!/usr/bin/env python3
"""Check the first-player Light Cavalry on two local CompleteHD map returns.

One capture retains the original army and the other follows its removal.
The inputs must be the indexed 1920x1080 map backings, before cursor drawing.
This is a pixel comparison. It cannot determine the battle outcome or camera
from a screenshot. Verify those independently before choosing the inputs.
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
from hd_layout_asset_composition import decode_sprite, sprite_pixels
from modal_primary_surface_audit import resource_member

WIDTH, HEIGHT = 1920, 1080
NORMAL_BYTES = 28_357_077
NORMAL_SHA256 = "cfee4443248ac36e2d19184f436dede9054d0761e50246677716d86b0bfe0f2e"


def compare(backing_with_unit: bytes, backing_after_loss: bytes,
            sprite: Mapping[tuple[int, int], int], *, tile: Sequence[int], camera: Sequence[int]) -> dict:
    """Reconstruct every pixel of the surviving map from the other backing."""
    if len(backing_with_unit) != WIDTH * HEIGHT or len(backing_after_loss) != WIDTH * HEIGHT:
        raise ValueError("Both inputs must be tightly packed 1920x1080 indexed map backings")
    if len(tile) != 2 or len(camera) != 2 or any(type(n) is not int for n in (*tile, *camera)):
        raise ValueError("Expected integer world and camera positions")
    x, y = tile
    sx, sy = camera
    if not (0 <= x < 100 and 0 <= y < 100 and 0 <= sx <= 71 and 0 <= sy <= 84):
        raise ValueError("Expected the original 100x100 scenario")
    left, top = 32 + (x - sx) * 64, 16 + (y - sy) * 64
    if not (32 <= left and left + 64 <= WIDTH - 32 and 16 <= top and top + 64 <= HEIGHT - 16):
        raise ValueError("The entire tile must be visible")
    if (left + 64 > 1674 and top < 230) or (left + 64 > 1696 and top + 64 > 1000):
        raise ValueError("The unit tile must clear the minimap and map controls")
    if not sprite or any(type(u) is not int or type(v) is not int or not (0 <= u < 64 and 0 <= v < 64)
                         for u, v in sprite):
        raise ValueError("Expected one unit sprite within the tile")
    if any(type(index) is not int or not 0 <= index < 256 for index in sprite.values()):
        raise ValueError("Invalid palette index")
    expected = bytearray(backing_after_loss)
    changed = []
    for (u, v), color in sprite.items():
        px, py = left + u, top + v
        offset = py * WIDTH + px
        if expected[offset] != color:
            changed.append((px, py))
        expected[offset] = color
    if not changed:
        raise ValueError("No visible unit difference")
    if expected != backing_with_unit:
        raise ValueError("The complete unit sprite does not explain the two maps")
    xs, ys = zip(*changed)
    return dict(tile=list(tile), camera=list(camera), opaque_pixels=len(sprite),
                changed_pixels=len(changed), unchanged_under_sprite=len(sprite) - len(changed),
                changed_bounds=[min(xs), min(ys), max(xs), max(ys)])


def _read(path: Path, expected: int) -> bytes:
    if not path.is_file() or path.stat().st_size != expected:
        raise ValueError(f"Wrong length for {path.name}, expected {expected} bytes")
    with path.open("rb") as stream:
        raw = stream.read(expected + 1)
    if len(raw) != expected:
        raise ValueError(f"{path.name} changed while reading")
    return raw


def compare_files(survivor: Path, casualty: Path, normal: Path, *,
                  tile: Sequence[int], camera: Sequence[int]) -> dict:
    if survivor.resolve() == casualty.resolve():
        raise ValueError("Supply two different map backings")
    data = _read(normal, NORMAL_BYTES)
    if sha256(data).hexdigest() != NORMAL_SHA256:
        raise ValueError("Unknown normal.res")
    art = resource_member(data, ("GFX", "UNITS_GO", "CAVL1.S32"))
    sprite = sprite_pixels(decode_sprite(art, 0), 0, 0)
    return compare(_read(survivor, WIDTH * HEIGHT), _read(casualty, WIDTH * HEIGHT), sprite,
                   tile=tile, camera=camera)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survivor", type=Path, help="map backing after retreat or victory")
    parser.add_argument("casualty", type=Path, help="map backing after the attacker was lost")
    parser.add_argument("normal", type=Path, help="local original normal.res")
    parser.add_argument("--tile", type=int, nargs=2, required=True, metavar=("X", "Y"))
    parser.add_argument("--camera", type=int, nargs=2, required=True, metavar=("X", "Y"))
    args = parser.parse_args()
    try:
        result = compare_files(args.survivor, args.casualty, args.normal, tile=args.tile, camera=args.camera)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
