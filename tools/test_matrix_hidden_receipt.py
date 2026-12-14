"""Synthetic fixtures for the hidden-lane receipt builder.

Farm lists point at complete retained run directories built by the continuity
replay's own fixtures. No game, debugger, capture or candidate authentication
runs; the evaluator's real replays grade the synthetic runs.
"""
from __future__ import annotations

from contextlib import redirect_stdout
from datetime import timedelta
import io
import json
from pathlib import Path, PureWindowsPath
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import matrix_continuity_lanes as continuity  # noqa: E402
import matrix_hidden_receipt as receipt  # noqa: E402
import matrix_release_evidence as release  # noqa: E402
import matrix_soak_lanes as soak  # noqa: E402
from test_matrix_continuity_lanes import Run, SOURCE, STATE, flipped  # noqa: E402
from test_matrix_soak_lanes import IDENTITY, MARKER, PRODUCER, START, sha, write  # noqa: E402

LANE = "save_load_roundtrip"
CELL = "framed/1920x1080"


def farm_list(farm: Path, name: str, cell: str, lane: str, rows: list) -> Path:
    path = farm / "lists" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"cell": cell, "lane": lane, "rows": rows}), encoding="utf-8")
    return path


def grade_round_trip(root: Path):
    def grade(steps):
        return continuity.replay(LANE, {"steps": steps}, root / "lane.json", IDENTITY, release._reference_bytes,
                                 PRODUCER, MARKER, Path(__file__).resolve().parents[1])
    return grade


class FarmListTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="clash-hidden-receipt-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_lists_are_filtered_by_content_and_ordered_newest_session_first(self):
        one, two = self.root / "farm-a", self.root / "farm-b"
        session = lambda stamp: {"session": f"C:\\ClashTests\\x\\session-{stamp}-0123abcd"}
        older = farm_list(one, "framed-1920x1080-long_map_idle.json", CELL, "long_map_idle",
                          [session("20261103-120000")])
        newer = farm_list(two, "renamed.json", CELL, "long_map_idle", [session("20261112-080000")])
        farm_list(one, "other-cell.json", "framed/1024x768", "long_map_idle", [session("20261120-000000")])
        farm_list(one, "other-lane.json", CELL, "long_map_pan", [session("20261120-000000")])
        farm_list(two, "no-rows.json", CELL, "long_map_idle", [])
        (two / "lists" / "broken.json").write_text("{not json", encoding="utf-8")
        (two / "lists" / "array.json").write_text("[1, 2]", encoding="utf-8")
        found = receipt.farm_lists([one, two, self.root / "missing"], CELL, "long_map_idle")
        self.assertEqual([path for _, path, _ in found], [newer, older])
        self.assertEqual([stamp for stamp, _, _ in found], ["20261112-080000", "20261103-120000"])

    def test_soak_steps_pin_each_run_report_and_log(self):
        session = self.root / "session-20261112-080000-0123abcd"
        report = write(session / "session-report.json", b"{}")
        log = write(session / "cdb.log", b"log\r\n")
        rows = [{"tier": "long2h", "route": "map-idle", "duration_sec": 7200, "session": str(session),
                 "extra": None, "passed": True}]
        steps = receipt.lane_steps("long_map_idle", rows)
        self.assertEqual(steps, [{"tier": "long2h", "route": "map-idle", "duration_sec": 7200,
                                  "session_report": report, "cdb_log": log}])
        self.assertEqual(set(steps[0]), soak.STEP_KEYS)
        with self.assertRaisesRegex(ValueError, "requires exactly 5"):
            receipt.lane_steps("short_soak_ladder", rows)
        (session / "cdb.log").unlink()
        with self.assertRaises(FileNotFoundError):
            receipt.lane_steps("long_map_idle", rows)

    def test_continuity_steps_equal_the_replay_fixture_steps(self):
        (first, request_a), (second, request_b) = continuity.SCHEDULE[LANE]
        runs = [Run(self.root, first, request_a, START, loaded=SOURCE, saved=STATE),
                Run(self.root, second, request_b, START + timedelta(seconds=300), loaded=STATE, saved=STATE)]
        expected = [run.save() for run in runs]
        rows = [{"role": run.role, "session": str(run.directory)} for run in runs]
        self.assertEqual(receipt.lane_steps(LANE, rows), expected)

    def test_unknown_lane_has_no_steps(self):
        with self.assertRaisesRegex(ValueError, "no hidden replay"):
            receipt.lane_steps("geometry", [])


class ChoiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="clash-hidden-receipt-choice-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def round_trip(self, name: str, *, resaved: bytes) -> list[dict]:
        (first, request_a), (second, request_b) = continuity.SCHEDULE[LANE]
        base = self.root / name
        runs = [Run(base, first, request_a, START, loaded=SOURCE, saved=STATE),
                Run(base, second, request_b, START + timedelta(seconds=300), loaded=STATE, saved=resaved)]
        for run in runs:
            run.save()
        return [{"role": run.role, "session": str(run.directory)} for run in runs]

    def test_first_passing_list_is_kept_through_the_real_replay(self):
        drifted = self.round_trip("drifted", resaved=flipped(STATE, 100))
        good = self.round_trip("good", resaved=STATE)
        candidates = [("20261112-000000", self.root / "newer.json", {"rows": drifted}),
                      ("20261104-000000", self.root / "older.json", {"rows": good})]
        chosen, tried = receipt.choose(LANE, candidates, receipt.lane_steps, grade_round_trip(self.root))
        self.assertEqual(chosen["list"], str(self.root / "older.json"))
        self.assertFalse(receipt.failing_checks(chosen["checks"]))
        self.assertEqual([attempt["passed"] for attempt in tried], [False, True])
        self.assertIn("state_hashes_match", tried[0]["notes"])

    def test_newest_usable_list_is_kept_when_none_passes(self):
        drifted = self.round_trip("drifted", resaved=flipped(STATE, 100))
        missing = [{"role": "save", "session": str(self.root / "gone")},
                   {"role": "reload_save", "session": str(self.root / "gone")}]
        candidates = [("20261113-000000", self.root / "missing.json", {"rows": missing}),
                      ("20261112-000000", self.root / "drifted.json", {"rows": drifted}),
                      ("20261101-000000", self.root / "drifted-old.json", {"rows": drifted})]
        chosen, tried = receipt.choose(LANE, candidates, receipt.lane_steps, grade_round_trip(self.root))
        self.assertEqual(chosen["list"], str(self.root / "drifted.json"))
        self.assertEqual(receipt.failing_checks(chosen["checks"]), ["state_hashes_match"])
        self.assertEqual(len(tried), 3)
        self.assertTrue(tried[0]["notes"][0].startswith("list unusable: FileNotFoundError"))

    def test_no_candidates_choose_nothing(self):
        self.assertEqual(receipt.choose(LANE, [], receipt.lane_steps, grade_round_trip(self.root)), (None, []))


