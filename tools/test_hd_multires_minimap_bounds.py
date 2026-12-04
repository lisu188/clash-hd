#!/usr/bin/env python3
"""Synthetic PE regressions for the separately versioned minimap backing intersection."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.patcher import hd_multires_minimap_bounds as bounds
from test_hd_multires_minimap_relocation import fixture
from test_pe_extension import independent_image, rebase


def synthetic():
    template = fixture(64)
    view = bounds.pe.inspect_pe(template)
    raw = bytearray(template)
    for rva, old in ((bounds.UPPER_TEST_RVA, bounds.UPPER_OLD), (bounds.BOTTOM_TEST_RVA, bounds.BOTTOM_OLD)):
        at = view.file_offset(rva, len(old))
        raw[at:at+len(old)] = old
    return bytes(raw)


class MinimapBoundsTests(unittest.TestCase):
    def test_exact_edits_replay_and_survive_rebase(self):
        image = synthetic()
        stage = "synthetic-minimap-bounds-validation"
        result, rows = bounds._edit(image, stage)
        self.assertEqual(len(result), len(image))
        self.assertEqual(len(rows), 3)
        replay = bytearray(image)
        old_image, _, old_fields, _ = independent_image(image)
        new_image, _, new_fields, _ = independent_image(result)
        self.assertEqual(old_fields, new_fields)
        for row in rows:
            at, old, new = row["offset"], bytes.fromhex(row["old_hex"]), bytes.fromhex(row["new_hex"])
            self.assertEqual(old, replay[at:at+len(old)])
            self.assertEqual((row["stage"], row["group"]), (stage, bounds.GROUP))
            replay[at:at+len(old)] = new
            for delta in (0, 0x30000):
                memory = rebase(new_image, new_fields, delta)
                self.assertEqual(memory[row["rva"]:row["rva"]+len(new)], new)
        self.assertEqual(result, replay)
        gate = bounds.UPPER_TEST_RVA
        self.assertEqual(gate+7+int.from_bytes(new_image[gate+3:gate+7], "little", signed=True), bounds.HELPER_RVA)
        self.assertEqual(old_image[gate+9:gate+13], new_image[gate+9:gate+13])

    def test_source_rows_and_occupied_cave_fail_closed(self):
        original = synthetic()
        for rva in (bounds.HELPER_RVA, bounds.UPPER_TEST_RVA, bounds.BOTTOM_TEST_RVA):
            image = bytearray(original)
            image[bounds.pe.inspect_pe(original).file_offset(rva,1)] ^= 1
            with self.subTest(rva=rva), self.assertRaisesRegex(ValueError, "old bytes"):
                bounds._edit(bytes(image), "synthetic-validation")

    def test_exact_published_parent_hash_and_stage(self):
        report = json.loads((ROOT / "reports/hd-multires-partial-tile-repairs-cpu-20261204.json").read_bytes())
        self.assertEqual(bounds.PARENT_SHA256, {f"{profile}/{resolution}": sha
                         for profile, cells in report["candidates"].items() for resolution, sha in cells.items()})
        self.assertEqual(len(bounds.PARENT_SHA256), 32)
        self.assertNotEqual(bounds.stage("framed"), bounds.predecessor.stage("framed"))
        with self.assertRaisesRegex(ValueError, "exact repaired v1 parent"):
            bounds.repair_authenticated(synthetic(), dict(profile="framed", resolution="1366x768"),
                                        stage=bounds.stage("framed"))


if __name__ == "__main__":
    unittest.main()
