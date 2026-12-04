"""Verify Complete HD battle, ordinary map return, then owned castle and school in one hidden process."""

import argparse
import json
import os
from pathlib import Path
import re
import struct
import check_battle_1080_hidden as battle
import framed_modal_canvas_probe as modal
import battle_castle_return as castle_return
from src.patcher import battle_hd_complete as recipe
from src.patcher import battle_hd_complete_v2 as native_present
from src.patcher import battle_hd_complete_facilities as combined
from src.patcher import battle_hd_complete_facilities_list as combined_list
from src.patcher.framed_modal_canvas import STATE


def commands(run, image, meta, probe, facility="school"):
    route = battle.commands(run, "", meta)
    pe = recipe.pe
    view = pe.inspect_pe(image)
    base = meta["allocation"]["code_va"]
    state = meta["allocation"]["state_va"]
    for token, target, count in (
        ("00563300", base + 0x1300, 1),
        ("00566533", base + 0x4533, 2),
        ("00566800", state, 2),
        ("00566804", state + 4, 1),
    ):
        pe._require(route.count(token) == count, "ambiguous inherited tactical observer")
        route = route.replace(token, f"{target:08x}")
    stop = f".writemem {(run/'map-return.indexed8').as_posix()} poi(poi(005202e0)+4) L?1fa400; q"
    pe._require(route.count(stop) == 1, "missing natural battle return")
    route = route.replace(stop, stop.removesuffix("q") + "r @$t19=3; r @$t15=7")
    destination = modal.ROUTES[facility]
    for va, expected in {
        0x40B0C8: "b8d84c540089ea",
        0x42239A: "e801eb030089f231c9b8d84c5400",
        modal.LOOP: modal.COMMON[modal.LOOP],
        modal.GATE: modal.COMMON[modal.GATE],
        modal.CALLBACK: modal.COMMON[modal.CALLBACK],
        destination.entry_va: destination.entry_bytes,
        destination.branch_va: "b9" + struct.pack("<I", destination.entry_va).hex(),
        destination.present_call_va: "e8"
        + struct.pack("<i", modal.PRESENT - destination.stop_va).hex()
        + destination.return_bytes,
    }.items():
        raw = bytes.fromhex(expected)
        at = view.file_offset(va - view.image_base, len(raw))
        pe._require(image[at : at + len(raw)] == raw, "castle observer bytes differ at " + hex(va))
    lines = [
        r'bp 0040b0c8 ".if ((@$t19 == 3) & (@$t15 == 7)) { .if ((poi(005202e4) == 0) | (poi(005202e0) == 0) | (poi(00532048) != 0) | (poi(005199d8) != 0040ad40)) { .echo COMPLETE_BATTLE_REJECT_MAP; q }; r @$t1=poi(005202e4)+7c6ea; .if ((by(@$t1+2)>4) | (by(@$t1)>=poi(poi(005202e4)+222e0)) | (by(@$t1+1)>=poi(poi(005202e4)+222e4))) { .echo COMPLETE_BATTLE_REJECT_OWNER; q }; r @$t16=@$tid; r @$t17=@esp-4; r @$t15=8; .echo COMPLETE_BATTLE_CASTLE_CALL; r esp=@$t17; ed @esp 0040b0c8; r eax=0; r eip=00422180 }; gc"',
        r'bp 0042239f ".if ((@$t16 == @$tid) & (@esp == (@$t17-0n56)) & (poi(@$t17) == 0040b0c8) & (poi(00526a64)==@$t1)) { .echo COMPLETE_BATTLE_CASTLE_OVERVIEW; r @$t0=4; r @$t4=@$t17; r @$t2=@$tid; gc } .else { .echo COMPLETE_BATTLE_REJECT_OVERVIEW; q }"',
    ]
    _, legacy = modal._legacy_commands(destination, 1920, 1080, 0, "existing_flags")
    for index in range(84, 89):
        va, body = legacy[index]
        lines.append(f'bp {va:08x} "{body}"')
    owner = meta["modal_state_va"]

    def field(name):
        return f"poi({owner+STATE[name]:08x})"

    guard = [
        f"(@$t0==9)",
        "(@$tid==@$t16)",
        f"(@esp==(@$t6-0n{destination.local_stack_bytes}))",
        "(poi(@$t6)==0042262e)",
        f"({field('phase')}==1)",
        f"({field('owner_tid')}==@$tid)",
        f"({field('root_esp')}==@$t17)",
        f"({field('fault')}==0)",
        f"({field('allocations')}==1)",
        f"({field('frees')}==0)",
        f"({field('mirrors')}==3)",
        f"(poi(005202e0)=={field('native')})",
    ]
    copies = []
    for name, w, h in (("native", 640, 480), ("physical", 1920, 1080)):
        surf = field(name)
        pixels = field(name + "_pixels")
        guard.extend(
            (f"(wo({surf})==0n{w})", f"(wo({surf}+2)==0n{h})", f"(poi({surf}+4)=={pixels})", f"({pixels}!=0)")
        )
        copies.append(f".writemem {(run/(facility+'-'+name+'.indexed8')).as_posix()} {pixels} L?{w*h:x}")
    guard.extend(
        (
            "(wo(0051d4c0)==0n1920)",
            "(wo(0051d4c2)==0n1080)",
            "(poi(0051d57c)!=0)",
            "(poi(poi(0051d57c)+48)==0n1920)",
            "(poi(poi(0051d57c)+5c)!=0)",
        )
    )
    # Read the 256 PALETTEENTRYs from the actual attached surface while the facility owns it.
    # On a round trip, the proxy's last palette on disk already belongs to the map.
    surface = "poi(poi(0051d57c)+a4)"
    palette = f"poi({surface}+1c)"
    guard.extend((f"({surface}!=0)", f"({palette}!=0)"))
    copies.append(f".writemem {(run/(facility+'-palette.bin')).as_posix()} {palette}+c L?400")
    copies.append(
        f".writemem {(run/(facility+'-primary.indexed8')).as_posix()} poi(poi(0051d57c)+5c) L?1fa400"
    )
    action = "; ".join(copies)
    lines.append(
        f'bp {destination.stop_va:08x} ".if ({" & ".join(guard)}) {{ .echo COMPLETE_BATTLE_{facility.upper()}_PRESENT; {action}; q }} .else {{ .echo COMPLETE_BATTLE_REJECT_{facility.upper()}; q }}"'
    )
    pe._require(route.endswith("\ng\n"), "missing final execution boundary")
    chunks = meta["probe_contract"]["required_chunks"]
    admission = f".if ((@$t19 == 0) | (@$t18 != 0n{chunks})) {{ .echo COMPLETE_BATTLE_REJECT_BYTES; q }}\n"
    return probe + admission + route[:-2] + "\n".join(lines) + "\ng\n"


