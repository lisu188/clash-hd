#!/usr/bin/env python3
"""Public rejection and synthetic import checks for the opt-in storage fixture."""

import contextlib
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import world200_native_storage_cpu as tool


class NativeStorageAuthenticationTests(unittest.TestCase):
    def test_unknown_original_rejected_before_cpu_dependencies(self):
        with patch.object(tool, "_tools") as tooling:
            with self.assertRaisesRegex(tool.FixtureError, "exact supported original SHA-256"):
                tool.run_original(b"MZ" + bytes(1022))
            tooling.assert_not_called()

    def test_mutable_and_nonbyte_originals_rejected_before_dependencies(self):
        with patch.object(tool, "_tools") as tooling:
            for value in (bytearray(b"MZ"), memoryview(b"MZ"), "MZ", None):
                with self.subTest(type=type(value).__name__):
                    with self.assertRaisesRegex(tool.FixtureError, "exact supported original SHA-256"):
                        tool.run_original(value)
            tooling.assert_not_called()

    def test_missing_dependencies_explain_pinned_versions(self):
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

    def synthetic_imports(self):
        raw = bytearray(0xEB000)
        struct.pack_into("<II", raw, 104, 0x100, 40)
        struct.pack_into("<5I", raw, 0x100, 0x300, 0, 0, 0x200, 0xEA4E8)
        raw[0x200:0x20D] = b"KERNEL32.dll\0"
        names = {rva: symbol for symbol, rva in tool.IMPORTS}
        cursor = 0x500
        for index in range((0xEA5E0 - 0xEA4E8) // 4 + 1):
            slot = 0xEA4E8 + index * 4
            symbol = names.get(slot, "SyntheticUnused")
            encoded = b"\0\0" + symbol.encode("ascii") + b"\0"
            raw[cursor:cursor + len(encoded)] = encoded
            struct.pack_into("<I", raw, 0x300 + index * 4, cursor)
            struct.pack_into("<I", raw, slot, cursor)
            cursor += len(encoded)

        def file_offset(rva, size):
            tool.require(0 <= rva < len(raw) and 0 < size <= len(raw) - rva,
                         "synthetic import range is unmapped")
            return rva

        return raw, SimpleNamespace(optional_offset=0, image_base=0x400000, file_offset=file_offset)

    def test_synthetic_imports_require_exact_dll_symbol_and_iat(self):
        raw, pe = self.synthetic_imports()
        rows = tool._imports(bytes(raw), pe)
        self.assertEqual([(row["symbol"], row["iat_rva"]) for row in rows], list(tool.IMPORTS))
        self.assertTrue(all(row["dll"] == "KERNEL32.dll" for row in rows))
        for mutation in ("dll", "symbol", "iat", "lookup"):
            with self.subTest(mutation=mutation):
                changed = bytearray(raw)
                if mutation == "dll":
                    changed[0x200] = ord("X")
                elif mutation == "symbol":
                    pointer, = struct.unpack_from("<I", changed, 0xEA5DC)
                    changed[pointer + 2] = ord("X")
                elif mutation == "iat":
                    struct.pack_into("<I", changed, 0x100 + 16, 0xEA4EC)
                else:
                    struct.pack_into("<I", changed, 0xEA5DC, 0)
                with self.assertRaises(tool.FixtureError):
                    tool._imports(bytes(changed), pe)

    def test_synthetic_imports_reject_missing_terminator(self):
        raw, pe = self.synthetic_imports()
        struct.pack_into("<II", raw, 104, 0x100, 20)
        with self.assertRaisesRegex(tool.FixtureError, "unterminated original import directory"):
            tool._imports(bytes(raw), pe)


if __name__ == "__main__":
    unittest.main()
