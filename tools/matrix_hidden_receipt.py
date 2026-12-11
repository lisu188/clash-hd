#!/usr/bin/env python3
"""Assemble and grade the successor cells' hidden-host lanes from retained farm runs.

Offline only: this reads retained session reports, CDB logs, frames and saves,
writes new files under one external output root and launches nothing.

An index directory supplies the historical hd_multires_v1 cells. A latest-map
qualification bundle instead supplies the launcher's exact deployed file
references for the same profile and resolution. Each lane with a matrix-context
hidden replay (tools/matrix_soak_lanes.py, tools/matrix_continuity_lanes.py)
takes every farm list written for that cell and lane, newest session first. A
list is pinned as a matrix_cell_lane_evidence_v1 report and replayed; the first
list that passes is kept, otherwise the newest usable one. The cell also gets
its resolution_coverage report and a placeholder for every lane that has no
verifier, then a matrix_cell_release_manifest_v1.

tools/matrix_release_evidence.py then evaluates that manifest on its own: it
reauthenticates the candidate and replays every pinned file again. Its verdict
is the receipt's verdict. This builder's replay only chooses among lists and
fills the claimed checks, which the evaluator compares with its own.

A pass is hidden_cdb_host evidence with disclosed debugger-forced mechanisms.
It is not visible composition, manual input, release acceptance or promotion.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePath, PureWindowsPath
import re
import sys
from typing import Any, Callable, Iterable

ROOT = Path(__file__).resolve().parents[1]
for _directory in (ROOT, ROOT / "tools"):
    if str(_directory) not in sys.path:
        sys.path.insert(0, str(_directory))

import complete_hd_evidence as evidence  # noqa: E402
import hd_multires_route_extras as route_extras  # noqa: E402
import matrix_continuity_lanes as continuity_lanes  # noqa: E402
import matrix_release_evidence as release  # noqa: E402
import matrix_soak_lanes as soak_lanes  # noqa: E402
import resolution_release_matrix as matrix  # noqa: E402

SCHEMA = "hd_multires_hidden_lanes_receipt_v1"
HIDDEN_LANES = (*soak_lanes.LANES, *continuity_lanes.LANES)
IMPLEMENTED_LANES = ("resolution_coverage", *HIDDEN_LANES)
EXTERNAL = PureWindowsPath("C:/ClashTests")
ORIGINAL = Path("C:/Clash/clash95.exe")
NO_EVIDENCE = "no runtime evidence has been collected for this lane"
EVIDENCE_LIMITS = ("hidden_cdb_host observations of debugger-forced routes with disclosed mechanisms; "
                   "not visible composition, manual input, release acceptance or promotion")
SESSION_NAME = re.compile(r"session-(\d{8}-\d{6})-[0-9a-f]{8}")
MAX_LIST_BYTES = 1024 * 1024
MAX_PRODUCER_BYTES = 4 * 1024 * 1024
MAX_NOTES = 8
MAX_NOTE_CHARS = 400
_CHUNK = 1024 * 1024

Grade = Callable[[dict], tuple[dict, list[str]]]


def successor_cells() -> tuple[str, ...]:
    return tuple(f"{profile}/{resolution}" for profile in matrix.PROFILES for resolution in matrix.MULTIRES_PRESETS)


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        while chunk := source.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def file_ref(path: Path) -> dict:
    """A path and SHA-256 reference to one existing regular file."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"retained file is missing: {path}")
    return {"path": str(path), "sha256": sha_file(path)}


def output_root(path: Path, *, external: PurePath = EXTERNAL, repo_root: Path = ROOT) -> Path:
    """A new or empty directory strictly inside the external root and outside the repository."""
    target = matrix._plain_path(Path(path))
    pure = type(external)(str(target))
    if not pure.is_relative_to(external) or pure == external:
        raise ValueError(f"output root must lie inside {external}: {target}")
    if target.resolve().is_relative_to(repo_root.resolve()):
        raise ValueError("output root must lie outside the repository")
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise ValueError(f"output root must be new or empty: {target}")
    return target


