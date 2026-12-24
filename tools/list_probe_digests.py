#!/usr/bin/env python3
"""Renew the digests of the 1080p check texts after the recipe got a new step.

The launcher writes these texts with a fast function and accepts a result only
if its digest is in ``src/launcher/probe_digests.py``. This tool builds the
1080p game once with the reviewed function and lists the digests of its texts.
It needs a local original executable, starts nothing and keeps no game data.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/launcher"))
import bootstrap

bootstrap.ensure_repo_paths()
import package_resources
import probe_digests
import probe_text
from src.patcher import hd_multires_candidate as reviewed
from src.world200 import candidate

HEADER = '''"""Digests of all check texts of the 1080p recipe, rendered by the reviewed function.

Each covers the text and its record. ``tools/list_probe_digests.py`` renews the
list when the recipe gets a new step. A missing digest only costs time, because
the reviewed function then renders that text itself.
"""

KNOWN = frozenset((
'''


def render_digests(original: bytes) -> list[str]:
    """Build once. Every text comes from the reviewed function and must match the fast one."""
    digests, render = set(), reviewed.render_probe

    def both(image, metadata, inherited):
        result = render(image, metadata, inherited)
        if probe_text.render(reviewed, image, metadata, inherited) != result:
            raise ValueError("The fast function differs at " + metadata["stage"])
        digests.add(probe_text.digest(result))
        return result

    with package_resources.checking_1080_sources():
        reviewed.render_probe = both
        candidate.parent.build_candidate(original, candidate.RESOLUTION)
    return sorted(digests)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path, help="local original clash95.exe, read only")
    parser.add_argument("--write", action="store_true", help="replace src/launcher/probe_digests.py")
    args = parser.parse_args()
    original = args.original.read_bytes()
    candidate.authenticate_original(original)
    digests = render_digests(original)
    print(f"{len(digests)} texts, {len(set(digests) - probe_digests.KNOWN)} new, "
          f"{len(probe_digests.KNOWN - set(digests))} no longer used")
    if args.write:
        text = HEADER + "".join(f'    "{digest}",\n' for digest in digests) + "))\n"
        (ROOT / "src/launcher/probe_digests.py").write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
