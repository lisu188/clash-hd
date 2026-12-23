#!/usr/bin/env python3
"""Synthetic checks for the versioned hidden session producer; nothing here launches a process."""
from __future__ import annotations

from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
sys.dont_write_bytecode = True

import hashlib
import hd_multires_hidden_session as v1
import hd_multires_hidden_session_v2 as v2
import matrix_soak_lanes as soak


class Native:
    """Counters of a synthetic target process."""

    def telemetry(self, target):
        return {"working_set": 40_000_000, "private_bytes": 20_000_000, "handles": 592}


def gaps(rows):
    times = [row["elapsed_sec"] for row in rows]
    return [later - earlier for earlier, later in zip(times, times[1:])]


class SamplerTests(unittest.TestCase):
    def test_samples_follow_the_fixed_one_second_grid(self):
        sampler = v2._Sampler(Native(), object(), time.monotonic()).start()
        time.sleep(3.4)
        sampler.stop()
        rows = sampler.snapshot()
        self.assertIsNone(sampler.error)
        self.assertIn(len(rows), (3, 4, 5))
        # Each slot is taken on the grid, not a second after the previous read.
        for index, row in enumerate(rows):
            self.assertLess(abs(row["elapsed_sec"] - index), 0.5, rows)
        self.assertEqual(set(rows[0]), {"elapsed_sec", "working_set", "private_bytes", "handles"})
        self.assertEqual(sampler.priority_raised, os.name == "nt")

    def test_a_stalled_read_leaves_its_gap_and_is_never_backfilled(self):
        calls = []

        def check():
            calls.append(time.monotonic())
            if len(calls) == 2:
                time.sleep(2.6)  # one stalled slot, as a blocked read would
            return {"slot_check": len(calls)}

        sampler = v2._Sampler(Native(), object(), time.monotonic(), check).start()
        time.sleep(5.3)
        sampler.stop()
        rows = sampler.snapshot()
        # The stalled read lands late and the slots it covered are skipped, so the
        # replay's gap bound still sees the stall.
        self.assertGreater(max(gaps(rows)), 2.5, rows)
        self.assertFalse(any(0.5 < row["elapsed_sec"] < 3.0 for row in rows), rows)
        self.assertEqual([row["slot_check"] for row in rows], list(range(1, len(rows) + 1)))

    def test_a_failing_check_stops_sampling_and_is_surfaced(self):
        def check():
            raise ValueError("Map surface descriptor changed during sampling.")

        sampler = v2._Sampler(Native(), object(), time.monotonic(), check).start()
        time.sleep(0.3)
        sampler.stop()
        self.assertIsInstance(sampler.error, ValueError)
        self.assertEqual(sampler.snapshot(), [])


class PlanTests(unittest.TestCase):
    def test_plan_pins_both_producers_and_names_its_sampler(self):
        report = {"schema": v1.SCHEMA, "pending": [], "producer_source_hashes": {v1.PRODUCER_SOURCES[0]: "0" * 64}}
        with patch.object(v1, "plan", return_value=(report, "context", "loaded", "metadata", [])):
            preflight, context, loaded, metadata, rows = v2.plan(Path("bundle.json"), "map-idle", 120)
        self.assertEqual((context, loaded, metadata, rows), ("context", "loaded", "metadata", []))
        self.assertEqual(preflight["schema"], v2.SCHEMA)
        self.assertEqual(preflight["telemetry_sampler"], v2.SAMPLER)
        self.assertEqual(tuple(preflight["producer_source_hashes"]), v2.PRODUCER_SOURCES)
        for name in (v2.V1, v2.PRODUCER):
            self.assertEqual(preflight["producer_source_hashes"][name],
                             hashlib.sha256((ROOT / name).read_bytes()).hexdigest())
        self.assertEqual(report["schema"], v1.SCHEMA, "v1's own preflight object is left untouched")

    def test_execution_requires_a_v2_preflight(self):
        for preflight in ({"schema": v1.SCHEMA, "pending": []},
                          {"schema": v2.SCHEMA, "pending": []},
                          {"schema": v2.SCHEMA, "telemetry_sampler": "inline", "pending": []}):
            with self.subTest(preflight=preflight):
                with self.assertRaisesRegex(ValueError, "v2 preflight"):
                    v2.execute(preflight, None, None, None, [], output_root=Path("."), asset_root=Path("."))
        with self.assertRaisesRegex(ValueError, "pending item"):
            v2.execute({"schema": v2.SCHEMA, "telemetry_sampler": v2.SAMPLER, "pending": ["pending item"]},
                       None, None, None, [], output_root=Path("."), asset_root=Path("."))

    def test_replays_bind_each_producer_to_its_own_schema(self):
        import completehd_muted as muted
        self.assertEqual(v2.PRODUCER_SOURCES, (*v1.PRODUCER_SOURCES, v2.PRODUCER))
        self.assertEqual(v2.V1, soak.PRODUCER)
        self.assertEqual(soak.PRODUCERS, {soak.PRODUCER: v1.SCHEMA, v2.PRODUCER: v2.SCHEMA,
                                          muted.PRODUCER: muted.SCHEMA})
        self.assertEqual(muted.SOURCES, (*v2.PRODUCER_SOURCES, "tools/completehd_muted.py", muted.PRODUCER))
        self.assertEqual(soak.V2_SAMPLER, v2.SAMPLER)
        self.assertEqual(soak.SESSION_SCHEMA_V2, v2.SCHEMA)



CENTRED = {"origin": [640, 300], "native_row_top": 155, "row_pitch": 22, "rows": 10, "native_source_preserved": True}


