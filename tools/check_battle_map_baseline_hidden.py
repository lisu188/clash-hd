"""Compare the same saved map before any battle on Classic and the separately playable tactical stage."""

import argparse
import json
import os
from pathlib import Path
import re
import check_battle_edge_input_hidden as route
from src.patcher.hd_multires_minimap_relocation import PARENT_SHA256

EXPECTED = {
    "classic": PARENT_SHA256["classic/1280x720"],
    "tactical": "d4c95f68f21396f4b818d3e8f077944a6715c424b870e04b6a1810b00c03af98",
}


def snapshot(run, label):
    physical = (run / (label + "-e0.indexed8")).as_posix()
    primary = (run / (label + "-primary.indexed8")).as_posix()
    return (
        f".echo MAP_BASELINE_{label.upper()}; "
        ".if ((wo(poi(005202e0)) != 0n1280) | (wo(poi(005202e0)+2) != 0n720) | "
        "(wo(0051d4c0) != 0n1280) | (wo(0051d4c2) != 0n720) | (poi(poi(0051d57c)+48) != 0n1280)) "
        "{ .echo MAP_BASELINE_REJECT_DIMENSIONS; q }; "
        f".writemem {physical} poi(poi(005202e0)+4) L?e1000; "
        f".writemem {primary} poi(poi(0051d57c)+5c) L?e1000; "
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=EXPECTED, required=True)
    for name in ("candidate", "assets", "output", "proxy"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    host = route.host
    run = host._external(args.output)
    if not re.fullmatch(r"[a-zA-Z0-9_:/.-]+", run.as_posix()):
        raise ValueError("use a plain debugger-compatible diagnostic path")
    if route.sha(args.candidate) != EXPECTED[args.variant] or route.sha(args.proxy) != route.PROXY_SHA:
        raise ValueError("unsupported candidate or non-presenting proxy")
    host.stage_assets(args.assets, host.asset_inventory(), create=False)
    if route.sha(args.assets / "save/0.dat") != route.SAVE_SHA:
        raise ValueError("isolated save differs")
    run.mkdir(parents=True, exist_ok=False)
    exe = run / "clash95-compare.exe"
    host._new(exe, args.candidate.read_bytes())
    host._new(run / "ddraw.dll", args.proxy.read_bytes())
    start = route.commands(run, "").split(".echo === Clash95 battle HD forced lifecycle validation ===")[0]
    script = (
        start
        + "\n"
        + 'bp 0040b0c3 ".if (@$t19 == 0) { '
        + snapshot(run, "before")
        + "r @$t19=1; r esp=@esp-4; ed @esp 0040b0c3; r eip=00406fa0; gc } "
        + ".else { "
        + snapshot(run, "redraw")
        + 'q }"\ng\n'
    )
    host._new(run / "map.cdb", script.encode("ascii"))
    env = dict(os.environ, CLASH_PROXY_PRESENT="0", _NT_SYMBOL_PATH=".", _NT_ALT_SYMBOL_PATH="")
    with (run / "stdout.txt").open("xb") as stream:
        with route.OwnedHiddenProcess(
            [host.CDB, "-hd", "-logo", run / "map.log", "-cf", run / "map.cdb", exe], args.assets, env, stream
        ) as job:
            job.wait(180)
    captures = {p.stem: route.sha(p) for p in run.glob("*.indexed8") if p.stat().st_size == 1280 * 720}
    if len(captures) != 4:
        raise ValueError("incomplete before/after-repaint baseline")
    route.write_previews(run, captures)
    result = dict(
        variant=args.variant,
        candidate_sha256=EXPECTED[args.variant],
        save_sha256=route.SAVE_SHA,
        resolution="1280x720",
        proxy_sha256=route.PROXY_SHA,
        indexed8=captures,
        input="forced slot zero",
        battle_entered=False,
        forced_native_map_redraw=True,
        log_sha256=route.sha(run / "map.log"),
    )
    host._json(run / "result.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