def _session_stamp(row: Any) -> str:
    session = row.get("session") if type(row) is dict else None
    match = SESSION_NAME.fullmatch(PureWindowsPath(str(session)).name) if type(session) is str else None
    return match.group(1) if match else ""


def farm_lists(farm_roots: Iterable[Path], cell_id: str, lane: str) -> list[tuple[str, Path, dict]]:
    """Every list a farm wrote for this cell and lane, newest session first."""
    found = []
    for farm in farm_roots:
        folder = Path(farm) / "lists"
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.json")):
            try:
                with path.open("rb") as source:
                    raw = source.read(MAX_LIST_BYTES + 1)
                if len(raw) > MAX_LIST_BYTES:
                    continue
                data = json.loads(raw.decode("utf-8"))
            except (OSError, UnicodeDecodeError, ValueError):
                continue
            rows = data.get("rows") if type(data) is dict else None
            if (type(data) is not dict or data.get("cell") != cell_id or data.get("lane") != lane
                    or type(rows) is not list or not rows
                    or any(type(row) is not dict or type(row.get("session")) is not str for row in rows)):
                continue
            found.append((max(_session_stamp(row) for row in rows), path, data))
    found.sort(key=lambda item: (item[0], str(item[1])), reverse=True)
    return found


def lane_steps(lane: str, rows: list) -> list[dict]:
    """Pin each listed run's session report, CDB log and every save its lane replays."""
    if lane in soak_lanes.LANES:
        schedule = soak_lanes.SCHEDULE[lane]
    elif lane in continuity_lanes.LANES:
        schedule = continuity_lanes.SCHEDULE[lane]
    else:
        raise ValueError(f"{lane} has no hidden replay")
    if len(rows) != len(schedule):
        raise ValueError(f"list has {len(rows)} rows; {lane} requires exactly {len(schedule)}")
    steps = []
    for index, (row, expected) in enumerate(zip(rows, schedule)):
        session = Path(row["session"])
        pinned = {"session_report": file_ref(session / "session-report.json"),
                  "cdb_log": file_ref(session / "cdb.log")}
        if lane in soak_lanes.LANES:
            steps.append({"tier": row.get("tier"), "route": row.get("route"),
                          "duration_sec": row.get("duration_sec"), **pinned})
            continue
        role, request = expected
        spec = route_extras.prepare(request, route=route_extras.ROUTE, duration=route_extras.DURATION)
        keys = continuity_lanes.SAVE_KEYS[lane][index]
        saves = {key: file_ref(session / "route-extra" / PureWindowsPath(name).name)
                 for key, name in zip(keys, spec["post_files"])}
        steps.append({"role": row.get("role"), **pinned, **saves})
    return steps


def failing_checks(checks: Any) -> list[str]:
    if type(checks) is not dict:
        return []
    return [name for name, value in checks.items() if type(value) is not dict or value.get("passed") is not True]


def _bounded(notes: Iterable[Any]) -> list[str]:
    return [str(note)[:MAX_NOTE_CHARS] for note in list(notes)[:MAX_NOTES]]


def lane_report(lane: str, identity: dict, producer: dict, steps: list, checks: dict, notes: list[str]) -> dict:
    """A lane report that claims exactly what its own replay measured."""
    lanes = soak_lanes if lane in soak_lanes.LANES else continuity_lanes
    failures = [*notes, *(f"check failed: {name}" for name in failing_checks(checks))]
    return {"schema": release.LANE_SCHEMA, "lane": lane, "identity": identity,
            "evidence_class": lanes.EVIDENCE_CLASS, "producer": producer, "steps": steps,
            "checks": checks, "passed": not failures, "failures": failures,
            "stable_stage_should_change": False}


