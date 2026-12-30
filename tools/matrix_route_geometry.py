"""Replay the recorded castle, army and Keep routes on top of an existing map geometry capture.

complete_hd_route_geometry.py compares the pictures of a build with those of the original. This module binds them to one
freshly authenticated matrix cell. Only the fixed recorder counts, its debugger text is composed again from the cell's own
two executables, and every report, picture and palette is read again by its digest. The other three geometry checks still
come from the map and pan captures. All of it is hidden evidence, no proof of a visible window or a real mouse.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import complete_hd_evidence as evidence
import complete_hd_route_geometry as geometry
import complete_hd_routes as recorder
import matrix_map_geometry as idle
import matrix_pan_geometry as pan
import resolution_release_matrix as matrix


EVIDENCE_CLASS = "hidden_cdb_route_geometry_v1"
KEYS = {"schema", "lane", "identity", "evidence_class", "map_geometry", "recorder", "routes", "stable_stage_should_change"}
RECORDER = "tools/complete_hd_routes.py"
CELL = "completehd", "1920x1080"
# What the recorder takes from the metadata of a build. Its debugger text depends on nothing else but the executable.
DECLARED = ("profile", "resolution", "stage", "recipe_revision", "candidate_sha256", "original_sha256", "startup_slot_list")


def _commands(side, context, pinned):
    """The identity of one side, and the debugger text that the recorder must have used for each of its routes."""
    refs = context["artifact_refs"]
    if side == "original":
        exe, image = pinned(refs["base_executable"], Path("."), "original executable", maximum=32 << 20)
        own = recorder.identify(exe, side, matrix.sha(image))
    else:
        _, image = pinned(refs["executable"], Path("."), "candidate executable", maximum=32 << 20)
        bound = matrix.candidate_artifact_limit(context["identity"], "metadata", json_default=2 << 20, binary_default=32 << 20)
        _, raw = pinned(refs["metadata"], Path("."), "route candidate metadata", maximum=bound)
        meta = evidence.parse_evidence_json(raw, "route candidate metadata")
        own = {key: meta[key] for key in DECLARED}
        if matrix.sha(image) != own["candidate_sha256"]:
            raise ValueError("the candidate's metadata describes another executable")
    return own, recorder.build_commands(image, own, side, recorder.ROUTES)[1]


def _side(side, refs, producer, parent, context, pinned) -> Path:
    """Check the reports and files of one side, and return the folder that holds nothing else."""
    if set(refs) != set(recorder.ROUTES):
        raise ValueError(f"the side {side} needs every route of the recorder exactly once")
    own, commands = _commands(side, context, pinned)
    folders = set()
    for route, ref in refs.items():
        path, raw = pinned(ref, parent, f"{side} {route} report", maximum=1 << 20)
        row = evidence.parse_evidence_json(raw, f"{side} {route} report")
        expected = dict(schema=recorder.SCHEMA, side=side, route=route, candidate_sha256=own["candidate_sha256"],
                        stage=own["stage"], recipe_revision=own["recipe_revision"], producer_sha256=producer,
                        command_sha256=matrix.sha(commands[route]), sites_checked=len(recorder.sites(route)), failures=[],
                        cleanup_verified=True, visible_runtime=False, physical_input=False, promotion_ready=False)
        wrong = [key for key, value in expected.items() if key not in row or not evidence._same_raw_json(row[key], value)]
        if row.get("proxy_sha256") not in recorder.PROXIES:
            wrong.append("proxy_sha256")
        if (path.parent.name, path.name) != (route, "report.json"):
            wrong.append("place on the disk")
        if wrong:
            raise ValueError(f"{side} {route} is not a clean recording of this cell: " + ", ".join(wrong))
        folders.add(path.parent.parent)
        files = {name: picture["sha256"] for name, picture in row["pictures"].items()}
        files |= {f"{name}-palette.bin": digest for name, digest in row["palettes"].items()}
        for name, digest in files.items():
            if Path(name).name != name:
                raise ValueError(f"{side} {route} names a file in another folder")
            pinned({"path": name, "sha256": digest}, path.parent, f"{side} {route} {name}", maximum=1920 * 1080)
    if len(folders) != 1:
        raise ValueError(f"the routes of the side {side} lie in different folders")
    folder = folders.pop()
    if {path.parent.name for path in folder.glob("*/report.json")} != set(refs):
        raise ValueError(f"the folder of the side {side} holds other routes too")
    return folder


def _routes(report, context, parent, pinned) -> dict:
    """The five checks of the pictures, each in the form of the other geometry checks."""
    if (context["identity"]["profile"], context["identity"]["resolution"]) != CELL:
        raise ValueError("only Complete HD 1920x1080 has recorded routes")
    path, source = pinned(report["recorder"], parent, "route recorder", maximum=4 << 20)
    if path != (matrix.ROOT / RECORDER).resolve():
        raise ValueError("the fixed route recorder is required")
    producer = matrix.sha(source.replace(b"\r\n", b"\n"))
    folders = [_side(side, report["routes"][side], producer, parent, context, pinned) for side in ("hd", "original")]
    result, checks = geometry.verify(*folders), {}
    for name in geometry.CHECKS:
        row = result["checks"][name]
        passed = row["passed"] is True and result["evidence"] == "recorded"
        reasons = [*row["faults"], *("missing: " + text for text in row["missing"])] or ["these are no recorded routes"]
        checks[name] = dict(passed=passed, failures=[] if passed else reasons, numbers=row["numbers"], masks=row["masks"])
    return checks


def replay(report, report_path, context, read, retained):
    if set(report) != KEYS or report["evidence_class"] != EVIDENCE_CLASS or report["stable_stage_should_change"] is not False:
        raise ValueError("route geometry requires its fixed evidence envelope and protected stable stage")
    parent = report_path.parent

    def pinned(ref, base, label, *, maximum):
        path, data = read(ref, base, label, maximum=maximum)
        retained.append((ref, base, maximum))
        return path, data

    path, raw = pinned(report["map_geometry"], parent, "map geometry", maximum=2 << 20)
    seed = evidence.parse_evidence_json(raw, "map geometry")
    earlier = {idle.EVIDENCE_CLASS: idle, pan.EVIDENCE_CLASS: pan}.get(seed["evidence_class"])
    if (earlier is None or seed["schema"] != report["schema"] or seed["lane"] != "geometry"
            or not evidence._same_raw_json(seed["identity"], context["identity"])):
        raise ValueError("map geometry belongs to another lane, class or candidate")
    checks = earlier.replay(seed, path, context, read, retained)
    try:
        checks.update(_routes(report, context, parent, pinned))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError) as error:
        checks.update({name: {"passed": False, "failures": [f"{type(error).__name__}: {error}"]} for name in geometry.CHECKS})
    return checks


def main(argv=None):
    import matrix_hidden_receipt as receipt
    import matrix_release_evidence as release
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--release-cell", type=Path, required=True, help="existing release cell with retained map geometry")
    parser.add_argument("--routes", type=Path, required=True, help="output folder of the recorder, with both sides")
    parser.add_argument("--output-root", type=Path, required=True, help="new directory under C:/ClashTests")
    args = parser.parse_args(argv)
    source, _, manifest = release._json_file(args.release_cell, "existing cell")
    output = receipt.output_root(args.output_root)

    def absolute(ref):
        return dict(ref, path=str(matrix._plain_path(source.parent / ref["path"])))
    lanes = {key: absolute(ref) for key, ref in manifest["lanes"].items()}
    _, _, seed = release._json_reference(lanes["geometry"], source.parent, "map geometry")
    recorded = {side: {route: receipt.file_ref(matrix._plain_path(args.routes / side / route / "report.json"))
                       for route in recorder.ROUTES} for side in ("hd", "original")}
    report = dict(schema=release.LANE_SCHEMA, lane="geometry", identity=seed["identity"], evidence_class=EVIDENCE_CLASS,
                  map_geometry=lanes["geometry"], recorder=receipt.file_ref(matrix.ROOT / RECORDER), routes=recorded,
                  stable_stage_should_change=False)
    output.mkdir(parents=True, exist_ok=True)
    lanes["geometry"] = receipt._write_new(output / "geometry.json", report)
    declaration = dict(manifest, lanes=lanes, launcher_manifest=absolute(manifest["launcher_manifest"]),
                       candidate={key: absolute(ref) for key, ref in manifest["candidate"].items()})
    receipt._write_new(output / "release-cell.json", declaration)
    result = release.evaluate_release_manifest(output / "release-cell.json")
    receipt._write_new(output / "release-evaluation.json", result, default=str)
    lane = result["lanes"]["geometry"]
    print(json.dumps({"checks": {name: row["passed"] for name, row in lane["checks"].items()}, "failures": lane["failures"]}))
    return int(not (result["candidate_authentication_passed"] and result["source_consistency_passed"]
                    and all(lane["checks"].get(name, {}).get("passed") is True for name in geometry.CHECKS)))


if __name__ == "__main__":
    raise SystemExit(main())
