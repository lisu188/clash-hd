"""Source-only checks for the 1080p overlay recipe and its data reads."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_army as army
from src.patcher import battle_hd_complete_polish as polish


class OverlayRecipe(unittest.TestCase):
    def test_isolated_successor(self):
        self.assertEqual(polish.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(polish.STAGE, army.STAGE.removesuffix("-validation") + "-polish-validation")
        self.assertEqual(polish.REVISION, "complete_hd_tactical_polish_1080_v1")
        with patch.object(army, "build_candidate") as build:
            with self.assertRaises(ValueError):
                polish.build_candidate(b"unknown", "1920x1080")
            build.assert_not_called()
        with self.assertRaises(ValueError):
            polish._install(bytes(2093056))
        with patch.object(polish, "source_hashes", return_value={}):
            with patch.object(polish.pe, "_identity"), self.assertRaisesRegex(ValueError, "authenticated army"):
                polish.issue(b"", b"", {}, "")

    def test_disjoint_and_guarded(self):
        seen = set()
        end = 0
        edits = polish.coordinate_edits()
        self.assertEqual(len(edits), 190)
        for va, old, new, purpose in sorted(edits):
            self.assertTrue(purpose)
            self.assertGreaterEqual(va, end, purpose)
            self.assertEqual(len(old), len(new), purpose)
            self.assertNotEqual(old, new, purpose)
            end = va + len(old)
            if va >= 0x62F700 and va < 0x632000:
                self.assertEqual(old, bytes(len(old)), purpose)
            seen.add(va)
        self.assertTrue({0x4469F6, 0x62DDA7, 0x518600, 0x519410, 0x63244B}.issubset(seen))

    def test_inherit_and_extend_data_guards(self):
        ancestry = {"probe_contract": {"checked_ranges": [{"rva": 0x110000, "bytes": 2}]}}
        view = SimpleNamespace(headers_size=0x400, image_base=0x400000, sections=[
            SimpleNamespace(rva=0x220000, raw_size=0x20000, characteristics=0x60000020)])
        edits = [SimpleNamespace(rva=0x110035, new=bytes(7)), SimpleNamespace(rva=0x230400, new=bytes(64))]
        self.assertEqual(polish._probe_reads(view, ancestry, edits).splitlines(),
                         ["wo(00510000)", "dwo(00510035)", "wo(00510039)", "by(0051003b)"])
        self.assertEqual(len(ancestry["probe_contract"]["checked_ranges"]), 1)


if __name__ == "__main__":
    unittest.main()
