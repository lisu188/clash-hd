"""Source-only checks for the 1080p AI redraw guards and scratch memory."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_cursor as previous
from src.patcher import battle_hd_complete_ai_present as batch


class AiPresentationRecipe(unittest.TestCase):
    def test_isolated_successor(self):
        self.assertEqual(batch.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(batch.STAGE, previous.STAGE.removesuffix("-validation") + "-aipresent-validation")
        self.assertEqual(batch.REVISION, "complete_hd_tactical_ai_present_1080_v1")
        with patch.object(previous, "build_candidate") as build:
            with self.assertRaises(ValueError):
                batch.build_candidate(b"unknown", "1920x1080")
            build.assert_not_called()
        with self.assertRaises(ValueError):
            batch._install(bytes(2093056))
        with patch.object(batch, "source_hashes", return_value={}):
            with patch.object(batch.pe, "_identity"), self.assertRaisesRegex(ValueError, "authenticated cursor"):
                batch.issue(b"", b"", {}, "")

    def test_disjoint_and_guarded(self):
        seen = set()
        end = 0
        edits = batch.coordinate_edits()
        self.assertEqual(len(edits), 3)
        for va, old, new, purpose in sorted(edits):
            self.assertTrue(purpose)
            self.assertGreaterEqual(va, end, purpose)
            self.assertEqual(len(old), len(new), purpose)
            self.assertNotEqual(old, new, purpose)
            end = va + len(old)
            if va >= 0x62F700 and va < 0x632000:
                self.assertEqual(old, bytes(len(old)), purpose)
            seen.add(va)
        self.assertEqual(seen, {0x40AEA6, 0x563B83, 0x631400})

    def test_reserved_scratch_and_probe(self):
        state = SimpleNamespace(name=b".hdstate", rva=0x196000, virtual_size=4096,
                                characteristics=0xC0000040)
        view = SimpleNamespace(headers_size=0x400, image_base=0x400000, sections=[state],
                               file_offset=lambda rva, size: rva - state.rva)
        image = bytes(4096)
        self.assertEqual(batch._scratch(view, image, set()), 0xF00)
        bounds = {"probe_contract": {"checked_ranges": []}}
        self.assertEqual(batch._probe_reads(view, bounds, []).splitlines(),
                         [f"dwo({va:08x})" for va in range(0x596F00, 0x596F40, 4)])
        for address in (0x196EFD, 0x196F00, 0x196F3F):
            with self.assertRaises(ValueError):
                batch._scratch(view, image, {address})
        with self.assertRaises(ValueError):
            batch._scratch(view, image[:0xF3F] + b"\x01" + image[0xF40:], set())
        for field, value in (("virtual_size", 0xF3F), ("name", b".other"),
                             ("characteristics", 0xE0000040), ("characteristics", 0x40000040)):
            with patch.object(state, field, value), self.assertRaises(ValueError):
                batch._scratch(view, image, set())


if __name__ == "__main__":
    unittest.main()
