#!/usr/bin/env python3
"""Verify the single Complete HD castle publication hook and preserve owned slow paths."""
import argparse
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.patcher import hd_multires_complete_primary as primary
from test_pe_extension import independent_image, rebase


class PrimaryTests(unittest.TestCase):
    def test_explicit_profile_original_and_preset(self):
        self.assertNotEqual(primary.stage(), primary.bounds.stage("completehd"))
        with self.assertRaises(ValueError):
            primary.stage("modalwidgets")
        for resolution in ("1920x1080", "800x600"):
            with self.assertRaises(ValueError):
                primary.build_candidate(b"unknown", resolution)

    def test_source_closure(self):
        sources = primary.source_hashes()
        for name in (primary.SOURCE, primary.bounds.SOURCE, "src/patcher/framed_modal_primary.py",
                     "src/patcher/owned_modal_all_presets_emit.py", "src/patcher/hd_multires_classic_bounded.py"):
            self.assertEqual(primary.pe._sha((ROOT/name).read_bytes()), sources[name])


def original_check(original, resolution):
    image, meta, probe = primary.build_candidate(original, resolution)
    test = unittest.TestCase()
    parent, facility = meta["predecessor"], meta["castle_primary"]
    test.assertEqual(facility["output_sha256"], primary.pe._sha(image))
    test.assertEqual(parent["candidate_sha256"], facility["input_sha256"])
    test.assertEqual(meta["probe_sha256"], primary.pe._sha(probe.encode()))
    test.assertEqual(probe.count(meta["probe_contract"]["acceptance_marker"]), 1)
    test.assertEqual(meta["probe_contract"]["startup_zero_ranges"], parent["probe_contract"]["startup_zero_ranges"])
    test.assertTrue(meta["probe_contract"]["acceptance_marker"].endswith(" revision=" + primary.REVISION))
    view = primary.pe.inspect_pe(image)
    code = facility["entry_va"] - view.image_base
    expected_hook = next(row for row in facility["patch_records"] if row["va"] == primary.FULL_BLIT)
    test.assertEqual(bytes.fromhex(expected_hook["old_hex"]), b"\xe9" + struct.pack(
        "<i", facility["inherited_full_blit_va"] - primary.FULL_BLIT - 5))
    memory, _, fields, _ = independent_image(image)
    test.assertEqual(len([v for v in fields if code <= v < code + facility["code_bytes"]]),
                     facility["highlow_fields_added"])
    for delta in (0, 0x30000):
        mapped = rebase(memory, fields, delta)
        hook = primary.FULL_BLIT - view.image_base
        test.assertEqual(mapped[hook], 0xE9)
        test.assertEqual(hook + 5 + struct.unpack_from("<i", mapped, hook+1)[0], code)
        end = code + facility["code_bytes"]
        test.assertEqual(mapped[end-5], 0xE9)
        test.assertEqual(end + struct.unpack_from("<i", mapped, end-4)[0],
                         facility["inherited_full_blit_va"] - view.image_base)
        for row in parent["minimap_intersection"]["patch_records"] + parent["predecessor"]["return_frame"]["patch_records"]:
            raw = bytearray.fromhex(row["new_hex"])
            for field in fields:
                if row["rva"] <= field < row["rva"]+len(raw):
                    offset = field-row["rva"]
                    value, = struct.unpack_from("<I",raw,offset)
                    struct.pack_into("<I",raw,offset,(value+delta)&0xffffffff)
            test.assertEqual(mapped[row["rva"]:row["rva"]+len(raw)], raw)
    print(resolution, meta["candidate_sha256"], meta["probe_sha256"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path)
    parser.add_argument("--resolution", choices=primary.RESOLUTIONS, action="append")
    args = parser.parse_args()
    if args.resolution and not args.original:
        parser.error("--resolution requires --original")
    if not unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(PrimaryTests)).wasSuccessful():
        raise SystemExit(1)
    if args.original:
        original = args.original.read_bytes()
        for resolution in args.resolution or primary.RESOLUTIONS:
            original_check(original, resolution)
