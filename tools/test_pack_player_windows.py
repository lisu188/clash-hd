"""Synthetic tests for the Windows player archive. No network, games or process creation."""
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import call, patch
from urllib.error import HTTPError, URLError
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pack_player_windows as player


class PlayerZip(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.exe = self.root / player.APP
        self.raw = b"MZsynthetic"
        self.exe.write_bytes(self.raw)
        self.sha = player.digest(self.raw)
        self.out = self.root / player.ARCHIVE
        self.revision = "a" * 40
        self.version = "1.0.0-rc.1"
        self.terms = {key: key.encode() for key in ("ClashHD", "Python", "Tcl", "Tk", "PyInstaller", *player.NOTICES)}

    def test_only_the_tested_launcher_start_guide_and_notices_are_included(self):
        (self.root / "unrelated.dat").write_bytes(b"excluded")
        args = (self.raw, self.version, self.revision)
        first = player.archive(*args, self.terms)
        self.assertEqual(first, player.archive(*args, dict(reversed(self.terms.items()))))
        with zipfile.ZipFile(io.BytesIO(first)) as z:
            self.assertEqual(z.comment, self.revision.encode())
            self.assertEqual(z.namelist(), [player.APP, "START HERE.txt"] +
                             [f"Licenses/{name}.txt" for name in sorted(self.terms)])
            self.assertEqual(z.read(player.APP), self.raw)
            start = z.read("START HERE.txt").decode()
            for word in ("GOG", self.version, self.revision, player.APP, "1920 x 1080", "Play", "clash95.exe",
                         "Choose game folder", "DATA", "Settings", "Back to menu"):
                self.assertIn(word, start)
            for name, data in self.terms.items():
                self.assertEqual(z.read(f"Licenses/{name}.txt"), data)

    def test_fail_closed_on_wrong_executable_hash_and_existing_destination(self):
        self.assertEqual(player.validate_inputs(self.exe, self.sha, self.out), self.raw)
        with self.assertRaises(ValueError):
            player.validate_inputs(self.exe, "b" * 64, self.out)
        for f in (self.root / "game.exe", player.ROOT / player.APP):
            with self.assertRaises(ValueError):
                player.validate_inputs(f, self.sha, self.out)
        for f in (self.root / "backup.zip", player.ROOT / player.ARCHIVE):
            with self.assertRaises(ValueError):
                player.validate_inputs(self.exe, self.sha, f)
        self.exe.write_bytes(b"other")
        with self.assertRaises(ValueError):
            player.validate_inputs(self.exe, player.digest(b"other"), self.out)
        self.exe.write_bytes(self.raw)
        self.out.write_bytes(b"keep")
        with self.assertRaises(ValueError):
            player.validate_inputs(self.exe, self.sha, self.out)
        self.assertEqual(self.out.read_bytes(), b"keep")

    @patch("pack_player_windows.time.sleep")
    @patch("pack_player_windows.urllib.request.urlopen")
    def test_notice_retries_only_temporary_errors_and_uses_same_url(self, get, pause):
        path = "pinned/version/LICENSE"
        url = "https://raw.githubusercontent.com/" + path
        failure = HTTPError(url, 503, "busy", {}, io.BytesIO())
        get.side_effect = [failure, URLError(TimeoutError()), io.BytesIO(b"license")]
        self.assertEqual(player.read_notice("Test", path, player.digest(b"license")), b"license")
        self.assertTrue(failure.closed)
        self.assertEqual(get.call_args_list, [call(url, timeout=30)] * 3)
        self.assertEqual(pause.call_args_list, [call(1), call(2)])

    @patch("pack_player_windows.time.sleep")
    @patch("pack_player_windows.urllib.request.urlopen")
    def test_notice_exhaustion_and_permanent_failures_stop_packaging(self, get, pause):
        for error, attempts in ((ConnectionResetError(), 3), (HTTPError("url", 404, "", {}, None), 1),
                                (URLError("invalid certificate"), 1)):
            with self.subTest(error=error):
                get.reset_mock()
                pause.reset_mock()
                get.side_effect = error
                with self.assertRaises(type(error)):
                    player.read_notice("Test", "pinned", player.digest(b"license"))
                self.assertEqual(get.call_count, attempts)
                self.assertEqual(pause.call_count, attempts - 1)

    @patch("pack_player_windows.time.sleep")
    @patch("pack_player_windows.urllib.request.urlopen")
    def test_notice_never_retries_or_accepts_invalid_content(self, get, pause):
        for data, expected in ((b"different", b"license"), (b"x" * 65537, b"x" * 65537)):
            get.reset_mock()
            get.return_value = io.BytesIO(data)
            with self.assertRaisesRegex(ValueError, "Unexpected license text"):
                player.read_notice("Test", "pinned", player.digest(expected))
            get.assert_called_once()
            pause.assert_not_called()

    def test_reject_invalid_versions_or_notices(self):
        for version, revision, terms in (
            ("1.0 /", self.revision, self.terms), (self.version, "main", self.terms),
            (self.version, self.revision, {}), (self.version, self.revision, dict(self.terms, Tcl=b"")),
            (self.version, self.revision, dict(self.terms, Python=b"binary\0")),
            (self.version, self.revision, {**self.terms, "../other.exe": b"other"}),
        ):
            with self.subTest(version=version, revision=revision), self.assertRaises(ValueError):
                player.archive(self.raw, version, revision, terms)

    def test_exact_source_inventory_native_library_and_python_module_boundaries(self):
        record = "src/launcher/core.py"
        inventory = json.dumps({"files": {record: player.digest(b"source")}}).encode()
        library = io.BytesIO()
        with zipfile.ZipFile(library, "w") as z:
            z.writestr("encodings/__init__.pyc", b"fixture")
        data = {"inventory": inventory, record: b"source", "python314.dll": b"python",
                "_tkinter.pyd": b"tk", "base_library.zip": library.getvalue()}
        for name in ("python314.dll", "_tkinter.pyd"):
            (self.root / name).write_bytes(data[name])
        modules = {"src.launcher.core": (), "tkinter": ()}
        toc = {name: ("b",) for name in data}
        toc.update({"run": ("s",), "PYZ.pyz": ("z",)})
        bundle = SimpleNamespace(toc=toc, extract=data.__getitem__,
                                 open_embedded_archive=lambda name: SimpleNamespace(toc=modules))

        def verify():
            player.verify_bundle(bundle, self.root, inventory, "inventory")

        verify()
        for name in ("ddraw.dll", "dinput.dll", "other.exe", "game.res", "extra.py", "SAVE.DAT",
                     "src\\launcher\\core.py", "SRC/Launcher/Core.py"):
            with self.subTest(name=name), patch.dict(toc, {name: ("b",)}), patch.dict(data, {name: b"other"}):
                with self.assertRaises(ValueError):
                    verify()
        for name in ("inventory", record, "python314.dll", "_tkinter.pyd"):
            with self.subTest(name=name), patch.dict(data, {name: b"changed"}), self.assertRaises(ValueError):
                verify()
        for name in ("PIL", "numpy", "test_probe", "src.unreviewed"):
            with self.subTest(module=name), patch.dict(modules, {name: ()}), self.assertRaises(ValueError):
                verify()
        del toc["run"]
        with self.assertRaises(ValueError):
            verify()


if __name__ == "__main__":
    unittest.main()
