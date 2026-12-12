"""Play out both sides with the native tactical AI, then advance one native adventure-map turn."""

import argparse
import json
import os
from pathlib import Path
import re
import check_battle_completehd_hidden as route

pe = route.recipe.pe
SITES = {
    0x42F2FA: "6915ec0252008f0500",
    0x43CD00: "53515256575583ec04",
    0x42E5A0: "51565783ec0c890424",
    0x42C4E0: "53515256578b154820",
    0x40B0C8: "b8d84c540089eae8fc",
    0x40AA60: "53515256556830c84e",
}


def commands(folder, image, original, meta, probe):
    for data in (original, image):
        view = pe.inspect_pe(data)
        for va, expected in SITES.items():
            signature = bytes.fromhex(expected)
            at = view.file_offset(va - view.image_base, len(signature))
            pe._require(
                data[at : at + len(signature)] == signature, "native battle/turn observer site differs"
            )
    inherited = route.commands(folder, image, meta, "")
    stop = '\nbp 0040b0c8 ".if ((@$t19 == 3)'
    pe._require(inherited.count(stop) == 1, "castle observer boundary differs")
    lines = inherited.split(stop)[0].splitlines()
    obsolete = (
        "bp 0042F2FA ",
        "bp /1 0042f2fa ",
        "bp 0042E501 ",
        "bp 0042DDD7 ",
        "bp 0042E53E ",
        "bp 0042E5A0 ",
    )
    for prefix in obsolete:
        pe._require(sum(s.startswith(prefix) for s in lines) == 1, "ambiguous inherited observer " + prefix)
    lines = [line for line in lines if not line.startswith(obsolete)]
    # These are construction diagnostics for the centered map frame. A completed
    # unit attack with an eliminated opponent can revisit the epilogue. Observe
    # its original caller and later map poll without arming software breakpoints
    # inside the injected epilogue.
    lines = [line for line in lines if "BATTLE1080_RETURN_" not in line]
    # t8/t9 and t13/t14 hold the two controller addresses and original values.
    # No combat-unit fields, damage, survival predicates, or battle result are written.
    present = (
        "r @$t7=1; r @$t15=5; r @$t16=0; r @$t8=poi(005202e4)+(poi(poi(00532048)+344)*0n1423)+22313; "
        "r @$t13=poi(005202e4)+(poi(poi(00532048)+348)*0n1423)+22313; "
        "r @$t9=poi(@$t8); r @$t14=poi(@$t13); "
        ".if ((@$t8==@$t13) | (@$t9>1) | (@$t14>1)) { .echo AIBATTLE_REJECT_CONTROLLERS; q }; "
        "ed @$t8 0; ed @$t13 0; .echo AIBATTLE_NATIVE_CONTROLLERS; "
        f".writemem {(folder/'battle-primary.indexed8').as_posix()} poi(poi(0051d57c)+5c) L?1fa400"
    )
    scan = (
        "r @$t1=0; r @$t2=0; .for (r @$t3=0; @$t3<0n22; r @$t3=@$t3+1) { "
        "r @$t4=poi(00532048)+0n852+@$t3*0n31; .if (wo(@$t4)!=ffff) { "
        ".if (by(@$t4+2)==poi(poi(00532048)+344)) { r @$t1=@$t1+1 } "
        ".elsif (by(@$t4+2)==poi(poi(00532048)+348)) { r @$t2=@$t2+1 } "
        ".else { .echo AIBATTLE_REJECT_GROUP; q } } }"
    )

    def message(label, args):
        return '.printf \\"' + label + '\\\\n\\", ' + args

    before = message(
        "AIBATTLE_INITIAL_GROUPS attacker=%d defender=%d owners=(%d,%d)",
        "@$t1, @$t2, poi(poi(00532048)+344), poi(poi(00532048)+348)",
    )
    ai_turn = message("AIBATTLE_AI_TURN n=%d player=%d", "@$t16, @al")
    outcome = message(
        "AIBATTLE_GROUPS_AT_RESULTS attacker=%d defender=%d result=%d turns=%d", "@$t1, @$t2, @ebp, @$t16"
    )
    lines.extend(
        (
            f'bp /1 0042f2fa "{present}; {scan}; {before}; gc"',
            f'bp 0043cd00 "r @$t16=@$t16+1; .if (@$t16>0n64) {{ .echo AIBATTLE_REJECT_TURN_CAP; q }}; {ai_turn}; gc"',
            f'bp 0042e5a0 "{scan}; {outcome}; ed @$t8 @$t9; ed @$t13 @$t14; .echo AIBATTLE_CONTROLLERS_RESTORED; gc"',
        )
    )
    next_call = (
        ".if ((poi(00532048)!=0) | (poi(005199d8)!=0040ad40)) { .echo AIBATTLE_REJECT_MAP; q }; "
        "r @$t0=poi(005202ec); r @$t1=wo(poi(005202e4)+222f6); r @$t4=@esp; "
        "r @$t15=8; r esp=@esp-4; ed @esp 0040b0c8; r eax=0; r edx=5; r ecx=0; "
        ".echo AIBATTLE_NEXT_PLAYER_CALL; r eip=0040aa60"
    )
    next_return = (
        ".if ((@esp!=@$t4) | (poi(005202ec)==@$t0) | (wo(poi(005202e4)+222f6)<@$t1)"
        " | (poi(00532048)!=0)) { .echo AIBATTLE_REJECT_NEXT_PLAYER; q }; "
        + message(
            "AIBATTLE_NEXT_PLAYER_RETURN old=%d new=%d before_day=%d after_day=%d",
            "@$t0, poi(005202ec), @$t1, wo(poi(005202e4)+222f6)",
        )
        + "; q"
    )
    lines.append(
        f'bp 0040b0c8 ".if ((@$t19==3) & (@$t15==7)) {{ {next_call} }} '
        f'.elsif ((@$t19==3) & (@$t15==8)) {{ {next_return} }}; gc"'
    )
    return probe + "\n".join(lines) + "\ng\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("issued", "output", "assets", "proxy"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    host = route.battle.route.host
    folder = host._external(args.output)
    issued = host._external(args.issued)
    pe._require(re.fullmatch(r"[a-zA-Z0-9_:/.-]+", folder.as_posix()), "plain external CDB output required")
    image = (issued / "candidate.exe").read_bytes()
    original = (host.GAME / "clash95.exe").read_bytes()
    probe = (issued / "probe.cdb").read_bytes()
    metadata = (issued / "candidate.json").read_bytes()
    admission = route.ISSUED_COMBINATIONS.get(pe._sha(metadata))
    pe._require(admission is not None, "unknown issued AI candidate metadata")
    stage, _, expected_probe, _ = admission
    pe._require(
        stage in (route.combined_list, route.castle_return.stage, route.castle_return.mouse_stage),
        "unsupported AI stage",
    )
    for data, expected, purpose in (
        (image, stage.CANDIDATE_SHA256, "candidate"),
        (original, stage.BASE_SHA256, "retail executable"),
        (probe, expected_probe, "complete loaded-byte checks"),
        (args.proxy.read_bytes(), route.battle.route.PROXY_SHA, "nonpresenting proxy"),
    ):
        pe._identity(data, expected, purpose)
    meta = json.loads(metadata)
    setup = commands(folder, image, original, meta, probe.decode("ascii")).encode("ascii")
    host.stage_assets(args.assets, host.asset_inventory(), create=False)
    private_save = args.assets / "save/0.dat"
    pe._require(
        route.battle.route.sha(private_save) == route.battle.route.SAVE_SHA, "isolated reference slot differs"
    )
    live = host._live_save_hashes()
    folder.mkdir(parents=True, exist_ok=False)
    exe = folder / "battle-ai.exe"
    host._new(exe, image)
    host._new(folder / "ddraw.dll", args.proxy.read_bytes())
    host._new(folder / "session.cdb", setup)
    env = dict(os.environ, CLASH_PROXY_PRESENT="0", _NT_SYMBOL_PATH=".", _NT_ALT_SYMBOL_PATH="")
    with (folder / "stdout.txt").open("xb") as stream:
        with route.battle.route.OwnedHiddenProcess(
            [host.CDB, "-hd", "-logo", folder / "battle.log", "-cf", folder / "session.cdb", exe],
            args.assets,
            env,
            stream,
        ) as job:
            job.wait(900)
    log = host._read_log(folder / "battle.log")
    stages = (
        "AIBATTLE_NATIVE_CONTROLLERS",
        "AIBATTLE_INITIAL_GROUPS",
        "AIBATTLE_AI_TURN",
        "AIBATTLE_GROUPS_AT_RESULTS",
        "AIBATTLE_CONTROLLERS_RESTORED",
        "BATTLE_HD_LIFECYCLE_RESULTS_RETURN",
        "BATTLE_HD_LIFECYCLE_OWNER_RESTORED",
        "BATTLE_HD_LIFECYCLE_MAP_POLL",
        "BATTLE_HD_LIFECYCLE_MAP_REDRAW_RETURNED",
        "AIBATTLE_NEXT_PLAYER_CALL",
        "AIBATTLE_NEXT_PLAYER_RETURN",
    )
    observed = [re.search("^" + tag + r"(?: .*)?$", log, re.M) for tag in stages]
    outcome = re.search(
        r"^AIBATTLE_GROUPS_AT_RESULTS attacker=(\d+) defender=(\d+) result=(\d+) turns=(\d+)$", log, re.M
    )
    captures = {
        name: route.battle.route.sha(folder / (name + ".indexed8"))
        for name in ("battle-primary", "map-return-natural-primary", "map-return-primary", "map-return")
        if (folder / (name + ".indexed8")).is_file()
    }
    route.battle.write_previews(folder, captures)
    saved = (
        live == host._live_save_hashes()
        and route.battle.route.sha(private_save) == route.battle.route.SAVE_SHA
    )
    groups = list(map(int, outcome.groups())) if outcome else []
    passed = (
        meta["probe_contract"]["acceptance_marker"] in log.splitlines()
        and all(observed)
        and all(a.start() < b.start() for a, b in zip(observed, observed[1:]))
        and len(groups) == 4
        and (groups[0] == 0) != (groups[1] == 0)
        and groups[2] == 0
        and 1 <= groups[3] <= 64
        and len(captures) == 4
        and saved
        and job.cleanup.get("job_empty")
        and job.cleanup.get("handles_closed")
        and not re.search(
            r"^(AIBATTLE_REJECT|BATTLE_AV|BATTLE_HD_LIFECYCLE_FAIL|HDMULTI_INCOMPLETE)", log, re.M
        )
    )
    result = dict(
        passed=bool(passed),
        resolution=stage.RESOLUTION,
        stage=stage.STAGE,
        candidate_sha256=stage.CANDIDATE_SHA256,
        probe_sha256=expected_probe,
        commands_sha256=pe._sha(setup),
        proxy_sha256=route.battle.route.PROXY_SHA,
        save_sha256=route.battle.route.SAVE_SHA,
        observed=[m.group() if m else None for m in observed],
        groups_at_results=groups,
        ai_turns=re.findall(r"^AIBATTLE_AI_TURN n=(\d+) player=(\d+)$", log, re.M),
        indexed8=captures,
        cleanup=job.cleanup,
        live_saves_unchanged=saved,
        battle_entry="debugger-positioned adjacent armies and invoked native Unit_Attack",
        controller="both players temporarily use the native tactical AI",
        next_turn="debugger-invoked native nextPlayer",
        player_driven_victory=False,
        visible_wrapper_proof=False,
        promotion_ready=False,
    )
    host._json(folder / "result.json", result)
    print(json.dumps(result, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