def placeholder(lane: str, identity: dict) -> dict:
    return {"schema": release.LANE_SCHEMA, "lane": lane, "identity": identity, "evidence_class": None,
            "passed": False, "failures": [NO_EVIDENCE]}


def choose(lane: str, candidates: list[tuple[str, Path, dict]], build: Callable[[str, list], list],
           grade: Callable[[list], tuple[dict, list[str]]]) -> tuple[dict | None, list[dict]]:
    """The first candidate list whose replay passes, else the newest usable one, and every attempt."""
    chosen, fallback, tried = None, None, []
    for stamp, path, data in candidates:
        attempt = {"list": str(path), "newest_session": stamp, "passed": False, "notes": []}
        tried.append(attempt)
        try:
            steps = build(lane, data["rows"])
            checks, notes = grade(steps)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            attempt["notes"] = _bounded([f"list unusable: {type(exc).__name__}: {exc}"])
            continue
        failing = failing_checks(checks)
        attempt.update(passed=not notes and not failing, notes=_bounded([*notes, *failing]))
        selection = {"list": str(path), "steps": steps, "checks": checks, "notes": notes,
                     "sessions": [PureWindowsPath(str(row.get("session"))).name for row in data["rows"]]}
        if attempt["passed"]:
            chosen = selection
            break
        if fallback is None:
            fallback = selection
    return chosen or fallback, tried


def _dump(value: Any, *, default: Callable | None = None) -> str:
    return json.dumps(value, indent=2, allow_nan=False, default=default) + "\n"


def _write_new(path: Path, value: Any, *, default: Callable | None = None) -> dict:
    text = _dump(value, default=default)
    with Path(path).open("x", encoding="utf-8", newline="\n") as target:
        target.write(text)
    return file_ref(path)


def candidate_refs(index_root: Path, cell_id: str, original: Path) -> dict:
    folder = Path(index_root) / cell_id
    refs = {"base_executable": file_ref(original), "executable": file_ref(folder / "candidate.exe"),
            "metadata": file_ref(folder / "candidate.json")}
    probe = folder / "candidate.cdb"
    if probe.is_file():
        refs["probe"] = file_ref(probe)
    return refs


def current_bundle_refs(root: Path, cell_id: str, original: Path) -> tuple[dict, dict]:
    """Resolve the four declared files without copying or replacing the launcher's artifacts."""
    refs, declaration, _ = bundle_refs(root, cell_id, original)
    return refs, declaration


def bundle_refs(root: Path, cell_id: str, original: Path) -> tuple[dict, dict, str]:
    """Like current_bundle_refs, for a latest-map or an admitted tactical-battle bundle; also return its schema."""
    import hd_multires_qualification as qualification
    path = matrix._plain_path(Path(root) / cell_id / "bundle.json")
    raw = qualification.read_file(path, matrix.MAX_JSON_BYTES)
    bundle = evidence.parse_evidence_json(raw, "current launcher bundle")
    if (type(bundle) is not dict or set(bundle) != {"schema", "cell_id", "artifacts"}
            or bundle["schema"] not in (qualification.CURRENT_SCHEMA, qualification.BATTLE_SCHEMA)
            or bundle["cell_id"] != cell_id
            or type(bundle["artifacts"]) is not dict or set(bundle["artifacts"]) != set(qualification.ARTIFACT_NAMES)):
        raise ValueError("exact current launcher candidate bundle, cell and four artifact references required")
    refs = {}
    for name, ref in bundle["artifacts"].items():
        if (type(ref) is not dict or set(ref) != {"path", "sha256"} or type(ref["path"]) is not str
                or not ref["path"] or type(ref["sha256"]) is not str or not evidence.SHA_RE.fullmatch(ref["sha256"])):
            raise ValueError("current launcher artifact requires a path and SHA-256")
        refs[name] = {"path": str(qualification.plain_path(path.parent / ref["path"])), "sha256": ref["sha256"].lower()}
    supplied_original = qualification.plain_path(original)
    if (Path(refs["base_executable"]["path"]) != supplied_original
            or refs["base_executable"]["sha256"] != sha_file(supplied_original)):
        raise ValueError("current launcher bundle must reference the selected original executable")
    return refs, {"path": str(path), "sha256": hashlib.sha256(raw).hexdigest()}, bundle["schema"]


