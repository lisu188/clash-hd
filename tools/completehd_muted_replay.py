"""Verify retained evidence unique to CompleteHD's muted diagnostic.

All ordinary host-clock, telemetry, frame and save checks still run in the
calling soak or continuity lane. A passing session alone cannot pass a lane.
"""
from __future__ import annotations

from pathlib import Path

import complete_hd_evidence as evidence
import completehd_muted as mute
import completehd_muted_session as runner

same = evidence._same_raw_json


def bindings(session, step, log, read, root, run, marker):
    """Check all the issued files against the fixed stream, plus observed state."""
    mute.check_identity(session["identity"])
    route, _, extra = runner.step_spec(step, session)
    if (session["step"] != step or session["command_sha256"] != mute.COMMANDS[step]
            or session["telemetry_sampler"] != mute.v2.SAMPLER or session["image_bound_before_game"] is not True
            or session["nonpresenting_proxy"] is not True or session["source_authentication_passed"] is not True
            or session["input_injected"] is not False or session["manual_input_proof"] is not False
            or session["promotion_ready"] is not False or session["stable_stage_should_change"] is not False
            or not same(session["quiet_policy"], mute.POLICY) or not same(session["route_extra"], extra)
            or not same(session["flags_at_entry"], [0] * 4) or not same(session["flags_at_exit"], [0] * 4)):
        return False
    if not same(session["changed_private_saves"], runner.verify_saves(
            session["private_before"], session["private_after"], extra)):
        return False
    pins = session["producer_source_hashes"]
    if set(pins) != set(mute.SOURCES):
        return False
    for name in mute.SOURCES:
        path, data = read(dict(path=name, sha256=pins[name]), root, "muted producer", maximum=runner.MAX_SOURCE)
        if path != (root / name).resolve() or mute.v1._sha(data) != pins[name]:
            return False
    text = log.decode("latin-1").replace("\r\n", "\n")
    events = mute.observations(text, finished=True, route=route)
    if not same(session["mute_entry"], events) or not same(session["mute_exit"], events):
        return False
    seen = mute.v1.parse_observations(text, session["identity"], {"probe_contract": {"acceptance_marker": marker}})
    target = seen["target"]
    if (not seen["initial_image_bytes_verified"] or seen["failures"] or not target
            or target["base"] != mute.v1.MAP_IMAGE_BASE):
        return False
    lines = text.splitlines()
    target_index = next(i for i, line in enumerate(lines) if mute.v1.TARGET.fullmatch(line))
    if not lines.index(marker) < target_index < lines.index(mute.GUARDS[0]):
        return False
    processes = session["native_processes"]
    if (len(processes) != 2 or [row["role"] for row in processes] != ["debugger", "candidate"]
            or not all(row["task_job_member"] is True for row in processes)
            or processes[1]["pid"] != target["pid"] or processes[0]["pid"] == processes[1]["pid"]
            or Path(processes[1]["image_path"]) != run / "clash95_hd_session.exe"):
        return False
    expected = {"candidate": ("clash95_hd_session.exe", mute.recipe.CANDIDATE_SHA256, 32 << 20),
                "canonical_probe": ("candidate.cdb", mute.recipe.PROBE_SHA256, 64 << 20),
                "session_commands": ("session.cdb", mute.COMMANDS[step], 64 << 20),
                "memory_proxy": ("ddraw.dll", session["proxy_sha256"], 32 << 20)}
    proxy = session["proxy_log"]
    proxy_path = run / "ddraw_surfdump_proxy.log"
    if proxy["path"] != str(proxy_path):
        return False
    path, raw = read(proxy, run, "muted proxy log", maximum=mute.v1.MAX_LOG)
    if (path != proxy_path or mute.v1._sha(raw) != proxy["sha256"]
            or b"loaded present_enabled=0" not in raw or b"present_enabled=1" in raw):
        return False
    refs = session["launch_artifacts"]
    for key, (name, digest, maximum) in expected.items():
        ref = refs[key]
        if ref != runner.artifact(run / name, digest):
            return False
        path, data = read(ref, run, f"muted {key}", maximum=maximum)
        if path != run / name or mute.v1._sha(data) != digest:
            return False
    return True


def verified(session, step, log, read, root, run, marker):
    try:
        return bindings(session, step, log, read, root, run, marker)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, StopIteration, OverflowError):
        return False
