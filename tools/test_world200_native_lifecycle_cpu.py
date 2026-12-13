#!/usr/bin/env python3
"""Source-only rejection checks for the opt-in original reset CPU fixture."""

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import world200_native_lifecycle_cpu as tool


class NativeLifecycleCPURejectionTests(unittest.TestCase):
    def test_unknown_executable_is_rejected_before_cpu_tooling(self):
        with patch.object(tool, "_tools") as tooling:
            with self.assertRaisesRegex(tool.FixtureError, "exact supported original SHA-256"):
                tool.run_original(b"MZ" + bytes(1022))
            tooling.assert_not_called()

    def test_mutable_or_nonbyte_input_is_rejected_before_cpu_tooling(self):
        with patch.object(tool, "_tools") as tooling:
            for value in (bytearray(b"MZ"), memoryview(b"MZ"), "MZ", None):
                with self.subTest(type=type(value).__name__):
                    with self.assertRaisesRegex(tool.FixtureError, "exact supported original SHA-256"):
                        tool.run_original(value)
            tooling.assert_not_called()

    def test_missing_cpu_dependencies_explain_pinned_requirements(self):
        with patch.dict(sys.modules, {"capstone": None, "unicorn": None}):
            with self.assertRaisesRegex(tool.FixtureError, "capstone==5.0.6 and unicorn==2.1.4"):
                tool._tools()

    def test_missing_original_reports_failure_and_creates_no_files(self):
        with tempfile.TemporaryDirectory() as directory:
            output = io.StringIO()
            with patch.object(tool, "_tools") as tooling, contextlib.redirect_stdout(output):
                status = tool.main(["--original", str(Path(directory) / "absent.exe")])
            report = json.loads(output.getvalue())
            self.assertEqual(status, 2)
            self.assertEqual(report["schema"], tool.SCHEMA)
            self.assertEqual(report["status"], "failed")
            self.assertIs(report["original_opcode_cpu_verified"], False)
            self.assertIn("FileNotFoundError", report["error"])
            self.assertEqual(list(Path(directory).iterdir()), [])
            tooling.assert_not_called()


if __name__ == "__main__":
    unittest.main()
