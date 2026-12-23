"""Synthetic skirmish launcher checks. Never start a game or inspect a retail install."""

from __future__ import annotations

from contextlib import ExitStack, redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/launcher"))
import bootstrap

bootstrap.ensure_repo_paths()
import core
import large_world as world
import large_world_assets as assets
import run
import settings
from src.world200 import persistence
from tools.test_world200_persistence import synthetic_snapshot


MODE = ["--world-mode", "large200"]


class CommandLine(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.data = dict(settings.defaults(), hd_resolution="1280x720",
                         clash_dir=str(self.root / "game"), candidates_root=str(self.root / "outputs"))
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(settings, "load_settings", return_value=self.data))
        stack.enter_context(patch.object(settings, "settings_dir", return_value=self.root / "profile"))
        self.launch = stack.enter_context(patch.object(core, "launch_game"))
        self.prepare = stack.enter_context(patch.object(world, "prepare"))
        stack.enter_context(patch.object(core, "check_environment", side_effect=AssertionError("retail access")))

    def cli(self, flags):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(io.StringIO()):
            code = run.main(MODE + flags)
        return code, output.getvalue()

    def test_explicit_mode_never_uses_saved_hd_size_or_changes_defaults(self):
        self.assertEqual(run.parse_args(["--dry-run"]).resolution, "1280x720")
        for value in (0, 0xFFFFFFFF):
            args = run.parse_args(MODE + ["--seed", str(value)])
            self.assertEqual((args.stage, args.resolution, args.seed), (world.STAGE, "1920x1080", value))
            self.assertFalse(args.automatic)
            self.assertTrue(args.describe_plan)
        self.assertTrue(run.parse_args([]).automatic)

    def test_mixed_flags_do_not_build_or_launch(self):
        for args in (["--seed", "0"], ["--resume-save", "test.chdsav"],
                     MODE + ["--profile", "framed"], MODE + ["--resolution", "1280x720"],
                     MODE + ["--stage", "classic"], MODE + ["--hd-repairs"], MODE + ["--battle-hd"],
                     MODE + ["--map-size", "200", "200", "--prepare"], MODE + ["--map-size", "200", "199"],
                     MODE + ["--seed", "1", "--resume-save", "test.chdsav"], MODE + ["--yes-launch"],
                     MODE + ["--launch", "--yes-launch", "--dry-run"], MODE + ["--package-selftest", "x"],
                     MODE + ["--gui-selftest"], MODE + ["--prepare", "--launch", "--yes-launch"]):
            with self.subTest(args=args), self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                run.main(args)
        for value in ("-1", "+2", "0xFF", "4294967296", "5.2", "", "2" * 10000, "１"):
            with self.assertRaises(ValueError):
                world.parse_seed(value)
        self.assertEqual(self.cli(["--launch"])[0], 2)
        self.assertEqual(self.cli(["--scaling", "stretch"])[0], 1)
        self.prepare.assert_not_called()
        self.launch.assert_not_called()

    def test_description_is_read_only_and_reports_native_geometry(self):
        with patch.object(world.secrets, "randbits", return_value=42):
            code, raw = self.cli(["--describe-plan", "--map-size", "200", "200", "--client-size", "1920", "1080"])
        self.assertEqual(code, 0)
        data = json.loads(raw)
        self.assertEqual(data["plan"]["seed"], 42)
        self.assertEqual(data["world_plan"]["max_scroll"], [171, 184])
        self.assertEqual(data["world_plan"]["full_tiles"], [29, 16])
        self.assertEqual(data["presentation_plan"]["content_rectangle"], [0, 0, 1920, 1080])
        self.assertTrue(data["source_preflight"]["passed"])
        self.assertFalse(data["game_runtime_executed"])
        self.assertEqual(list(self.root.iterdir()), [])
        self.prepare.assert_not_called()
        self.launch.assert_not_called()

    def test_dry_run_and_prepare_never_start_game(self):
        with patch.object(world, "inspect", return_value={"resource_count": 130}):
            code, raw = self.cli(["--dry-run", "--seed", "13"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(raw)["resource_count"], 130)
        self.prepare.assert_not_called()
        session = self.prepare.return_value
        session.plan.to_dict.return_value = {"candidate_dir": str(self.root / "private")}
        session.candidate_sha256, session.staged_slots = "1" * 64, ()
        code, raw = self.cli(["--prepare", "--seed", "13"])
        self.assertTrue(json.loads(raw)["prepared"])
        self.assertEqual(code, 0)
        self.assertEqual(self.prepare.call_args.args[0].seed, 13)
        self.launch.assert_not_called()
        session.collect.assert_not_called()

    def test_resume_rejects_retail_or_malformed_saves_before_build(self):
        for name in ("3.sav", "4.chdsav"):
            file = self.root / name
            file.write_bytes(b"invalid")
            self.assertEqual(self.cli(["--resume-save", str(file), "--prepare"])[0], 1)
            self.assertEqual(file.read_bytes(), b"invalid")
        self.prepare.assert_not_called()
        self.launch.assert_not_called()

    def test_double_flag_waits_for_exit_before_collecting_even_on_nonzero_exit(self):
        item = synthetic_snapshot()
        file = self.root / "turn.chdsav"
        persistence.save_atomic(file, item)
        sequence = []
        session = self.prepare.return_value
        self.launch.return_value.wait.side_effect = lambda: sequence.append("exit") or 23
        session.collect.side_effect = lambda: sequence.append("collect") or (file,)
        code, output = self.cli(["--resume-save", str(file), "--launch", "--yes-launch"])
        self.assertEqual((code, sequence), (23, ["exit", "collect"]))
        self.assertIn(str(file), output)
        self.launch.assert_called_once_with(session.plan, confirmed=True)
        request = self.prepare.call_args.args[0]
        self.assertEqual(request.snapshot.seed, item.seed)
        self.assertEqual(request.seed, item.seed)
        self.assertEqual(request.describe()["resume_slot"], 10)


class PrivateResources(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.game, self.pool, self.run = [self.root / name for name in ("game", "pool", "run")]
        self.archive = assets.ARCHIVES[0]
        for name in (self.archive, "CLASH.CFG", "save/0.sav", "unlisted.dll", "GFX/CACHE/unlisted.dll",
                     "GFX/CACHE/0571e64b.s32", "ddraw.dll"):
            file = self.game / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(name.encode())
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(assets, "ARCHIVES", (self.archive,)))
        stack.enter_context(patch.object(assets, "PRIVATE", ("CLASH.CFG",)))
        self.rows = assets.inventory(self.game, "ddraw.dll")

    def test_runtime_ignores_retail_save_and_unlisted_files_and_preserves_originals(self):
        self.assertEqual(len(self.rows), 4)
        self.assertEqual(assets.required(self.rows, self.pool, self.game), sum(row.size for row in self.rows))
        assets.deploy(self.rows, self.pool, self.game, self.run)
        second = self.root / "second"
        assets.deploy(self.rows, self.pool, self.game, second)
        self.assertFalse((self.run / self.archive).samefile(self.game / self.archive))
        self.assertFalse((self.run / self.archive).stat().st_mode & stat.S_IWRITE)
        self.assertEqual(assets.required(self.rows, self.pool, self.game), sum(row.size for row in self.rows[1:]))
        self.assertFalse((self.run / "CLASH.CFG").samefile(second / "CLASH.CFG"))
        (self.run / "CLASH.CFG").write_bytes(b"changed")
        self.assertEqual((self.game / "CLASH.CFG").read_bytes(), b"CLASH.CFG")
        self.assertEqual((second / "CLASH.CFG").read_bytes(), b"CLASH.CFG")
        self.assertEqual(list((self.run / "save").iterdir()), [])
        self.assertFalse(list(self.run.rglob("unlisted.dll")))

    def test_hardlink_to_retail_is_never_reused(self):
        cached = self.rows[0].pool_file(self.pool)
        cached.parent.mkdir(parents=True)
        try:
            cached.hardlink_to(self.game / self.archive)
        except PermissionError as exc:
            self.skipTest(f"Hard link creation denied for temporary fixtures: {exc}")
        with self.assertRaises(ValueError):
            assets.required(self.rows, self.pool, self.game)

    def test_alias_or_corrupt_cache_is_never_reused_or_overwritten(self):
        cached = self.rows[0].pool_file(self.pool)
        cached.parent.mkdir(parents=True)
        cached.write_bytes(b"wrong")
        cached.chmod(stat.S_IREAD)
        with self.assertRaises(ValueError):
            assets.required(self.rows, self.pool, self.game)
        self.assertEqual(cached.read_bytes(), b"wrong")
        cached.chmod(stat.S_IREAD | stat.S_IWRITE)
        cached.write_bytes((self.game / self.archive).read_bytes())
        cached.chmod(stat.S_IREAD)
        with self.assertRaises(ValueError):
            assets.required(self.rows, self.pool, self.pool / self.rows[0].sha256)

    def test_changed_resource_stops_deployment(self):
        (self.game / "CLASH.CFG").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "changed"):
            assets.deploy(self.rows, self.pool, self.game, self.run)

    def test_session_runs_in_private_directory_only_after_confirmation(self):
        self.run.mkdir()
        (self.run / "game.exe").write_bytes(b"synthetic")
        (self.run / "ddraw.dll").write_bytes(b"synthetic")
        plan = world.SkirmishPlan(world.STAGE, world.RESOLUTION, "integer", self.game, self.root,
            self.run, self.run / "game.exe", self.game / "ddraw.dll", self.run / "ddraw.dll",
            self.run / "dxcfg.ini", self.run / "world200.json", self.game / "clash95.exe", "1" * 64, "completehd")
        popen = Mock()
        with self.assertRaises(PermissionError):
            core.launch_game(plan, confirmed=False, popen=popen)
        popen.assert_not_called()
        from launcher_gog_fixture import installation
        with self.assertRaisesRegex(core.LauncherError, "GOG"):
            core.launch_game(plan, confirmed=True, popen=popen)
        popen.assert_not_called()
        (self.game / "clash95.exe").write_bytes(b"synthetic original")
        with installation(self.game, b"synthetic original"):
            core.launch_game(plan, confirmed=True, popen=popen)
        popen.assert_called_once_with([str(plan.candidate_exe)], cwd=str(self.run))

    def test_untrusted_parent_cache_never_launches_or_rebuilds(self):
        r = world.request(clash_dir=self.game, candidates_root=self.root, scaling_mode="integer", seed=0)
        folder = r.output / "parents" / world.candidate.PARENT_SHA256
        folder.mkdir(parents=True)
        cached = folder / "completehd.bin"
        cached.write_bytes(b"\0" * 2_093_056)
        with patch.object(world.publication, "checked_directory", side_effect=lambda p: p), \
                patch.object(world.candidate, "authenticate_original"), \
                patch.object(world.candidate.parent, "build_candidate") as build:
            with self.assertRaisesRegex(ValueError, "failed verification"):
                world._parent(r, b"synthetic", lambda _: None)
            build.assert_not_called()


if __name__ == "__main__":
    unittest.main()
