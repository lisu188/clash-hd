"""Portable Autoscout object and regeneration checks. No compiler or game required."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import compile_autoscout as compiler


TEXT, DEBUG, FIXUPS, SYMBOLS = 100, 112, 116, 136
LINKED = bytes.fromhex("c3 e8 faffffff c3 e9 f5ffffff")


def fixture() -> bytes:
    """Two public functions, one static helper and one auxiliary section record."""
    header = struct.pack("<HHIIIHH", 0x14C, 2, 123, SYMBOLS, 5, 0, 0)
    text = struct.pack("<8sIIIIIIHHI", b".text$mn", 0, 0, 12, TEXT, FIXUPS, 0, 2, 0, 0x60100020)
    debug = struct.pack("<8sIIIIIIHHI", b".debug$F", 0, 0, 4, DEBUG, 0, 0, 0, 0, 0x42100040)
    code = bytes.fromhex("c3 e8 00000000 c3 e9 00000000")
    fixups = struct.pack("<IIHIIH", 2, 2, 0x14, 8, 4, 0x14)
    symbols = (struct.pack("<8sIhHBB", b".text$mn", 0, 1, 0, 3, 1) + bytes(18)
               + struct.pack("<8sIhHBB", b"_helper", 0, 1, 0x20, 3, 0)
               + struct.pack("<8sIhHBB", b"_z", 7, 1, 0x20, 2, 0)
               + struct.pack("<8sIhHBB", struct.pack("<II", 0, 4), 1, 1, 0x20, 2, 0))
    strings = b"_dispatch\0"
    return (header + text + debug + code + b"omit" + fixups + symbols
            + struct.pack("<I", len(strings) + 4) + strings)


def changed(offset, fmt, value):
    data = bytearray(fixture())
    struct.pack_into("<" + fmt, data, offset, value)
    return bytes(data)


class ObjectTests(unittest.TestCase):
    def test_internal_calls_and_names(self):
        code, entries = compiler.parse_coff(fixture())
        self.assertEqual(LINKED, code)
        self.assertEqual(list(entries.items()), [("dispatch", 1), ("z", 7)])
        self.assertEqual(compiler.parse_coff(changed(4, "I", 0)), (code, entries))
        # A nonzero addend is relative to the symbol, before the next-IP adjustment.
        self.assertEqual(compiler.parse_coff(changed(TEXT + 2, "i", 1))[0][2:6], b"\xfb\xff\xff\xff")

    def test_reject_all_truncations_and_trailing_data(self):
        obj = fixture()
        for size in range(len(obj)):
            with self.subTest(size=size), self.assertRaises(ValueError):
                compiler.parse_coff(obj[:size])
        with self.assertRaises(ValueError):
            compiler.parse_coff(obj + b"\0")

    def reject(self, cases):
        for offset, fmt, value in cases:
            with self.subTest(offset=offset, value=value), self.assertRaises(ValueError):
                compiler.parse_coff(changed(offset, fmt, value))

    def test_reject_non_x86_headers_hidden_data_overlaps_and_bad_extents(self):
        self.reject([
            (0, "H", 0x8664), (2, "H", 0), (8, "I", 5), (12, "I", 0xFFFFFFFF),
            (16, "H", 224), (18, "H", 2), (20, "8s", b".data"), (60, "8s", b".rdata"),
            (60, "8s", b".bss"), (60, "8s", b".text"), (20 + 20, "I", TEXT - 1),
            (20 + 16, "I", 0xFFFFFFFF), (60 + 20, "I", TEXT), (20 + 24, "I", SYMBOLS - 1),
            (20 + 32, "H", 65535), (20 + 36, "I", 0xE0100020), (60 + 36, "I", 0x60100020),
        ])

    def test_reject_imports_auxiliary_symbols_and_invalid_c_names(self):
        helper, short, long = SYMBOLS + 36, SYMBOLS + 54, SYMBOLS + 72
        self.reject([
            (helper + 12, "h", 0), (helper + 12, "h", 3), (long + 12, "h", 2),
            (short + 14, "H", 0), (short + 16, "B", 105), (long + 17, "B", 1),
            (short, "8s", b"_z@4"), (short, "8s", b"noncdecl"), (short, "8s", b"_1"),
            (short + 8, "I", 12), (long, "8s", b"_z"), (long + 4, "I", 2),
            (long + 4, "I", 0xFFFFFFFE), (-1, "B", 33), (long + 18, "I", 200),
        ])

    def test_reject_bad_relative_targets_and_absolute_relocations(self):
        self.reject([
            (FIXUPS + 8, "H", 6), (FIXUPS + 4, "I", 0), (FIXUPS + 4, "I", 1),
            (FIXUPS + 4, "I", 5), (FIXUPS + 10, "I", 4), (FIXUPS + 10, "I", 9),
            (TEXT + 2, "i", -1), (TEXT + 8, "i", 11),
        ])


class RegenerationTests(unittest.TestCase):
    def test_stable_ascii_source_and_flags(self):
        with tempfile.TemporaryDirectory() as work:
            exe = Path(work).resolve() / "cl.exe"
            source = b"int dispatch(void) { return 0; }\n"

            def compile_fixture(command, *, cwd, env, check, timeout):
                self.assertEqual(command[0], str(exe))
                self.assertTrue({"/O1", "/GS-", "/Zl", "/Gy-", "/Gd", "/W4", "/WX",
                                 "/arch:IA32", "/c", "/X", "/TC"}.issubset(command))
                self.assertFalse({"CL", "_CL_", "INCLUDE"} & env.keys())
                self.assertTrue(check and timeout > 0)
                self.assertEqual((cwd / "autoscout.c").read_bytes(), source)
                (cwd / "autoscout.obj").write_bytes(fixture())

            with mock.patch.object(Path, "is_file", return_value=True), \
                    mock.patch.dict(os.environ, {"CL": "/O2", "_CL_": "/GS", "INCLUDE": "ignored"}), \
                    mock.patch.object(compiler.subprocess, "run", side_effect=compile_fixture):
                result = compiler.generate(exe, source)
                self.assertEqual(result, compiler.generate(exe, source.replace(b"\n", b"\r\n")))
            module = result.decode("ascii")
            self.assertIn(f'SOURCE_SHA256 = "{hashlib.sha256(source).hexdigest()}"', module)
            self.assertIn('ENTRIES = {\n    "dispatch": 1,\n    "z": 7,\n}', module)
            self.assertIn(f'TEXT = bytes.fromhex(\n    "{LINKED.hex()}"\n)', module)
            self.assertNotIn("\r", module)

    def test_no_implicit_or_stale_writes(self):
        with tempfile.TemporaryDirectory() as work, mock.patch.object(compiler, "compile_source",
                return_value=fixture()), redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            source, output = Path(work) / "sample.c", Path(work) / "sample.py"
            source.write_bytes(b"int dispatch(void) { return 0; }\n")
            args = ["--source", str(source), "--output", str(output), "--compiler", "cl.exe"]
            for mode in ([], ["--check", "--write"], ["--check"]):
                with self.assertRaises(SystemExit):
                    compiler.main(args + mode)
                self.assertFalse(output.exists())
            self.assertEqual(compiler.main(args + ["--write"]), 0)
            self.assertEqual(compiler.main(args + ["--check"]), 0)
            expected = output.read_bytes()
            source.write_bytes(b"int dispatch(void) { return 1; }\n")
            with self.assertRaises(SystemExit):
                compiler.main(args + ["--check"])
            self.assertEqual(output.read_bytes(), expected)

    def test_explicit_compiler_and_self_contained_input(self):
        with mock.patch.object(compiler.subprocess, "run") as run:
            with self.assertRaises(ValueError):
                compiler.compile_source(Path("cl.exe"), b"")
            with mock.patch.object(Path, "is_file", return_value=True), self.assertRaises(ValueError):
                compiler.compile_source(Path("cl.exe").resolve(), b'#include "outside.h"\n')
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
