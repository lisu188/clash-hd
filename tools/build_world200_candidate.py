"""Build the isolated World200 validation image without launching anything."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.world200 import candidate
from src.world200.publication import checked_directory, publish, reserve


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", required=True, type=Path)
    parser.add_argument("--parent", type=Path, help=f"Reuse an exact, previously built {candidate.PARENT_SHA256[:8]} parent")
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--resume-slot", type=int, choices=range(11))
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = checked_directory(args.output)
    reserve(output, 64 * 1024**2)
    image, meta = candidate.build_candidate(
        args.original.read_bytes(), seed=args.seed, resume_slot=args.resume_slot,
        parent_image=args.parent.read_bytes() if args.parent else None)
    destination = publish(output, image, meta)
    print(json.dumps({key: meta[key] for key in ("stage", "resolution", "seed", "resume_slot",
                                                 "candidate_sha256", "candidate_bytes", "probe_sha256")}
                     | dict(executable=str(destination), edits=len(meta["stage_edits"]),
                            verified_by_replay=True, launched=False), indent=2))


if __name__ == "__main__":
    main()
