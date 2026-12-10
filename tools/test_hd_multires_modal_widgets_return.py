#!/usr/bin/env python3
"""Verify Modal Widgets return-frame ancestry, original replay and optional x86 execution."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.patcher import hd_multires_modal_widgets_return as candidate
from test_hd_multires_complete_slots import check_return_cpu
from test_pe_extension import independent_image, rebase


class SourceTests(unittest.TestCase):
    def test_versioned_domain(self):
        self.assertNotEqual(candidate.STAGE, candidate.previous.stage("modalwidgets"))
        self.assertTrue(candidate.STAGE.endswith("-validation"))
        with self.assertRaisesRegex(ValueError, "resolution"):
            candidate.build_candidate(b"", "800x600")
        with self.assertRaisesRegex(ValueError, "original executable"):
            candidate.build_candidate(b"", "1920x1080")

    def test_ancestry_resolves_only_the_owned_canvas(self):
        owner = dict(modal_state_offsets=candidate.canvas.STATE)
        context = dict(predecessor=dict(base_candidate=owner))
        for layer in ("slots", "primary", "text", "widgets"):
            context = dict(layer_kind=layer, base_candidate=context)
        parent = dict(predecessor=dict(stage=candidate.multires.stage("modalwidgets"),
            recipe_revision=candidate.multires.REVISION, predecessor=dict(predecessor=context)))
        self.assertIs(candidate._owner(parent), owner)
        context["layer_kind"] = "primary"
        with self.assertRaisesRegex(ValueError, "layer order"):
            candidate._owner(parent)

    def test_source_inventory_includes_parent_and_shared_repaint(self):
        hashes = candidate.source_hashes()
        for name in (candidate.SOURCE, candidate.RETURN_SOURCE, candidate.previous.SOURCE,
                     candidate.previous.RELOCATION_SOURCE, "src/patcher/hd_multires_classic_bounded.py"):
            self.assertEqual(hashes[name], hashlib.sha256((ROOT / name).read_bytes()).hexdigest())


def original_check(original, resolution, cpu):
    case = unittest.TestCase()
    image, meta, probe = candidate.build_candidate(original, resolution)
    inherited = meta["predecessor"]
    case.assertEqual(inherited["profile"], "modalwidgets")
    case.assertEqual(inherited["candidate_sha256"], meta["return_frame"]["input_sha256"])
    case.assertEqual(meta["return_frame"]["output_sha256"], hashlib.sha256(image).hexdigest())
    case.assertEqual(meta["probe_sha256"], hashlib.sha256(probe.encode()).hexdigest())
    case.assertEqual(probe.count(meta["probe_contract"]["acceptance_marker"]), 1)
    case.assertEqual(meta["probe_contract"]["startup_zero_ranges"], inherited["probe_contract"]["startup_zero_ranges"])
    case.assertTrue(all(not meta[k] for k in ("runtime_verified", "manual_input_proof", "promotion_ready")))
    memory, sections, fields, _ = independent_image(image)
    case.assertEqual(len(sections), 15)
    case.assertEqual(sections[-1][0], b".hdwgt")
    case.assertNotIn(candidate.previous.minimap.DISPLACED, fields)
    case.assertTrue(set(candidate.previous.minimap.ABSOLUTE_FIELDS) <= set(fields))
    case.assertEqual(meta["return_frame"]["patch_records"][0]["va"], candidate.repaint.RETURN_SITE)
    if cpu:
        for delta in (0, 0x30000):
            check_return_cpu(rebase(memory, fields, delta), meta, delta)
    print(f"{resolution} {meta['candidate_sha256']} {meta['probe_sha256']}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path)
    parser.add_argument("--resolution", choices=candidate.RESOLUTIONS, action="append")
    parser.add_argument("--cpu", action="store_true")
    args = parser.parse_args()
    if (args.cpu or args.resolution) and not args.original:
        parser.error("--resolution and --cpu require --original")
    if not unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(SourceTests)).wasSuccessful():
        raise SystemExit(1)
    if args.original:
        original = args.original.read_bytes()
        for resolution in args.resolution or candidate.RESOLUTIONS:
            original_check(original, resolution, args.cpu)
