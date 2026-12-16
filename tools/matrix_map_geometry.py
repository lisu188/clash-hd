"""Replay the loaded-image and frame/footer parts of matrix map geometry."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import complete_hd_evidence as evidence
import frame_surface_audit as frame
import hd_multires_hidden_session as session_tool
import matrix_soak_lanes as soak
import resolution_release_matrix as matrix


EVIDENCE_CLASS = "hidden_cdb_geometry"
KEYS = {"schema", "lane", "identity", "evidence_class", "producer", "step", "frame_resource",
        "stable_stage_should_change"}
PENDING = {
    "partial_tiles": "The idle surface has no independently identified source pixels for each partial tile.",
    "minimap_viewport": "This capture does not bind the viewport boundary through camera movement.",
    "army_panel": "The idle route does not select and verify an army panel.",
    "modal_canvas": "The idle route does not enter and measure a modal canvas.",
    "centered_native_screens": "The ordinary-map surface does not exercise the centered native screens.",
    "map_return": "The idle route does not leave and return to the ordinary map.",
}


def _check(passed, reason, **measurements):
    return {"passed": passed, "failures": [] if passed else [reason], **measurements}


def declared_footer(meta: dict, width: int, height: int):
    """The authenticated candidate's own map footer (metadata map_footer_xywh), or None for the native rule."""
    declared = meta.get("map_footer_xywh")
    if declared is None:
        return None
    if (type(declared) is not list or len(declared) != 4 or any(type(v) is not int for v in declared)
            or declared[2:] != [324, 15] or declared[1] != height - 15 or not 32 <= declared[0] <= width - 32 - 324):
        raise ValueError("declared map footer must be one native 324x15 footer on the bottom band, between the corners")
    return declared[0], declared[1]


def replay(report, report_path, context, read, retained):
    """Recompute two of eight checks from one exact, independently authenticated map-idle run."""
    if set(report) != KEYS or report["evidence_class"] != EVIDENCE_CLASS or report["stable_stage_should_change"] is not False:
        raise ValueError("geometry requires its fixed evidence envelope and protected stable stage")
    identity = context["identity"]
    if not (matrix._multires_identity(identity) or matrix._latest_repair_identity(identity)
            or matrix._battle_identity(identity)):
        raise ValueError("map geometry requires a supported HD map candidate")
    parent = report_path.parent

    def pinned(ref, base, label, *, maximum):
        path, data = read(ref, base, label, maximum=maximum)
        retained.append((ref, base, maximum))
        return path, data

    producer, producer_bytes = pinned(report["producer"], parent, "map geometry producer", maximum=4 << 20)
    producer_name = next((name for name in soak.PRODUCERS if producer == (matrix.ROOT / name).resolve()), None)
    if producer_name is None:
        raise ValueError("fixed hidden session producer required")
    step = report["step"]
    if type(step) is not dict or set(step) != soak.STEP_KEYS:
        raise ValueError("map geometry requires one fixed pinned map-idle step")
    schedule = (step["tier"], step["route"], step["duration_sec"])
    if schedule not in (("short2", "map-idle", 120), ("short10", "map-idle", 600)):
        raise ValueError("short map-idle capture required")
    bound = matrix.candidate_artifact_limit(identity, "metadata", json_default=2 << 20, binary_default=32 << 20)
    _, meta_raw = pinned(context["artifact_refs"]["metadata"], Path("."), "geometry candidate metadata", maximum=bound)
    meta = evidence.parse_evidence_json(meta_raw, "geometry candidate metadata")
    marker = meta["probe_contract"]["acceptance_marker"]
    if not evidence._text(marker):
        raise ValueError("canonical loaded-image marker missing from reconstructed recipe")
    status = soak._step(step, schedule, parent, identity, pinned, matrix.sha(producer_bytes), marker, matrix.ROOT,
                        producer_name)
    if not (status["completed"] and status["clean"] and status["render"]):
        raise ValueError("geometry requires a completed, clean, capture-bound idle route: " + ", ".join(status["notes"]))
    session_path, raw = pinned(step["session_report"], parent, "geometry session", maximum=soak.MAX_SESSION_BYTES)
    log_path, log = pinned(step["cdb_log"], parent, "geometry CDB log", maximum=soak.MAX_LOG_BYTES)
    session = evidence.parse_evidence_json(raw, "geometry session")
    run = session_path.parent
    for key, name, field, limit in (("candidate", "clash95_hd_session.exe", "candidate_sha256", 32 << 20),
                                    ("canonical_probe", "candidate.cdb", "probe_sha256", 64 << 20)):
        ref = session["launch_artifacts"][key]
        path, _ = pinned(ref, run, "geometry loaded " + key, maximum=limit)
        if path != run / name or ref["sha256"] != identity[field]:
            raise ValueError("session-local image/probe differs from the authenticated candidate")
    observed = session_tool.parse_observations(log.decode("utf-8", errors="replace").replace("\r\n", "\n"), identity, meta)
    target = observed["target"]
    processes = [p for p in session["native_processes"] if p.get("role") == "candidate"]
    if (log_path != run / "cdb.log" or not target or observed["failures"] or not observed["initial_image_bytes_verified"]
            or len(processes) != 1 or processes[0].get("pid") != target["pid"]
            or processes[0].get("task_job_member") is not True
            or Path(processes[0].get("image_path", "")) != run / "clash95_hd_session.exe"
            or session["map_entry"]["pid"] != target["pid"]):
        raise ValueError("loaded-image marker, map and task-owned process do not identify one retained executable")
    captured = session["frames"][-1]
    width, height = map(int, identity["resolution"].split("x"))
    if not captured["path"].startswith("map-frame-") or (captured["width"], captured["height"]) != (width, height):
        raise ValueError("final frame is not an ordinary map surface at the selected resolution")
    _, pixels = pinned({"path": captured["path"], "sha256": captured["sha256"]}, run, "final geometry frame",
                       maximum=width * height)
    checks = {"loaded_candidate_contract": _check(True, "", candidate_sha256=identity["candidate_sha256"],
              probe_sha256=identity["probe_sha256"], canonical_marker_count=1)}
    if identity["profile"] == "classic":
        checks["frame_and_footer"] = _check(False, "Classic has no four-sided frame oracle in this verifier.")
    else:
        _, artwork = pinned(report["frame_resource"], parent, "native frame artwork", maximum=8 << 20)
        footer = declared_footer(meta, width, height)
        measured = frame.audit_surface(pixels, frame.FramedViewport(width, height), frame.load_native_frame(artwork),
                                       footer_xy=footer)
        checks["frame_and_footer"] = _check(measured["passed"], "Frame bands or footer differ from the original artwork.",
            frame_sha256=captured["sha256"], resource_sha256=frame.RESOURCE_SHA256,
            footer_origin=measured["footer"]["origin"],
            footer_origin_source="candidate_declared" if footer else "native_rule",
            bands={b["name"]: {"pixels": b["checked_pixels"], "mismatches": b["mismatches"]} for b in measured["bands"]},
            footer_pixels=measured["footer"]["checked_pixels"], footer_matches=measured["footer"]["exact_matches"])
    checks.update({name: _check(False, reason) for name, reason in PENDING.items()})
    return checks