class CentredLoadTests(unittest.TestCase):
    def compose(self, metadata, **kwargs):
        template = (ROOT / v1.SOAK_TEMPLATE).read_bytes()
        return v2.map_command_script(b"CANONICAL_PROBE_BYTES\r\n", {"resolution": "1920x1080"},
                                     dict(metadata, probe_contract={"required_chunks": 47}),
                                     route="map-idle", duration=120, soak_template=template, **kwargs)

    def test_a_native_list_keeps_the_v1_commands_byte_for_byte(self):
        template = (ROOT / v1.SOAK_TEMPLATE).read_bytes()
        native = v1.map_command_script(b"CANONICAL_PROBE_BYTES\r\n", {"resolution": "1920x1080"},
                                       {"probe_contract": {"required_chunks": 47}}, route="map-idle", duration=120,
                                       soak_template=template)
        self.assertEqual(self.compose({}), native)
        self.assertEqual(v2.forced_load_point({}, "1920x1080", 0),
                         dict(load_slot=0, point=[320, 166], native_point=[320, 166], startup_slot_origin=None))

    def test_a_centred_list_moves_exactly_the_two_load_writes_and_nothing_else(self):
        native, centred = self.compose({}), self.compose({"startup_slot_list": CENTRED})
        old = b"ed 00544cfc 00005000; ed 00544d00 00002980;"
        new = f"ed 00544cfc {960 << 6:08x}; ed 00544d00 {466 << 6:08x};".encode()
        self.assertEqual(native.count(old), 2)
        self.assertEqual((centred.count(old), centred.count(new)), (0, 2))
        self.assertEqual(centred, native.replace(old, new))
        # The main-menu point is already shifted by v1 and stays where it is.
        main = f"ed 00544cfc {(220 + 640) << 6:08x}; ed 00544d00 {(158 + 300) << 6:08x};".encode()
        self.assertEqual(centred.count(main), native.count(main))
        self.assertGreater(native.count(main), 0)
        self.assertEqual(v2.forced_load_point({"startup_slot_list": CENTRED}, "1920x1080", 3)["point"], [960, 532])

    def test_an_undeclared_or_inconsistent_list_fails_closed(self):
        for change in ({"origin": [640, 299]}, {"origin": [0, 0]}, {"row_pitch": 21}, {"rows": 9},
                       {"native_row_top": 142}, {"native_source_preserved": False}, {"extra": 1}):
            with self.subTest(change=change):
                with self.assertRaisesRegex(ValueError, "startup slot list"):
                    self.compose({"startup_slot_list": dict(CENTRED, **change)})
        with self.assertRaisesRegex(ValueError, "startup slot list"):
            v2.forced_load_point({"startup_slot_list": CENTRED}, "2560x1440", 0)
        for slot in (-1, 10, True, "0"):
            with self.assertRaisesRegex(ValueError, "ten native rows"):
                v2.forced_load_point({}, "1920x1080", slot)
        with patch.object(v1, "map_command_script", return_value=b"no load writes"):
            with self.assertRaisesRegex(ValueError, "two expected native writes"):
                self.compose({"startup_slot_list": CENTRED})

    def test_the_plan_records_the_point_it_forces(self):
        report = {"schema": v1.SCHEMA, "pending": [], "route": "map-idle",
                  "producer_source_hashes": {v1.PRODUCER_SOURCES[0]: "0" * 64}}
        context = {"identity": {"resolution": "1920x1080"}}
        with patch.object(v1, "plan", return_value=(report, context, "loaded", {"startup_slot_list": CENTRED}, [])):
            preflight = v2.plan(Path("bundle.json"), "map-idle", 120)[0]
        self.assertEqual(preflight["forced_load_point"]["point"], [960, 466])
        self.assertEqual(preflight["forced_load_point"]["startup_slot_origin"], [640, 300])
        with patch.object(v1, "plan", return_value=(dict(report, route="menu-idle"), context, "loaded", {}, [])):
            self.assertNotIn("forced_load_point", v2.plan(Path("bundle.json"), "menu-idle", 120)[0])

    def test_execution_refuses_a_point_the_preflight_did_not_record(self):
        template = (ROOT / v1.SOAK_TEMPLATE).read_bytes()
        context, loaded = {"identity": {"resolution": "1920x1080"}}, {"executable": (None, b"synthetic candidate")}
        preflight = {"schema": v2.SCHEMA, "telemetry_sampler": v2.SAMPLER, "pending": [], "route": "map-idle",
                     "duration_sec": 120, "producer_source_hashes": {v1.SOAK_TEMPLATE: v1._sha(template)}}
        native = v2.forced_load_point({}, "1920x1080", 0)
        # The candidate centres its list: the native point, another slot and no record at all are all refused.
        for recorded in (native, v2.forced_load_point({"startup_slot_list": CENTRED}, "1920x1080", 1), None):
            with self.subTest(recorded=recorded), tempfile.TemporaryDirectory() as folder, \
                    patch.object(v1, "_external", side_effect=Path), patch.object(v1.qualification, "_reserve"), \
                    patch.object(v1, "stage_assets"), patch.object(v1, "HiddenJob") as job, \
                    redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(ValueError, "differs from the preflight"):
                    v2.execute(dict(preflight, forced_load_point=recorded), context, loaded,
                               {"startup_slot_list": CENTRED}, [], output_root=Path(folder), asset_root=Path(folder))
                job.assert_not_called()
                self.assertEqual(list(Path(folder).glob("*/session.cdb")), [], "no commands may be written")


if __name__ == "__main__":
    unittest.main()
