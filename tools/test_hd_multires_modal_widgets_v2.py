#!/usr/bin/env python3
"""Verify exact bounds ancestry, per-preset original replay and the combined return code."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.patcher import hd_multires_modal_widgets_v2 as v2
from test_hd_multires_complete_slots import check_return_cpu
from test_pe_extension import independent_image, rebase


class CompositionTests(unittest.TestCase):
    def test_selectors_have_distinct_validation_identities(self):
        self.assertNotEqual(v2.STAGE, v2.widgets.STAGE)
        self.assertNotEqual(v2.STAGE, v2.bounds.stage("modalwidgets"))
        with self.assertRaisesRegex(ValueError, "only supported profile"):
            v2.stage("completehd")
        for path in (v2.SOURCE, v2.bounds.SOURCE, v2.widgets.SOURCE, v2.widgets.RETURN_SOURCE):
            self.assertEqual(v2.source_hashes()[path], hashlib.sha256((ROOT / path).read_bytes()).hexdigest())

    def test_caller_supplied_predecessor_cannot_select_ownership_metadata_or_probe(self):
        canonical = (b"image", {"resolution": "1920x1080", "owner": 123}, "probe")
        with patch.object(v2.bounds, "build_candidate", return_value=canonical):
            with self.assertRaisesRegex(ValueError, "supplied minimap bounds predecessor"):
                v2.compose_authenticated(b"", b"image", {"resolution": "1920x1080", "owner": 456}, "probe")
            with self.assertRaisesRegex(ValueError, "supplied minimap bounds predecessor"):
                v2.compose_authenticated(b"", b"image", canonical[1], "replaced")

    def test_retained_json_matches_original_in_memory_manifest(self):
        canonical = (b"image", {"resolution": "1920x1080", "origin": (4, 8)}, "probe")
        restored = json.loads(json.dumps(canonical[1]))
        with patch.object(v2.bounds, "build_candidate", return_value=canonical), patch.object(v2, "_issue") as issue:
            v2.compose_authenticated(b"", canonical[0], restored, canonical[2])
            self.assertIs(issue.call_args.args[2], canonical[1])


def original_check(original, resolution, cpu):
    image, meta, probe = v2.build_candidate(original, resolution)
    test = unittest.TestCase()
    parent = meta["predecessor"]
    test.assertEqual(parent["stage"], v2.bounds.stage(v2.PROFILE))
    test.assertEqual(parent["candidate_sha256"], meta["return_frame"]["input_sha256"])
    test.assertEqual(meta["return_frame"]["output_sha256"], hashlib.sha256(image).hexdigest())
    test.assertEqual(meta["probe_sha256"], hashlib.sha256(probe.encode()).hexdigest())
    test.assertEqual(probe.count(meta["probe_contract"]["acceptance_marker"]), 1)
    test.assertIn("revision="+v2.REVISION, meta["probe_contract"]["acceptance_marker"])
    test.assertEqual(meta["probe_contract"]["startup_zero_ranges"], parent["probe_contract"]["startup_zero_ranges"])
    memory, sections, fields, _ = independent_image(image)
    test.assertEqual(len(sections), 15)
    for delta in (0, 0x30000):
        mapped = rebase(memory, fields, delta)
        for row in meta["minimap_intersection"]["patch_records"]:
            new = bytes.fromhex(row["new_hex"])
            test.assertEqual(mapped[row["rva"]:row["rva"]+len(new)], new)
        if cpu:
            check_return_cpu(mapped, meta, delta)
    print(resolution, meta["candidate_sha256"], meta["probe_sha256"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path)
    parser.add_argument("--resolution", choices=v2.RESOLUTIONS, action="append")
    parser.add_argument("--cpu", action="store_true")
    args = parser.parse_args()
    if (args.cpu or args.resolution) and not args.original:
        parser.error("--resolution and --cpu require --original")
    if not unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(CompositionTests)).wasSuccessful():
        raise SystemExit(1)
    if args.original:
        original = args.original.read_bytes()
        for resolution in args.resolution or v2.RESOLUTIONS:
            original_check(original, resolution, args.cpu)
