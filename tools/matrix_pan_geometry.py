"""Replay a pinned native pan and its moving minimap outline alongside an existing map geometry capture."""
from __future__ import annotations

import argparse
from bisect import bisect_right
import json
import math
from pathlib import Path

import hd_multires_map_art as art
import matrix_map_geometry as idle
import minimap_viewport_audit as minimap

evidence, matrix, session_tool, soak = idle.evidence, idle.matrix, idle.session_tool, idle.soak
EVIDENCE_CLASS = "hidden_cdb_pan_geometry_v1"
KEYS = {"schema", "lane", "identity", "evidence_class", "idle_geometry", "pan_step", "stable_stage_should_change"}
PAN_SCHEDULE = {600: "short10", 1800: "short30"}


def measure(frames, duration, rows, world, layout, read_frame):
    """Predict camera positions from native timing first, then compare the four outlines in every indexed frame."""
    events = rows["PanEvents"]
    positions = {(row["X"], row["Y"]) for row in events}
    if len(positions) != 4 or len(frames) != duration // session_tool.MAP_FRAME_INTERVAL_SEC + 1:
        raise ValueError("the four-position pan and its complete one-minute frame sequence are required")
    if world[0] * 64 < layout.width - 64 or world[1] * 64 < layout.height - 32:
        raise ValueError("the full-world anchored minimap oracle requires a world at least as large as the viewport")
    event_ticks = [r["TickDelta"] for r in events]
    final_tick = rows["RouteEnds"][0]["TickDelta"]
    final_time = frames[-1]["elapsed_sec"]
    if (type(final_time) not in (int, float) or not math.isfinite(final_time)
            or abs(final_time - duration) > session_tool.MAP_HOST_JITTER_SEC
            or event_ticks != sorted(set(event_ticks)) or not 0 < event_ticks[0] < event_ticks[-1] < final_tick):
        raise ValueError("pan capture endpoints or native camera ticks are invalid")
    previous_pixels, previous_outline = b"", set()
    seen, observations = set(), []
    checked_changes = uncleared = preexisting = 0
    for i, frame in enumerate(frames):
        elapsed = frame["elapsed_sec"]
        if (type(elapsed) not in (int, float) or not math.isfinite(elapsed)
                or frame["path"] != f"map-frame-{i:04d}.indexed8"):
            raise ValueError("frame name or time differs from the native pan capture schedule")
        # The producer schedules each next read from the previous host read, and captures a final frame at route end.
        interval = elapsed - frames[i - 1]["elapsed_sec"] if i else 0
        if ((i == 0 and elapsed != 0) or (i and not 0 < interval <= session_tool.MAP_FRAME_INTERVAL_SEC + session_tool.MAP_HOST_JITTER_SEC)
                or (0 < i < len(frames) - 1 and interval < session_tool.MAP_FRAME_INTERVAL_SEC)):
            raise ValueError("frame time differs from the producer's one-minute capture schedule")
        if i == 0 or i == len(frames) - 1:
            row = (rows["RouteStarts"] if i == 0 else rows["RouteEnds"])[0]
            expected = (row["ScrollX"], row["ScrollY"])
            delta = 0.0
        else:
            # SOAK_PAN_SET logs the settled position after the native handler. It lasts until the next event.
            # Host frames and game ticks have separate clocks. Their paired route endpoints align their scales.
            capture_tick = elapsed * final_tick / final_time
            event_index = bisect_right(event_ticks, capture_tick) - 1
            if not 0 <= event_index < len(events) - 1:
                raise ValueError("interior frame time falls outside the native camera samples")
            row = events[event_index]
            expected = (row["X"], row["Y"])
            delta = (capture_tick - row["TickDelta"]) / soak.TICKS_PER_SECOND
        if expected not in positions:
            raise ValueError("frame endpoint differs from the native camera route")
        pixels = read_frame(frame)
        if len(pixels) != layout.width * layout.height:
            raise ValueError("minimap comparison requires the full indexed canvas")
        candidates = {point: art.minimap_outline(pixels, layout, world, point) for point in sorted(positions)}
        matches = [point for point, finding in candidates.items() if finding["matched"]]
        if matches != [expected]:
            raise ValueError(f"{frame['path']} does not uniquely match the source outline at the recorded camera position")
        seen.add(expected)
        finding = candidates[expected]
        outline = set(minimap.perimeter(finding["rect"]))
        if previous_outline:
            old, new = previous_outline - outline, outline - previous_outline
            checked_changes += len(old) + len(new)
            uncleared += sum(pixels[y * layout.width + x] == minimap.COLOR for x, y in old)
            preexisting += sum(previous_pixels[y * layout.width + x] == minimap.COLOR for x, y in new)
        previous_pixels, previous_outline = pixels, outline
        observations.append({"frame": frame["path"], "indexed_sha256": frame["sha256"], "scroll": list(expected),
                             "rect": finding["rect"], "perimeter_pixels": finding["pixels"],
                             "seconds_since_native_position": round(delta, 3)})
    if seen != positions or not checked_changes or uncleared or preexisting:
        raise ValueError(f"pan did not distinctly transfer all four outlines: {uncleared} stale, {preexisting} preexisting")
    return {"passed": True, "failures": [], "map_tiles": list(world), "pan_events": len(events),
            "frames": observations, "changed_pixels_checked": checked_changes,
            "stale_old_pixels": uncleared, "preexisting_new_pixels": preexisting}


