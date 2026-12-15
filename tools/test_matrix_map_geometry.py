"""Reproduce the two candidate-bound matrix geometry checks without retail assets."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import matrix_map_geometry as geometry
import matrix_release_evidence as release
import test_matrix_soak_lanes as runs
from test_frame_surface_audit import synthetic_frame, surface


class MapGeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.art = synthetic_frame()
        cls.canvas = bytes(surface(cls.art, geometry.frame.FramedViewport(1024, 768)))

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        repo = root / "repo"
        self.enterContext(patch.object(geometry.matrix, "ROOT", repo))
        self.enterContext(patch.object(geometry.frame, "load_native_frame", return_value=self.art))
        producer = runs.write(repo / geometry.soak.PRODUCER, runs.PRODUCER)
        self.report_path = root / "lane.json"
        with patch.multiple(runs, WIDTH=1024, HEIGHT=768):
            self.run_data = runs.Run(root, "short2", "map-idle", 120, runs.START)
        run = self.run_data
        image = runs.write(run.directory / "clash95_hd_session.exe", b"fixture candidate")
        probe = runs.write(run.directory / "candidate.cdb", b"fixture canonical probe")
        identity = dict(runs.IDENTITY, resolution="1024x768", cell_id="framed/1024x768",
                        stage=geometry.evidence.STABLE_STAGE + "-framed-hd-multires-validation",
                        candidate_sha256=image["sha256"], probe_sha256=probe["sha256"])
        run.session.update(identity={key: identity[key] for key in geometry.soak.SESSION_IDENTITY_KEYS},
            launch_artifacts={"candidate": image, "canonical_probe": probe}, map_entry={"pid": 0xABC},
            native_processes=[{"pid": 0xABC, "image_path": image["path"], "role": "candidate", "task_job_member": True}])
        self.set_pixels(self.canvas)
        meta = {"probe_contract": {"acceptance_marker": runs.MARKER}}
        self.context = {"identity": identity, "artifact_refs": {"metadata": runs.write(root / "meta", json.dumps(meta).encode())}}
        self.report = dict(schema=release.LANE_SCHEMA, lane="geometry", identity=identity,
            evidence_class=geometry.EVIDENCE_CLASS, producer=producer, step=run.save(),
            frame_resource=runs.write(root / "resource", b"synthetic"), stable_stage_should_change=False)

    def set_pixels(self, pixels):
        frame = self.run_data.session["frames"][-1]
        self.run_data.frame_bytes[frame["path"]] = pixels
        frame["sha256"] = runs.sha(pixels)

    def replay(self):
        self.report["step"] = self.run_data.save()
        retained = []
        checks = geometry.replay(self.report, self.report_path, self.context, release._reference_bytes, retained)
        self.assertIn(self.report["frame_resource"], [row[0] for row in retained])
        return checks

    def test_exact_bands_and_footer_leave_six_geometry_checks_open(self):
        checks = self.replay()
        self.assertEqual(list(checks), list(geometry.evidence.LANES["geometry"][1]))
        self.assertEqual([k for k, row in checks.items() if row["passed"]], ["loaded_candidate_contract", "frame_and_footer"])
        self.assertEqual(checks["frame_and_footer"]["footer_matches"], 4860)
        self.assertTrue(all(b["pixels"] and b["mismatches"] == 0 for b in checks["frame_and_footer"]["bands"].values()))

    def test_a_candidate_declared_footer_is_graded_at_its_own_origin(self):
        layout = geometry.frame.FramedViewport(1024, 768)
        self.assertEqual(geometry.frame.footer_origin(layout), (347, 753))
        pixels = bytearray(self.canvas)
        for (x, y), value in geometry.frame.expected_frame_pixels(self.art, layout, footer_xy=(350, 753)).items():
            pixels[y * 1024 + x] = value
        self.set_pixels(bytes(pixels))
        self.assertFalse(self.replay()["frame_and_footer"]["passed"], "the native rule must not accept a moved footer")
        root = self.report_path.parent

        def declare(value, name):
            meta = {"probe_contract": {"acceptance_marker": runs.MARKER}, "map_footer_xywh": value}
            self.context["artifact_refs"]["metadata"] = runs.write(root / name, json.dumps(meta).encode())

        declare([350, 753, 324, 15], "meta-declared")
        row = self.replay()["frame_and_footer"]
        self.assertTrue(row["passed"])
        self.assertEqual((row["footer_origin"], row["footer_origin_source"], row["footer_matches"]),
                         ([350, 753], "candidate_declared", 4860))
        for index, bad in enumerate(([350, 752, 324, 15], [350, 753, 320, 15], [701, 753, 324, 15], [350, 753],
                                     "350,753", [350.0, 753, 324, 15],
                                     # These fit the width but would cover a frame corner.
                                     [0, 753, 324, 15], [31, 753, 324, 15], [669, 753, 324, 15], [700, 753, 324, 15])):
            with self.subTest(bad=bad):
                declare(bad, f"meta-bad-{index}")
                with self.assertRaisesRegex(ValueError, "declared map footer"):
                    self.replay()

    def test_rehashed_corrupt_pixel_is_measured_independently_of_the_session(self):
        pixels = bytearray(self.canvas)
        pixels[0] ^= 1
        self.set_pixels(bytes(pixels))
        checks = self.replay()
        self.assertTrue(checks["loaded_candidate_contract"]["passed"])
        self.assertFalse(checks["frame_and_footer"]["passed"])
        self.assertEqual(checks["frame_and_footer"]["bands"]["top"]["mismatches"], 1)

    def test_rehashed_replacement_executable_is_rejected(self):
        candidate = self.run_data.directory / "clash95_hd_session.exe"
        self.run_data.session["launch_artifacts"]["candidate"] = runs.write(candidate, b"different fixture candidate")
        with self.assertRaisesRegex(ValueError, "image/probe"):
            self.replay()

    def test_release_evaluator_reports_all_eight_checks_and_keeps_the_lane_open(self):
        ref = runs.write(self.report_path, json.dumps(self.report).encode())
        lane = release._lane("geometry", ref, self.report_path.parent, self.context, {}, {}, [])
        self.assertFalse(lane["passed"])
        self.assertFalse(lane["implemented"])
        self.assertEqual(list(lane["checks"]), lane["required_checks"])
        self.assertTrue(lane["checks"]["frame_and_footer"]["passed"])
        self.assertTrue(all(any(reason.startswith(key + ":") for reason in lane["failures"]) for key in geometry.PENDING))
        self.report["identity"] = dict(self.context["identity"], candidate_sha256="a" * 64)
        ref = runs.write(self.report_path, json.dumps(self.report).encode())
        unrelated = release._lane("geometry", ref, self.report_path.parent, self.context, {}, {}, [])
        self.assertFalse(unrelated["passed"])
        self.assertFalse(unrelated["checks"])

    def test_unrelated_native_process_and_self_asserted_pass_are_rejected(self):
        self.run_data.session["native_processes"][0]["pid"] += 1
        with self.assertRaisesRegex(ValueError, "task-owned process"):
            self.replay()
        self.report["passed"] = True
        with self.assertRaisesRegex(ValueError, "fixed evidence envelope"):
            self.replay()


if __name__ == "__main__":
    unittest.main()
