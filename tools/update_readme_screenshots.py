"""Refresh approved README links offline. No screenshot is read or written."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
TAG = "hd-1080p-preview-images"
PREVIEW = f"https://github.com/lisu188/clash-hd/releases/download/{TAG}/"
RELEASE_ID = 489974355

# Only these ten views appear in the README. Check both name and SHA-256
# against the release. A changed image requires a fresh publication review.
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
    ("Lead a 14-column battle", "Fourteen-column battlefield with unit statistics and commands in one frame over the shaded map",
     "battle-14x7-de31739e.png",
     "f6452fbd7da360385329a535aae094dd64d0c8a88acb2dba5d9922949772b61b"),
    ("Lead a 16-column battle", "Wider battlefield with the same tile size and the command panel beside the troops",
     "battle-16x7-de31739e.png",
     "3a1905b88db65d691d936a75cd6c123ea475ff7e4eac0dc8eb2a489efc802ad2"),
    ("Enter a castle", "Centered castle in a carved frame over the dimmed adventure map",
     "castle-frame-730d9ebc.png",
     "99eb380b6a75bd08b6af37ca8cbccdad1e96ba7de938b04350340bc4b868f202"),
    ("Visit the Barracks", "Two rows of troops in the framed Barracks with the minimap still visible",
     "barracks-730d9ebc.png",
     "9f69c74c245a5ce0c58cef16187aa4e9914c7491dfdc8ceb9d0705adace25b89"),
    ("Choose a resolution", "Windows launcher with 1366×768 selected, the 200 × 200 skirmish button and Play",
     "launcher-windows-3544b25a.png",
     "3544b25aba7008c05cb4582134ff6e3dda7a357ddaad1467b5b915d5177c6b1c"),
    ("Command a battle at 1366×768", "Selected infantry, unit statistics and battle commands in a centered frame over the shaded map",
     "battle-1366x768-74ec3b77.png",
     "068950cd3f0b890f9cccf28fcfc918572687b5222d628dff6d33422c3ebc7203"),
)

# Historical comparisons remain available from the release page only.
ARCHIVE = {
    "tactical-field-40283216.png": "db8941e606291b95b4ca8115e2b977fcabc6aeea623d49d52cd952353279f2e4",
    "castle-overview-53e25676.png": "27faaf7ce410b54b38041d8572dcafaf3b7f4b918f525ba293a83523d830c3c6",
    "castle-return-53e25676.png": "d36b413d4cd27e2844dfd4f1f23050a320a12f6d64ceb9a6b36cded1b8dae4ad",
    "castle-backdrop-2ac1615f.png": "73362d426df9957f33092f6ef84a2eb304fbad70cc821b9b3d70c419679a42aa",
    "castle-return-2ac1615f.png": "242dc114753130ac45f1bf60af2b9bfd934548a4fb90ab94a1f3dc457fe09d9c",
}
APPROVED = {**ARCHIVE, **{v[2]: v[3] for v in VIEWS}}

# These two complete root READMEs used the original seven-view sequence.
# No change to their bytes qualifies for the historical exception.
EARLIER_READMES = frozenset((
    "5b66069555da6ab72f32296077a6ef2cd520bbd8ce1e3ec48cc4d38263088834",
    "ea7770e8dd4b09a4a89aa98837ec63c133e218354a5fe9bd01094254d07a67bd",
))


def panel(view: tuple[str, str, str, str]) -> str:
    _, alt, asset, digest = view
    if not re.fullmatch(r"[a-z][a-z0-9-]*-[0-9a-f]{8}\.png", asset):
        raise ValueError(f"Unexpected preview asset {asset!r}")
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError(f"Missing SHA-256 for {asset}")
    if APPROVED.get(asset) != digest or asset in ARCHIVE:
        raise ValueError(f"Unapproved preview {asset!r}")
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


def render(source: str, *, earlier: bool = False) -> str:
    if len({v[2] for v in VIEWS}) != len(VIEWS) or len({v[3] for v in VIEWS}) != len(VIEWS):
        raise ValueError("Duplicate preview asset")
    if len(VIEWS) != 10:
        raise ValueError("Expected eight 1080p views, the launcher and the 1366×768 battle")
    if source.find("<!-- hd-cover:end -->") >= source.find("<!-- hd-gallery:start -->"):
        raise ValueError("Cover and gallery must be separate and ordered")
    source = replace_block(source, "cover", panel(VIEWS[0]))
    gallery = "\n\n".join((pair(*VIEWS[1:3]), panel(VIEWS[3]), pair(*VIEWS[4:6]), pair(*VIEWS[6:8])))
    if not earlier:
        gallery += ("\n\n### After RC1\n\n"
                    "The new launcher shows artwork from your installed game. At 1366×768, the battlefield "
                    "and commands fit together in a centered window. These previews show work in progress.\n\n"
                    + pair(*VIEWS[8:]))
    return replace_block(source, "gallery", gallery)


def review_copy(data: bytes) -> bytes:
    """Scan all surrounding text, including that of the two frozen historical pages."""
    if hashlib.sha256(data).hexdigest() in EARLIER_READMES:
        for name in APPROVED:
            data = data.replace((PREVIEW + name).encode("ascii"), b"")
        return data
    try:
        source = data.decode("utf-8").replace("\r\n", "\n")
        views = VIEWS
        if render(source) != source:
            if render(source, earlier=True) != source:
                return data
            views = VIEWS[:8]
    except (UnicodeDecodeError, ValueError):
        return data
    for view in views:
        embed = panel(view)
        if source.count(embed) != 1:
            return data
        source = source.replace(embed, "")
    return source.encode("utf-8")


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