def replay(report, report_path, context, read, retained):
    if set(report) != KEYS or report["evidence_class"] != EVIDENCE_CLASS or report["stable_stage_should_change"] is not False:
        raise ValueError("moving minimap requires the fixed versioned geometry envelope")
    identity, parent = context["identity"], report_path.parent

    def pinned(ref, base, label, *, maximum):
        path, data = read(ref, base, label, maximum=maximum)
        retained.append((ref, base, maximum))
        return path, data

    path, raw = pinned(report["idle_geometry"], parent, "idle geometry", maximum=2 << 20)
    seed = evidence.parse_evidence_json(raw, "idle geometry")
    if (seed["schema"] != report["schema"] or seed["lane"] != "geometry"
            or not evidence._same_raw_json(seed["identity"], identity)):
        raise ValueError("idle geometry belongs to another lane or candidate")
    checks = idle.replay(seed, path, context, read, retained)
    try:
        checks["minimap_viewport"] = _pan_check(report["pan_step"], identity, context, parent, seed, pinned)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError) as error:
        checks["minimap_viewport"] = {"passed": False, "failures": [str(error)]}
    return checks


def _pan_check(step, identity, context, parent, seed, pinned):
    duration = step["duration_sec"]
    if type(duration) is not int or duration not in PAN_SCHEDULE:
        raise ValueError("moving minimap requires a ten- or thirty-minute native pan")
    if identity["features"].get("minimap_viewport") is not True:
        raise ValueError("the candidate must include the viewport minimap outline")
    limit = matrix.candidate_artifact_limit(identity, "metadata", json_default=2 << 20, binary_default=32 << 20)
    _, meta_raw = pinned(context["artifact_refs"]["metadata"], Path("."), "pan candidate metadata", maximum=limit)
    meta = evidence.parse_evidence_json(meta_raw, "pan metadata")
    # The pan run must come from the same pinned producer as its idle geometry seed.
    producer = next((name for name in soak.PRODUCERS
                     if Path(seed["producer"]["path"]) == (matrix.ROOT / name).resolve()), None)
    if producer is None:
        raise ValueError("moving minimap requires a fixed hidden session producer")
    status = soak._step(step, (PAN_SCHEDULE[duration], "map-pan", duration), parent, identity, pinned,
                        seed["producer"]["sha256"], meta["probe_contract"]["acceptance_marker"], matrix.ROOT, producer)
    if not all(status[key] for key in ("completed", "clean", "render", "progression", "liveness")):
        raise ValueError("moving minimap requires a complete clean native pan: " + ", ".join(status["notes"]))
    path, raw = pinned(step["session_report"], parent, "pan session", maximum=soak.MAX_SESSION_BYTES)
    session = evidence.parse_evidence_json(raw, "pan session")
    run = path.parent
    _, log = pinned(step["cdb_log"], parent, "pan CDB log", maximum=soak.MAX_LOG_BYTES)
    for key, name, field, limit in (("candidate", "clash95_hd_session.exe", "candidate_sha256", 32 << 20),
                                    ("canonical_probe", "candidate.cdb", "probe_sha256", 64 << 20)):
        ref = session["launch_artifacts"][key]
        path, data = pinned(ref, run, "pan loaded " + key, maximum=limit)
        if path != run / name or ref["sha256"] != identity[field]:
            raise ValueError("pan launched image or canonical probe differs from the reconstructed candidate")
        if key == "canonical_probe":
            probe = data
    sources = session["producer_source_hashes"]
    if producer == soak.PRODUCER_MUTED:
        import completehd_muted as muted
        inventory, composer = muted.SOURCES, muted.v2
    elif producer == soak.PRODUCER_V2:
        import hd_multires_hidden_session_v2 as session_v2
        inventory, composer = session_v2.PRODUCER_SOURCES, session_v2
    else:
        inventory, composer = session_tool.PRODUCER_SOURCES, session_tool
    if set(sources) != set(inventory):
        raise ValueError("pan producer source inventory is incomplete")
    for name in inventory:
        pinned({"path": name, "sha256": sources[name]}, matrix.ROOT, "pan producer source", maximum=4 << 20)
    extra = session.get("route_extra")
    # Each producer composes its own commands: v2 places the forced Load point on a centred list.
    commands = composer.map_command_script(probe, identity, meta, route="map-pan", duration=duration,
        soak_template=(matrix.ROOT / session_tool.SOAK_TEMPLATE).read_bytes(), extra=extra,
        extra_template=session_tool._extra_template(extra))
    if producer == soak.PRODUCER_MUTED:
        commands = muted.compose(probe, commands)
    path, issued = pinned(session["launch_artifacts"]["session_commands"], run, "pan commands", maximum=64 << 20)
    if path != run / "session.cdb" or commands != issued:
        raise ValueError("pan session commands differ from the independently composed native probe")
    text = log.decode("utf-8", errors="replace").replace("\r\n", "\n")
    observed = session_tool.parse_observations(text, identity, meta)
    if observed["failures"] or not observed["initial_image_bytes_verified"] or not observed["target"]:
        raise ValueError("pan image was not observed in the runtime log")
    target = observed["target"]
    owned = [p for p in session["native_processes"] if p.get("role") == "candidate"]
    if (len(owned) != 1 or owned[0].get("pid") != target["pid"] or owned[0].get("task_job_member") is not True
            or Path(owned[0].get("image_path", "")) != run / "clash95_hd_session.exe"):
        raise ValueError("pan native camera and launched candidate do not share the task-owned process")
    ready = session_tool.map_ready("\n".join(line.strip() for line in text.split("\n")), identity, target)
    if ready["failures"] or ready["playgame"] is None or ready["surface"] is None:
        raise ValueError("pan native log does not bind the map and its software surface")
    entry = ready["playgame"]
    if list(entry["map"]) != session["map_entry"]["map"] or entry["pid"] != session["map_entry"]["pid"]:
        raise ValueError("camera world dimensions or process differ from the native playgame observation")

    def frame_data(frame):
        return pinned({"path": frame["path"], "sha256": frame["sha256"]}, run, "pan minimap frame",
                      maximum=frame["bytes"])[1]

    layout = art.FramedViewport(*map(int, identity["resolution"].split("x")))
    finding = measure(session["frames"], duration, soak.soak_log.parse_soak_log(log), entry["map"], layout, frame_data)
    finding.update(session_sha256=step["session_report"]["sha256"], log_sha256=step["cdb_log"]["sha256"],
                   session_commands_sha256=matrix.sha(issued))
    return finding


