#!/usr/bin/env python3
"""Replay one pinned CompleteHD step on a private Windows desktop with audio off.

Read-only unless --execute is present. Supply the report and two reviewed
hashes from a successful local v2 --smoke-only run. Never run a command
file or an executable named by a report. Use the rebuilt script, authenticated
candidate and the memory proxy from that fixed smoke directory.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import time
import uuid

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import completehd_muted as muted
from completehd_muted import require, v1, v2
import matrix_continuity_lanes as continuity
import matrix_soak_lanes as soak

MAX_SOURCE = 4 * 1024 * 1024


def routes():
    steps = {f"{route}-{seconds}": (route, seconds, soak.PAN_EXTRA if route == "map-pan" else None)
             for lane in soak.SCHEDULE.values() for _, route, seconds in lane}
    steps.update({name: ("map-idle", 120, spec) for lane in continuity.SCHEDULE.values() for name, spec in lane})
    require(set(steps) == set(muted.COMMANDS), "The fixed schedule changed.")
    return steps


def step_spec(step, pre):
    route, seconds, request = routes()[step]
    extra = v1.route_extras.prepare(request, route=route, duration=seconds) if request else None
    require((pre.get("route"), pre.get("duration_sec"), pre.get("route_extra")) == (route, seconds, extra),
            "Step differs from the preflight.")
    require(pre.get("load_slot") == (None if route == "menu-idle" else extra["load_slot"] if extra else 0),
            "Load slot differs from the fixed route.")
    return route, seconds, extra


def scripts(step, pre, loaded, metadata):
    image, probe = loaded["executable"][1], loaded["probe"][1]
    muted.check_identity(pre["identity"])
    muted.check_image(image, probe)
    route, seconds, extra = step_spec(step, pre)
    if route == "menu-idle":
        normal = v1.command_script(probe, pre["identity"], metadata, hidden_menu_entry=True)
    else:
        template = v1.qualification.read_file(ROOT / v1.SOAK_TEMPLATE, v1.soak_composition.MAX_TEMPLATE_BYTES)
        normal = v2.map_command_script(probe, pre["identity"], metadata, route=route, duration=seconds,
                                       soak_template=template, extra=extra, extra_template=v1._extra_template(extra))
    command = muted.compose(probe, normal)
    require(v1._sha(command) == muted.COMMANDS[step], "Unreviewed muted command stream.")
    return v1.command_script(probe, pre["identity"], metadata, smoke_only=True), command


def artifact(path, digest):
    return dict(path=str(path), sha256=digest)


def check_smoke(report, folder, pre, smoke_script, proxy_sha):
    require(report.get("schema") == v2.SCHEMA and report.get("diagnostic_scope") == "initial_image_only"
            and report.get("smoke_only") is True and report.get("executed") is True
            and report.get("diagnostic_passed") is True and report.get("failures") == []
            and report.get("initial_image_bytes_verified") is True and report.get("live_saves_unchanged") is True
            and report.get("launch_artifacts_unchanged") is True and report.get("input_injected") is False
            and report.get("cleanup", {}).get("cleanup_verified") is True
            and report.get("proxy_build_cleanup", {}).get("cleanup_verified") is True,
            "The reviewed initial smoke did not pass and clean up.")
    require(all(report.get(k) == pre[k] for k in ("bundle", "bundle_sha256", "identity", "cdb", "asset_root"))
            and report.get("run_directory") == str(folder) and report.get("proxy_sha256") == proxy_sha,
            "The smoke report describes a different runtime.")
    require(report.get("producer_source_hashes") == {k: pre["producer_source_hashes"][k] for k in v2.PRODUCER_SOURCES},
            "Smoke producer sources changed.")
    pinned = dict(debugger=pre["cdb"],
                  candidate=artifact(folder / "clash95_hd_session.exe", pre["identity"]["candidate_sha256"]),
                  canonical_probe=artifact(folder / "candidate.cdb", pre["identity"]["probe_sha256"]),
                  memory_proxy=artifact(folder / "ddraw.dll", proxy_sha),
                  session_commands=artifact(folder / "session.cdb", v1._sha(smoke_script)))
    require(pinned == report.get("launch_artifacts"), "Unexpected smoke artifacts or command stream.")
    return pinned


def smoke_proxy(pre, metadata, smoke_script):
    ref = pre["initial_smoke"]
    index = v1.qualification.plain_path(Path(ref["path"]))
    raw = v1.qualification.read_file(index, 2 * 1024 * 1024)
    require(index.name == "session-report.json" and v1._sha(raw) == ref["sha256"], "Unexpected smoke report.")
    report = v1.qualification.policy.parse_evidence_json(raw, "v2 initial smoke")
    folder, digest = index.parent, pre["proxy_sha256"]
    pinned = check_smoke(report, folder, pre, smoke_script, digest)
    v1.verify_launch_artifacts(pinned)
    raw = v1.qualification.read_file(folder / "cdb.log", v1.MAX_LOG)
    require(report.get("retained_log") == dict(path="cdb.log", sha256=v1._sha(raw), bytes=len(raw)),
            "Smoke log changed.")
    text = raw.decode("latin-1").replace("\r\n", "\n")
    observed = v1.parse_observations(text, pre["identity"], metadata)
    pid = next(p["pid"] for p in report["native_processes"] if p["role"] == "candidate")
    require(observed["initial_image_bytes_verified"] and not observed["failures"]
            and observed["target"] == dict(pid=pid, base=v1.MAP_IMAGE_BASE) and observed["menu"] is None
            and text.splitlines().count("HDSESSION_INITIAL_SMOKE_COMPLETE") == 1, "Smoke startup markers differ.")
    proxy = folder / "ddraw.dll"
    require(v1._pe_x86(proxy) == digest, "Unexpected memory proxy.")
    return v1.qualification.read_file(proxy, 32 * 1024 * 1024)


def verify_inputs(pre, context):
    for group in (context["source_hashes"], pre["producer_source_hashes"]):
        for name, expected in group.items():
            require(v1._file_sha(ROOT / name, MAX_SOURCE) == expected, f"Source changed since preflight {name}")
    require(v1._file_sha(Path(pre["bundle"])) == pre["bundle_sha256"]
            and v1._file_sha(v1.GAME / "clash95.exe") == pre["identity"]["base_sha256"]
            and v1._pe_x86(v1.CDB) == pre["cdb"]["sha256"], "Changed game, bundle or CDB.")
    require(v1._file_sha(Path(pre["initial_smoke"]["path"])) == pre["initial_smoke"]["sha256"],
            "Initial smoke receipt changed.")
    assets = Path(pre["asset_root"])
    require(v1._file_sha(assets / "asset-stage.json") == pre["asset_manifest_sha256"],
            "Asset manifest changed.")
    muted.check_options(assets / "options.cfg")
    require(not any(p.suffix.lower() in {".exe", ".dll", ".com"} for p in assets.iterdir()),
            "Unexpected executable in private asset directory.")


def plan(args):
    assets = v1._external(args.asset_root)
    work = v1._external(args.output_root)
    index = v1._external(args.smoke_report)
    require(not work.is_relative_to(assets) and not assets.is_relative_to(work)
            and not work.is_relative_to(index.parent), "Keep output separate from the runtime and smoke run.")
    muted.reserve(v1.EXTERNAL)
    route, seconds, request = routes()[args.step]
    pre, context, loaded, metadata, rows = v2.plan(args.bundle, route, seconds, hidden_menu_entry=route == "menu-idle",
                                                   route_extra=request)
    require(not pre["pending"] and pre["source_authentication_passed"], "Incomplete v2 preflight.")
    muted.check_options(assets / "options.cfg")
    v1.stage_assets(assets, rows, create=False)
    pre.update(schema=muted.SCHEMA, step=args.step, quiet_policy=dict(muted.POLICY),
               asset_root=str(assets), asset_manifest_sha256=v1._file_sha(assets / "asset-stage.json"),
               initial_smoke=artifact(index, args.smoke_sha256), proxy_sha256=args.proxy_sha256,
               command_sha256=muted.COMMANDS[args.step])
    for name in muted.SOURCES[len(v2.PRODUCER_SOURCES):]:
        pre["producer_source_hashes"][name] = v1._file_sha(ROOT / name, MAX_SOURCE)
    smoke_script, command = scripts(args.step, pre, loaded, metadata)
    proxy = smoke_proxy(pre, metadata, smoke_script)
    require(v1._sha(proxy) == args.proxy_sha256, "Memory proxy changed while reading.")
    verify_inputs(pre, context)
    return pre, context, loaded, metadata, command, proxy


def snapshots(assets):
    directory = v1.qualification.plain_path(assets / "save", existing=False)
    files = list(directory.iterdir())
    require(len(files) <= 1024, "Unbounded private save folder.")
    return {f"save/{p.name}": v1._save_state(assets, f"save/{p.name}") for p in files}


def outputs(extra):
    names = extra["post_files"] if extra else []
    return set(names) | {name[:-4] + ".fac" for name in names}


def preserve_saves(run, assets, before, extra):
    """Retain the destination pairs before any debugger process is created."""
    names = outputs(extra)
    if not names:
        return
    folder = run / "prior-saves"
    folder.mkdir()
    for name in sorted(names):
        if name in before:
            data = v1.qualification.read_file(assets / name, v1.route_extras.MAX_SAVE_BYTES)
            require(v1._sha(data) == before[name]["sha256"], "Private save changed before backup.")
            target = folder / Path(name).name
            v1._new(target, data)
            require(v1._file_sha(target) == before[name]["sha256"], "Private save backup failed.")
    v1._json(folder / "manifest.json", {name: before.get(name) for name in sorted(names)})


def verify_saves(before, after, extra):
    changed = {k for k in set(before) | set(after) if before.get(k) != after.get(k)}
    require(changed <= outputs(extra) and set(before) <= set(after), "Unexpected change to private saves.")
    return sorted(changed)


class GuardedTail:
    """Check the disk reserve even when the game writes no new log lines."""
    def __init__(self, path, offset):
        self.path = path
        self.tail = v1._LogTail(path, offset)

    def lines(self):
        muted.reserve(self.path.parent)
        batch = self.tail.lines()
        require(not any(line.startswith("MUTED_STOP") for line in batch), "A mute guard stopped the game.")
        return batch


def prestart(native, debugger, debugger_id, run, pre, report, metadata, deadline):
    log = run / "cdb.log"
    while time.monotonic() < deadline:
        time.sleep(0.25)
        muted.reserve(run)
        require(native.alive(debugger), "Debugger exited before the initial check.")
        if not log.exists():
            continue
        size = log.stat().st_size
        require(size <= v1.MAX_LOG, "CDB log limit exceeded.")
        with log.open("rb") as stream:
            stream.seek(max(0, size - 8192))
            if b"\nMUTED_HOLD\r\n" not in stream.read(8192):
                continue
        payload = log.read_bytes()
        offset = payload.rfind(b"\n") + 1
        require(0 < offset <= v1.MAX_LOG, "Missing or unbounded initial stop.")
        text = payload[:offset].decode("latin-1").replace("\r\n", "\n")
        seen = v1.parse_observations(text, pre["identity"], metadata)
        bound = seen["target"]
        require(seen["initial_image_bytes_verified"] and not seen["failures"] and bound
                and bound["base"] == v1.MAP_IMAGE_BASE, "Unverified initial image or target.")
        target, info = native.adopt(bound["pid"], run / "clash95_hd_session.exe", debugger_id["creation_filetime"])
        report["native_processes"].append(info | dict(role="candidate"))
        with log.open("rb") as stream:
            stream.seek(offset)
            later = stream.read(v1.MAX_LOG + 1)
        require(b"MUTED_RESUME" not in later and len(later) + offset <= v1.MAX_LOG, "Prestart hold expired.")
        lines = text.splitlines()
        start = next(i for i, line in enumerate(lines) if v1.TARGET.fullmatch(line.strip()))
        post = [line.strip() for line in lines[start:]]
        require([line for line in post if line.startswith("MUTED_")] == list(muted.GUARDS[:2]),
                "Authentication missed the initial debugger hold.")
        report.update(initial_image_bytes_verified=True, image_bound_before_game=True)
        return target, bound, post, GuardedTail(log, offset)
    raise TimeoutError("The initial debugger hold was not observed.")


def check_proxy(run):
    text = v1._read_log(run / "ddraw_surfdump_proxy.log")
    require("loaded present_enabled=0" in text and "present_enabled=1" not in text, "Unexpected presentation mode.")


def observe(native, debugger, debugger_id, run, report, pre, metadata):
    deadline = time.monotonic() + 300
    target, bound, post, tail = prestart(native, debugger, debugger_id, run, pre, report, metadata, deadline)
    menu_route = pre["route"] == "menu-idle"
    while time.monotonic() < deadline:
        time.sleep(0.12)
        require(native.alive(debugger) and native.alive(target), "Early debugger or candidate exit.")
        post.extend(tail.lines())
        text = "\n".join(post)
        if menu_route:
            entry = v1.parse_observations(text, pre["identity"], metadata)
            require(not entry["failures"] and entry["target"] == bound, "Wrong menu target or invalid startup.")
            menu = entry["menu"]
            if menu is None:
                continue
            pixels = menu["pixels"] or v1.proxy_surface_buffer(
                v1._read_log(run / "ddraw_surfdump_proxy.log"), menu["width"], menu["height"])
            if pixels is None:
                continue
            report["menu_surface"] = menu | dict(frame_pixels=pixels,
                frame_source="descriptor" if menu["pixels"] else "proxy_surface_buffer")
        else:
            ready = v1.map_ready(text, pre["identity"], bound)
            require(not ready["failures"], str(ready["failures"]))
            if ready["surface"] is None:
                continue
        check_proxy(run)
        report["mute_entry"] = muted.observations(text, finished=False, route=pre["route"])
        report["flags_at_entry"] = muted.audio_flags(native, target)
        print(f"Muted hidden session ready {pre['step']}", flush=True)
        if menu_route:
            v2._menu_idle(native, target, debugger, tail, bound, menu, pixels, run, report, pre)
        else:
            v2._map_steady_state(native, target, debugger, run / "cdb.log", tail, post, run, report, pre, ready)
        report["flags_at_exit"] = muted.audio_flags(native, target)
        check_proxy(run)
        report["nonpresenting_proxy"] = True
        return
    raise TimeoutError("The fixed menu or map route did not become ready.")


def execute(pre, context, loaded, metadata, command, proxy, *, output_root, allow_save_writes=False):
    work, assets = v1._external(output_root), v1._external(Path(pre["asset_root"]))
    stage = pre["step"]
    _, _, extra = step_spec(stage, pre)
    require(not outputs(extra) or allow_save_writes is True, "Saving requires --allow-isolated-save-writes.")
    require(pre.get("schema") == muted.SCHEMA and pre.get("telemetry_sampler") == v2.SAMPLER
            and pre.get("pending") == [] and pre.get("quiet_policy") == muted.POLICY
            and pre.get("executed") is False and pre.get("source_authentication_passed") is True
            and pre.get("identity") == context.get("identity"), "Expected the authenticated muted preflight.")
    muted.check_identity(pre["identity"])
    require(v1._sha(loaded["executable"][1]) == muted.recipe.CANDIDATE_SHA256
            and v1._sha(loaded["probe"][1]) == muted.recipe.PROBE_SHA256
            and v1._sha(command) == muted.COMMANDS[stage] == pre["command_sha256"]
            and v1._sha(proxy) == pre["proxy_sha256"], "Session inputs changed.")
    verify_inputs(pre, context)
    muted.reserve(v1.EXTERNAL)
    v1.qualification._reserve(work, 512 * 1024 * 1024)
    run = work / ("session-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8])
    run.mkdir(parents=True, exist_ok=False)
    report = pre | dict(executed=True, started_at=v1._now(), run_directory=str(run), failures=[],
        initial_image_bytes_verified=False, natural_menu_idle_verified=False, native_processes=[], frames=[], samples=[],
        map_entry=None, map_surface=None, map_route_completed=False, soak_route=None)
    v1._json(run / "preflight.json", pre)
    candidate, commands, log = run / "clash95_hd_session.exe", run / "session.cdb", run / "cdb.log"
    v1._new(candidate, loaded["executable"][1])
    v1._new(run / "candidate.cdb", loaded["probe"][1])
    v1._new(commands, command)
    v1._new(run / "ddraw.dll", proxy)
    refs = dict(candidate=artifact(candidate, pre["identity"]["candidate_sha256"]),
                session_commands=artifact(commands, pre["command_sha256"]),
                memory_proxy=artifact(run / "ddraw.dll", pre["proxy_sha256"]),
                canonical_probe=artifact(run / "candidate.cdb", pre["identity"]["probe_sha256"]), debugger=pre["cdb"])
    report["launch_artifacts"] = refs
    before, live = snapshots(assets), v1._live_save_hashes()
    report["private_before"] = before
    if extra:
        report["route_extra_files"] = dict(before={name: before.get(name)
            for name in extra["pre_files"] + extra["post_files"]}, after=None, retained=None)
    native = v1.HiddenJob()
    try:
        if pre["load_slot"] is not None:
            require(f"save/{pre['load_slot']}.dat" in before, "Missing private load slot.")
        preserve_saves(run, assets, before, extra)
        v1.verify_launch_artifacts(refs)
        require(snapshots(assets) == before, "Private saves changed after preflight.")
        muted.check_options(assets / "options.cfg")
        muted.reserve(run)
        native.open()
        env = dict(os.environ, CLASH_PROXY_PRESENT="0", _NT_SYMBOL_PATH=".", _NT_ALT_SYMBOL_PATH="")
        print(f"Starting muted {stage} in {run}", flush=True)
        debugger, debugger_id = native.spawn(v1.CDB,
            ["-y", ".", "-logo", str(log), "-cf", str(commands), str(candidate), "-n"], assets, env)
        report["native_processes"].append(debugger_id | dict(role="debugger"))
        observe(native, debugger, debugger_id, run, report, pre, metadata)
    except Exception as error:
        report["failures"].append(repr(error))
    finally:
        try:
            report["cleanup"] = native.close()
        except Exception as error:
            report["cleanup"] = dict(cleanup_verified=False, errors=[repr(error)])
        if not report["cleanup"]["cleanup_verified"]:
            report["failures"].append("Task-owned process cleanup was not verified.")
        try:
            raw = v1.qualification.read_file(log, v1.MAX_LOG)
            report["retained_log"] = dict(path="cdb.log", sha256=v1._sha(raw), bytes=len(raw))
            check_proxy(run)
            proxy_log = run / "ddraw_surfdump_proxy.log"
            report["proxy_log"] = artifact(proxy_log, v1._file_sha(proxy_log, v1.MAX_LOG))
            if extra:
                report["failures"].extend(v1._collect_route_extra(extra, assets, run, raw, report))
            report["mute_exit"] = muted.observations(raw.decode("latin-1"), finished=True, route=pre["route"])
            require(report.get("mute_entry") == report["mute_exit"] and report.get("flags_at_exit") == [0] * 4,
                    "Missing mute evidence at the start or end.")
        except Exception as error:
            report["failures"].append(repr(error))
        try:
            report["live_saves_unchanged"] = live == v1._live_save_hashes()
            require(report["live_saves_unchanged"], "Installed saves changed during the run.")
            report["private_after"] = snapshots(assets)
            report["changed_private_saves"] = verify_saves(before, report["private_after"], extra)
        except Exception as error:
            report["failures"].append(repr(error))
        try:
            verify_inputs(pre, context)
            report["launch_artifacts_unchanged"] = v1.verify_launch_artifacts(refs)
        except Exception as error:
            report["failures"].append(repr(error))
        report["finished_at"] = v1._now()
        report["diagnostic_passed"] = (not report["failures"] and report["initial_image_bytes_verified"]
            and (report["natural_menu_idle_verified"] if pre["route"] == "menu-idle" else report["map_route_completed"]))
        v1._json(run / "session-report.json", report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for option in ("bundle", "smoke-report", "asset-root", "output-root"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--smoke-sha256", required=True)
    parser.add_argument("--proxy-sha256", required=True)
    parser.add_argument("--step", required=True, choices=tuple(routes()))
    parser.add_argument("--execute", action="store_true", help="Run the selected hidden diagnostic.")
    parser.add_argument("--allow-isolated-save-writes", action="store_true",
                        help="Back up then write the selected private test slots for one continuity check.")
    args = parser.parse_args(argv)
    prepared = plan(args)
    pre = prepared[0]
    print(json.dumps(dict(step=args.step, identity=pre["identity"], command_sha256=pre["command_sha256"],
                          private_outputs=sorted(outputs(pre["route_extra"])), execute=args.execute)), flush=True)
    if not args.execute:
        return 0
    report = execute(*prepared, output_root=args.output_root, allow_save_writes=args.allow_isolated_save_writes)
    print(json.dumps(dict(run=report["run_directory"], passed=report["diagnostic_passed"],
                          failures=report["failures"], cleanup=report["cleanup"]["cleanup_verified"])))
    return 0 if report["diagnostic_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
