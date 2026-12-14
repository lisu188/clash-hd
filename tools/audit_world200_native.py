#!/usr/bin/env python3
"""Inventory a user-supplied original in memory; no game/candidate is launched."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.world200.native_audit import audit_original


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path, required=True)
    parser.add_argument("--output", type=Path,
                        help="optional new JSON report outside the source checkout")
    parser.add_argument("--include-sites", action="store_true",
                        help="include operand locations in the local report (requires --output)")
    parser.add_argument("--consumer-contracts", action="store_true",
                        help="verify reviewed native consumers and the pinned Complete HD source closure")
    args = parser.parse_args(argv)
    if args.include_sites and args.output is None:
        parser.error("--include-sites requires an external --output path")
    if args.output is not None:
        output = args.output.resolve()
        if output == ROOT or ROOT in output.parents:
            parser.error("native review inventories must remain outside the checkout")
        if output == args.original.resolve():
            parser.error("the original executable cannot be an output")
        if output.suffix.lower() != ".json":
            parser.error("the report must use a .json extension")
        if output.exists():
            parser.error("the report already exists; choose a fresh path")
    try:
        raw = args.original.read_bytes()
        if args.consumer_contracts:
            from src.world200.consumer_audit import audit_consumers

            report = audit_consumers(raw, include_sites=args.include_sites)
        else:
            report = audit_original(raw, include_sites=args.include_sites)
        if args.output is not None:
            # Exclusive create also handles another writer arriving after preflight.
            with output.open("x", encoding="utf-8") as handle:
                json.dump(report, handle, indent=2)
                handle.write("\n")
        compact = {key: value for key, value in report.items() if key != "review_sites"}
        print(json.dumps(compact, indent=2))
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(2, f"native inventory failed: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
