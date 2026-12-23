"""Identify the complete original cursor before separating it from software-surface comparisons."""

from hashlib import sha256

from hd_layout_asset_composition import decode_sprite
from modal_primary_surface_audit import resource_member

WIDTH, HEIGHT = 1920, 1080
CASTLE_REFERENCES = {
    # First post-cursor primary from the independently sampled school-palette Workshop and retail Peasants.
    "affe9932f491a7900d5b1a0362c9af8fe432d3683477c8871ee53f084d1dbbfb": (
        1920,
        "c20a684217f247df98879062c2e6e38e0624781cd49df01eef8249796b592856",
    ),
    "4f007b9fc88417d5cfa88f7e5eae1a1d44b827819cfed2a95430614aed838734": (
        640,
        "5c0ca4c006ca68b19a1517aa564bede43f571150acd10aacecae58b39bcb006a",
    ),
}
RETAIL_PEASANTS = "81f33be2432ad7e9c18d2768bd63110fd71f9fb93a5525b6cc78a1a94cd8440a"


def original_cursor(archive):
    source = resource_member(archive, ("GFX", "MOUSE.S32"))
    if sha256(source).hexdigest() != "62ca6363e0dd8bb1395afaa7287649be95da1ad006b1abc1dd3f1fb994749f68":
        raise ValueError("unexpected native mouse artwork")
    art = decode_sprite(source, 2)
    if (art.width, art.height) != (29, 27):
        raise ValueError("unrecognized pointer dimensions")
    return {(i % 29, i // 29): value for i, value in enumerate(art.pixels) if value is not None}


def castle_cursor(shape, reference, palette):
    width, expected_palette = CASTLE_REFERENCES[sha256(reference).hexdigest()]
    if sha256(palette).hexdigest() != expected_palette:
        raise ValueError("castle cursor and capture palettes differ")
    return {(x, y): reference[(166 + y) * width + 320 + x] for x, y in shape}


def find_cursor(surface, artwork):
    """Verify every opaque source index at the unique complete cursor location."""
    if len(surface) != WIDTH * HEIGHT or not artwork:
        raise ValueError("expected a full 1080p surface and a nonempty cursor")
    # The battle sword is 30x29. The ordinary magnifier occupies 29x27.
    # A match at the right edge must not wrap its last column into the next row.
    right = max(x for x, _ in artwork)
    bottom = max(y for _, y in artwork)
    runs = []
    for (x, y), _ in artwork.items():
        if (x - 1, y) in artwork:
            continue
        end = x + 1
        while (end, y) in artwork:
            end += 1
        runs.append((bytes(artwork[col, y] for col in range(x, end)), x, y))
    signature, left, top = max(runs, key=lambda row: len(row[0]))
    matches = []
    at = surface.find(signature)
    while at >= 0:
        x, y = at % WIDTH - left, at // WIDTH - top
        if 0 <= x < WIDTH - right and 0 <= y < HEIGHT - bottom:
            pixels = {(y + dy) * WIDTH + x + dx: color for (dx, dy), color in artwork.items()}
            if all(surface[i] == color for i, color in pixels.items()):
                matches.append(((x, y), pixels))
        at = surface.find(signature, at + 1)
    if len(matches) > 1:
        raise ValueError("more than one complete source cursor is visible")
    return matches[0] if matches else (None, {})