class ReportTests(unittest.TestCase):
    def test_explicit_latest_bundle_uses_its_exact_declared_paths_and_original(self):
        import hd_multires_qualification as qualification
        with tempfile.TemporaryDirectory() as temp:
            # The receipt resolves declared paths, and a runner's temp root can be an 8.3 short name.
            root = Path(temp).resolve()
            cell = "modalwidgets/1920x1080"
            folder = root / cell
            folder.mkdir(parents=True)
            original = root / "owned-original"
            original.write_bytes(b"fixture")
            shipped = root / "launcher"
            shipped.mkdir()
            refs = {"base_executable": receipt.file_ref(original)}
            for name in ("executable", "metadata", "probe"):
                artifact = shipped / name
                artifact.write_text(name)
                refs[name] = receipt.file_ref(artifact)
            spec = dict(schema=qualification.CURRENT_SCHEMA, cell_id=cell, artifacts=refs)
            bundle = folder / "bundle.json"
            bundle.write_text(json.dumps(spec))
            selected, declaration = receipt.current_bundle_refs(root, cell, original)
            self.assertEqual(selected, refs)
            self.assertEqual(Path(declaration["path"]), bundle)
            self.assertEqual(declaration["sha256"], receipt.sha_file(bundle))
            with self.assertRaisesRegex(ValueError, "selected original"):
                receipt.current_bundle_refs(root, cell, shipped / "probe")
            for replacement in (dict(schema=qualification.SCHEMA), dict(cell_id="framed/1920x1080"),
                                dict(artifacts=refs | {"unexpected": refs["probe"]})):
                bundle.write_text(json.dumps(spec | replacement))
                with self.assertRaisesRegex(ValueError, "exact current launcher"):
                    receipt.current_bundle_refs(root, cell, original)

    def test_a_tactical_battle_bundle_is_read_with_its_own_schema(self):
        import hd_multires_qualification as qualification
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            cell = "framed/1920x1080"
            (root / cell).mkdir(parents=True)
            original = root / "owned-original"
            original.write_bytes(b"fixture")
            refs = {"base_executable": receipt.file_ref(original)}
            for name in ("executable", "metadata", "probe"):
                artifact = root / name
                artifact.write_text(name)
                refs[name] = receipt.file_ref(artifact)
            bundle = root / cell / "bundle.json"
            spec = dict(schema=qualification.BATTLE_SCHEMA, cell_id=cell, artifacts=refs)
            bundle.write_text(json.dumps(spec))
            selected, declaration, schema = receipt.bundle_refs(root, cell, original)
            self.assertEqual((selected, schema), (refs, qualification.BATTLE_SCHEMA))
            self.assertEqual(declaration, {"path": str(bundle), "sha256": receipt.sha_file(bundle)})
            # The latest-map reader keeps its two-value form; the plain bundle schema stays rejected.
            self.assertEqual(receipt.current_bundle_refs(root, cell, original), (refs, declaration))
            bundle.write_text(json.dumps(spec | dict(schema=qualification.SCHEMA)))
            with self.assertRaisesRegex(ValueError, "exact current launcher"):
                receipt.bundle_refs(root, cell, original)

    def test_a_lane_report_claims_exactly_its_measured_checks(self):
        producer = {"path": "C:\\x\\tools\\hd_multires_hidden_session.py", "sha256": sha(PRODUCER)}
        passing = {"a": {"passed": True, "failures": []}}
        report = receipt.lane_report(LANE, IDENTITY, producer, [], passing, [])
        self.assertEqual(set(report), soak.LANE_KEYS)
        self.assertTrue(report["passed"])
        self.assertEqual(report["failures"], [])
        self.assertEqual(report["evidence_class"], continuity.EVIDENCE_CLASS)
        failing = {"a": {"passed": True, "failures": []}, "b": {"passed": False, "failures": ["b"]}}
        report = receipt.lane_report("long_map_pan", IDENTITY, producer, [], failing, ["replay note"])
        self.assertFalse(report["passed"])
        self.assertEqual(report["failures"], ["replay note", "check failed: b"])
        self.assertEqual(report["evidence_class"], soak.EVIDENCE_CLASS)
        self.assertFalse(report["stable_stage_should_change"])

    def test_placeholder_and_failing_check_names(self):
        stub = receipt.placeholder("geometry", IDENTITY)
        self.assertEqual(stub["failures"], [receipt.NO_EVIDENCE])
        self.assertFalse(stub["passed"])
        self.assertEqual(receipt.failing_checks({"x": {"passed": True}, "y": {"passed": False}, "z": None}),
                         ["y", "z"])
        self.assertEqual(receipt.failing_checks(None), [])

    def test_summary_counts_each_implemented_lane(self):
        cells = {"a": {"lanes": {lane: {"passed": True} for lane in receipt.IMPLEMENTED_LANES}},
                 "b": {"lanes": {"campaign_routes": {"passed": False}, "resolution_coverage": {"passed": True}}}}
        summary = receipt.summarize(cells, len(cells))
        self.assertEqual(summary["resolution_coverage"], {"passed": 2, "cells": 2})
        self.assertEqual(summary["campaign_routes"], {"passed": 1, "cells": 2})
        self.assertEqual(summary["long_map_pan"], {"passed": 1, "cells": 2})
        self.assertEqual(list(summary), list(receipt.IMPLEMENTED_LANES))

    def test_partial_build_counts_each_requested_cell_and_preserves_receipt_on_error(self):
        healthy = {"lanes": {"resolution_coverage": {"passed": True}}}
        missing = "classic/1280x720"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            original = root / "synthetic-input"
            original.write_bytes(b"synthetic")
            for name, requested, outcomes, status in (
                ("partial", [CELL, CELL, missing], [healthy, FileNotFoundError("missing input")], 1),
                ("complete", [CELL], [healthy], 0),
            ):
                with self.subTest(name=name):
                    output = root / name
                    argv = ["--index-root", temp, "--farm-root", temp, "--output-root", str(output),
                            "--original", str(original)]
                    for cell in requested:
                        argv.extend(["--cell", cell])
                    stdout = io.StringIO()
                    with patch.object(receipt, "output_root", return_value=output), \
                            patch.object(receipt, "assemble_cell", side_effect=outcomes) as assembly, \
                            redirect_stdout(stdout):
                        self.assertEqual(receipt.main(argv), status)
                    result = json.loads((output / "receipt.json").read_bytes())
                    unique = list(dict.fromkeys(requested))
                    self.assertEqual([call.args[0] for call in assembly.call_args_list], unique)
                    self.assertEqual(result["cell_counts"],
                                     {"requested": len(unique), "assembled": 1, "errors": status})
                    self.assertEqual(set(result["cell_errors"]), {missing} if status else set())
                    self.assertEqual(result["summary"]["resolution_coverage"], {"passed": 1, "cells": len(unique)})
                    self.assertEqual(result["summary"]["long_map_pan"], {"passed": 0, "cells": len(unique)})
                    self.assertIn(f"resolution_coverage: 1/{len(unique)}", stdout.getvalue())

    def test_successor_cells_exclude_every_800x600_cell(self):
        cells = receipt.successor_cells()
        self.assertEqual(len(cells), 32)
        self.assertFalse([cell for cell in cells if cell.endswith("/800x600")])


class OutputRootTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="clash-hidden-receipt-out-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.external = PureWindowsPath(str(self.root.resolve()))

    def test_only_a_new_or_empty_directory_strictly_inside_the_external_root(self):
        target = receipt.output_root(self.root / "receipt", external=self.external)
        self.assertEqual(target, (self.root / "receipt").resolve())
        (self.root / "empty").mkdir()
        receipt.output_root(self.root / "empty", external=self.external)
        (self.root / "used").mkdir()
        (self.root / "used" / "file").write_text("x", encoding="utf-8")
        for path, message in ((self.root, "inside"), (self.root / "used", "new or empty"),
                              (self.root.parent / "elsewhere", "inside")):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, message):
                receipt.output_root(path, external=self.external)

    def test_the_repository_is_never_an_output_root(self):
        repo = Path(__file__).resolve().parents[1]
        with self.assertRaisesRegex(ValueError, "outside the repository"):
            receipt.output_root(repo / "receipt-out", external=PureWindowsPath(str(repo.parent)), repo_root=repo)

    def test_written_files_are_never_overwritten(self):
        path = self.root / "lane.json"
        ref = receipt._write_new(path, {"a": 1})
        self.assertEqual(ref, {"path": str(path), "sha256": sha(path.read_bytes())})
        with self.assertRaises(FileExistsError):
            receipt._write_new(path, {"a": 2})
        with self.assertRaises(ValueError):
            receipt._write_new(self.root / "nan.json", {"a": float("nan")})


if __name__ == "__main__":
    unittest.main()
