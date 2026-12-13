#!/usr/bin/env python3
"""Versioned hidden session producer v2: the v1 routes with thread-sampled host telemetry.

The frozen v1 producer (tools/hd_multires_hidden_session.py) is pinned by its retained
evidence and stays byte-for-byte unchanged. Its map and menu loops take the per-second process
telemetry on the same thread that reads, writes and fsyncs every 60-second frame and tails the
debugger log. A single stall there (5-17 s, often at a frame write with realtime scanning on)
opened a gap above the replay's 5 s bound and failed whole two-hour lanes.

v2 reuses every v1 route, command script, extra, parser, staging and cleanup unchanged except
in two places. It moves sampling to one dedicated thread at raised priority on the fixed 1 s
grid, together with the surface-descriptor (map) or menu-control checks that v1 made at each
sample. And on a candidate that centres its startup Load list (metadata startup_slot_list), the
forced Load point moves onto that list; the preflight records the point it forces. Frame I/O and
log tailing stay on the main thread. Sessions record schema hd_multires_hidden_session_v2, the
sampler mode, and pin both producer files. Like v1 this is hidden_cdb_host diagnostic evidence:
never input, visible composition or promotion proof.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True
import argparse
import ctypes
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import struct
import threading
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import hd_multires_hidden_session as v1

SCHEMA = "hd_multires_hidden_session_v2"
V1 = "tools/hd_multires_hidden_session.py"
PRODUCER = "tools/hd_multires_hidden_session_v2.py"
PRODUCER_SOURCES = (*v1.PRODUCER_SOURCES, PRODUCER)
SAMPLER = "dedicated_thread_fixed_1s_grid"
# THREAD_PRIORITY_HIGHEST: above every normal-priority thread of this process and the farm.
SAMPLER_PRIORITY = 2


def _raise_thread_priority() -> bool:
    if os.name != "nt":
        return False
    kernel = ctypes.windll.kernel32
    kernel.GetCurrentThread.restype = ctypes.c_void_p
    return bool(kernel.SetThreadPriority(ctypes.c_void_p(kernel.GetCurrentThread()), SAMPLER_PRIORITY))


class _Sampler:
    """Fixed 1 s telemetry grid on its own thread; frame I/O and log tailing cannot delay it.

    ``check`` runs at each slot before the counters are read; it returns extra sample fields or
    raises, exactly where v1 checked the surface descriptor or menu controls. A slot missed by a
    stall is skipped, never filled in afterwards, so a real gap stays visible in the samples.
    """

    def __init__(self, native, target, started: float, check=None):
        self.native, self.target, self.started, self.check = native, target, started, check
        self.samples: list[dict] = []
        self.error: BaseException | None = None
        self.priority_raised = False
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._run, name="hd-session-telemetry", daemon=True)

    def start(self):
        self._thread.start()
        return self

    def _run(self):
        try:
            self.priority_raised = _raise_thread_priority()
            slot = self.started
            while not self._stop.is_set():
                now = time.monotonic()
                if now < slot:
                    self._stop.wait(slot - now)
                    continue
                extra = self.check() if self.check else {}
                row = dict(elapsed_sec=time.monotonic() - self.started, **extra, **self.native.telemetry(self.target))
                with self._lock:
                    self.samples.append(row)
                slot += 1
                now = time.monotonic()
                while slot <= now - 1:
                    slot += 1
        except BaseException as error:  # surfaced by the main loop, never swallowed
            self.error = error

    def snapshot(self) -> list[dict]:
        with self._lock:
            return list(self.samples)

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=15)
        if self._thread.is_alive():
            raise RuntimeError("Telemetry sampler thread did not stop.")


# v1 forces the startup Load row at native coordinates: its list at 0x448A68 used to test
# unshifted points. Candidates that centre that list (Complete HD load rows and later) shift
# its row hit test by the canvas origin and declare it as metadata["startup_slot_list"]; v2
# moves the same forced point onto that list. Nothing else in the route changes.
STARTUP_SLOT_KEYS = {"origin", "native_row_top", "row_pitch", "rows", "native_source_preserved"}


def forced_load_point(metadata: dict, resolution: str, load_slot: int) -> dict:
    """The forced startup Load point for one slot, native or on the declared centred list."""
    if type(load_slot) is not int or not 0 <= load_slot < 10:
        raise ValueError("The forced Load slot must be one of the ten native rows.")
    native = [320, 166 + 22 * load_slot]
    slots = metadata.get("startup_slot_list")
    if slots is None:
        return dict(load_slot=load_slot, point=native, native_point=native, startup_slot_origin=None)
    width, height = (int(value) for value in resolution.split("x"))
    origin = [(width - 640) // 2, (height - 480) // 2]
    if (type(slots) is not dict or set(slots) != STARTUP_SLOT_KEYS or slots["origin"] != origin
            or slots["native_row_top"] != 155 or slots["row_pitch"] != 22 or slots["rows"] != 10
            or slots["native_source_preserved"] is not True):
        raise ValueError("The candidate's startup slot list is not the native list centred on the canvas.")
    return dict(load_slot=load_slot, point=[native[0] + origin[0], native[1] + origin[1]],
                native_point=native, startup_slot_origin=origin)


def map_command_script(probe: bytes, identity: dict, metadata: dict, *, route, duration, soak_template,
                       extra=None, extra_template=None) -> bytes:
    """v1's forced map route with the startup Load point placed on the candidate's own list."""
    commands = v1.map_command_script(probe, identity, metadata, route=route, duration=duration,
                                     soak_template=soak_template, extra=extra, extra_template=extra_template)
    load = forced_load_point(metadata, identity["resolution"], extra["load_slot"] if extra else v1.MAP_LOAD_SLOT)
    if load["startup_slot_origin"] is None:
        return commands
    native_x, native_y = v1.soak_composition.load_mouse_raw(load["load_slot"])
    native = f"ed 00544cfc {native_x}; ed 00544d00 {native_y};".encode("ascii")
    # Exactly the startup menu hook (0x419B80) and the Load list (0x448A68) write this point.
    if commands.count(native) != 2:
        raise ValueError("The forced Load point is not the two expected native writes.")
    x, y = load["point"]
    return commands.replace(native, f"ed 00544cfc {x << 6:08x}; ed 00544d00 {y << 6:08x};".encode("ascii"))


def plan(*args, **kwargs):
    report, context, loaded, metadata, rows = v1.plan(*args, **kwargs)
    producers = {name: v1._sha(v1.qualification.read_file(ROOT / name, 4 * 1024 * 1024)) for name in PRODUCER_SOURCES}
    report = dict(report, schema=SCHEMA, producer_source_hashes=producers, telemetry_sampler=SAMPLER)
    if report.get("route") in ("map-idle", "map-pan"):
        extra = report.get("route_extra")
        report["forced_load_point"] = forced_load_point(metadata, context["identity"]["resolution"],
                                                        extra["load_slot"] if extra else v1.MAP_LOAD_SLOT)
    return report, context, loaded, metadata, rows


def _menu_idle(native, target, debugger, tail, bound, menu, pixels, run, report, preflight):
    """v1._menu_idle with the control and descriptor checks and telemetry on the sampler thread."""
    duration = preflight["duration_sec"]
    started = next_frame = time.monotonic()
    first = {}

    def check():
        controls = native.read(target, bound["base"] + 0x143d78, 8)
        first.setdefault("controls", controls)
        if controls != first["controls"] or struct.unpack_from("<I", controls)[0] != 0:
            raise ValueError("Native main-menu control/exit state changed during the idle diagnostic.")
        width, height, locked = struct.unpack("<HHI", native.read(target, menu["surface"], 8))
        if (width, height) != (menu["width"], menu["height"]) or locked not in (0, pixels):
            raise ValueError("Native menu surface descriptor changed during sampling.")
        return dict(menu_exit=struct.unpack_from("<I", controls)[0], menu_choice=struct.unpack_from("<I", controls, 4)[0])

    sampler = _Sampler(native, target, started, check).start()
    try:
        while True:
            now = time.monotonic()
            for line in tail.lines():
                if line in v1.MENU_FAILURE_TOKENS:
                    raise ValueError("Menu idle recorded a runtime failure: " + line)
            if sampler.error is not None:
                raise sampler.error
            if not native.alive(debugger) or not native.alive(target):
                raise ValueError("Debugger/candidate exited before the requested diagnostic completed.")
            if now >= next_frame or now - started >= duration:
                count = menu["width"] * menu["height"]
                v1.qualification._reserve(run, count + 32 * 1024 * 1024)
                frame = native.read(target, pixels, count)
                filename = f"menu-frame-{len(report['frames']):04d}.indexed8"
                v1._new(run / filename, frame)
                report["frames"].append(dict(path=filename, sha256=v1._sha(frame), bytes=count,
                    elapsed_sec=now - started, width=menu["width"], height=menu["height"],
                    coherent_snapshot_verified=False))
                next_frame = now + 30
            if now - started >= duration:
                measured = now - started
                break
            time.sleep(0.25)
    finally:
        sampler.stop()
        report["samples"] = sampler.snapshot()
        report["telemetry_sampler_priority_raised"] = sampler.priority_raised
    if sampler.error is not None:
        raise sampler.error
    report["natural_menu_idle_verified"] = True
    report["measured_menu_host_seconds"] = measured


def _map_steady_state(native, target, debugger, log_path, tail, seen, run, report, preflight, ready):
    """v1._map_steady_state with the descriptor check and telemetry on the sampler thread."""
    surface, route, duration = ready["surface"], preflight["route"], preflight["duration_sec"]
    report["map_entry"] = ready["playgame"]
    report["map_surface"] = {key: surface[key] for key in ("descriptor", "width", "height", "pixels", "bytes")}
    descriptor = struct.pack("<HHI", surface["width"], surface["height"], surface["pixels"])
    started = next_frame = time.monotonic()
    ended = None

    def check():
        if native.read(target, surface["descriptor"], 8) != descriptor:
            raise ValueError("Map surface descriptor changed during sampling.")
        return {}

    print(json.dumps(dict(event="forced_map_ready", route=route, duration_sec=duration,
                          surface=report["map_surface"], telemetry_sampler=SAMPLER)), flush=True)
    sampler = _Sampler(native, target, started, check).start()
    try:
        while True:
            now = time.monotonic()
            lines, seen = seen + tail.lines(), []
            for line in lines:
                if line in v1.MAP_FAILURE_TOKENS or line in ("AV_SURFDUMP", "SURFDUMP_INVALID") or line.startswith("SOAK_PAN_UNSAFE"):
                    raise ValueError("Map route recorded a runtime failure: " + line)
                if line.startswith("SOAK_ROUTE_END "):
                    ended = now
            if sampler.error is not None:
                raise sampler.error
            if not native.alive(debugger) or not native.alive(target):
                raise ValueError("Debugger/candidate exited before the soak route end.")
            if now >= next_frame or ended is not None:
                v1.qualification._reserve(run, surface["bytes"] + 32 * 1024 * 1024)
                frame = native.read(target, surface["pixels"], surface["bytes"])
                filename = f"map-frame-{len(report['frames']):04d}.indexed8"
                v1._new(run / filename, frame)
                report["frames"].append(dict(path=filename, sha256=v1._sha(frame), bytes=surface["bytes"],
                    elapsed_sec=now - started, width=surface["width"], height=surface["height"],
                    coherent_snapshot_verified=False))
                next_frame = now + v1.MAP_FRAME_INTERVAL_SEC
            if ended is not None:
                report["measured_map_host_seconds"] = ended - started
                break
            if now - started > duration + v1.MAP_END_GRACE_SEC:
                raise TimeoutError("The soak route end was not observed within its bounded interval.")
            time.sleep(0.25)
    finally:
        sampler.stop()
        report["samples"] = sampler.snapshot()
        report["telemetry_sampler_priority_raised"] = sampler.priority_raised
    if sampler.error is not None:
        raise sampler.error
    rows = v1.soak_log.parse_soak_log(log_path.read_bytes())
    failures = list(rows["failures"]) + v1.soak_log._global_order_failures(rows)
    ticks = duration * v1.soak_composition.TICKS_PER_SECOND
    end = rows["RouteEnds"][0] if len(rows["RouteEnds"]) == 1 else None
    if end is None or end["RouteTicks"] != ticks or end["TickDelta"] < ticks or end["Pan"] != (route == "map-pan"):
        failures.append("soak route end does not cover the fixed route duration")
    if report["measured_map_host_seconds"] < duration - v1.MAP_HOST_JITTER_SEC:
        failures.append("host clock does not corroborate the fixed route duration")
    if route == "map-pan":
        if len(rows["PanPlans"]) != 1 or len(rows["PanEvents"]) < duration // v1.MAP_PAN_INTERVAL_SEC - 2:
            failures.append("forced pan route lacks its single plan or its scheduled native arrow-key steps")
    elif rows["PanPlans"] or rows["PanEvents"]:
        failures.append("idle map route recorded forced pan rows")
    report["drag_scroll_skips"] = sum(line.startswith(b"HDSESSION_FORCE_SKIP_DRAG_SCROLL ")
                                      for line in log_path.read_bytes().split(b"\n"))
    report["soak_route"] = dict(route_start=rows["RouteStarts"][0] if rows["RouteStarts"] else None, route_end=end,
        heartbeats=len(rows["Heartbeats"]), pan_plans=rows["PanPlans"], pan_events=len(rows["PanEvents"]),
        final_scroll=[end["ScrollX"], end["ScrollY"]] if end else None, failures=failures)
    if failures:
        raise ValueError("; ".join(failures))
    report["map_route_completed"] = True
    print(json.dumps(dict(event="forced_map_route_completed", route=route, frames=len(report["frames"]),
                          heartbeats=len(rows["Heartbeats"]), pan_events=len(rows["PanEvents"]))), flush=True)


def execute(preflight, context, loaded, metadata, rows, *, output_root, asset_root, ready_timeout=300):
    """v1.execute with the v2 sampling loops; every other step is the v1 helper itself."""
    if preflight.get("schema") != SCHEMA or preflight.get("telemetry_sampler") != SAMPLER:
        raise ValueError("v2 execution requires its own v2 preflight.")
    if preflight["pending"]:
        raise ValueError("; ".join(preflight["pending"]))
    output_root, asset_root = v1._external(output_root), v1._external(asset_root)
    v1.qualification._reserve(output_root, sum(row["bytes"] for row in rows) + 512 * 1024 * 1024)
    print(json.dumps(dict(event="isolated_asset_stage", files=len(rows), bytes=sum(r["bytes"] for r in rows))), flush=True)
    v1.stage_assets(asset_root, rows)
    run = output_root / ("session-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8])
    run.mkdir(parents=True, exist_ok=False)
    map_route = preflight["route"] != "menu-idle"
    report = preflight | dict(executed=True, started_at=v1._now(), run_directory=str(run), failures=[],
        initial_image_bytes_verified=False, natural_menu_idle_verified=False, native_processes=[], frames=[], samples=[],
        acquisition_returns=[], acquisition_observation_completed=False, input_acquisition_verified=False,
        map_entry=None, map_surface=None, map_route_completed=False, soak_route=None)
    v1._json(run / "preflight.json", preflight)
    local_candidate = run / "clash95_hd_session.exe"
    v1._new(local_candidate, loaded["executable"][1])
    commands = run / "session.cdb"
    extra = preflight.get("route_extra")
    report["asset_root"] = str(asset_root)
    if map_route:
        soak_template = v1.qualification.read_file(ROOT / v1.SOAK_TEMPLATE, v1.soak_composition.MAX_TEMPLATE_BYTES)
        if v1._sha(soak_template) != preflight["producer_source_hashes"][v1.SOAK_TEMPLATE]:
            raise ValueError("Soak route template changed after preflight.")
        extra_template = v1._extra_template(extra)
        if extra and v1._sha(extra_template) != preflight["producer_source_hashes"][extra["template"]]:
            raise ValueError("Route extra template changed after preflight.")
        if preflight.get("forced_load_point") != forced_load_point(metadata, context["identity"]["resolution"],
                                                                   extra["load_slot"] if extra else v1.MAP_LOAD_SLOT):
            raise ValueError("The forced Load point differs from the preflight.")
        v1._new(commands, map_command_script(loaded["probe"][1], context["identity"], metadata,
            route=preflight["route"], duration=preflight["duration_sec"], soak_template=soak_template,
            extra=extra, extra_template=extra_template))
        if extra:
            report["route_extra_files"] = dict(before={name: v1._save_state(asset_root, name)
                for name in extra["pre_files"] + extra["post_files"]}, after=None, retained=None)
            if report["route_extra_files"]["before"][extra["pre_files"][0]] is None:
                raise ValueError("The route extra's load slot has no isolated save to load.")
    else:
        v1._new(commands, v1.command_script(loaded["probe"][1], context["identity"], metadata,
            smoke_only=preflight["smoke_only"], acquire_only=preflight.get("acquire_only", False),
            hidden_menu_entry=preflight.get("hidden_menu_entry", False)))
    v1._new(run / "candidate.cdb", loaded["probe"][1])
    launch_artifacts = {"candidate": dict(path=str(local_candidate), sha256=v1._sha(loaded["executable"][1])),
        "canonical_probe": dict(path=str(run / "candidate.cdb"), sha256=v1._sha(loaded["probe"][1])),
        "session_commands": dict(path=str(commands), sha256=v1._file_sha(commands, 64 * 1024 * 1024)),
        "debugger": preflight["cdb"] | {"path": str(v1.CDB)}}
    report["launch_artifacts"] = launch_artifacts
    log = run / "cdb.log"
    before_saves = v1._live_save_hashes()
    native = None
    try:
        builder = v1.HiddenJob()
        try:
            builder.open()
            build_env = dict(os.environ, CLASH_PROXY_PRESENT="0")
            system_root = Path(os.environ.get("SystemRoot", "C:/Windows"))
            choices = [Path(shutil.which("pwsh") or "C:/Program Files/PowerShell/7/pwsh.exe"),
                Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/native/powershell/pwsh.exe",
                system_root / "System32/WindowsPowerShell/v1.0/powershell.exe"]
            powershell = next((p for p in choices if p.is_file()), None)
            if powershell is None:
                raise FileNotFoundError("A local PowerShell installation is required to build the memory proxy.")
            report["proxy_build_tool"] = dict(path=str(powershell), sha256=v1._file_sha(powershell, 32 * 1024 * 1024))
            build_env["PSModulePath"] = str(powershell.parent / "Modules") + ";C:\\Program Files\\WindowsPowerShell\\Modules"
            invocation = ("$ErrorActionPreference='Stop'; try { & " + v1._ps_quote(ROOT / "scripts/build/build_ddraw_surfdump_proxy.ps1")
                + " -OutputDll " + v1._ps_quote(run / "ddraw.dll") + " -LogDir " + v1._ps_quote(run / "proxy-build")
                + "; [System.IO.File]::WriteAllText(" + v1._ps_quote(run / "proxy-invocation.log")
                + ", 'BUILD_SCRIPT_COMPLETED'); exit 0 } catch { [System.IO.File]::WriteAllText("
                + v1._ps_quote(run / "proxy-invocation.log") + ", $_.Exception.ToString()); exit 1 }")
            build_handle, build_identity = builder.spawn(
                powershell,
                ["-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-Command", invocation],
                run, build_env)
            deadline = time.monotonic() + 180
            while builder.alive(build_handle):
                if time.monotonic() >= deadline:
                    raise TimeoutError("Source-built proxy compilation exceeded its bounded interval.")
                time.sleep(0.1)
            build_code = builder.exit_code(build_handle)
        finally:
            build_cleanup = builder.close()
            report["proxy_build_cleanup"] = build_cleanup
        v1._json(run / "proxy-build-session.json", dict(identity=build_identity, exit_code=build_code, cleanup=build_cleanup))
        if build_code or not build_cleanup["cleanup_verified"]:
            raise ValueError("Memory-only proxy compilation failed; retained build logs identify the failure.")
        report["proxy_sha256"] = v1._pe_x86(run / "ddraw.dll")
        launch_artifacts["memory_proxy"] = dict(path=str(run / "ddraw.dll"), sha256=report["proxy_sha256"])
        for name, expected in preflight["producer_source_hashes"].items():
            if v1._sha((ROOT / name).read_bytes()) != expected:
                raise ValueError("Session producer source changed before launch.")
        if v1.qualification.authenticate_bundle(Path(preflight["bundle"]))["identity"] != context["identity"]:
            raise ValueError("Candidate bundle changed before native launch.")
        v1.verify_launch_artifacts(launch_artifacts)
        environment = dict(os.environ, CLASH_PROXY_PRESENT="0", _NT_SYMBOL_PATH=".", _NT_ALT_SYMBOL_PATH="")
        native = v1.HiddenJob()
        native.open()
        print(json.dumps(dict(event="hidden_debugger_start", identity=context["identity"], smoke_only=preflight["smoke_only"])), flush=True)
        cdb_handle, cdb_identity = native.spawn(v1.CDB, ["-y", ".", "-logo", str(log), "-cf", str(commands), str(local_candidate)], asset_root, environment)
        report["native_processes"].append(cdb_identity | {"role": "debugger"})
        start, menu_started = time.monotonic(), None
        target_handle = None
        map_tail, map_lines, map_target = None, [], None
        while True:
            if map_tail is not None:
                now = time.monotonic()
                map_lines.extend(map_tail.lines())
                if not native.alive(cdb_handle) or not native.alive(target_handle):
                    raise ValueError("Debugger/candidate exited before the forced map route was ready.")
                ready = v1.map_ready("\n".join(map_lines), context["identity"], map_target)
                if ready["failures"]:
                    raise ValueError("; ".join(ready["failures"]))
                if ready["surface"] is not None:
                    _map_steady_state(native, target_handle, cdb_handle, log, map_tail, map_lines, run, report,
                                      preflight, ready)
                    break
                if now - start > ready_timeout:
                    raise TimeoutError("Forced map entry and soak readiness were not observed within the bounded startup interval.")
                time.sleep(0.25)
                continue
            raw = log.read_bytes() if log.exists() else b""
            if len(raw) > v1.MAX_LOG:
                raise ValueError("CDB diagnostic log exceeded its retained output budget.")
            text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
            observed = v1.parse_observations(text, context["identity"], metadata)
            report["acquisition_returns"] = observed["acquisition_returns"]
            report["acquisition_failed_hresult_count"] = sum(r["failed_hresult"] for r in observed["acquisition_returns"])
            if observed["initial_image_bytes_verified"] and not report["initial_image_bytes_verified"]:
                print(json.dumps(dict(event="initial_image_bytes_verified", identity=context["identity"])), flush=True)
            report["initial_image_bytes_verified"] = observed["initial_image_bytes_verified"]
            if observed["failures"]:
                raise ValueError("; ".join(observed["failures"]))
            if observed["target"] and target_handle is None:
                target_handle, target_identity = native.adopt(observed["target"]["pid"], local_candidate,
                    cdb_identity["creation_filetime"])
                report["native_processes"].append(target_identity | {"role": "candidate"})
            if preflight["smoke_only"] and "HDSESSION_INITIAL_SMOKE_COMPLETE" in text.splitlines():
                if not observed["initial_image_bytes_verified"] or target_handle is None:
                    raise ValueError("Initial smoke lacks the exact marker and retained candidate path/generation binding.")
                break
            if preflight.get("acquire_only") and observed["acquisition_returns"] and target_handle is not None:
                if (len(observed["acquisition_returns"]) == 2 or report["acquisition_failed_hresult_count"]):
                    report["acquisition_observation_completed"] = True
                    break
            now = time.monotonic()
            if map_route:
                if not native.alive(cdb_handle) or (target_handle and not native.alive(target_handle)):
                    raise ValueError("Debugger/candidate exited before the forced map route was ready.")
                if observed["initial_image_bytes_verified"] and target_handle is not None:
                    complete = text.split("\n")[:-1]
                    marker = next(index for index, line in enumerate(complete) if v1.TARGET.fullmatch(line.strip()))
                    map_target, map_lines = observed["target"], [line.strip() for line in complete[marker + 1:]]
                    map_tail = v1._LogTail(log, raw.rfind(b"\n") + 1)
                    continue
                if now - start > ready_timeout:
                    raise TimeoutError("Forced map entry and soak readiness were not observed within the bounded startup interval.")
                time.sleep(0.25)
                continue
            if observed["menu"] and menu_started is None:
                if not observed["initial_image_bytes_verified"] or target_handle is None:
                    raise ValueError("Menu observation precedes authenticated image/process binding.")
                menu = observed["menu"]
                menu_pixels = menu["pixels"] or v1.proxy_surface_buffer(
                    v1._read_log(run / "ddraw_surfdump_proxy.log"), menu["width"], menu["height"])
                if menu_pixels is not None:
                    menu_started = now
                    report["menu_surface"] = menu | dict(frame_pixels=menu_pixels, frame_source=(
                        "game_descriptor" if menu["pixels"] else "proxy_surface_buffer"))
                    print(json.dumps(dict(event="natural_menu_observed", identity=context["identity"], duration_sec=preflight["duration_sec"])), flush=True)
                    _menu_idle(native, target_handle, cdb_handle, v1._LogTail(log, raw.rfind(b"\n") + 1),
                               observed["target"], menu, menu_pixels, run, report, preflight)
                    break
            if not native.alive(cdb_handle) or (target_handle and not native.alive(target_handle)):
                raise ValueError("Debugger/candidate exited before the requested diagnostic completed.")
            if menu_started is None and now - start > ready_timeout:
                raise TimeoutError(("Native acquisition returns" if preflight.get("acquire_only") else "Natural menu readiness")
                    + " were not observed within the bounded startup interval.")
            time.sleep(0.25)
        proxy_log = v1._read_log(run / "ddraw_surfdump_proxy.log")
        if not preflight["smoke_only"] and ("loaded present_enabled=0" not in proxy_log or "present_enabled=1" in proxy_log):
            raise ValueError("Proxy did not retain the non-presenting hidden configuration.")
    except Exception as error:
        report["failures"].append(type(error).__name__ + ": " + str(error))
    finally:
        report["cleanup"] = native.close() if native else dict(cleanup_verified=True, reason="no native session was created")
        if not report["cleanup"]["cleanup_verified"]:
            report["failures"].append("Task-owned native cleanup was not verified.")
        final_log = b""
        try:
            final_log = log.read_bytes() if log.exists() else b""
            report["retained_log"] = dict(path=log.name, sha256=v1._sha(final_log), bytes=len(final_log))
        except OSError as error:
            report["failures"].append("Retained CDB log could not be pinned: " + str(error))
        if extra and report.get("route_extra_files"):
            try:
                report["failures"].extend(v1._collect_route_extra(extra, asset_root, run, final_log, report))
            except (OSError, ValueError) as error:
                report["failures"].append("Route extra collection failed: " + str(error))
        try:
            report["live_saves_unchanged"] = v1._live_save_hashes() == before_saves
        except OSError as error:
            report["live_saves_unchanged"] = False
            report["failures"].append("Live-save recheck failed: " + str(error))
        if not report["live_saves_unchanged"]:
            report["failures"].append("Live source-save hashes changed during the isolated run.")
        try:
            report["launch_artifacts_unchanged"] = v1.verify_launch_artifacts(launch_artifacts)
            if v1._sha(Path(preflight["bundle"]).read_bytes()) != preflight["bundle_sha256"]:
                raise ValueError("Candidate bundle index changed during session.")
            for name, expected in context["source_hashes"].items():
                if v1._file_sha(ROOT / name, 4 * 1024 * 1024) != expected:
                    raise ValueError("Candidate source closure changed during session: " + name)
        except (OSError, ValueError) as error:
            report["launch_artifacts_unchanged"] = False
            report["failures"].append(str(error))
        for name, expected in preflight["producer_source_hashes"].items():
            try:
                unchanged = v1._sha((ROOT / name).read_bytes()) == expected
            except OSError:
                unchanged = False
            if not unchanged:
                report["failures"].append("Producer source changed during session: " + name)
        report["finished_at"] = v1._now()
        report["diagnostic_passed"] = not report["failures"] and report["initial_image_bytes_verified"] and (
            preflight["smoke_only"] or report["natural_menu_idle_verified"] or report["acquisition_observation_completed"]
            or report["map_route_completed"])
        v1._json(run / "session-report.json", report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--route", choices=tuple(v1.ROUTES), default="menu-idle")
    parser.add_argument("--duration", type=int, default=120)
    parser.add_argument("--smoke-only", action="store_true")
    parser.add_argument("--acquire-only", action="store_true")
    parser.add_argument("--hidden-menu-entry", action="store_true")
    parser.add_argument("--route-extra", type=json.loads, default=None)
    parser.add_argument("--output-root", type=Path, default=Path("C:/ClashTests/hd-multires-hidden"))
    parser.add_argument("--asset-root", type=Path, default=Path("C:/ClashTests/hd-multires-runtime-assets-20261025"))
    parser.add_argument("--ready-timeout", type=int, default=300)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    if not 30 <= args.ready_timeout <= 600:
        parser.error("--ready-timeout must be between 30 and 600 seconds")
    try:
        preflight, context, loaded, metadata, rows = plan(args.bundle, args.route, args.duration,
            smoke_only=args.smoke_only, acquire_only=args.acquire_only, hidden_menu_entry=args.hidden_menu_entry,
            route_extra=args.route_extra)
        report = execute(preflight, context, loaded, metadata, rows, output_root=args.output_root,
                         asset_root=args.asset_root, ready_timeout=args.ready_timeout) if args.execute else preflight
        print(json.dumps(report, indent=2), flush=True)
        return (0 if report.get("diagnostic_passed") else 1) if args.execute else (2 if report["pending"] else 0)
    except (OSError, ValueError, KeyError, TypeError, ImportError) as error:
        print(json.dumps(dict(schema=SCHEMA, executed=False, failure=str(error), runtime_evidence_verified=False)), flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
