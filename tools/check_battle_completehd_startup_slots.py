"""Reproduce the 1080p startup Load fix from a user-supplied original."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_startup_slots as slots


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path, help="new directory outside the checkout")
    parser.add_argument("--natural-castle", action="store_true", help="include the validated natural castle entry and return layers")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    original = args.original.resolve(strict=True)
    dest = args.output.resolve()
    if dest.is_relative_to(root) or dest.is_relative_to(original.parent) or dest.exists():
        parser.error("choose a new output directory outside the checkout and game install")
    if args.natural_castle:
        from src.patcher import battle_hd_complete_castle_load_rows as recipe
    else:
        recipe = slots
    image, meta, probe = recipe.build_candidate(original.read_bytes(), recipe.RESOLUTION)
    dest.mkdir(parents=True, exist_ok=False)
    for name, data in (("candidate.exe", image), ("probe.cdb", probe.encode("ascii")),
                       ("candidate.json", (json.dumps(meta, indent=2)+"\n").encode())):
        with (dest/name).open("xb") as stream:
            stream.write(data)
    print(json.dumps({"directory":str(dest),"candidate_sha256":meta["candidate_sha256"],
                      "probe_sha256":meta["probe_sha256"],"stage":meta["stage"]}))


if __name__ == "__main__":
    main()
