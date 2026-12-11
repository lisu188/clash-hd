"""Synthetic source-artifact fixtures for the matrix-cell hidden save/load round trip replay.

Each fixture is a complete retained run directory: session report, CDB log and
the save the run retained. No game, debugger or capture runs.
"""
from __future__ import annotations

import copy
from datetime import timedelta
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import hd_multires_route_extras as extras
import matrix_continuity_lanes as continuity
import matrix_release_evidence as release
from test_matrix_soak_lanes import IDENTITY, MARKER, PRODUCER, START, sha, write

LANE = "save_load_roundtrip"
SOURCE = b"slot zero" + bytes(range(64))
STATE = bytes((index * 7) % 251 for index in range(extras.SAVE_BYTES))
# The first record's process-local pointer field, as a file offset.
POINTER = extras.SAVE_HEADER_BYTES + extras.POINTER_FIELDS[0][0] + extras.POINTER_FIELDS[0][3]
ASSETS = "C:/ClashTests/hd-continuity-assets-synthetic"


def flipped(data: bytes, offset: int) -> bytes:
    return data[:offset] + bytes([data[offset] ^ 1]) + data[offset + 1:]


class Run:
    """One retained forced-save run directory, editable before it is written."""

    def __init__(self, root: Path, role: str, request: dict, started, *, loaded: bytes, saved: bytes):
        self.spec = extras.prepare(request, route="map-idle", duration=120)
        load, save = self.spec["load_slot"], self.spec["save_slot"]
        self.role, self.directory, self.saved = role, root / f"session-{role}", saved
        self.log_lines = [MARKER, "HDSESSION_TARGET pid=abc base=00400000",
                          *[f"HDSESSION_LOADSAVE selected_arg={load} selected_global={load} accept=1 choice=5 "
                            "gd=0a000000"] * 2,
                          f"HDCONT_SAVE_CALL slot={save} load_slot={load} gd=0a000000 player=0 scroll=(10,17) tick=100",
                          f"HDCONT_SAVE_RETURNED slot={save} eax=1 tick=101",
                          *(["HDNEUTRAL_MOUSE_READ hresult=8007000c"] if self.spec.get("neutral_mouse") else []),
                          "SOAK_ROUTE_START route_ticks=7680 pan=0 player=0 tick=102 gd=0a000000 scroll=(10,17)"]
        source, target = self.spec["pre_files"][0], self.spec["post_files"][0]
        state = lambda data, mtime: {"sha256": sha(data), "bytes": len(data), "mtime_ns": mtime}
        self.session = {
            "schema": continuity.soak.SESSION_SCHEMA, "executed": True, "route": "map-idle", "duration_sec": 120,
            "identity": {key: IDENTITY[key] for key in continuity.soak.SESSION_IDENTITY_KEYS},
            "environment": "hidden_cdb_host", "input_responsiveness": "not_applicable_hidden",
            "input_injected": False, "manual_input_proof": False, "initial_image_bytes_verified": True,
            "diagnostic_passed": True, "failures": [], "smoke_only": False, "acquire_only": False,
            "map_route_completed": True, "input_or_callback_forced": True,
            "forced_mechanisms": dict(continuity.soak.MAP_MECHANISMS, **self.spec["mechanisms"]),
            "load_slot": load, "route_extra": copy.deepcopy(self.spec), "asset_root": ASSETS,
            "producer_source_hashes": {continuity.PRODUCER: sha(PRODUCER)},
            "run_directory": str(self.directory),
            "route_extra_files": {
                "before": {source: state(loaded, 5), target: state(b"old", 6)},
                "after": {source: state(loaded, 5), target: state(saved, 9)},
                "retained": {target: {"path": f"route-extra/{save}.dat", "sha256": sha(saved), "bytes": len(saved)}}},
            "cleanup": {"cleanup_verified": True}, "live_saves_unchanged": True, "launch_artifacts_unchanged": True,
            "started_at": started.isoformat(), "finished_at": (started + timedelta(seconds=150)).isoformat(),
        }

    def save(self) -> dict:
        log = ("\r\n".join(self.log_lines) + "\r\n").encode("ascii")
        session = copy.deepcopy(self.session)
        session.setdefault("retained_log", {"path": "cdb.log", "sha256": sha(log), "bytes": len(log)})
        session.setdefault("route_extra_observations", extras.observe(self.spec, log.decode("latin-1"))[0])
        return {"role": self.role,
                "session_report": write(self.directory / "session-report.json", json.dumps(session).encode()),
                "cdb_log": write(self.directory / "cdb.log", log),
                "save": write(self.directory / "route-extra" / f"{self.spec['save_slot']}.dat", self.saved)}


class RoundTripReplayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="clash-continuity-lanes-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cases = 0

    def lane(self, *, resaved=STATE):
        self.cases += 1
        root = self.root / f"case-{self.cases}"
        (first, request_a), (second, request_b) = continuity.SCHEDULE[LANE]
        runs = [Run(root, first, request_a, START, loaded=SOURCE, saved=STATE),
                Run(root, second, request_b, START + timedelta(seconds=300), loaded=STATE, saved=resaved)]
        return root, runs

    def replay(self, root, runs, *, producer=PRODUCER, mutate=None, producer_name=continuity.PRODUCER):
        report = {"steps": [run.save() for run in runs]}
        if mutate:
            mutate(report)
        return continuity.replay(LANE, report, root / "lane.json", IDENTITY, release._reference_bytes, producer,
                                 MARKER, Path(__file__).resolve().parents[1], producer_name)

    def failed(self, root, runs, **kwargs):
        checks, failures = self.replay(root, runs, **kwargs)
        return {key for key, value in checks.items() if not value["passed"]}, failures

    def test_round_trip_passes_only_from_its_retained_runs_in_policy_order(self):
        checks, failures = self.replay(*self.lane())
        self.assertEqual(list(checks), list(continuity.evidence.LANES[LANE][1]))
        self.assertFalse(failures)
        self.assertTrue(all(value == {"passed": True, "failures": []} for value in checks.values()), checks)

    def test_versioned_producer_runs_replay_only_under_their_own_pin(self):
        soak = continuity.soak
        frozen = (Path(__file__).resolve().parents[1] / soak.PRODUCER).read_bytes()

        def v2_lane():
            root, runs = self.lane()
            for run in runs:
                run.session.update(schema=soak.SESSION_SCHEMA_V2, telemetry_sampler=soak.V2_SAMPLER,
                                   producer_source_hashes={soak.PRODUCER: sha(frozen), soak.PRODUCER_V2: sha(PRODUCER)})
            return root, runs

        checks, failures = self.replay(*v2_lane(), producer_name=soak.PRODUCER_V2)
        self.assertFalse(failures)
        self.assertTrue(all(value["passed"] for value in checks.values()), checks)
        for label, mutate, name in (
                ("v2 run named v1", lambda runs: None, soak.PRODUCER),
                ("v1 run named v2", lambda runs: runs[1].session.update(schema=soak.SESSION_SCHEMA), soak.PRODUCER_V2),
                ("other v1 bytes", lambda runs: runs[0].session["producer_source_hashes"].__setitem__(
                    soak.PRODUCER, "8" * 64), soak.PRODUCER_V2),
                ("sampler missing", lambda runs: runs[1].session.pop("telemetry_sampler"), soak.PRODUCER_V2)):
            with self.subTest(case=label):
                root, runs = v2_lane()
                mutate(runs)
                failed, failures = self.failed(root, runs, producer_name=name)
                self.assertIn("roundtrip_completed", failed, failures)
                self.assertTrue(any("pinned producer" in item for item in failures), failures)
        self.assertEqual(continuity.STEP_BOUNDS["save"], extras.MAX_SAVE_BYTES)

    def test_each_gate_fails_closed_on_its_own_artifact(self):
        everything = set(continuity.evidence.LANES[LANE][1])
        cases = {
            # Resaving the reloaded game must reproduce its state outside the pointer fields.
            "state drift": (dict(resaved=flipped(STATE, 100)), None, {"state_hashes_match"}, None),
            "truncated save": (dict(resaved=STATE + b"!"), None, {"roundtrip_completed", "state_hashes_match"},
                               "16-byte name"),
            "other reload source": (None, lambda runs: runs[1].session["route_extra_files"]["before"]
                                    ["save/7.dat"].__setitem__("sha256", "9" * 64), {"roundtrip_completed",
                                    "state_hashes_match"}, "unchanged loaded slot"),
            "tampered retained save": (None, lambda runs: setattr(runs[0], "saved", STATE + b"x"),
                                       {"roundtrip_completed", "state_hashes_match"}, "rewritten save"),
            "save not rewritten": (None, lambda runs: runs[1].session["route_extra_files"]["after"]["save/8.dat"]
                                   .__setitem__("mtime_ns", 6), {"roundtrip_completed", "state_hashes_match"},
                                   "rewritten save"),
            "native save failed": (None, lambda runs: runs[0].log_lines.__setitem__(5, "HDCONT_SAVE_RETURNED slot=7 eax=0 tick=101"),
                                   {"roundtrip_completed"}, "save markers"),
            "another candidate": (None, lambda runs: runs[1].session["identity"].__setitem__("candidate_sha256", "9" * 64),
                                  everything, "another candidate"),
            "producer": (None, lambda runs: runs[0].session["producer_source_hashes"].__setitem__(continuity.PRODUCER, "8" * 64),
                         {"roundtrip_completed"}, "pinned producer"),
            "soak run": (None, lambda runs: runs[0].session.__setitem__("route_extra", None), {"roundtrip_completed"},
                         "forced-save run"),
            "undisclosed save": (None, lambda runs: runs[0].session.__setitem__("forced_mechanisms",
                                 dict(continuity.soak.MAP_MECHANISMS)), {"roundtrip_completed"}, "forced-save run"),
            "two roots": (None, lambda runs: runs[1].session.__setitem__("asset_root", ASSETS + "-2"),
                          {"roundtrip_completed", "isolated_saves"}, None),
            "live game root": (None, lambda runs: [run.session.__setitem__("asset_root", "C:/Clash") for run in runs],
                               {"isolated_saves"}, None),
            "live saves": (None, lambda runs: runs[1].session.__setitem__("live_saves_unchanged", False),
                           {"live_saves_unchanged"}, None),
            "reload first": (None, lambda runs: runs[1].session.__setitem__("started_at", runs[0].session["started_at"]),
                             {"roundtrip_completed"}, None),
            "cleanup": (None, lambda runs: runs[1].session["cleanup"].__setitem__("cleanup_verified", False),
                        {"roundtrip_completed"}, None),
            "failure token": (None, lambda runs: runs[1].log_lines.append("HDSESSION_AV"), {"roundtrip_completed"},
                              "runtime failure"),
            # The shared parser's explicit failure rows count even when the session reported success.
            "surface invalid": (None, lambda runs: runs[1].log_lines.insert(-1, "SURFDUMP_INVALID"),
                                {"roundtrip_completed"}, "runtime failure or a forced pan"),
        }
        for label, (options, mutate, expected, note) in cases.items():
            with self.subTest(case=label):
                root, runs = self.lane(**(options or {}))
                if mutate:
                    mutate(runs)
                failed, failures = self.failed(root, runs)
                self.assertEqual(failed, expected, failures)
                if note:
                    self.assertTrue(any(note in item for item in failures), failures)

    def test_process_pointer_residue_alone_is_not_state_drift(self):
        root, runs = self.lane(resaved=flipped(flipped(STATE, POINTER + 2), POINTER))
        checks, failures = self.replay(root, runs)
        self.assertFalse(failures)
        self.assertTrue(all(value["passed"] for value in checks.values()), checks)
        # One byte past the field is game state again.
        root, runs = self.lane(resaved=flipped(STATE, POINTER + 4))
        self.assertEqual(self.failed(root, runs)[0], {"state_hashes_match"})

    def test_schedule_roles_and_external_location_are_fixed(self):
        for mutate in (lambda report: report["steps"].reverse(),
                       lambda report: report["steps"].pop(),
                       lambda report: report["steps"][0].__setitem__("extra", True),
                       lambda report: report["steps"][1].pop("save")):
            with self.subTest(mutate=mutate):
                root, runs = self.lane()
                failed, failures = self.failed(root, runs, mutate=mutate)
                self.assertIn("roundtrip_completed", failed)
                self.assertTrue(failures)
        root, runs = self.lane()
        failed, _ = self.failed(root, runs, producer=b"another producer\n")
        self.assertIn("roundtrip_completed", failed)
        repo_root = Path(__file__).resolve().parents[1]
        checks, failures = continuity.replay(LANE, {"steps": [run.save() for run in runs]}, root / "lane.json",
                                             IDENTITY, release._reference_bytes, PRODUCER, MARKER, root)
        self.assertTrue(any("external run directory" in item for item in failures), failures)
        self.assertFalse(checks["roundtrip_completed"]["passed"])
        self.assertTrue(repo_root.is_dir())

    def test_release_dispatch_pins_every_step_file_with_its_bound(self):
        root, runs = self.lane()
        producer = (release.matrix.ROOT / continuity.PRODUCER).resolve()
        for run in runs:
            run.session["producer_source_hashes"] = {continuity.PRODUCER: sha(producer.read_bytes())}
        steps = [run.save() for run in runs]
        checks, _ = continuity.replay(LANE, {"steps": steps}, root / "lane.json", IDENTITY, release._reference_bytes,
                                      producer.read_bytes(), MARKER, release.matrix.ROOT)
        report = {"schema": release.LANE_SCHEMA, "lane": LANE, "identity": IDENTITY,
                  "evidence_class": continuity.EVIDENCE_CLASS,
                  "producer": {"path": str(producer), "sha256": sha(producer.read_bytes())},
                  "steps": steps, "checks": checks, "passed": True, "failures": [], "stable_stage_should_change": False}
        metadata = write(root / "candidate.json", json.dumps({"probe_contract": {"acceptance_marker": MARKER}}).encode())
        context = {"identity": IDENTITY, "artifact_refs": {"metadata": metadata}}
        refs, failures = [], []
        measured = release._hidden_lane(LANE, continuity, report, root / "lane.json", context, refs, failures)
        self.assertFalse(failures)
        self.assertTrue(all(value["passed"] for value in measured.values()))
        bounds = [4 * 1024 * 1024] + [continuity.STEP_BOUNDS[key] for key in ("session_report", "cdb_log", "save")] * 2
        self.assertEqual([entry[2] for entry in refs], bounds)
        for change, message in (({"evidence_class": "approved_hidden_cdb_host_soak"}, "approved_hidden_cdb_continuity"),
                                ({"passed": False}, "affirmative report")):
            with self.subTest(change=sorted(change)):
                failures = []
                release._hidden_lane(LANE, continuity, dict(report, **change), root / "lane.json", context, [], failures)
                self.assertTrue(any(message in item for item in failures), failures)


