#!/usr/bin/env python3
"""Compare a first-player 100x100 save with a Classic, CompleteHD or Framed map.

Use the live camera origin for each frame. It can change during AI turns.
Use --pointer with the 1080p minimap, --framed-pointer for a Framed map
with its minimap open, or --bare-map on a surface with neither minimap
nor pointer. These checks assume black unexplored terrain,
no selection or dialog, and a 192x64 command area or AI banner. They check
exploration coverage only. Enemy sight and boundary art are out of scope.
"""

import argparse
import json
from pathlib import Path
import struct
import sys

import numpy as np
from frame_image import read_png

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.display_plan import parse_dimensions
from src.patcher.framed_minimap import viewport_rect


def explored(save):
    # The supported save has a 16-byte header. Native 0040F060 reads by
    # column, with 13 bytes per column and four padding bits after row 99.
    if len(save) != 586414 or struct.unpack_from('<2I', save, 16 + 0x222E0) != (100, 100):
        raise ValueError('expected a 100x100 classic save')
    raw = np.frombuffer(save, np.uint8, count=1300, offset=16 + 0x22331)
    cells = np.unpackbits(raw.reshape(100, 13), axis=1, bitorder='little')[:, :100].T
    if not cells.any():
        raise ValueError('no explored cells for comparison')
    return cells.astype(bool)


def audit(save, image, camera, pointer):
    known = explored(save)
    x0, y0 = camera
    px, py = pointer
    if image.size != (1920, 1080) or not (0 <= x0 <= 71 and 0 <= y0 <= 84):
        raise ValueError('expected 1920x1080 and a bounded 29x16 camera')
    if not (32 <= px < 1674 and 16 <= py < 1000):
        raise ValueError('park the pointer on the map clear of the HUD')
    visible = np.any(image.rgb() != 0, axis=2)
    # A thin viewport line covers at most two of four samples on this route.
    mini = visible[23:223, 1681:1881].reshape(100, 2, 100, 2).sum((1, 3)) >= 3
    uncovered = visible.copy()
    uncovered[max(0, py-5):py+37, max(0, px-5):px+37] = False
    result, checked = _terrain(known, visible, uncovered, camera, minimap=True)
    differences = int(np.count_nonzero(mini != known))
    result['minimap_mismatches'] = differences
    result['passed'] = result['passed'] and differences == 0
    return result, checked


def audit_framed(save, image, camera, pointer):
    """Check the Framed border separately from its 2x2 exploration samples."""
    known = explored(save)
    w, h = image.size
    parse_dimensions(f"{w}x{h}")
    px, py = pointer
    if not (32 <= px < w - 246 and 16 <= py < h - 80):
        raise ValueError('park the pointer on the map clear of the HUD')
    left, top, right, bottom = viewport_rect(
        width=w, height=h, world_width=100, world_height=100,
        scroll_x=camera[0], scroll_y=camera[1], scale=2, origin_x=w-246, origin_y=16)
    rgb = image.rgb()
    visible = np.any(rgb != 0, axis=2)
    outline = np.zeros_like(visible)
    outline[[top, bottom], left:right+1] = True
    outline[top:bottom+1, [left, right]] = True
    expected = outline[22:224, w-240:w-38]
    white = np.all(rgb[22:224, w-240:w-38] == 255, axis=2)
    outline_errors = int(np.count_nonzero(expected != white))

    # A fractional tile at the southeast corner can cover three samples
    # with a white line. Require the exact border and every non-border pixel.
    usable = ~expected[1:-1, 1:-1]
    samples = usable.reshape(100, 2, 100, 2).sum((1, 3))
    lit = (visible[23:223, w-239:w-39] & usable).reshape(100, 2, 100, 2).sum((1, 3))
    differences = int(np.count_nonzero((samples == 0) | (lit != known * samples)))
    uncovered = visible.copy()
    uncovered[py-5:py+37, px-5:px+37] = False
    result, checked = _terrain(known, visible, uncovered, camera, minimap=True)
    result.update(minimap_mismatches=differences, outline_mismatches=outline_errors,
                  minimum_samples=int(samples.min()))
    result['passed'] = result['passed'] and differences == outline_errors == 0
    return result, checked


def audit_bare_map(save, image, camera):
    """Check all full terrain tiles outside the commands on a pointer-free surface."""
    if image.size not in ((640, 480), (1920, 1080)):
        raise ValueError('expected a 640x480 or 1920x1080 map')
    known = explored(save)
    visible = np.any(image.rgb() != 0, axis=2)
    result, checked = _terrain(known, visible, visible, camera, minimap=False)
    result['scope'] = 'terrain only, without minimap or pointer'
    return result, checked


def _terrain(known, visible, uncovered, camera, *, minimap):
    height, width = visible.shape
    # The 1080p map has 24 pixels of padding below its last full tile.
    cols, rows = (width - 64) // 64, (height - 32) // 64
    x0, y0 = camera
    if not (0 <= x0 <= 100 - cols and 0 <= y0 <= 100 - rows):
        raise ValueError('camera outside the 100x100 map')
    controls_left = width - 32 - 192
    controls_top = height - 16 - 64
    checked = set()
    dark = boundary = 0
    missing, leaks = [], []
    for dy in range(rows):
        for dx in range(cols):
            left, top = 32 + dx*64, 16 + dy*64
            if minimap and left+64 > width-246 and top < 230:
                continue
            if left+64 > controls_left and top+64 > controls_top:
                continue  # lower-right commands or AI banner
            x, y = x0+dx, y0+dy
            if known[y, x]:
                checked.add((x, y))
                # Allow small black sprite details in otherwise revealed terrain.
                if visible[top+24:top+40, left+24:left+40].sum() < 220:
                    missing.append((x, y))
            elif known[max(0, y-1):y+2, max(0, x-1):x+2].any():
                boundary += 1  # native feathering can enter neighboring tiles
            else:
                dark += 1
                if uncovered[top:top+64, left:left+64].any():
                    leaks.append((x, y))
    return dict(passed=not (missing or leaks), camera=[x0, y0],
                explored=int(known.sum()),
                explored_checked=len(checked), dark_checked=dark, boundary_skipped=boundary,
                missing=missing, leaks=leaks), checked


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('save', type=Path)
    parser.add_argument('frame', type=Path)
    parser.add_argument('--camera', nargs=2, type=int, required=True, metavar=('X', 'Y'))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--pointer', nargs=2, type=int, metavar=('X', 'Y'),
                      help='1080p map with open minimap')
    mode.add_argument('--framed-pointer', nargs=2, type=int, metavar=('X', 'Y'),
                      help='Framed map with the corrected minimap open')
    mode.add_argument('--bare-map', action='store_true',
                      help='640x480 or 1920x1080 map without minimap or pointer')
    args = parser.parse_args()
    image = read_png(args.frame)
    save = args.save.read_bytes()
    if args.framed_pointer:
        result, _ = audit_framed(save, image, args.camera, args.framed_pointer)
    elif args.bare_map:
        result, _ = audit_bare_map(save, image, args.camera)
    else:
        result, _ = audit(save, image, args.camera, args.pointer)
    print(json.dumps(result, indent=2))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