def main(argv=None):
    import matrix_hidden_receipt as receipt
    import matrix_release_evidence as release
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-cell", type=Path, required=True, help="existing release cell with retained idle geometry")
    parser.add_argument("--pan-session", type=Path, required=True, help="retained map-pan session-report.json")
    parser.add_argument("--output-root", type=Path, required=True, help="new directory under C:/ClashTests")
    args = parser.parse_args(argv)
    source, _, manifest = release._json_file(args.release_cell, "existing cell")
    output = receipt.output_root(args.output_root)
    pan_path, _, session = release._json_file(args.pan_session, "pan session")
    def absolute(ref):
        return dict(ref, path=str(matrix._plain_path(source.parent / ref["path"])))
    lanes = {key: absolute(ref) for key, ref in manifest["lanes"].items()}
    _, _, seed = release._json_reference(lanes["geometry"], source.parent, "idle geometry")
    duration = session["duration_sec"]
    step = dict(tier=PAN_SCHEDULE[duration], route="map-pan", duration_sec=duration,
                session_report=receipt.file_ref(pan_path), cdb_log=receipt.file_ref(pan_path.with_name("cdb.log")))
    report = dict(schema=release.LANE_SCHEMA, lane="geometry", identity=seed["identity"], evidence_class=EVIDENCE_CLASS,
                  idle_geometry=lanes["geometry"], pan_step=step, stable_stage_should_change=False)
    output.mkdir(parents=True, exist_ok=True)
    lanes["geometry"] = receipt._write_new(output / "geometry.json", report)
    declaration = dict(manifest, lanes=lanes, launcher_manifest=absolute(manifest["launcher_manifest"]),
                       candidate={k: absolute(v) for k, v in manifest["candidate"].items()})
    receipt._write_new(output / "release-cell.json", declaration)
    result = release.evaluate_release_manifest(output / "release-cell.json")
    receipt._write_new(output / "release-evaluation.json", result, default=str)
    lane = result["lanes"]["geometry"]
    print(json.dumps({"checks": {k: v["passed"] for k, v in lane["checks"].items()}, "failures": lane["failures"]}))
    return int(not (result["candidate_authentication_passed"] and result["source_consistency_passed"]
                    and lane["checks"].get("minimap_viewport", {}).get("passed") is True))


if __name__ == "__main__":
    raise SystemExit(main())