def assemble_cell(cell_id: str, index_root: Path, farm_roots: list[Path], out_root: Path,
                  original: Path = ORIGINAL, *, bundle_mode: bool = False) -> dict:
    """Write one cell's lane reports, manifest and independent evaluation; return its summary."""
    folder = out_root / cell_id
    folder.mkdir(parents=True, exist_ok=False)
    schema = None
    if bundle_mode:
        candidate, bundle_ref, schema = bundle_refs(index_root, cell_id, original)
    else:
        candidate, bundle_ref = candidate_refs(index_root, cell_id, original), None
    launcher_path = matrix.ROOT / "src/launcher/resolutions.json"
    launcher = file_ref(launcher_path)
    manifest, _ = matrix._inventory(matrix.ROOT)
    context = matrix.authenticate_candidate(cell_id, candidate, folder, manifest, repo_root=matrix.ROOT)
    identity = context["identity"] = release.cell_identity(context, cell_id, manifest, launcher["sha256"])
    if bundle_mode:
        import hd_multires_qualification as qualification
        if schema == qualification.BATTLE_SCHEMA:
            from hd_multires_battle_recipe import is_battle_identity
            if not is_battle_identity(identity["profile"], identity["resolution"], identity["stage"],
                                      identity["recipe_revision"]):
                raise ValueError("tactical-battle bundle does not contain its exact admitted battle recipe")
        else:
            from hd_multires_current_recipe import is_latest_identity
            if not is_latest_identity(identity["profile"], identity["resolution"], identity["stage"],
                                      identity["recipe_revision"]):
                raise ValueError("current launcher bundle does not contain its exact latest map recipe")
    metadata_bound = matrix.candidate_artifact_limit(identity, "metadata", json_default=release.MAX_JSON_BYTES,
                                                     binary_default=release.MAX_CANDIDATE_BYTES)
    _, metadata_raw = release._reference_bytes(context["artifact_refs"]["metadata"], Path("."),
                                               "candidate metadata", maximum=metadata_bound)
    marker = evidence.parse_evidence_json(metadata_raw, "candidate metadata")["probe_contract"]["acceptance_marker"]
    producers = {}
    for name in soak_lanes.PRODUCERS:
        producer_path = (matrix.ROOT / name).resolve()
        producer_raw = producer_path.read_bytes()
        if len(producer_raw) > MAX_PRODUCER_BYTES:
            raise ValueError("hidden session producer exceeds its bound")
        producers[name] = ({"path": str(producer_path), "sha256": hashlib.sha256(producer_raw).hexdigest()}, producer_raw)

    def producer_for(steps: list) -> str:
        """The one producer every run of a list names through its session schema (v1 when mixed or unknown)."""
        schemas = set()
        for step in steps:
            path = Path(step["session_report"]["path"])
            session = evidence.parse_evidence_json(matrix._bounded_bytes(path, str(path), soak_lanes.MAX_SESSION_BYTES),
                                                   "farm session report")
            schemas.add(session.get("schema") if type(session) is dict else None)
        return next((name for name, schema in soak_lanes.PRODUCERS.items() if schemas == {schema}), soak_lanes.PRODUCER)

    reports, chosen_lists = {}, {}
    for lane in HIDDEN_LANES:
        lanes = soak_lanes if lane in soak_lanes.LANES else continuity_lanes
        report_path = folder / f"lane-{lane}.json"

        def grade(steps: list, lane: str = lane, lanes: Any = lanes, report_path: Path = report_path):
            name = producer_for(steps)
            ref, raw = producers[name]
            draft = lane_report(lane, identity, ref, steps, {}, [])
            return lanes.replay(lane, draft, report_path, identity, release._reference_bytes,
                                raw, marker, matrix.ROOT, name)

        candidates = farm_lists(farm_roots, cell_id, lane)
        selection, tried = choose(lane, candidates, lane_steps, grade)
        if selection is None:
            reports[lane] = placeholder(lane, identity)
        else:
            reports[lane] = lane_report(lane, identity, producers[producer_for(selection["steps"])][0],
                                        selection["steps"], selection["checks"], _bounded(selection["notes"]))
        chosen_lists[lane] = {"list": selection["list"] if selection else None,
                              "sessions": selection["sessions"] if selection else [],
                              "lists_given": len(candidates), "tried": tried}

    coverage = release._coverage_checks(context, manifest)
    coverage_failures = [f"check failed: {name}" for name in failing_checks(coverage)]
    reports["resolution_coverage"] = {
        "schema": release.LANE_SCHEMA, "lane": "resolution_coverage", "identity": identity,
        "evidence_class": "repo_resolution_coverage",
        "producer": file_ref(matrix.ROOT / release.PRODUCER), "source_artifacts": [launcher],
        "checks": coverage, "passed": not coverage_failures, "failures": coverage_failures,
        "stable_stage_should_change": False, "release_resolutions": [identity["resolution"]]}
    for lane in release.REQUIRED_LANES:
        reports.setdefault(lane, placeholder(lane, identity))
    lane_refs = {lane: _write_new(folder / f"lane-{lane}.json", reports[lane]) for lane in release.REQUIRED_LANES}
    _write_new(folder / "chosen-lists.json", chosen_lists)
    manifest_ref = _write_new(folder / "release-cell.json", {
        "schema": release.RELEASE_SCHEMA, "cell_id": cell_id, "candidate": candidate,
        "launcher_manifest": launcher, "lanes": lane_refs})
    evaluation = release.evaluate_release_manifest(Path(manifest_ref["path"]))
    evaluation_ref = _write_new(folder / "release-evaluation.json", evaluation, default=str)
    result = summarize_cell(cell_id, identity, evaluation, chosen_lists, lane_refs, manifest_ref, evaluation_ref)
    if bundle_ref is not None:
        release._reference_bytes(bundle_ref, folder, "current launcher bundle", maximum=matrix.MAX_JSON_BYTES)
        result["launcher_bundle"] = bundle_ref
    return result


