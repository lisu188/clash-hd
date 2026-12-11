#!/usr/bin/env python3
"""Synthetic checks for the versioned hidden session producer; nothing here launches a process."""
from __future__ import annotations

import os
from pathlib import Path
import sys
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

    def test_replays_know_exactly_this_pairing(self):
        self.assertEqual(v2.PRODUCER_SOURCES, (*v1.PRODUCER_SOURCES, v2.PRODUCER))
        self.assertEqual(v2.V1, soak.PRODUCER)
        self.assertEqual(soak.PRODUCERS, {soak.PRODUCER: v1.SCHEMA, v2.PRODUCER: v2.SCHEMA})
        self.assertEqual(soak.V2_SAMPLER, v2.SAMPLER)
        self.assertEqual(soak.SESSION_SCHEMA_V2, v2.SCHEMA)


if __name__ == "__main__":
    unittest.main()