TURN = "turn_advancement"
WIDTH, HEIGHT = 16, 8


class TurnRun:
    """One retained forced-turn run directory with its frames, editable before it is written."""

    def __init__(self, root: Path, started, *, before: bytes = STATE, after: bytes = flipped(STATE, 100),
                 players=(1, 2, 3, 0)):
        role, request = continuity.SCHEDULE[TURN][0]
        self.spec = extras.prepare(request, route="map-idle", duration=120)
        self.role, self.directory = role, root / "session-turn"
        self.saves = {"save/5.dat": before, "save/6.dat": after}
        self.log_lines = [MARKER, "HDSESSION_TARGET pid=abc base=00400000",
                          "HDSESSION_LOADSAVE selected_arg=0 selected_global=0 accept=1 choice=5 gd=0a000000",
                          "SOAK_ROUTE_START route_ticks=7680 pan=0 player=0 tick=1000 gd=0a000000 scroll=(10,17)",
                          "HDTURN_START player=0 day=1 gd=0a000000 tick=1001 active=(1,1,1,1,0)",
                          "HDTURN_SAVE_CALL slot=5 player=0 day=1", "HDTURN_SAVE_RETURNED slot=5 eax=1",
                          "HDNEUTRAL_MOUSE_READ hresult=8007000c"]
        for advance, player in enumerate(players, 1):
            self.log_lines.append(f"HDTURN_NEXT_CALL advance={advance} player={players[advance - 2] if advance > 1 else 0} "
                                  f"day=1 tick={1000 + 128 * advance}")
            if player == 0:
                self.log_lines += [f"HDTURN_DAY_INCREMENT advance={advance} player=0 day=2",
                                   "HDTURN_BANNER_EXIT player=0 day=2 polls=8",
                                   "HDTURN_RELEASE_WAIT_ENTRY wait=1 player=0 day=2",
                                   "HDTURN_RELEASE_RETURN player=0 day=2 left=8 right=1"]
            self.log_lines.append(f"HDTURN_NEXT_RETURN advance={advance} player={player} day={1 + (player == 0)} "
                                  f"tick={1040 + 128 * advance}")
        self.log_lines += [f"HDTURN_FULL_DAY_RETURNED initial_day=1 final_day=2 player=0 advances={len(players)}",
                           "HDTURN_SAVE_CALL slot=6 player=0 day=2", "HDTURN_SAVE_RETURNED slot=6 eax=1",
                           f"HDTURN_DONE player=0 day=2 advances={len(players)}",
                           "SOAK_ROUTE_END route_ticks=7680 pan=0 hits=3499 tickdelta=7681 player=0 scroll=(10,17)"]
        frames = [bytes((index + shift) % 251 for index in range(WIDTH * HEIGHT)) for shift in (0, 7)]
        self.frame_bytes = {f"map-frame-{index:04d}.indexed8": data for index, data in enumerate(frames)}
        state = lambda data, mtime: {"sha256": sha(data), "bytes": len(data), "mtime_ns": mtime}
        identity = dict(IDENTITY, resolution=f"{WIDTH}x{HEIGHT}")
        self.session = {
            "schema": continuity.soak.SESSION_SCHEMA, "executed": True, "route": "map-idle", "duration_sec": 120,
            "identity": {key: identity[key] for key in continuity.soak.SESSION_IDENTITY_KEYS},
            "environment": "hidden_cdb_host", "input_responsiveness": "not_applicable_hidden",
            "input_injected": False, "manual_input_proof": False, "initial_image_bytes_verified": True,
            "diagnostic_passed": True, "failures": [], "smoke_only": False, "acquire_only": False,
            "map_route_completed": True, "input_or_callback_forced": True,
            "forced_mechanisms": dict(continuity.soak.MAP_MECHANISMS, **self.spec["mechanisms"]),
            "load_slot": 0, "route_extra": copy.deepcopy(self.spec), "asset_root": ASSETS,
            "producer_source_hashes": {continuity.PRODUCER: sha(PRODUCER)}, "run_directory": str(self.directory),
            "route_extra_files": {
                "before": {"save/0.dat": state(SOURCE, 5), "save/5.dat": state(b"old5", 6), "save/6.dat": None},
                "after": {"save/0.dat": state(SOURCE, 5), "save/5.dat": state(before, 9), "save/6.dat": state(after, 9)},
                "retained": {name: {"path": f"route-extra/{Path(name).name}", "sha256": sha(data), "bytes": len(data)}
                             for name, data in self.saves.items()}},
            "frames": [{"path": name, "sha256": sha(data), "bytes": len(data), "elapsed_sec": elapsed,
                        "width": WIDTH, "height": HEIGHT, "coherent_snapshot_verified": False}
                       for (name, data), elapsed in zip(self.frame_bytes.items(), (0.0, 119.9))],
            "cleanup": {"cleanup_verified": True}, "live_saves_unchanged": True, "launch_artifacts_unchanged": True,
            "started_at": started.isoformat(), "finished_at": (started + timedelta(seconds=150)).isoformat(),
        }

    def save(self) -> dict:
        log = ("\r\n".join(self.log_lines) + "\r\n").encode("ascii")
        session = copy.deepcopy(self.session)
        session.setdefault("retained_log", {"path": "cdb.log", "sha256": sha(log), "bytes": len(log)})
        session.setdefault("route_extra_observations", extras.observe(self.spec, log.decode("latin-1"))[0])
        for name, data in self.frame_bytes.items():
            write(self.directory / name, data)
        return {"role": self.role,
                "session_report": write(self.directory / "session-report.json", json.dumps(session).encode()),
                "cdb_log": write(self.directory / "cdb.log", log),
                **{key: write(self.directory / "route-extra" / Path(name).name, self.saves[name])
                   for key, name in zip(continuity.SAVE_KEYS[TURN][0], self.spec["post_files"])}}


class TurnReplayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="clash-turn-lanes-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cases = 0
        self.identity = dict(IDENTITY, resolution=f"{WIDTH}x{HEIGHT}")

    def run_case(self, mutate=None, **options):
        self.cases += 1
        run = TurnRun(self.root / f"case-{self.cases}", START, **options)
        if mutate:
            mutate(run)
        checks, failures = continuity.replay(TURN, {"steps": [run.save()]}, self.root / "lane.json", self.identity,
                                             release._reference_bytes, PRODUCER, MARKER,
                                             Path(__file__).resolve().parents[1])
        return checks, failures

    def test_one_forced_day_replays_all_four_checks_in_policy_order(self):
        checks, failures = self.run_case()
        self.assertEqual(list(checks), list(continuity.evidence.LANES[TURN][1]))
        self.assertFalse(failures)
        self.assertTrue(all(value == {"passed": True, "failures": []} for value in checks.values()), checks)
        self.assertEqual(continuity.STEP_BOUNDS["before_save"], extras.MAX_SAVE_BYTES)

    def test_each_turn_check_fails_closed_on_its_own_artifact(self):
        everything = set(continuity.evidence.LANES[TURN][1])
        cases = {
            "skipped player": (dict(players=(1, 3, 0)), None, {"player_cycle_completed"}),
            "unchanged state": (dict(after=STATE), None, {"day_advanced"}),
            "frame before the day": (None, lambda run: run.session["frames"][-1].__setitem__("elapsed_sec", 5.0),
                                     {"post_day_map_health"}),
            "route ended first": (None, lambda run: run.log_lines.insert(-2, run.log_lines.pop()),
                                  {"post_day_map_health"}),
            "flat final frame": (None, lambda run: (run.frame_bytes.__setitem__("map-frame-0001.indexed8",
                                                                                 bytes(WIDTH * HEIGHT)),
                                                    run.session["frames"][1].__setitem__("sha256", sha(bytes(WIDTH * HEIGHT)))),
                                 {"post_day_map_health"}),
            "lost release": (None, lambda run: run.log_lines.remove("HDTURN_RELEASE_RETURN player=0 day=2 left=8 right=1"),
                             everything),
            "live saves": (None, lambda run: run.session.__setitem__("live_saves_unchanged", False), everything),
            "live game root": (None, lambda run: run.session.__setitem__("asset_root", "C:/Clash"), everything),
            "soak run": (None, lambda run: run.session.__setitem__("route_extra", None), everything),
            "moved source": (None, lambda run: run.session["route_extra_files"]["after"]["save/0.dat"]
                             .__setitem__("sha256", "9" * 64), everything),
        }
        for label, (options, mutate, expected) in cases.items():
            with self.subTest(case=label):
                checks, failures = self.run_case(mutate, **(options or {}))
                self.assertEqual({key for key, value in checks.items() if not value["passed"]}, expected, failures)

    def test_turn_steps_pin_both_saves_and_only_their_fixed_role(self):
        for mutate in (lambda step: step.pop("after_save"), lambda step: step.__setitem__("role", "save"),
                       lambda step: step.__setitem__("save", step["before_save"])):
            with self.subTest(mutate=mutate):
                self.cases += 1
                run = TurnRun(self.root / f"case-{self.cases}", START)
                step = run.save()
                mutate(step)
                checks, failures = continuity.replay(TURN, {"steps": [step]}, self.root / "lane.json", self.identity,
                                                     release._reference_bytes, PRODUCER, MARKER,
                                                     Path(__file__).resolve().parents[1])
                self.assertFalse(any(value["passed"] for value in checks.values()))
                self.assertTrue(any("fixed role" in item for item in failures), failures)


