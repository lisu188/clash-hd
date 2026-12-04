"""Check Full HD battle artwork geometry, original-backed replay and stage identity."""

import hashlib
import os
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_1080 as recipe
from src.patcher import battle_hd_1080_hud as hud


class FullHdBattle(unittest.TestCase):
    def test_artwork_copies_cover_each_physical_edge(self):
        copies = hud.frame_blits()
        self.assertEqual(len(copies), 21)
        coverage = bytearray(1920 * 1080)
        for sx, sy, width, height, x, y in copies:
            self.assertTrue(0 <= sx < sx + width <= 640 and 0 <= sy < sy + height <= 480)
            self.assertTrue(0 <= x < x + width <= 1920 and 0 <= y < y + height <= 1080)
            for row in range(y, y + height):
                begin = row * 1920 + x
                self.assertFalse(any(coverage[begin : begin + width]))
                coverage[begin : begin + width] = bytes([1]) * width
        for band in hud.VIEW.frame_bands:
            for y in range(band.top, band.bottom + 1):
                begin = y * 1920 + band.left
                self.assertTrue(all(coverage[begin : begin + band.width]))
        for native, physical in zip(hud.NATIVE_COMMANDS, hud.COMMANDS):
            self.assertEqual(hud.VIEW.native_hud_to_screen(*native), physical)
            self.assertEqual(hud.VIEW.hud_to_native(*physical), native)
        self.assertEqual(hud.VIEW.arena.as_tuple(), (32, 16, 1311, 463))
        self.assertIsNone(hud.VIEW.screen_to_cell(1312, 16, scroll_x=0))
        self.assertIsNone(hud.VIEW.hud_to_native(1760, 367 + 1))

    def test_canonical_stage_only(self):
        self.assertEqual(recipe.RESOLUTIONS, ("1920x1080",))
        self.assertNotEqual(recipe.STAGE, recipe.previous.STAGE)
        self.assertNotEqual(recipe.REVISION, recipe.previous.REVISION)
        inputs = recipe.source_hashes()
        for path in (*recipe.FILES, "tools/build_framed_candidate.py"):
            self.assertEqual(
                inputs[path],
                hashlib.sha256((recipe.previous.tactical.edge.ROOT / path).read_bytes()).hexdigest(),
            )

    @unittest.skipUnless(os.environ.get("CLASH_HD_BATTLE_1080_ORIGINAL"), "explicit local original required")
    def test_candidate_replay_and_stage_specific_descriptors(self):
        original = Path(os.environ["CLASH_HD_BATTLE_1080_ORIGINAL"]).read_bytes()
        with self.assertRaises(ValueError):
            recipe.build_candidate(original, "1280x720")
        image, meta, probe = recipe.build_candidate(original, "1920x1080")
        self.assertEqual(hashlib.sha256(image).hexdigest(), recipe.CANDIDATE_SHA256)
        self.assertEqual(meta["probe_sha256"], hashlib.sha256(probe.encode()).hexdigest())
        self.assertEqual(
            meta["probe_sha256"], "cb22babf4f6f2f502af0651aeebc1f4d90d85bb2b7dfab378d3eed8bab7ffd2b"
        )
        self.assertEqual(meta["battle_capacity"], [20, 7])
        self.assertEqual(meta["field_inclusive"], [32, 16, 1311, 463])
        self.assertEqual(meta["predecessor_candidate_sha256"], recipe.previous.PARENT_SHA256)
        self.assertTrue(
            all(row["candidate_stage"] == recipe.STAGE and row["group"] for row in meta["patch_records"])
        )
        for row in (*meta["stage_edits"], *meta["extension_edits"]):
            self.assertTrue(row["stage"] == recipe.STAGE and row["group"])
        view = recipe.pe.inspect_pe(image)
        for index, expected in enumerate(hud.COMMANDS):
            offset = view.file_offset(0x514B78 + index * 53 - view.image_base, 8)
            self.assertEqual(struct.unpack_from("<ii", image, offset), expected)
        for claim in ("promotion_ready", "runtime_verified", "manual_input_proof"):
            self.assertFalse(meta[claim])


if __name__ == "__main__":
    unittest.main()