def main(argv=None):
    import matrix_hidden_receipt as receipt
    import matrix_release_evidence as release
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-cell", type=Path, required=True)
    parser.add_argument("--session-report", type=Path, required=True)
    parser.add_argument("--frame-resource", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True, help="new directory under C:/ClashTests")
    args = parser.parse_args(argv)
    source, _, manifest = release._json_file(args.release_cell, "existing cell")
    output = receipt.output_root(args.output_root)
    session_path = matrix._plain_path(args.session_report)
    session = evidence.parse_evidence_json(matrix._bounded_bytes(session_path, "session", soak.MAX_SESSION_BYTES), "session")
    # Preserve the source manifest's authored SHA pins when rebasing relative references.
    def absolute(ref):
        return dict(ref, path=str(matrix._plain_path(source.parent / ref["path"])))
    lanes = {name: absolute(ref) for name, ref in manifest["lanes"].items()}
    _, _, coverage = release._json_reference(lanes["resolution_coverage"], source.parent, "coverage")
    duration = session["duration_sec"]
    step = dict(tier={120: "short2", 600: "short10"}[duration], route="map-idle", duration_sec=duration,
                session_report=receipt.file_ref(session_path), cdb_log=receipt.file_ref(session_path.with_name("cdb.log")))
    producer = next(name for name, schema in soak.PRODUCERS.items() if schema == session.get("schema"))
    report = dict(schema=release.LANE_SCHEMA, lane="geometry", identity=coverage["identity"], evidence_class=EVIDENCE_CLASS,
                  producer=receipt.file_ref(matrix.ROOT / producer), step=step,
                  frame_resource=receipt.file_ref(matrix._plain_path(args.frame_resource)), stable_stage_should_change=False)
    output.mkdir(parents=True, exist_ok=True)
    lanes["geometry"] = receipt._write_new(output / "geometry.json", report)
    declaration = dict(manifest, lanes=lanes, launcher_manifest=absolute(manifest["launcher_manifest"]),
                       candidate={k: absolute(v) for k, v in manifest["candidate"].items()})
    receipt._write_new(output / "release-cell.json", declaration)
    result = release.evaluate_release_manifest(output / "release-cell.json")
    receipt._write_new(output / "release-evaluation.json", result, default=str)
    geometry = result["lanes"]["geometry"]
    print(json.dumps({"candidate_authentication_passed": result["candidate_authentication_passed"],
        "source_consistency_passed": result["source_consistency_passed"], "geometry": geometry}, indent=2))
    return int(not (result["candidate_authentication_passed"] and result["source_consistency_passed"]
                    and geometry["checks"].get("loaded_candidate_contract", {}).get("passed") is True))


if __name__ == "__main__":
    raise SystemExit(main())
