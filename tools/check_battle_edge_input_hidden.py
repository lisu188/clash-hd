"""Replay the disclosed forced battle entry, retreat and map return on a hidden desktop."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.patcher import battle_hd_edge_input as battle
import hd_multires_hidden_session as host
from hidden_soak_probe_composition import START_ANIMS_BREAKPOINTS, load_mouse_raw
from owned_hidden_process import OwnedHiddenProcess

PROXY_SHA = "d7132c03706a9d25de1c45235c890d173f2b9d3866bdce4dd2a0a1e8cd49c619"
SAVE_SHA = "4f2182409d209985a527f07c4116b19e44332416698d6acb0a3d35ae68db8a89"


def commands(run, canonical_probe, *, framed_map=False):
    base = (ROOT / "probes/cdb/render/clash95_surface_dump_probe.cdb").read_text()
    lifecycle = (ROOT / "probes/cdb/battle/clash95_battle_hd_lifecycle_extra.cdb").read_text()
    # Keep only startup/acquire and native menu/load hooks. The battle
    # lifecycle owns all scratch registers once the initial map starts.
    start = base.index('bp 00401DDA')
    end = base.index('bp 00406FA0')
    menu = base[start:end].replace("__START_ANIMS_BP__", START_ANIMS_BREAKPOINTS)
    x, y = load_mouse_raw(0)
    for token, value in (("00004b00", f"{540*64:08x}"), ("00003680", f"{278*64:08x}"),
                         ("__LOAD_SLOT__", "0"), ("__LOAD_MOUSE_RAW_X__", x), ("__LOAD_MOUSE_RAW_Y__", y),
                         ("__PRE_ENTRY_LOAD_COORD_ACTION__", ""), ("__VISIBILITY_PLAYGAME_ACTION__", "")):
        menu = menu.replace(token, value)
    raw = (run / "battle.indexed8").as_posix()
    after = (run / "map-return.indexed8").as_posix()
    def primary(stem):
        return (".if ((poi(0051d57c) != 0) & (wo(0051d4c0) == 0n1280) & (wo(0051d4c2) == 0n720)) { "
                ".if ((poi(poi(0051d57c)+48) == 0n1280) & (poi(poi(0051d57c)+5c) != 0)) { "
                f".writemem {(run/(stem+'.indexed8')).as_posix()} poi(poi(0051d57c)+5c) L?e1000; }}; }}; ")
    point = 'bp 0042E501 ".if (@$t15 == 0) { '
    if lifecycle.count(point) != 1:
        raise ValueError("native command poll anchor changed")
    lifecycle = lifecycle.replace(point, point + primary("battle-primary"))
    if framed_map:
        poll = ".echo BATTLE_HD_LIFECYCLE_FORCE_MAP_REDRAW owner=00406fa0;"
        if lifecycle.count(poll) != 1:
            raise ValueError("native post-battle poll anchor changed")
        lifecycle = lifecycle.replace(poll,primary("map-return-natural-primary") + poll)
        cursor = ('.if (poi(00544d14) != 0) { .printf \\"BATTLE_FRAMED_CURSOR sprite=%d xy=(%d,%d) '
                  'visible=%d\\\\n\\", poi(poi(00544d14))+poi(poi(00544d14)+20), poi(00544d08), '
                  'poi(00544d0c), poi(00544d10); }; ')
        lifecycle = lifecycle.replace("__SURFACE_DUMP_ACTION__",cursor+"__SURFACE_DUMP_ACTION__")
    lifecycle = lifecycle.replace("__SURFACE_DUMP_ACTION__", primary("map-return-primary")
                                  + f".writemem {after} poi(poi(005202e0)+4) L?e1000; q")
    if "__" in menu or "__" in lifecycle:
        raise ValueError("unresolved battle lifecycle probe input")
    return "\n".join([canonical_probe, 'sxe -c ".echo BATTLE_AV; .exr -1; r; kb; q" av',
        *(f"r @$t{i}=0" for i in range(20)), menu, lifecycle,
        f'bp /1 0042f2fa ".echo BATTLE_FIRST_PRESENT; .writemem {raw} poi(poi(005202e0)+4) L?e1000; gc"',
        'bp /1 00563300 ".echo BATTLE_RETURN_CLEAR; gc"', "g", ""])


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_previews(run, captures):
    from PIL import Image
    from hd_layout_asset_composition import RESOURCE_SHA256, resource_member
    archive = (host.GAME / "DATA/minimum.res").read_bytes()
    if hashlib.sha256(archive).hexdigest() != RESOURCE_SHA256:
        raise ValueError("unsupported palette archive")
    palette = resource_member(archive, "MAP.PAL")[8:]
    for stem, digest in captures.items():
        raw = (run / (stem+".indexed8")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest or len(raw) != 1280*720:
            raise ValueError("captured surface changed")
        image = Image.frombytes("P", (1280,720), raw)
        image.putpalette(palette)
        with (run / (stem+".png")).open("xb") as stream:
            image.save(stream, format="PNG")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--framed-map", action="store_true", help="verify the separately generated Framed map successor")
    for name in ("candidate", "proxy", "assets", "output"):
        parser.add_argument("--"+name, required=True, type=Path)
    args = parser.parse_args()
    run = host._external(args.output)
    if not re.fullmatch(r"[a-zA-Z0-9_:/.-]+", run.as_posix()):
        raise ValueError("diagnostic directory needs a plain debugger-compatible path")
    original = (host.GAME / "clash95.exe").read_bytes()
    recipe = battle
    if args.framed_map:
        from src.patcher import battle_hd_framed as recipe
    image, metadata, probe = recipe.build_candidate(original, "1280x720")
    if args.candidate.read_bytes() != image or sha(args.proxy) != PROXY_SHA:
        raise ValueError("launcher candidate or known non-presenting proxy differs")
    host.stage_assets(args.assets, host.asset_inventory())
    if sha(args.assets / "save/0.dat") != SAVE_SHA:
        raise ValueError("isolated save differs")
    run.mkdir(parents=True, exist_ok=False)
    exe = run / "clash95-battle.exe"
    host._new(exe, image)
    host._new(run / "ddraw.dll", args.proxy.read_bytes())
    if args.framed_map:
        for key in ("unit","building","recompose","after_guard","after_frame","after_panel","published"):
            va = metadata["return_observers"][key]
            probe += (f'bp {va:08x} ".printf \\"BATTLE_FRAMED_{key.upper()} eax=%d owner=%p post=%p '
                      'lower=%p tip=%p bounds=(%d,%d,%d,%d)\\\\n\\", @eax, poi(005199d8), poi(00526990), '
                      'poi(00526994), poi(00526ef4), poi(00526ef8), poi(00526efc), poi(00526f00), '
                      'poi(00526f04); gc"\n')
    host._new(run / "session.cdb", commands(run, probe,framed_map=args.framed_map).encode("ascii"))
    log = run / "battle.log"
    env = dict(os.environ, CLASH_PROXY_PRESENT="0", _NT_SYMBOL_PATH=".", _NT_ALT_SYMBOL_PATH="")
    with (run / "cdb-stdout.txt").open("xb") as stream:
        with OwnedHiddenProcess([host.CDB,"-hd","-logo",log,"-cf",run/"session.cdb",exe],
                                args.assets,env,stream) as job:
            job.wait(180)
    logged = host._read_log(log)
    markers = ("BATTLEEDGE_CONTRACT_PASS", "BATTLE_HD_LIFECYCLE_ENTRY", "BATTLE_FIRST_PRESENT",
               "BATTLE_HD_LIFECYCLE_RESULTS_ENTRY", "BATTLE_HD_LIFECYCLE_RESULTS_RETURN",
               "BATTLE_RETURN_CLEAR", "BATTLE_HD_LIFECYCLE_UNIT_ATTACK_CONTINUATION",
               "BATTLE_HD_LIFECYCLE_MAP_POLL", "BATTLE_HD_LIFECYCLE_MAP_REDRAW_RETURNED")
    seen = [re.search(r"^"+m+r"(?:\s|$)",logged,re.M) for m in markers]
    passed = all(seen) and all(a.start()<b.start() for a,b in zip(seen,seen[1:]))
    passed = bool(passed and not re.search(r"^(BATTLE_AV|BATTLE_HD_LIFECYCLE_FAIL|BATTLEEDGE_CONTRACT_FAIL)",logged,re.M))
    captures = {}
    stems = ["battle", "battle-primary", "map-return", "map-return-primary"]
    if args.framed_map:
        stems.append("map-return-natural-primary")
    for stem in stems:
        path = run / (stem+".indexed8")
        if path.is_file() and path.stat().st_size == 1280*720:
            captures[stem] = sha(path)
    write_previews(run, captures)
    result = dict(stage=recipe.STAGE, candidate_sha256=metadata["candidate_sha256"], resolution="1280x720",
                  proxy_sha256=PROXY_SHA, save_sha256=SAVE_SHA, commands_sha256=sha(run/"session.cdb"),
                  passed=passed and len(captures)==len(stems), markers={m:bool(found) for m,found in zip(markers,seen)},
                  indexed8=captures, input="CDB-forced menu, battle, retreat and results callbacks",
                  live_input_verified=False, release_ready=False)
    if args.framed_map:
        result["recomposition_published"] = bool(re.search(r"^BATTLE_FRAMED_PUBLISHED ",logged,re.M))
    host._json(run/"result.json",result)
    print(json.dumps(result,indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
