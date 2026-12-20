"""Refresh approved README links offline. No screenshot is read or written."""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
PREVIEW = "https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/"

# Compare the sha256 digest with the public release asset before adding it.
# Filenames identify the candidate. A replacement gets a new name.
VIEWS = (
    ("Explore the world", "Explored terrain across the adventure map, with the minimap and six action buttons",
     "adventure-map-2ac1615f.png",
     "62a77fa2976e67ca313d0b66122963c4d68183da9cf2fb40299d391e05f1317f"),
    ("Inspect a unit", "Light Cavalry statistics beside the selected army on the adventure map",
     "cavalry-inspection-40283216.png",
     "20a344e13fd37ebe7810f76351474c7a1e9d9ec34344462ae49debb1b8321498"),
    ("Move west", "The same army one tile west with the minimap in the upper right",
     "map-movement-40283216.png",
     "38551bf08cab8c741caccf5687f762760678b8ff6fb5b92bcbd84f93c0bac2d9"),
    ("Meet an opponent", "Two opposing armies and the Lead and Auto choices in the Valley",
     "valley-encounter-40283216.png",
     "4bc3297d70212c92742973fbdbed2989a83f5df17fc54809d7610a5885f6c007"),
    ("Lead a battle", "Centered tactical field with the command panel on the right",
     "tactical-field-40283216.png",
     "db8941e606291b95b4ca8115e2b977fcabc6aeea623d49d52cd952353279f2e4"),
    ("Enter a castle", "Centered castle in a carved frame over the dimmed adventure map",
     "castle-frame-730d9ebc.png",
     "99eb380b6a75bd08b6af37ca8cbccdad1e96ba7de938b04350340bc4b868f202"),
    ("Visit the Barracks", "Two rows of troops in the framed Barracks with the minimap still visible",
     "barracks-730d9ebc.png",
     "9f69c74c245a5ce0c58cef16187aa4e9914c7491dfdc8ceb9d0705adace25b89"),
)


def panel(view: tuple[str, str, str, str]) -> str:
    _, alt, asset, digest = view
    if not re.fullmatch(r"[a-z][a-z0-9-]*-[0-9a-f]{8}\.png", asset):
        raise ValueError(f"Unexpected preview asset {asset!r}")
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError(f"Missing SHA-256 for {asset}")
    url = PREVIEW + asset
    return f"[![{alt}]({url})]({url})"


def pair(left: tuple[str, str, str, str], right: tuple[str, str, str, str]) -> str:
    return (f"| {left[0]} | {right[0]} |\n"
            "| :---: | :---: |\n"
            f"| {panel(left)} | {panel(right)} |")


def replace_block(source: str, name: str, body: str) -> str:
    start, end = (f"<!-- hd-{name}:{tag} -->" for tag in ("start", "end"))
    if source.count(start) != 1 or source.count(end) != 1 or source.index(start) >= source.index(end):
        raise ValueError(f"Expected one ordered pair of {name} markers")
    return source[:source.index(start)] + f"{start}\n\n{body}\n\n" + source[source.index(end):]


def render(source: str) -> str:
    if len({v[2] for v in VIEWS}) != len(VIEWS) or len({v[3] for v in VIEWS}) != len(VIEWS):
        raise ValueError("Duplicate preview asset")
    if len(VIEWS) < 5 or len(VIEWS) % 2 != 1:
        raise ValueError("Use a wide cover followed by pairs of screenshots")
    if source.find("<!-- hd-cover:end -->") >= source.find("<!-- hd-gallery:start -->"):
        raise ValueError("Cover and gallery must be separate and ordered")
    source = replace_block(source, "cover", panel(VIEWS[0]))
    gallery = "\n\n".join(pair(*VIEWS[i:i+2]) for i in range(1, len(VIEWS), 2))
    return replace_block(source, "gallery", gallery)


def update(path: Path, check: bool) -> int:
    original = path.read_bytes()
    source = original.decode("utf-8").replace("\r\n", "\n")
    output = render(source)
    if output == source:
        return 0
    if check:
        print("Run python -B tools/update_readme_screenshots.py to refresh README.md", file=sys.stderr)
        return 1
    if b"\r\n" in original:
        output = output.replace("\n", "\r\n")
    path.write_bytes(output.encode("utf-8"))
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Report stale links without writing")
    raise SystemExit(update(ROOT / "README.md", parser.parse_args().check))