def summarize_cell(cell_id: str, identity: dict, evaluation: dict, chosen_lists: dict, lane_refs: dict,
                   manifest_ref: dict, evaluation_ref: dict) -> dict:
    lanes = {}
    for lane in IMPLEMENTED_LANES:
        result = evaluation.get("lanes", {}).get(lane, {})
        entry = {"passed": result.get("passed") is True, "failing_checks": failing_checks(result.get("checks")),
                 "failures": _bounded(result.get("failures", [])), "lane_report_sha256": lane_refs[lane]["sha256"]}
        if lane in chosen_lists:
            entry.update(list=chosen_lists[lane]["list"], sessions=chosen_lists[lane]["sessions"],
                         lists_given=chosen_lists[lane]["lists_given"])
        lanes[lane] = entry
    return {"cell_id": cell_id, "candidate_sha256": identity.get("candidate_sha256"),
            "probe_sha256": identity.get("probe_sha256"),
            "candidate_authentication_passed": evaluation.get("candidate_authentication_passed") is True,
            "release_manifest_sha256": manifest_ref["sha256"], "evaluation_sha256": evaluation_ref["sha256"],
            "lanes": lanes}


def summarize(cells: dict[str, dict], requested_count: int) -> dict:
    return {lane: {"passed": sum(1 for cell in cells.values() if cell["lanes"].get(lane, {}).get("passed")),
                   "cells": requested_count} for lane in IMPLEMENTED_LANES}


