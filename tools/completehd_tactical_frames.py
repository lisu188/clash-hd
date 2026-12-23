#!/usr/bin/env python3
"""Compare two local 1080p battle entries and returns on the same board.

This checks visible indices, independently of any debugger records. The
first run needs the initial offscreen battle as well as its primary.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

import action_bar_surface_audit as buttons
import battle_cursor_audit as cursors
from hd_layout_asset_composition import decode_sprite, sprite_pixels
from modal_primary_surface_audit import resource_member
from src.patcher.battle_hd_1080_hud import COMMANDS


W, H = cursors.WIDTH, cursors.HEIGHT


def _check(condition, detail):
    if not condition:
        raise ValueError(detail)


def _screen(data):
    _check(len(data) == W * H, "expected tightly packed 1920x1080 indices")
    return np.frombuffer(data, np.uint8).reshape(H, W)


def board_bounds(backing, columns):
    """Check all margins and the four extremities of the native seven-row field."""
    _check(type(columns) is int and 1 <= columns <= 20, "invalid field width")
    viewport = _screen(backing)[16:1064, 32:1760]
    rows = np.flatnonzero(viewport.any(axis=1))
    cols = np.flatnonzero(viewport.any(axis=0))
    left = (viewport.shape[1] - columns * 64) // 2
    _check(np.array_equal(cols, np.arange(left, left + columns * 64)), "horizontal field extent")
    _check(np.array_equal(rows, np.arange(300, 748)), "vertical field extent")
    return [32 + left, 316, 32 + left + columns * 64 - 1, 763]


def _overlay(surface, artwork):
    at, overlay = cursors.find_cursor(surface, artwork)
    _check(at is not None, "missing or incomplete cursor")
    return at, overlay


def _compose(backing, overlay):
    expected = bytearray(backing)
    for position, color in overlay.items():
        expected[position] = color
    return expected


def battle_entry(backing, primary, commands, sword, columns):
    """Only the live unit caption is allowed to differ after composition."""
    bounds = board_bounds(backing, columns)
    position, overlay = _overlay(primary, sword)
    left, top, right, bottom = bounds
    _check(all(left <= offset % W <= right and top <= offset // W <= bottom
               for offset in overlay), "sword outside field")
    expected = _compose(backing, commands | overlay)
    changed = _screen(primary) != _screen(expected)
    # This fixture starts with a unit name in the lower caption. Compare its
    # actual bytes between runs separately, retaining the underlying frame.
    caption = changed[1065:, 798:1122]
    count = int(caption.sum())
    _check(count > 0, "missing battle caption")
    _check(count == int(changed.sum()), "battle differs outside the caption")
    return dict(bounds=bounds, sword=list(position), caption_changes=count)


def map_return(backing, primary, repeated, pointer):
    _screen(backing)
    _check(primary == repeated, "map changed between the two return captures")
    position, overlay = _overlay(primary, pointer)
    _check(primary == _compose(backing, overlay), "map differs outside its pointer")
    return list(position)


def _load(directory, name):
    path = directory / (name + ".indexed8")
    _check(path.stat().st_size == W * H, "wrong surface size for " + name)
    data = path.read_bytes()
    _screen(data)
    return data


def _check_pair(entries, captions):
    _check(captions[0] == captions[1], "different battle captions")
    # Two distinct cursor locations reveal the pixels hidden by either cursor.
    for field in ("sword", "map_pointer"):
        (x1, y1), (x2, y2) = (entry[field] for entry in entries)
        width, height = (30, 29) if field == "sword" else (29, 27)
        _check(abs(x1 - x2) >= width or abs(y1 - y2) >= height, "overlapping " + field + " locations")


def compare(first, second, archive, columns):
    _check(first.resolve() != second.resolve(), "use two different capture directories")
    _check(sha256(archive).hexdigest() == buttons.RESOURCE_SHA256, "unknown artwork archive")
    pointer = cursors.original_cursor(archive)
    mouse = resource_member(archive, ("GFX", "MOUSE.S32"))
    sword = sprite_pixels(decode_sprite(mouse, 3), 0, 0)
    art = resource_member(archive, ("GFX", "BATTLE", "BUTTONS.S32"))
    commands = {}
    for (x, y), index in zip(COMMANDS[:5], (7, 1, 3, 5, 9), strict=True):
        for (u, v), color in sprite_pixels(decode_sprite(art, index), x, y).items():
            commands[v * W + u] = color

    battle = _load(first, "battle")
    backing = _load(first, "map-return")
    _check(_load(second, "map-return") == backing, "different map backings")
    sprites, _ = buttons.load_sprites(archive)
    cells = buttons.compare_cells(backing, W, H, sprites, stage=buttons.FRAMED_STAGE)
    _check(len(cells) == 6 and all(c["exact_source_match"] for c in cells),
           "map commands differ from original artwork")

    entries = []
    captions = []
    for directory in (first, second):
        primary = _load(directory, "battle-primary")
        observation = battle_entry(battle, primary, commands, sword, columns)
        captions.append(_screen(primary)[1065:, 798:1122].tobytes())
        observation["map_pointer"] = map_return(
            backing, _load(directory, "map-return-natural-primary"),
            _load(directory, "map-return-primary"), pointer,
        )
        entries.append(observation)
    _check_pair(entries, captions)
    return dict(entries=entries, map_commands=len(cells), battle_command_pixels=len(commands),
                sword_pixels=len(sword), pointer_pixels=len(pointer))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path, help="directory with battle backing and primary")
    parser.add_argument("second", type=Path, help="matching encounter with the pointer elsewhere")
    parser.add_argument("minimum_res", type=Path)
    parser.add_argument("--columns", required=True, type=int)
    args = parser.parse_args()
    try:
        result = compare(args.first, args.second, args.minimum_res.read_bytes(), args.columns)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
