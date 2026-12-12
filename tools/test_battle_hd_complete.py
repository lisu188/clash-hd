"""Verify Complete HD tactical resource separation and optional source-issued parent replay."""

import os
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete as recipe
from src.patcher import battle_hd_complete_facilities as combined
from src.patcher import battle_hd_complete_facilities_list as combined_list
from src.patcher import battle_hd_complete_v2 as native_present
from src.patcher import battle_hd_complete_castle_panel as castle_panel


class CompleteBattle(unittest.TestCase):
    def test_castle_panel_release_uses_only_relative_transfers(self):
        source = castle_panel.RELEASE_CALL
        thunk = 0x643750
        calls = (
            (0xE8, source, thunk),
            (0xE8, thunk, castle_panel.RECOMPOSE),
            (0xE9, thunk + 5, castle_panel.FRAME_PRESENTER),
        )
        for opcode, site, target in calls:
            branch = castle_panel._branch(opcode, site, target)
            self.assertEqual(len(branch), 5)
            self.assertEqual(branch[0], opcode)
            displacement = struct.unpack_from("<i", branch, 1)[0]
            for delta in (0, 0x310000):
                self.assertEqual(site + delta + 5 + displacement, target + delta)
        self.assertEqual(castle_panel.PARENT_SHA256, castle_panel.previous.CANDIDATE_SHA256)
        self.assertNotEqual(castle_panel.CANDIDATE_SHA256, castle_panel.PARENT_SHA256)
        with self.assertRaises(ValueError):
            castle_panel.build_candidate(b"unknown input", "1920x1080")

    def test_list_stage_requires_the_distinct_corrected_facilities(self):
        self.assertEqual(combined_list.RESOLUTIONS, combined.RESOLUTIONS)
        self.assertTrue(
            combined_list.STAGE.startswith(combined_list.facilities.STAGE.removesuffix("-validation"))
        )
        self.assertNotEqual(combined_list.STAGE, combined.STAGE)
        self.assertNotEqual(combined_list.PARENT_SHA256, recipe.install.FACILITY_PARENT_SHA256)
        self.assertNotEqual(combined_list.CANDIDATE_SHA256, combined.CANDIDATE_SHA256)
        self.assertEqual(combined_list.facilities.controls, combined.facilities)
        self.assertEqual(combined_list.previous, combined)
        with self.assertRaises(ValueError):
            combined_list.issue(b"", b"", b"unrecognized parent", {})

    @unittest.skipUnless(
        os.environ.get("CLASH_HD_BATTLE_FACILITIES_ORIGINAL"), "explicit local original required"
    )
    def test_original_to_list_corrected_tactical(self):
        original = Path(os.environ["CLASH_HD_BATTLE_FACILITIES_ORIGINAL"]).read_bytes()
        image, meta, probe = combined_list.build_candidate(original, "1920x1080")
        self.assertEqual(recipe.pe._sha(image), combined_list.CANDIDATE_SHA256)
        self.assertEqual(
            recipe.pe._sha(probe.encode()), "96fb5640608ea22570b1c97c43ced329628cf3d1f27c460acdcc1c53dc17cada"
        )
        self.assertEqual(meta["predecessor_candidate_sha256"], combined_list.PARENT_SHA256)
        self.assertEqual(len(set(meta["facility_hook_vas"])), 22)
        self.assertEqual(len(meta["allocation"]["retained_parent_sections"]), 5)
        self.assertIn(combined_list.SOURCE, meta["source_hashes"])
        self.assertIn(combined_list.facilities.SOURCE, meta["source_hashes"])
        self.assertFalse(meta["manual_input_proof"] or meta["promotion_ready"])

    def test_facilities_candidate_keeps_the_three_native_tactical_routes(self):
        self.assertEqual(combined.RESOLUTIONS, ("1920x1080",))
        self.assertTrue(combined.STAGE.startswith(combined.facilities.STAGE.removesuffix("-validation")))
        self.assertEqual(len({recipe.STAGE, native_present.STAGE, combined.STAGE}), 3)
        self.assertEqual(
            len({recipe.CANDIDATE_SHA256, native_present.CANDIDATE_SHA256, combined.CANDIDATE_SHA256}), 3
        )
        self.assertEqual(
            {site: target for site, _, _, target, _ in combined.physical.SITES},
            {0x42F2F5: 0x460EA0, 0x42E4ED: 0x42CB50, 0x42E501: 0x419DC0},
        )
        with self.assertRaises(ValueError):
            combined.build_candidate(b"unknown input", "1920x1080")

    def test_isolated_stage_and_relocation_manifests(self):
        self.assertNotEqual(recipe.STAGE, recipe.bounds.stage("completehd"))
        self.assertNotEqual(recipe.STAGE, recipe.framed.STAGE)
        self.assertEqual(recipe.RESOLUTIONS, ("1920x1080",))
        fields = sorted((*recipe.rebased.EXTERNAL_REL32, *recipe.rebased.ABSOLUTE32))
        self.assertEqual(len(fields), 158)
        self.assertTrue(all(a + 4 <= b for a, b in zip(fields, fields[1:])))
        self.assertEqual(len(set(recipe.install.TRANSFERS)), 46)
        self.assertEqual(len(recipe.install.DISPLACED), 9)

    def test_frame_uses_relocated_tactical_constructor(self):
        base = 0x5E8000
        bundle = recipe._frame(base + 0x5000, base)
        delegated = [r for r in bundle.relocations if r.target == base + 0x4000]
        self.assertEqual(len(delegated), 2)
        for field in delegated:
            displacement = struct.unpack_from("<i", bundle.code, field.offset)[0]
            self.assertEqual(bundle.base_va + field.offset + 4 + displacement, base + 0x4000)
        self.assertFalse(any(r.target == 0x566000 for r in bundle.relocations))

    def test_map_owner_entries_require_matching_authenticated_ancestry(self):
        expected = dict(recipe.MAP_ENTRIES)
        self.assertEqual(recipe._map({"predecessor": {"base_candidate": {"entry_vas": expected}}}), expected)
        with self.assertRaises(ValueError):
            recipe._map({"entry_vas": expected | {"draw_frame": 0x1234}})

    @unittest.skipUnless(
        os.environ.get("CLASH_HD_COMPLETE_BATTLE_ORIGINAL"), "explicit local original required"
    )
    def test_original_to_complete_tactical(self):
        original = Path(os.environ["CLASH_HD_COMPLETE_BATTLE_ORIGINAL"]).read_bytes()
        image, metadata, probe = recipe.build_candidate(original, "1920x1080")
        self.assertEqual(recipe.pe._sha(image), recipe.CANDIDATE_SHA256)
        self.assertEqual(recipe.pe._sha(probe.encode()), metadata["probe_sha256"])
        view = recipe.pe.inspect_pe(image)
        self.assertEqual(
            [(s.name.rstrip(b"\0"), s.characteristics) for s in view.sections[-2:]],
            [(b".hdbtl", recipe.pe.RX_CODE), (b".hdbstat", 0xC0000040)],
        )
        self.assertEqual(image[view.sections[-1].raw_offset :], bytes(view.file_alignment))
        self.assertEqual(metadata["battle_donor_sha256"], recipe.framed.CANDIDATE_SHA256)
        self.assertEqual(metadata["predecessor_candidate_sha256"], recipe.install.PARENT_SHA256)
        self.assertTrue(all(r["candidate_stage"] == recipe.STAGE for r in metadata["patch_records"]))
        self.assertFalse(metadata["manual_input_proof"] or metadata["promotion_ready"])


if __name__ == "__main__":
    unittest.main()
