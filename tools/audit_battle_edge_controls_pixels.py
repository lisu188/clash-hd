"""Compare a retained 1280x720 battle command-poll primary to the local native button artwork."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from hd_layout_asset_composition import RESOURCE_SHA256, decode_sprite
from modal_primary_surface_audit import resource_member
from src.patcher.battle_hd_edge_controls import DESCRIPTORS


def audit(raw, archive):
    if len(raw) != 1280*720 or hashlib.sha256(archive).hexdigest() != RESOURCE_SHA256:
        raise ValueError("the primary must be indexed 1280x720 and the archive must match the supported release")
    member = resource_member(archive, ("GFX","BATTLE","BUTTONS.S32"))
    controls = []
    for (x,y), index in zip(DESCRIPTORS, (7,1,3,5,9,12)):
        sprite = decode_sprite(member, index)
        mismatches = []
        opaque = 0
        for offset, pixel in enumerate(sprite.pixels):
            if pixel is None:
                continue
            row, col = divmod(offset, sprite.width)
            opaque += 1
            if raw[(y+row)*1280+x+col] != pixel:
                mismatches.append((x+col,y+row))
        bounds = None
        if mismatches:
            xs, ys = zip(*mismatches)
            bounds = [min(xs), min(ys), max(xs), max(ys)]
        controls.append(dict(origin=[x,y], sprite=index, opaque_pixels=opaque, matching=opaque-len(mismatches),
                             mismatch_bounds=bounds))
    return dict(member_sha256=hashlib.sha256(member).hexdigest(), primary_sha256=hashlib.sha256(raw).hexdigest(),
                controls=controls, lower_five_exact=all(c["matching"] == c["opaque_pixels"] for c in controls[:5]),
                top_exact=controls[5]["matching"] == controls[5]["opaque_pixels"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--primary", required=True, type=Path)
    parser.add_argument("--minimum-res", required=True, type=Path)
    args = parser.parse_args()
    result = audit(args.primary.read_bytes(), args.minimum_res.read_bytes())
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["lower_five_exact"] else 1)
