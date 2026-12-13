"""External generated-input publication, without a candidate or native save."""
from __future__ import annotations

from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
from src.world200.generator import generate_world
import world200_scenario as command


class ScenarioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = command.scenario_files(generate_world(13))

    def test_manifest_binds_generated_inputs_and_retains_runtime_limits(self):
        report = json.loads(self.files["scenario.json"])
        self.assertEqual(report["seed"], 13)
        self.assertEqual(report["schema"], "clash95_world200_scenario_v2")
        self.assertEqual(report["generator_revision"], "world200_generator_v2")
        self.assertEqual(report["coordinate_order"], "row,column")
        self.assertEqual(report["public_axes"], {"row": "y", "column": "x"})
        self.assertEqual(report["public_layer_order"], "row-major")
        self.assertEqual(report["native_map_order"], "x-major")
        self.assertEqual(report["native_map_stride_cells"], 200)
        self.assertEqual(report["native_fac_coordinate_order"], "x,y")
        self.assertEqual((len(report["armies"]), len(report["buildings"])), (8, 2))
        for name, receipt in report["files"].items():
            self.assertEqual(receipt, {"bytes": len(self.files[name]),
                                      "sha256": hashlib.sha256(self.files[name]).hexdigest()})
        self.assertFalse(report["native_candidate_available"])
        self.assertFalse(report["validation"]["native_playable"])

    def test_manifest_entities_map_artwork_and_fac_agree_on_screen_axes(self):
        report = json.loads(self.files["scenario.json"])
        raw_map = self.files["world.map"]
        fact_lines = self.files["scenario.fac"].decode("ascii").splitlines()
        row, column = next(site for site in report["castle_sites"]
                           if site[0] != site[1] and [site[1], site[0]] not in report["castle_sites"])
        # The manifest keeps screen rows/columns, the native file's first
        # stride is horizontal X, and the native FAC also puts X first.
        offset = 400 * column + 2 * row
        anchor = struct.unpack_from("<H", raw_map, offset)[0]
        self.assertIn(anchor, (707, 711))
        self.assertEqual(struct.unpack_from("<H", raw_map, offset + 400)[0], anchor + 1)
        self.assertEqual(struct.unpack_from("<H", raw_map, offset + 2)[0], anchor + 2)
        self.assertIn(f"(zamek_place {column} {row})", fact_lines)
        self.assertNotIn(f"(zamek_place {row} {column})", fact_lines)
        castle, cavalry = report["buildings"][0], report["armies"][0]
        self.assertEqual((cavalry["column"], cavalry["row"]),
                         (castle["column"], castle["row"] + 2))

    def test_fresh_output_and_existing_inputs_are_preserved(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "scenario"
            command.write_scenario(output, self.files)
            self.assertEqual({p.name: p.read_bytes() for p in output.iterdir()}, self.files)
            with self.assertRaises(FileExistsError):
                command.write_scenario(output, self.files)
            self.assertEqual({p.name: p.read_bytes() for p in output.iterdir()}, self.files)

    def test_partial_write_is_removed_without_touching_sibling(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            retained = root / "retained.txt"
            retained.write_text("retain", encoding="utf-8")
            output = root / "scenario"
            with patch.object(command.os, "fsync", side_effect=OSError("synthetic interruption")):
                with self.assertRaises(OSError):
                    command.write_scenario(output, self.files)
            self.assertFalse(output.exists())
            self.assertEqual(retained.read_text(encoding="utf-8"), "retain")

    def test_repo_output_and_low_disk_are_rejected_before_creation(self):
        with self.assertRaises(ValueError):
            command.write_scenario(ROOT / "world200-unwanted-output", self.files)
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "scenario"
            usage = shutil._ntuple_diskusage(10000000, 9100000, 900000)
            with patch.object(command.shutil, "disk_usage", return_value=usage):
                with self.assertRaises(ValueError):
                    command.write_scenario(output, self.files)
            self.assertFalse(output.exists())

    def test_inspection_does_not_create_output(self):
        with patch.object(command, "write_scenario", side_effect=AssertionError("unexpected write")):
            stream = io.StringIO()
            with redirect_stdout(stream):
                self.assertEqual(command.main(["--seed", "13"]), 0)
            report = json.loads(stream.getvalue())
        self.assertFalse(report["game_runtime_executed"])
        self.assertNotIn("output_directory", report)


if __name__ == "__main__":
    unittest.main()
