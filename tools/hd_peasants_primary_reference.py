"""Compare a centered Peasants primary to both original cursor phases at any supported size."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from PIL import Image, ImageChops

from castle_facility_artwork import decode_sprite, resource_member
from hd_layout_asset_composition import RESOURCE_SHA256

NATIVE = (640, 480)
CURSOR_SHA256 = "62ca6363e0dd8bb1395afaa7287649be95da1ad006b1abc1dd3f1fb994749f68"


def cursor_sprite(archive):
    if sha256(archive).hexdigest() != RESOURCE_SHA256:
        raise ValueError("the original minimum.res is required")
    member = resource_member(archive, ("GFX", "MOUSE.S32"))
    if sha256(member).hexdigest() != CURSOR_SHA256:
        raise ValueError("unexpected mouse sprite source")
    return decode_sprite(member, 2)


def cursor_mask(archive):
    sprite = cursor_sprite(archive)
    return tuple((i % sprite.width, i // sprite.width) for i, index in enumerate(sprite.pixels) if index is not None)


def map_cursor_background(primary, backing, size, origin, sprite):
    """Compare every native cursor color and transparent pixel to the restored map underneath."""
    width, height = size
    left, top = origin
    if len(primary) != width * height or len(backing) != len(primary):
        raise ValueError("map and primary lengths must match their dimensions")
    if not (0 <= left <= width - sprite.width and 0 <= top <= height - sprite.height):
        raise ValueError("complete cursor footprint must fit in the returned map")
    unpointed = bytearray(primary)
    opaque = opaque_mismatches = transparent = transparent_mismatches = 0
    for i, index in enumerate(sprite.pixels):
        offset = (top + i // sprite.width) * width + left + i % sprite.width
        if index is None:
            transparent += 1
            transparent_mismatches += primary[offset] != backing[offset]
        else:
            opaque += 1
            if primary[offset] == index:
                unpointed[offset] = backing[offset]
            else:
                opaque_mismatches += 1
    return bytes(unpointed), dict(origin=origin, size=(sprite.width, sprite.height), opaque_samples=opaque,
        opaque_color_mismatches=opaque_mismatches, transparent_samples=transparent,
        transparent_background_mismatches=transparent_mismatches)


def measure(observed, expected):
    difference = ImageChops.difference(observed, expected)
    total = observed.width * observed.height
    return dict(pixels=total, different_indices=total - difference.histogram()[0],
                difference_rect=difference.getbbox())


def compare(actual, width, height, before_cursor, after_cursor, mask, cursor_origin, destination_cursor_origin=None):
    """Compare indexed images with the original cursor at its observed physical location."""
    if not (type(width) is int and type(height) is int and 640 <= width <= 8192
            and 480 <= height <= 8192 and width % 2 == height % 2 == 0):
        raise ValueError("expected an even native-or-larger physical surface")
    if len(actual) != width * height or len(before_cursor) != 640*480 or len(after_cursor) != 640*480:
        raise ValueError("source or destination byte count differs from dimensions")
    dx, dy = (width - 640) // 2, (height - 480) // 2
    cx, cy = cursor_origin
    dest_x, dest_y = destination_cursor_origin if destination_cursor_origin is not None else cursor_origin
    points = set(mask)
    if not points or any(not (0 <= cx + x < 640 and 0 <= cy + y < 480) for x, y in points):
        raise ValueError("cursor must have opaque samples within the original capture")
    if any(not (0 <= dest_x + x < width and 0 <= dest_y + y < height) for x, y in points):
        raise ValueError("destination cursor is outside the physical surface")
    native = Image.frombytes("L", NATIVE, before_cursor)
    after = Image.frombytes("L", NATIVE, after_cursor)
    restored = after.copy()
    expected = Image.new("L", (width, height))
    expected.paste(native, (dx, dy))
    for x, y in points:
        pos = (cx + x, cy + y)
        restored.putpixel(pos, native.getpixel(pos))
        expected.putpixel((dest_x + x, dest_y + y), after.getpixel(pos))
    if restored.tobytes() != before_cursor:
        raise ValueError("original capture phases differ outside the known cursor")
    observed = Image.frombytes("L", (width, height), actual)
    center = (dx, dy, dx + 640, dy + 480)
    cropped = observed.crop(center)
    expected_center = expected.crop(center)
    rectangles = {"top": (0, 0, width, dy), "bottom": (0, dy + 480, width, height),
                  "left": (0, dy, dx, dy + 480), "right": (dx + 640, dy, width, dy + 480)}
    edges = {"top": (0, 0, 640, 1), "bottom": (0, 479, 640, 480),
             "left": (0, 0, 1, 480), "right": (639, 0, 640, 480)}
    whole = measure(observed, expected)
    return dict(center_rect=center, cursor_origin=(dest_x, dest_y), retail_cursor_origin=cursor_origin,
                cursor_opaque_indices=len(points),
                cursor_samples_inside_center=sum(dx <= dest_x + x < dx + 640 and dy <= dest_y + y < dy + 480 for x, y in points),
                original_before_vs_after=measure(native, after), whole=whole,
                center_vs_original_before_cursor=measure(cropped, native),
                center_with_observed_cursor=measure(cropped, expected_center),
                edges_with_observed_cursor={name: measure(cropped.crop(box), expected_center.crop(box)) for name, box in edges.items()},
                margins_with_observed_cursor={name: measure(observed.crop(box), expected.crop(box)) for name, box in rectangles.items()},
                passed=whole["different_indices"] == 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("actual", "before-cursor", "after-cursor", "minimum-res"):
        parser.add_argument("--" + field, type=Path, required=True)
    parser.add_argument("--size", type=int, nargs=2, metavar=("WIDTH", "HEIGHT"), required=True)
    parser.add_argument("--cursor", type=int, nargs=2, metavar=("LEFT", "TOP"), required=True)
    parser.add_argument("--destination-cursor", type=int, nargs=2, metavar=("LEFT", "TOP"))
    args = parser.parse_args()
    result = compare(args.actual.read_bytes(), *args.size, args.before_cursor.read_bytes(), args.after_cursor.read_bytes(),
                     cursor_mask(args.minimum_res.read_bytes()), args.cursor, args.destination_cursor)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["passed"] else 1)
