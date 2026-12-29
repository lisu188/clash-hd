"""Synthetic recordings bound to one matrix cell. No game, no debugger and no game pictures."""
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import matrix_release_evidence as release
import matrix_route_geometry as routes
from test_cli_fixture import fixture_directory
from test_matrix_soak_lanes import write

recorder, FIVE = routes.recorder, routes.geometry.CHECKS
EIGHT = routes.evidence.LANES["geometry"][1]
sha = lambda data: hashlib.sha256(data).hexdigest()
BUILD, RETAIL = b"the build", b"the original"
IDENTITY = dict(profile="completehd", resolution="1920x1080", stage="new-stage", recipe_revision="new-recipe",
                candidate_sha256=sha(BUILD))
PRODUCER = sha((routes.matrix.ROOT / routes.RECORDER).read_bytes().replace(b"\r\n", b"\n"))


def commands(image, own, side, names):
    return "MARKER", {name: b"|".join((image, own["stage"].encode(), side.encode(), name.encode())) for name in names}


def verified(evidence="recorded", **faults):
    return {"evidence": evidence, "checks": {name: dict(passed=name not in faults, faults=faults.get(name, []), missing=[],
                                                        numbers={"differing px": 0}, masks=[]) for name in FIVE}}


class RouteGeometryTests(unittest.TestCase):
    def setUp(self):
        self.root = root = self.enterContext(fixture_directory()).resolve()    # GitHub gives a short name on Windows.
        self.enterContext(mock.patch.object(recorder.candidate, "ORIGINAL_SHA256", sha(RETAIL)))
        self.enterContext(mock.patch.object(recorder, "build_commands", side_effect=commands))
        self.verify = self.enterContext(mock.patch.object(routes.geometry, "verify", return_value=verified()))
        self.earlier = self.enterContext(mock.patch.object(routes.pan, "replay", side_effect=lambda *_: {
            name: {"passed": name not in FIVE, "failures": [] if name not in FIVE else ["pending"]} for name in EIGHT}))
        meta = dict(IDENTITY, original_sha256=sha(RETAIL), startup_slot_list={"rows": 10}, other="not used")
        self.context = {"identity": IDENTITY, "artifact_refs": dict(
            executable=write(root / "candidate.exe", BUILD), base_executable=write(root / "original.exe", RETAIL),
            metadata=write(root / "candidate.json", json.dumps(meta).encode()))}
        self.recorded = {side: {route: self.record(side, route) for route in recorder.ROUTES} for side in ("hd", "original")}

    def record(self, side, route, where=None, /, **changes):
        folder = self.root / side / (where or route)
        own = dict(IDENTITY) if side == "hd" else dict(stage="unchanged-retail-reference", recipe_revision="original_retail",
                                                       candidate_sha256=sha(RETAIL))
        text = commands(BUILD if side == "hd" else RETAIL, own, side, [route])[1][route]
        picture, palette = f"{side} {route}".encode(), b"palette"
        write(folder / f"{route}-primary.indexed8", picture)
        write(folder / f"{route}-palette.bin", palette)
        row = dict(schema=recorder.SCHEMA, route=route, side=side, candidate_sha256=own["candidate_sha256"], stage=own["stage"],
                   recipe_revision=own["recipe_revision"], producer_sha256=PRODUCER, command_sha256=sha(text),
                   proxy_sha256=recorder.PROXIES[0], sites_checked=len(recorder.sites(route)), failures=[],
                   pictures={f"{route}-primary.indexed8": {"sha256": sha(picture)}}, palettes={route: sha(palette)},
                   cleanup_verified=True, visible_runtime=False, physical_input=False, promotion_ready=False)
        return write(folder / "report.json", json.dumps(row | changes).encode())

    def evaluate(self, **changes):
        seed = dict(schema=release.LANE_SCHEMA, lane="geometry", identity=IDENTITY, evidence_class=routes.pan.EVIDENCE_CLASS)
        report = dict(schema=release.LANE_SCHEMA, lane="geometry", identity=self.context["identity"],
                      evidence_class=routes.EVIDENCE_CLASS,
                      map_geometry=write(self.root / "map.json", json.dumps(seed | changes.pop("seed", {})).encode()),
                      recorder=dict(path=str(routes.matrix.ROOT / routes.RECORDER),
                                    sha256=sha((routes.matrix.ROOT / routes.RECORDER).read_bytes())),
                      routes=self.recorded, stable_stage_should_change=False) | changes
        self.retained = []
        return release._lane("geometry", write(self.root / "geometry.json", json.dumps(report).encode()), self.root,
                             self.context, {}, {}, self.retained)

    def lane(self, **changes):
        lane = self.evaluate(**changes)
        self.assertTrue(lane["passed"], lane["failures"])
        self.assertTrue(lane["implemented"])
        self.assertEqual({name: row["passed"] for name, row in lane["checks"].items()}, dict.fromkeys(EIGHT, True))
        return lane

    def refused(self, reason, **changes):
        """The five checks fail with the reason, the three earlier ones keep their own result."""
        lane = self.evaluate(**changes)
        self.assertFalse(lane["passed"])
        self.assertIn(reason, " ".join(lane["failures"]))
        self.assertEqual([name for name in EIGHT if lane["checks"][name]["passed"]], [n for n in EIGHT if n not in FIVE])
        return lane

    def test_a_whole_recording_passes_and_every_file_is_read_again_at_the_end(self):
        lane = self.lane()
        self.assertFalse(lane["runtime_evidence_verified"])
        self.verify.assert_called_with(self.root / "hd", self.root / "original")
        paths = [str(ref["path"]) for ref, *_ in self.retained]
        self.assertEqual(sum(path.endswith("report.json") for path in paths), 2 * len(recorder.ROUTES))
        self.assertEqual(sum(path.endswith(".indexed8") for path in paths), 2 * len(recorder.ROUTES))
        self.assertEqual(sum(path.endswith("-palette.bin") for path in paths), 2 * len(recorder.ROUTES))
        for ref, base, *bound in self.retained:
            release._reference_bytes(ref, base, "again", maximum=bound[0] if bound else 1 << 20)

    def test_reports_of_another_origin(self):
        good = self.recorded["hd"]["school"]
        for key, value in (("schema", "framed1080_sweep_diagnostic_v1"), ("candidate_sha256", "a" * 64), ("stage", "other"),
                           ("recipe_revision", "other"), ("producer_sha256", "b" * 64), ("command_sha256", "c" * 64),
                           ("proxy_sha256", "d" * 64), ("sites_checked", 1), ("failures", ["timeout"]),
                           ("cleanup_verified", False), ("cleanup_verified", 1), ("visible_runtime", True),
                           ("physical_input", True), ("promotion_ready", True), ("side", "original"), ("route", "smith")):
            with self.subTest(key=key, value=value):
                self.recorded["hd"]["school"] = self.record("hd", "school", **{key: value})
                self.refused(f"hd school is not a clean recording of this cell: {key}")
        self.recorded["hd"]["school"] = self.record("hd", "school")
        self.assertEqual(self.recorded["hd"]["school"], good)
        self.lane()

    def test_the_files_of_a_recording(self):
        for name in ("army-primary.indexed8", "army-palette.bin"):
            path = self.root / "original" / "army" / name
            data = path.read_bytes()
            path.write_bytes(data[:-1] + b"?")
            self.refused(f"{name} artifact SHA-256 mismatch")
            path.write_bytes(data)
        for changes in (dict(pictures={"deep/army-primary.indexed8": {"sha256": sha(b"x")}}), dict(palettes={"deep/army": sha(b"x")})):
            self.recorded["hd"]["army"] = self.record("hd", "army", **changes)
            self.refused("names a file in another folder")
        self.recorded["hd"]["army"] = self.record("hd", "army")
        extra = self.record("hd", "army", "army-again")
        self.refused("the folder of the side hd holds other routes too")
        self.recorded["hd"]["army"] = extra
        self.refused("hd army is not a clean recording of this cell: place on the disk")

    def test_every_route_of_both_sides_is_needed(self):
        for side in ("hd", "original"):
            kept = self.recorded[side].pop("keep-click")
            self.refused(f"the side {side} needs every route")
            self.recorded[side]["keep-click"] = kept
        self.lane()

    def test_a_check_that_fails_and_diagnostic_input(self):
        self.verify.return_value = verified(map_return=["the last map row is black"])
        lane = self.evaluate()
        self.assertEqual(lane["failures"], ["map_return: the last map row is black"])
        self.assertEqual([name for name, row in lane["checks"].items() if not row["passed"]], ["map_return"])
        self.verify.return_value = verified("diagnostic")
        self.refused("these are no recorded routes")

    def test_the_cell_the_recorder_and_the_envelope(self):
        copy = write(self.root / "complete_hd_routes.py", (routes.matrix.ROOT / routes.RECORDER).read_bytes())
        self.refused("the fixed route recorder is required", recorder=copy)
        meta = json.loads((self.root / "candidate.json").read_text())
        self.context["artifact_refs"]["metadata"] = write(self.root / "other.json", json.dumps(meta | {"candidate_sha256": "e" * 64}).encode())
        self.refused("metadata describes another executable")
        for changes in ({"seed": {"identity": dict(IDENTITY, stage="other")}}, {"seed": {"evidence_class": "visible"}},
                        {"seed": {"lane": "map_return"}}, {"stable_stage_should_change": True}, {"approved": True}):
            with self.subTest(changes=changes):
                lane = self.evaluate(**changes)
                self.assertFalse(lane["passed"] or lane["checks"] or lane["implemented"])
        framed = dict(IDENTITY, profile="framed")
        self.context["identity"] = framed
        self.refused("only Complete HD 1920x1080", seed={"identity": framed})


if __name__ == "__main__":
    unittest.main()