FULL_PROBE_SHA256 = "2840127b9d6c9b5e04fd8b2350c36bbe2d4d1b2b7666069b86f498e0396b5ef5"
NATIVE_PRESENT_PROBE = "040de0c7d0fc7b6fa0859a64d6d3b8538ec37be6d2bb73d96c26db008a11607b"


COMBINED_PROBE = "60c523c45531c39a6a7e5d8e303d5794b8cc41d7293695f19e7d2b685b478d1c"


ISSUED_COMBINATIONS = {
    "c545fd2af60a05b14fda6fdeeb8456a2e09ebf2137746f273fed4b142d2b4691": (
        castle_return.panel_stage,
        castle_return.panel_stage.PARENT_SHA256,
        castle_return.panel_stage.PROBE_SHA256,
        19665,
    ),
    "37b71a08bb57e28df09ab02b5453cdfc67a8f40fd40f2ef4065d610c82f4a00c": (
        castle_return.mouse_stage,
        castle_return.mouse_stage.PARENT_SHA256,
        "a2b7a13ddf0677ca243ce2e51b0b6a5150d0c17c1e6bb98d0de4d13a89cc621a",
        19665,
    ),
    "8c94f37425922041b2b8adc20287d57c34430e9cb73ef9efeecda3ac0c50a0d9": (
        castle_return.stage,
        castle_return.stage.PARENT_SHA256,
        "3c9a0fc38bf52ef49488fcc01173545f84535e59702b9b83c24073a0e099c96d",
        19665,
    ),
    "08483c614bb81d2fe8af54ec120d57efab0e2a430d6def331125accdf35e2dee": (
        combined,
        recipe.install.FACILITY_PARENT_SHA256,
        COMBINED_PROBE,
        18182,
    ),
    "33d8363bf9110f9d093fd5720c7a05edb3c19ece10855835c097463284ba5859": (
        combined_list,
        combined_list.PARENT_SHA256,
        "96fb5640608ea22570b1c97c43ced329628cf3d1f27c460acdcc1c53dc17cada",
        18939,
    ),
}


