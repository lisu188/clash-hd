"""Verify the player announcement recipe without game files."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_ai_present as previous
from src.patcher import battle_hd_complete_turn as turn


class TurnRecipe(unittest.TestCase):
    def test_isolated_successor(self):
        self.assertEqual(turn.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(turn.STAGE, previous.STAGE.removesuffix("-validation") + "-turn-validation")
        self.assertEqual(turn.REVISION, "complete_hd_tactical_turn_1080_v1")
        with patch.object(previous, "build_candidate") as build:
            with self.assertRaises(ValueError):
                turn.build_candidate(b"unknown", "1920x1080")
            build.assert_not_called()
        with self.assertRaises(ValueError):
            turn._install(bytes(2093056))
        with patch.object(turn, "source_hashes", return_value={}):
            with patch.object(turn.pe, "_identity"), self.assertRaisesRegex(ValueError, "authenticated AI"):
                turn.issue(b"", b"", {}, "")

    def test_wrong_bytes_overlap_and_loader_operands_rejected(self):
        view = SimpleNamespace(image_base=0x400000, file_offset=lambda rva, size: rva)
        edit = (0x400010, b"abc", b"xyz", "synthetic bytes")
        data = bytes(16) + b"abc" + bytes(8)
        with patch.object(turn.pe, "_identity"), patch.object(turn.pe, "inspect_pe", return_value=view):
            for src, spans, relocations in ((bytes(len(data)), [edit], set()),
                                            (data, [edit, edit], set()),
                                            (data, [edit], {13}),
                                            (data, [edit], {18})):
                with self.subTest(count=len(spans), relocations=relocations), patch.object(
                        turn.pe, "_old_relocations", return_value=(None, relocations)), patch.object(
                        turn, "coordinate_edits", return_value=spans):
                    with self.assertRaisesRegex(ValueError, "preimage"):
                        turn._install(src)


if __name__ == "__main__":
    unittest.main()