CAMPAIGN = "campaign_routes"
END = flipped(STATE, 200)


class CampaignRun(TurnRun):
    """One retained three-day forced-campaign run: TurnRun's session with campaign markers and slots."""

    def __init__(self, root: Path, started, *, after: bytes = END):
        super().__init__(root, started, after=after)
        role, request = continuity.SCHEDULE[CAMPAIGN][0]
        self.spec = extras.prepare(request, route="map-idle", duration=120)
        self.role, self.directory = role, root / "session-campaign"
        self.saves = {"save/3.dat": STATE, "save/4.dat": after}
        self.log_lines = [MARKER, "HDSESSION_TARGET pid=abc base=00400000",
                          "HDSESSION_LOADSAVE selected_arg=0 selected_global=0 accept=1 choice=5 gd=0a000000",
                          "SOAK_ROUTE_START route_ticks=7680 pan=0 player=0 tick=1000 gd=0a000000 scroll=(10,17)",
                          "HDCAMP_START days=3 player=0 day=1 gd=0a000000 tick=1001 active=(1,1,1,1,0)",
                          "HDCAMP_SAVE_CALL slot=3 player=0 day=1", "HDCAMP_SAVE_RETURNED slot=3 eax=1",
                          "HDNEUTRAL_MOUSE_READ hresult=8007000c"]
        advance = 0
        for day in (1, 2, 3):
            for player in (1, 2, 3, 0):
                advance += 1
                self.log_lines.append(f"HDCAMP_NEXT_CALL advance={advance} player={(player - 1) % 4} day={day} "
                                      f"tick={1000 + 128 * advance}")
                if player == 0:
                    self.log_lines += [f"HDCAMP_DAY_INCREMENT advance={advance} player=0 day={day + 1}",
                                       f"HDCAMP_BANNER_EXIT player=0 day={day + 1} polls=2",
                                       f"HDCAMP_RELEASE_WAIT_ENTRY wait={day} player=0 day={day + 1}",
                                       f"HDCAMP_RELEASE_RETURN player=0 day={day + 1} left=3 right=1"]
                self.log_lines.append(f"HDCAMP_NEXT_RETURN advance={advance} player={player} day={day + (player == 0)} "
                                      f"tick={1040 + 128 * advance}")
                if player == 0:
                    self.log_lines.append(f"HDCAMP_DAY_RETURNED days={day} day={day + 1} player=0 advances={advance}")
        self.log_lines += ["HDCAMP_FULL_DAY_RETURNED initial_day=1 final_day=4 player=0 advances=12",
                           "HDCAMP_SAVE_CALL slot=4 player=0 day=4", "HDCAMP_SAVE_RETURNED slot=4 eax=1",
                           "HDCAMP_DONE player=0 day=4 advances=12 days=3",
                           "SOAK_ROUTE_END route_ticks=7680 pan=0 hits=3605 tickdelta=7681 player=0 scroll=(10,17)"]
        state = lambda data, mtime: {"sha256": sha(data), "bytes": len(data), "mtime_ns": mtime}
        self.session.update(
            run_directory=str(self.directory), route_extra=copy.deepcopy(self.spec),
            forced_mechanisms=dict(continuity.soak.MAP_MECHANISMS, **self.spec["mechanisms"]),
            route_extra_files={
                "before": {"save/0.dat": state(SOURCE, 5), "save/3.dat": None, "save/4.dat": state(b"old4", 6)},
                "after": {"save/0.dat": state(SOURCE, 5), "save/3.dat": state(STATE, 9), "save/4.dat": state(after, 9)},
                "retained": {name: {"path": f"route-extra/{Path(name).name}", "sha256": sha(data), "bytes": len(data)}
                             for name, data in self.saves.items()}})

    def save(self) -> dict:
        step = super().save()
        step["role"] = self.role
        return step


class CampaignReplayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="clash-campaign-lanes-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cases = 0
        self.identity = dict(IDENTITY, resolution=f"{WIDTH}x{HEIGHT}")

    def lane(self, *, end=END, resaved=None):
        self.cases += 1
        root = self.root / f"case-{self.cases}"
        campaign = CampaignRun(root, START, after=end)
        role, request = continuity.SCHEDULE[CAMPAIGN][1]
        reload = Run(root, role, request, START + timedelta(seconds=300), loaded=end,
                     saved=end if resaved is None else resaved)
        reload.session["identity"] = {key: self.identity[key] for key in continuity.soak.SESSION_IDENTITY_KEYS}
        return root, [campaign, reload]

    def replay(self, root, runs):
        return continuity.replay(CAMPAIGN, {"steps": [run.save() for run in runs]}, root / "lane.json", self.identity,
                                 release._reference_bytes, PRODUCER, MARKER, Path(__file__).resolve().parents[1])

    def test_three_days_and_a_reload_replay_all_four_checks_in_policy_order(self):
        checks, failures = self.replay(*self.lane())
        self.assertEqual(list(checks), list(continuity.evidence.LANES[CAMPAIGN][1]))
        self.assertFalse(failures)
        self.assertTrue(all(value == {"passed": True, "failures": []} for value in checks.values()), checks)
        # A resave that differs only in process pointers is still the same state.
        checks, failures = self.replay(*self.lane(resaved=flipped(END, POINTER + 1)))
        self.assertTrue(all(value["passed"] for value in checks.values()), failures)

    def test_a_reload_resets_the_end_save_map_cell_animation_timers(self):
        # The redraw leaves timers in the end save; the native loader zeroes every loaded cell's.
        dimensions = extras.SAVE_HEADER_BYTES + extras.MAP_DIMENSIONS
        end = bytearray(END)
        end[dimensions:dimensions + 8] = (100).to_bytes(4, "little") + (100).to_bytes(4, "little")
        reset = bytearray(end)
        for x, y in ((10, 37), (11, 35), (64, 49)):
            for field in extras.MAP_CELL_TIMER_FIELDS:
                offset = extras.SAVE_HEADER_BYTES + x * extras.MAP_ROW_BYTES + y * extras.MAP_CELL_BYTES + field
                end[offset:offset + 4] = (0x01751562 + x).to_bytes(4, "little")
                reset[offset:offset + 4] = bytes(4)
        checks, failures = self.replay(*self.lane(end=bytes(end), resaved=bytes(reset)))
        self.assertTrue(all(value["passed"] for value in checks.values()), failures)
        # A changed terrain word in one of those cells is still another state.
        terrain = extras.SAVE_HEADER_BYTES + 10 * extras.MAP_ROW_BYTES + 37 * extras.MAP_CELL_BYTES
        checks, failures = self.replay(*self.lane(end=bytes(end), resaved=flipped(bytes(reset), terrain)))
        self.assertEqual({key for key, value in checks.items() if not value["passed"]}, {"state_consistent"}, failures)

    def test_each_campaign_check_fails_closed_on_its_own_artifact(self):
        everything = set(continuity.evidence.LANES[CAMPAIGN][1])
        cases = {
            "missing banner": (None, lambda runs: runs[0].log_lines.remove("HDCAMP_BANNER_EXIT player=0 day=3 polls=2"),
                               {"repeated_screen_transitions"}),
            "reload first": (None, lambda runs: runs[1].session.__setitem__("started_at", runs[0].session["started_at"]),
                             {"route_completed"}),
            "drifted reload": (dict(resaved=flipped(END, 300)), None, {"state_consistent"}),
            "frame before the last day": (None, lambda runs: runs[0].session["frames"][-1].__setitem__("elapsed_sec", 9.0),
                                          {"post_return_map_health"}),
            "live saves": (None, lambda runs: runs[0].session.__setitem__("live_saves_unchanged", False), everything),
            "two roots": (None, lambda runs: runs[1].session.__setitem__("asset_root", ASSETS + "-2"), everything),
        }
        for label, (options, mutate, expected) in cases.items():
            with self.subTest(case=label):
                root, runs = self.lane(**(options or {}))
                if mutate:
                    mutate(runs)
                checks, failures = self.replay(root, runs)
                self.assertEqual({key for key, value in checks.items() if not value["passed"]}, expected, failures)


if __name__ == "__main__":
    unittest.main()