def build_receipt(index_root: Path, farm_roots: list[Path], out_root: Path, cells: Iterable[str],
                  original: Path = ORIGINAL, source_commit: str | None = None, *, bundle_mode: bool = False) -> dict:
    requested = tuple(dict.fromkeys(cells))
    results, errors = {}, {}
    for cell_id in requested:
        try:
            results[cell_id] = assemble_cell(cell_id, index_root, farm_roots, out_root, original, bundle_mode=bundle_mode)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, ImportError) as exc:
            errors[cell_id] = f"{type(exc).__name__}: {str(exc)[:MAX_NOTE_CHARS]}"
        print(f"{cell_id}: " + (", ".join(f"{lane}={'pass' if entry['passed'] else 'FAIL'}"
                                          for lane, entry in results[cell_id]["lanes"].items())
                                if cell_id in results else f"ERROR {errors[cell_id]}"), flush=True)
    return {"schema": SCHEMA, "generated_at": datetime.now(timezone.utc).isoformat(),
            "source_commit": source_commit, "builder": file_ref(Path(__file__).resolve()),
            "evaluator": file_ref(matrix.ROOT / release.PRODUCER),
            "producer": file_ref(matrix.ROOT / soak_lanes.PRODUCER),
            "producers": {name: file_ref(matrix.ROOT / name) for name in soak_lanes.PRODUCERS},
            "original_sha256": sha_file(original), ("bundle_root" if bundle_mode else "index_root"): str(index_root),
            "farm_roots": [str(root) for root in farm_roots], "output_root": str(out_root),
            "evidence_limits": EVIDENCE_LIMITS, "runtime_launched": False,
            "implemented_lanes": list(IMPLEMENTED_LANES),
            "unimplemented_lanes": list(release.UNIMPLEMENTED_LANES),
            "cell_counts": {"requested": len(requested), "assembled": len(results), "errors": len(errors)},
            "summary": summarize(results, len(requested)), "cell_errors": errors, "cells": results}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    roots = parser.add_mutually_exclusive_group(required=True)
    roots.add_argument("--index-root", type=Path,
                        help="matrix index directory holding <profile>/<WxH>/candidate.{exe,json,cdb}")
    roots.add_argument("--bundle-root", type=Path,
                       help="explicit latest launcher map recipe bundles under <profile>/<WxH>/bundle.json")
    parser.add_argument("--farm-root", type=Path, action="append", required=True,
                        help="farm directory with a lists/ folder; repeat for every farm")
    parser.add_argument("--output-root", type=Path, required=True, help="new directory under C:/ClashTests")
    parser.add_argument("--original", type=Path, default=ORIGINAL)
    parser.add_argument("--cell", action="append", default=None, help="limit to these cells (default: all 32)")
    parser.add_argument("--source-commit", default=None, help="commit of this checkout, recorded in the receipt")
    args = parser.parse_args(argv)
    cells = tuple(args.cell) if args.cell else successor_cells()
    unknown = sorted(set(cells) - set(successor_cells()))
    if unknown:
        parser.error(f"unknown successor cells: {', '.join(unknown)}")
    out_root = output_root(args.output_root)
    out_root.mkdir(parents=True, exist_ok=True)
    receipt = build_receipt(args.bundle_root or args.index_root, args.farm_root, out_root, cells,
                            args.original, args.source_commit, bundle_mode=args.bundle_root is not None)
    _write_new(out_root / "receipt.json", receipt)
    counts = receipt["cell_counts"]
    print(f"Cells assembled: {counts['assembled']}/{counts['requested']} ({counts['errors']} errors)")
    for lane, row in receipt["summary"].items():
        print(f"{lane}: {row['passed']}/{row['cells']}")
    return 1 if receipt["cell_errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
