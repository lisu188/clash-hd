"""Verify Complete HD tactical resource separation and optional source-issued parent replay."""

import os
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete as recipe


class CompleteBattle(unittest.TestCase):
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
