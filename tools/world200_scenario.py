#!/usr/bin/env python3
"""Generate and inspect world200 scenario inputs; these cannot launch the game."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.world200 import landscape, landscape_v4
from src.world200.generator import GENERATOR_REVISION, GeneratedWorld, generate_fac, generate_world

LAYOUTS = {None: GENERATOR_REVISION, "v3": landscape.REVISION, "v4": landscape_v4.REVISION}


def scenario_files(world: GeneratedWorld) -> dict[str, bytes]:
    map_data, facts = world.to_map_bytes(), generate_fac(world)
    manifest = {
        "schema": "clash95_world200_scenario_v2",
        "seed": world.seed, "generator_revision": world.generator_revision,
        "width": world.width, "height": world.height, "theme": world.theme,
        "coordinate_order": "row,column",
        "public_axes": {"row": "y", "column": "x"},
        "public_layer_order": "row-major",
        "native_map_order": "x-major",
        "native_map_stride_cells": 200,
        "native_fac_coordinate_order": "x,y",
        "players": [asdict(player) for player in world.players],
        "buildings": [asdict(building) for building in world.buildings],
        "armies": [asdict(army) for army in world.armies],
        "castle_sites": world.castle_sites,
        "files": {name: {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                  for name, data in (("world.map", map_data), ("scenario.fac", facts))},
        "validation": world.validation,
        "native_candidate_available": False,
        "required_native_work": ["expanded storage and native consumer adapters",
                                 "native scenario initialization and rules handles",
                                 "native movement, minimap and persistence integration",
                                 "candidate-specific runtime validation"],
    }
    description = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    return {"world.map": map_data, "scenario.fac": facts, "scenario.json": description}


def write_scenario(directory: Path, files: dict[str, bytes]) -> Path:
    """Publish a fresh external directory; never replace an existing scenario."""
    directory = Path(os.path.abspath(os.fspath(directory)))
    if directory == ROOT or ROOT in directory.parents:
        raise ValueError("generated scenario inputs must remain outside the checkout")
    if set(files) != {"world.map", "scenario.fac", "scenario.json"} or any(type(v) is not bytes for v in files.values()):
        raise ValueError("unexpected scenario file set")
    for ancestor in reversed((directory.parent, *directory.parent.parents)):
        info = ancestor.lstat()
        if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & 0x400):
            raise ValueError("scenario parent must be an existing directory without links or reparse points")
    if os.path.lexists(directory):
        raise FileExistsError("scenario destination already exists; choose a fresh directory")
    usage = shutil.disk_usage(directory.parent)
    required = sum(len(data) for data in files.values()) + 65536
    if (usage.free - required) * 10 <= usage.total:
        raise ValueError("scenario output would violate the greater-than-10-percent disk reserve")
    # Reserve the final name exclusively. Only files successfully created by this
    # operation are removed on failure; a pre-existing directory is never touched.
    directory.mkdir()
    created = []
    try:
        for name, data in files.items():
            target = directory / name
            with target.open("xb") as stream:
                created.append(target)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
        return directory
    except BaseException:
        for target in reversed(created):
            target.unlink()
        directory.rmdir()
        raise


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, required=True, help="unsigned 32-bit reproducible world seed")
    parser.add_argument("--landscape", nargs="?", const="v4", choices=("v3", "v4"),
                        help="use the newest landscape (v4), or the former v3, instead of v2")
    parser.add_argument("--output-dir", type=Path, help="fresh directory outside the checkout; omitted means inspect only")
    args = parser.parse_args(argv)
    try:
        world = generate_world(args.seed, revision=LAYOUTS[args.landscape])
        files = scenario_files(world)
        report = json.loads(files["scenario.json"])
        if args.output_dir is not None:
            report["output_directory"] = str(write_scenario(args.output_dir, files))
        report["game_runtime_executed"] = False
        print(json.dumps(report, indent=2, sort_keys=True))
    except (ValueError, OSError) as error:
        parser.exit(2, f"scenario generation failed: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
