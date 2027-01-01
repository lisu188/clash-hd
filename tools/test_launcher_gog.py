"""Exercise the launcher and patcher with synthetic files and no game process."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src/launcher"), str(ROOT), str(ROOT / "tools")]
import core
import patch_clash95_hd as patcher
import run
from launcher_gog_fixture import installation


class GOG(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.game = self.root / "game"
        self.game.mkdir()
        self.raw = b"synthetic executable fixture"
        self.exe = self.game / core.BASE_EXE_NAME
        self.exe.write_bytes(self.raw)
        self.manifest = self.game / core.gog.MANIFEST
        self.out = self.root / "generated"
        self.expected = core.sha256_bytes(self.raw)

    def test_linux_uses_system_wine_only_for_the_verified_launch(self):
        target = self.out / "HD Games" / "Clash.exe"
        with (patch.object(sys, "platform", "linux"),
              patch.object(core.shutil, "which", return_value="/usr/bin/wine") as which,
              patch.object(core, "allow_foreground"),
              patch.object(core.subprocess, "Popen") as start):
            self.assertIs(core._start([str(target), "-n"], cwd=str(self.game)), start.return_value)
            which.assert_called_once_with("wine", path="/usr/local/bin:/usr/bin:/bin")
            start.assert_called_once_with(["/usr/bin/wine", str(target.resolve()), "-n"], cwd=str(self.game))
            which.return_value = None
            with self.assertRaisesRegex(core.LauncherError, "Wine"):
                core._start([str(target)], cwd=str(self.game))
            start.assert_called_once()

    def test_linux_open_folder_passes_one_absolute_argument_or_shows_the_path(self):
        with (patch.object(sys, "platform", "linux"),
              patch.object(core, "_linux_tool", return_value="/usr/bin/xdg-open") as tool,
              patch.object(core.subprocess, "Popen") as start):
            core.open_build_folder(self.out)
            tool.assert_called_once_with("xdg-open")
            start.assert_called_once_with(["/usr/bin/xdg-open", str(self.out)])
            tool.return_value = None
            with self.assertRaisesRegex(core.LauncherError, "file manager") as error:
                core.open_build_folder(self.out)
            self.assertIn(str(self.out), str(error.exception))
            start.assert_called_once()

    def report(self):
        return core.check_environment(self.game, self.out, expected_sha=self.expected, snapshot_rows=[])

    def test_discovery_skips_invalid_locations_and_rechecks_the_files(self):
        missing = self.root / "missing"
        wrapper = self.game / core.WRAPPER_DLL_NAME
        with installation(self.game, self.raw), patch.object(sys, "platform", "win32"), \
                patch.object(core.gog, "_registry_folders", return_value=(missing, self.game)), \
                patch.object(core.gog, "_local_folder", side_effect=lambda path: path == self.game):
            self.assertIsNone(core.gog.find_installation(missing, self.expected))
            wrapper.write_bytes(b"fixture")
            self.assertEqual(core.gog.find_installation(missing, self.expected), self.game)
            self.exe.write_bytes(b"changed")
            self.assertIsNone(core.gog.find_installation(missing, self.expected))
            self.exe.write_bytes(self.raw)
            self.manifest.write_text('{"gameId": "other"}', encoding="utf-8")
            self.assertIsNone(core.gog.find_installation(missing, self.expected))
            self.assertFalse(self.out.exists())

    def test_registry_lookup_reads_only_the_gog_path(self):
        from unittest.mock import MagicMock
        registry = MagicMock(KEY_WOW64_32KEY=512, KEY_WOW64_64KEY=256, KEY_QUERY_VALUE=1, REG_SZ=1)
        registry.QueryValueEx.side_effect = [(str(self.game), 1), ("ignore", 2)]
        with patch.dict(sys.modules, {"winreg": registry}):
            self.assertEqual(list(core.gog._registry_folders()), [self.game])
        self.assertEqual([call.args[1] for call in registry.QueryValueEx.call_args_list], ["path", "path"])
        for call, mode in zip(registry.OpenKey.call_args_list, (513, 257), strict=True):
            self.assertEqual(call.args, (registry.HKEY_LOCAL_MACHINE,
                                        r"SOFTWARE\GOG.com\Games\2056790662", 0, mode))

    def test_discovery_rejects_relative_paths_and_shares_before_file_access(self):
        for folder in (Path("Clash"), Path("//server/share/game")):
            with self.subTest(path=folder), patch.object(Path, "lstat") as probe:
                self.assertFalse(core.gog._local_folder(folder))
                probe.assert_not_called()

    def test_loose_executable_and_wrapper_fail_before_any_prepare(self):
        (self.game / "ddraw.dll").write_bytes(b"fixture")
        status = self.report()
        self.assertTrue(status.base_exe.passed and status.wrapper_dll.passed)
        self.assertFalse(status.gog_installation.passed or status.ready_to_patch)
        for width in ("800x600", "1920x1080"):
            for action in (["--prepare"], ["--launch", "--yes-launch"]):
                errors = io.StringIO()
                with patch.object(core.patch_clash95_hd, "EXPECTED_SHA256", self.expected), \
                        patch.object(run.completehd, "CANDIDATE_ROOT", self.out), \
                        patch.object(core, "launch_game") as launch, \
                        patch.object(run.completehd, "preparation") as prepare, \
                        redirect_stdout(io.StringIO()), redirect_stderr(errors):
                    code = run.main(["--resolution", width, "--clash-dir", str(self.game),
                                     "--candidates-root", str(self.out), *action])
                self.assertEqual(code, 1)
                self.assertIn(core.gog.MANIFEST, errors.getvalue())
                launch.assert_not_called()
                prepare.assert_not_called()
                self.assertFalse(self.out.exists())

    def test_offline_manifest_and_files(self):
        with installation(self.game, self.raw):
            self.assertTrue(self.report().ready_to_patch)
            core.require_installation(self.game)
            # Ignore all commands and unneeded private fields from the info file.
            self.manifest.write_text(json.dumps({"gameId": core.gog.GAME_ID,
                                                 "playTasks": [{"path": "invalid.exe"}],
                                                 "clientId": "private-fixture"}), encoding="utf-8")
            self.assertNotIn("private-fixture", json.dumps(self.report().to_dict()))
            core.require_installation(self.game)
            self.exe.write_bytes(b"unexpected build")
            with self.assertRaisesRegex(core.LauncherError, "SHA-256"):
                core.require_installation(self.game)
            self.exe.write_bytes(self.raw)
            for name in core.gog.REQUIRED:
                archive = self.game / "DATA" / name
                before = archive.read_bytes()
                archive.write_bytes(b"")
                self.assertFalse(self.report().ready_to_patch)
                archive.unlink()
                with self.assertRaisesRegex(core.LauncherError, name):
                    core.require_installation(self.game)
                archive.write_bytes(before)
            (self.game / "DATA/GFX3.RES").write_bytes(b"wrong frame data")
            self.assertFalse(self.report().ready_to_patch)
            self.assertFalse(self.out.exists())

    def test_invalid_or_unrelated_info_rejected(self):
        with installation(self.game, self.raw):
            for value in (b"[]", b"null", b"{}", b"broken", b"\xff", b'{"gameId":true}',
                          b'{"gameId":"different"}', b'{"gameId":"2056790662","rootGameId":"other"}',
                          b" " * (core.gog.MAX_INFO_BYTES + 1)):
                self.manifest.write_bytes(value)
                with self.assertRaises(core.LauncherError):
                    core.require_installation(self.game)
                self.assertFalse(self.report().ready_to_patch)

    def test_root_cli_rejects_an_override_and_a_loose_file(self):
        from src.patcher.complete_hd_candidate import STAGE
        for extra in ([], ["--allow-unknown-sha"], ["--stage", STAGE]):
            args = ["patch_clash95_hd.py", "--input", str(self.exe), "--output", str(self.out), *extra]
            with patch.object(sys, "argv", args), patch.object(patcher, "EXPECTED_SHA256", self.expected), \
                    patch.object(patcher._IMPL, "main") as build, self.assertRaisesRegex(SystemExit, "GOG"):
                patcher.main()
            build.assert_not_called()
            self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
