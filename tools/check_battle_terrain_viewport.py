#!/usr/bin/env python3
"""Verify retail/scrolled arenas and the native twenty-column limit with local game data."""
import argparse
import json
from pathlib import Path
import struct
from render_battle_terrain_viewport import ARCHIVES, ORIGINAL_SHA, ROOT, load_inputs, render, sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-dir", required=True, type=Path)
    args = parser.parse_args()
    cases = []
    for arena_name, theme, runs in (
            ("FAJNE3.MAB", 1, ((1920,1080,0), (800,600,0), (800,600,7))),
            ("HPD0.MAB", 2, ((2560,1440,0),)),
            ("VTD1.MAB", 3, ((3840,2160,0),))):
        original, arena, member, _ = load_inputs(args.game_dir, arena_name, theme)
        for width, height, scroll in runs:
            _, report = render(original, arena, member, width, height, scroll)
            cases.append(dict(arena=arena_name, theme=theme, arena_sha256=sha(arena), **report))
    # Populate every valid native column and vary the descriptor across the
    # last column. This is a deliberately constructed MAB, never a retail map.
    arena = bytearray(b"\xff"*800)
    for c in range(20):
        for r in range(7):
            struct.pack_into("<h", arena, 40*c+2*r, (7*c+r) % 140)
    _, report = render(original, bytes(arena), member, 1920,1080,0)
    cases.append(dict(arena="authored-20-column-fixture", theme=3, arena_sha256=sha(arena), **report))
    print(json.dumps(dict(stage="battle-terrain-viewport-validation", original_sha256=ORIGINAL_SHA,
                          archive_sha256=ARCHIVES, cases=cases, sources_sha256={path: sha((ROOT/path).read_bytes())
                          for path in ("tools/render_battle_terrain_viewport.py", "tools/check_battle_terrain_viewport.py",
                                       "src/patcher/framed_battle_field.py", "src/patcher/framed_battle_viewport.py")},
                          modeled=["owner admission", "empty battlefield overlays", "S32 descriptor table",
                                   "iterator allocations", "field and primary memory surfaces", "off-field cursor"],
                          native=["MAB dimensions", "complete Tile", "indexed sprite", "field rectangle copy"],
                          gameplay_runtime_verified=False), indent=2))


if __name__ == "__main__":
    main()
