#!/usr/bin/env python3
"""Compatibility wrapper for the Clash95 HD patcher implementation."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


_IMPL_PATH = Path(__file__).resolve().parent / "src" / "patcher" / "patch_clash95_hd.py"
_SPEC = importlib.util.spec_from_file_location("_clash95_hd_patcher_impl", _IMPL_PATH)
if _SPEC is None or _SPEC.loader is None:
    raise ImportError(f"Could not load Clash95 HD patcher implementation: {_IMPL_PATH}")
_IMPL = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _IMPL
_SPEC.loader.exec_module(_IMPL)

for _name, _value in vars(_IMPL).items():
    if not _name.startswith("_"):
        globals()[_name] = _value


def main() -> None:
    # Keep the authenticated legacy implementation unchanged. Extended PE
    # candidates have their own builder/manifest rather than a flat-patch lie.
    from src.patcher.complete_hd_candidate import STAGE, main as complete_main

    argv = sys.argv[1:]
    complete_requested = any(
        value == "--stage=" + STAGE
        or (value == "--stage" and index + 1 < len(argv) and argv[index + 1] == STAGE)
        for index, value in enumerate(argv)
    )
    from src.launcher import gog

    if complete_requested:
        # Match the input selected by the extended builder, including --input=.
        import argparse

        if "-h" in argv or "--help" in argv:
            raise SystemExit(complete_main(argv))
        parser = argparse.ArgumentParser(add_help=False)
        parser.add_argument("--input", type=Path, required=True)
        args, _ = parser.parse_known_args(argv)
    else:
        args = _IMPL.parse_args()
        try:
            _IMPL.parse_resolution(args.resolution)
        except _IMPL.ResolutionError as exc:
            raise SystemExit(str(exc)) from exc
        if not args.input.is_file():
            raise SystemExit(f"Input file does not exist: {args.input}")
        if args.allow_unknown_sha:
            raise SystemExit("The public patcher requires the supported GOG executable.")
    try:
        gog.require_original(args.input, EXPECTED_SHA256)
    except gog.InstallationError as exc:
        raise SystemExit(str(exc)) from exc
    if complete_requested:
        raise SystemExit(complete_main(argv))
    _IMPL.main()


if __name__ == "__main__":
    main()
