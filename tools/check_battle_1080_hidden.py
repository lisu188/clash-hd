"""Verify the independently built 1080p battle and map return on a private desktop."""

import argparse
import json
import os
from pathlib import Path
import re
import check_battle_edge_input_hidden as route
from src.patcher import battle_hd_1080 as recipe

STEMS = ("battle", "battle-primary", "map-return-natural-primary", "map-return-primary", "map-return")


def commands(run, probe, meta):
    template = route.commands(run, "", framed_map=True)
    for token, count, new in (
        ("0n1280", 6, "0n1920"),
        ("0n720", 4, "0n1080"),
        ("L?e1000", 5, "L?1fa400"),
        ("ed 00544cfc 00008700", 1, f"ed 00544cfc {860*64:08x}"),
        ("ed 00544d00 00004580", 1, f"ed 00544d00 {458*64:08x}"),
    ):
        if template.count(token) != count:
            raise ValueError("unrecognized inherited battle probe field " + token)
        template = template.replace(token, new)
    for name in ("unit", "building", "recompose", "after_guard", "after_frame", "after_panel", "published"):
        va = meta["return_observers"][name]
        probe += f'bp {va:08x} ".printf \\"BATTLE1080_RETURN_{name.upper()} eax=%d\\\\n\\", @eax; gc"\n'
    # Exact active arena dimensions at command poll establish native real-map capacity.
    anchor = 'bp 0042E501 ".if (@$t15 == 0) { '
    if template.count(anchor) != 1:
        raise ValueError("unexpected native battle poll")
    template = template.replace(
        anchor,
        anchor + '.printf \\"BATTLE1080_FIELD columns=%d rows=%d scroll=(%d,%d) '
        'primary=(%d,%d)\\\\n\\", poi(poi(00532048)+324), poi(poi(00532048)+320), poi(poi(00532048)+328), '
        "poi(poi(00532048)+32c), wo(0051d4c0), wo(0051d4c2); ",
    )
    for stem in ("battle", "map-return"):
        capture = f".writemem {(run/(stem+'.indexed8')).as_posix()} poi(poi(005202e0)+4) L?1fa400"
        if template.count(capture) != 1:
            raise ValueError("unexpected physical capture")
        gate = (
            ".if (poi(005202e0)==0) { .echo BATTLE1080_SURFACE_REJECT; q }; "
            ".if ((wo(poi(005202e0))!=0n1920) | (wo(poi(005202e0)+2)!=0n1080) | "
            "(poi(poi(005202e0)+4)==0)) { .echo BATTLE1080_SURFACE_REJECT; q }; "
        )
        template = template.replace(capture, gate + capture)
    return probe + template


def write_previews(run, captures):
    from PIL import Image
    from hd_layout_asset_composition import RESOURCE_SHA256, resource_member

    archive = (route.host.GAME / "DATA/minimum.res").read_bytes()
    recipe.pe._identity(archive, RESOURCE_SHA256, "palette resource")
    palette = resource_member(archive, "MAP.PAL")[8:]
    for name, digest in captures.items():
        raw = (run / (name + ".indexed8")).read_bytes()
        recipe.pe._identity(raw, digest, "retained surface")
        image = Image.frombytes("P", (1920, 1080), raw)
        image.putpalette(palette)
        with (run / (name + ".png")).open("xb") as stream:
            image.save(stream, format="PNG")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "assets", "proxy"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    host = route.host
    run = host._external(args.output)
    if not re.fullmatch(r"[a-zA-Z0-9_:/.-]+", run.as_posix()) or route.sha(args.proxy) != route.PROXY_SHA:
        raise ValueError("invalid debugger output path or proxy identity")
    original = (host.GAME / "clash95.exe").read_bytes()
    image, meta, probe = recipe.build_candidate(original, "1920x1080")
    host.stage_assets(args.assets, host.asset_inventory(), create=False)
    if route.sha(args.assets / "save/0.dat") != route.SAVE_SHA:
        raise ValueError("unsupported private save")
    run.mkdir(parents=True, exist_ok=False)
    exe = run / "clash95-battle.exe"
    host._new(exe, image)
    host._new(run / "ddraw.dll", args.proxy.read_bytes())
    host._new(run / "session.cdb", commands(run, probe, meta).encode("ascii"))
    env = dict(os.environ, CLASH_PROXY_PRESENT="0", _NT_SYMBOL_PATH=".", _NT_ALT_SYMBOL_PATH="")
    with (run / "stdout.txt").open("xb") as stream:
        with route.OwnedHiddenProcess(
            [host.CDB, "-hd", "-logo", run / "battle.log", "-cf", run / "session.cdb", exe],
            args.assets,
            env,
            stream,
        ) as job:
            job.wait(240)
    log = host._read_log(run / "battle.log")
    markers = (
        "BATTLEEDGE_CONTRACT_PASS",
        "BATTLE_HD_LIFECYCLE_ENTRY",
        "BATTLE_FIRST_PRESENT",
        "BATTLE1080_FIELD",
        "BATTLE_HD_LIFECYCLE_RESULTS_ENTRY",
        "BATTLE_HD_LIFECYCLE_RESULTS_RETURN",
        "BATTLE_RETURN_CLEAR",
        "BATTLE_HD_LIFECYCLE_UNIT_ATTACK_CONTINUATION",
        "BATTLE1080_RETURN_PUBLISHED",
        "BATTLE_HD_LIFECYCLE_MAP_POLL",
        "BATTLE_HD_LIFECYCLE_MAP_REDRAW_RETURNED",
    )
    seen = [re.search("^" + m + r"(?:\s|$)", log, re.M) for m in markers]
    captures = {
        name: route.sha(run / (name + ".indexed8"))
        for name in STEMS
        if (run / (name + ".indexed8")).is_file() and (run / (name + ".indexed8")).stat().st_size == 1920 * 1080
    }
    passed = (
        all(seen)
        and all(a.start() < b.start() for a, b in zip(seen, seen[1:]))
        and len(captures) == len(STEMS)
        and not re.search(r"^(BATTLE_HD_LIFECYCLE_FAIL|BATTLE_AV|BATTLEEDGE_CONTRACT_FAIL)", log, re.M)
    )
    write_previews(run, captures)
    result = dict(
        stage=recipe.STAGE,
        recipe_revision=recipe.REVISION,
        resolution="1920x1080",
        candidate_sha256=meta["candidate_sha256"],
        probe_sha256=meta["probe_sha256"],
        commands_sha256=route.sha(run / "session.cdb"),
        save_sha256=route.SAVE_SHA,
        proxy_sha256=route.PROXY_SHA,
        indexed8=captures,
        passed=bool(passed),
        markers={name: bool(value) for name, value in zip(markers, seen)},
        manual_input_proof=False,
        input="CDB-forced entry, retreat and results callbacks",
        release_ready=False,
    )
    host._json(run / "result.json", result)
    print(json.dumps(result, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