def retained_build(original, directory, battle_image):
    """Reconstruct the native run from two previously issued, hash-bound parent files."""
    host = battle.route.host
    directory = host._external(directory)
    pe = recipe.pe
    parent = (directory / "clash95_hd.exe").read_bytes()
    ancestry = json.loads((directory / "candidate.json").read_bytes())
    image, _, allocation, observers = recipe._compose(original, battle_image.read_bytes(), parent, ancestry)
    view = pe.inspect_pe(image)
    state = next(s for s in view.sections if s.name.rstrip(b"\0") == b".hdstate")
    meta = dict(
        stage=recipe.STAGE,
        profile="completehd",
        resolution="1920x1080",
        candidate_sha256=pe._sha(image),
        predecessor_candidate_sha256=recipe.install.PARENT_SHA256,
        battle_donor_sha256=recipe.framed.CANDIDATE_SHA256,
        allocation=allocation,
        return_observers=observers,
        modal_state_va=view.image_base + state.rva,
    )
    generic = recipe.bounds.predecessor.parent
    reads = recipe.bounds.predecessor._inherited_reads(view, ancestry["probe_contract"])
    probe, contract = generic.render_probe(image, meta, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + generic.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "incorrect probe marker")
    marker = old.removesuffix(suffix) + " revision=" + recipe.REVISION
    probe = probe.replace(old, marker)
    pe._identity(probe.encode(), FULL_PROBE_SHA256, "full normal constructor's 1080p Complete HD probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=FULL_PROBE_SHA256)
    return image, meta, probe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("output", "assets", "proxy"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--verified-parent-directory", type=Path)
    parser.add_argument("--verified-battle-image", type=Path)
    versions = parser.add_mutually_exclusive_group()
    versions.add_argument("--native-present", action="store_true")
    versions.add_argument("--combined-issued-directory", type=Path)
    parser.add_argument("--facility", choices=("school", "peasants"), default="school")
    parser.add_argument("--return-from-peasants", action="store_true")
    args = parser.parse_args()
    host = battle.route.host
    run = host._external(args.output)
    pe = recipe.pe
    pe._require(
        re.fullmatch(r"[a-zA-Z0-9_:/.-]+", run.as_posix())
        and battle.route.sha(args.proxy) == battle.route.PROXY_SHA,
        "unsupported output or nonpresenting proxy",
    )
    original = (host.GAME / "clash95.exe").read_bytes()
    if args.combined_issued_directory:
        pe._require(
            not args.verified_parent_directory and not args.verified_battle_image,
            "combined issue and other parent options cannot be used together",
        )
        folder = host._external(args.combined_issued_directory)
        image = (folder / "candidate.exe").read_bytes()
        probe = (folder / "probe.cdb").read_bytes().decode("ascii")
        metadata = (folder / "candidate.json").read_bytes()
        admission = ISSUED_COMBINATIONS.get(pe._sha(metadata))
        pe._require(admission is not None, "unknown issued Complete HD tactical and facilities metadata")
        stage_owner, facility_parent, expected_probe, required_chunks = admission
        meta = json.loads(metadata)
        pe._identity(original, stage_owner.BASE_SHA256, "retail executable")
        pe._identity(image, stage_owner.CANDIDATE_SHA256, "issued tactical and facilities candidate")
        pe._identity(probe.encode(), expected_probe, "combined full initial-image probe")
        view = pe.inspect_pe(image)
        addresses = {s.name.rstrip(b"\0"): view.image_base + s.rva for s in view.sections}
        pe._require(
            meta["stage"] == stage_owner.STAGE
            and meta["recipe_revision"] == stage_owner.REVISION
            and meta["resolution"] == stage_owner.RESOLUTION
            and meta["candidate_sha256"] == stage_owner.CANDIDATE_SHA256
            and meta["original_sha256"] == stage_owner.BASE_SHA256
            and meta["probe_sha256"] == expected_probe
            and meta["predecessor_candidate_sha256"] == facility_parent
            and meta["battle_donor_sha256"] == recipe.framed.CANDIDATE_SHA256
            and meta["allocation"]["code_va"] == addresses[b".hdbtl"]
            and meta["allocation"]["state_va"] == addresses[b".hdbstat"]
            and meta["modal_state_va"] == addresses[b".hdstate"]
            and meta["probe_contract"]["required_chunks"] == required_chunks
            and probe.count(meta["probe_contract"]["acceptance_marker"]) == 1,
            "combined candidate metadata differs from authenticated images",
        )
    else:
        if args.verified_parent_directory or args.verified_battle_image:
            pe._require(
                args.verified_parent_directory and args.verified_battle_image, "both issued parents required"
            )
            image, meta, probe = retained_build(
                original, args.verified_parent_directory, args.verified_battle_image
            )
        else:
            image, meta, probe = recipe.build_candidate(original, "1920x1080")
        pe._identity(probe.encode(), FULL_PROBE_SHA256, "frozen source-issued probe")
        stage_owner = native_present if args.native_present else recipe
        if args.native_present:
            image, meta, probe = native_present.reissue(original, image, meta)
            pe._identity(probe.encode(), NATIVE_PRESENT_PROBE, "physical tactical probe")
    host.stage_assets(args.assets, host.asset_inventory(), create=False)
    pe._require(
        battle.route.sha(args.assets / "save/0.dat") == battle.route.SAVE_SHA, "unsupported isolated slot"
    )
    run.mkdir(parents=True, exist_ok=False)
    exe = run / "clash95-battle.exe"
    host._new(exe, image)
    host._new(run / "ddraw.dll", args.proxy.read_bytes())
    session = commands(run, image, meta, probe, args.facility)
    if args.return_from_peasants:
        pe._require(args.facility == "peasants", "return-from-peasants requires the Peasants route")
        session = castle_return.extend(session, run, image, meta)
    host._new(run / "session.cdb", session.encode("ascii"))
    env = dict(os.environ, CLASH_PROXY_PRESENT="0", _NT_SYMBOL_PATH=".", _NT_ALT_SYMBOL_PATH="")
    original_saves = host._live_save_hashes()
    with (run / "stdout.txt").open("xb") as stream:
        with battle.route.OwnedHiddenProcess(
            [host.CDB, "-hd", "-logo", run / "battle.log", "-cf", run / "session.cdb", exe],
            args.assets,
            env,
            stream,
        ) as job:
            job.wait(900)
    log = host._read_log(run / "battle.log")
    facility_stems = tuple(args.facility + "-" + layer for layer in ("native", "physical", "primary"))
    return_stems = (*castle_return.STEMS, castle_return.OFFSCREEN) if args.return_from_peasants else ()
    stems = (*battle.STEMS, *facility_stems, *return_stems)
    captures = {}
    for name in stems:
        path = run / (name + ".indexed8")
        size = 640 * 480 if name == facility_stems[0] else 1920 * 1080
        if path.is_file() and path.stat().st_size == size:
            captures[name] = battle.route.sha(path)
    markers = (
        meta["probe_contract"]["acceptance_marker"],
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
        "COMPLETE_BATTLE_CASTLE_CALL",
        "COMPLETE_BATTLE_CASTLE_OVERVIEW",
        f"COMPLETE_BATTLE_{args.facility.upper()}_PRESENT",
        *(castle_return.MARKERS if args.return_from_peasants else ()),
    )
    log_lines = [
        line.removeprefix(
            "Some commands were skipped because previous commands caused target execution inside an event handler."
        )
        for line in log.splitlines()
    ]
    seen = [
        next((i for i, line in enumerate(log_lines) if line == key or line.startswith(key + " ")), None)
        for key in markers
    ]
    saved = (
        original_saves == host._live_save_hashes()
        and battle.route.sha(args.assets / "save/0.dat") == battle.route.SAVE_SHA
    )
    passed = (
        all(i is not None for i in seen)
        and all(a < b for a, b in zip(seen, seen[1:]))
        and len(captures) == len(stems)
        and saved
        and job.cleanup.get("handles_closed")
        and job.cleanup.get("job_empty")
        and not re.search(
            r"^(BATTLE_CASTLE_REJECT|COMPLETE_BATTLE_REJECT|BATTLE_HD_LIFECYCLE_FAIL|BATTLE_AV|HDMULTI_INCOMPLETE)",
            log,
            re.M,
        )
    )
    battle.write_previews(run, {k: v for k, v in captures.items() if k in (*battle.STEMS, *return_stems)})
    facility_palette = run / (args.facility + "-palette.bin")
    palette_sha = battle.route.sha(facility_palette) if facility_palette.is_file() else None
    for stem in facility_stems:
        if stem not in captures:
            continue
        from PIL import Image

        palette = facility_palette.read_bytes()
        pe._require(len(palette) == 1024, "live palette size differs")
        pic = Image.frombytes(
            "P",
            (640, 480) if stem == facility_stems[0] else (1920, 1080),
            (run / (stem + ".indexed8")).read_bytes(),
        )
        pic.putpalette(b"".join(palette[i : i + 3] for i in range(0, 1024, 4)))
        with (run / (stem + ".png")).open("xb") as stream:
            pic.save(stream, format="PNG")
    result = dict(
        facility=args.facility,
        facility_palette_sha256=palette_sha,
        requested_facility_return=args.return_from_peasants,
        returned_from_facility=bool(args.return_from_peasants and passed),
        castle_map_copy_sites=[
            va
            for va in meta.get("guarded_map_presentation_calls", ())
            if f"BATTLE_CASTLE_COPY_{va:08X}" in log_lines
        ],
        stage=stage_owner.STAGE,
        recipe_revision=stage_owner.REVISION,
        resolution=recipe.RESOLUTION,
        candidate_sha256=meta["candidate_sha256"],
        probe_sha256=meta["probe_sha256"],
        commands_sha256=battle.route.sha(run / "session.cdb"),
        save_sha256=battle.route.SAVE_SHA,
        proxy_sha256=battle.route.PROXY_SHA,
        parent_sha256=meta["predecessor_candidate_sha256"],
        battle_donor_sha256=meta["battle_donor_sha256"],
        indexed8=captures,
        passed=bool(passed),
        markers=dict(zip(markers, (i is not None for i in seen))),
        cleanup=job.cleanup,
        live_saves_unchanged=saved,
        manual_input_proof=False,
        visible_wrapper_proof=False,
        promotion_ready=False,
    )
    host._json(run / "result.json", result)
    print(json.dumps(result, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
