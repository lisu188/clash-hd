"""Standard + XL command line on synthetic saves and a mock game process."""

from __future__ import annotations

from contextlib import ExitStack, redirect_stderr, redirect_stdout
from dataclasses import replace
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/launcher"))
import bootstrap

bootstrap.ensure_repo_paths()
import core
import large_world
import run
import settings
import xl_game as game
from src.launcher import xl_sessions
from src.world200 import live_slots, persistence
from tools.test_launcher_xl_sessions import Fixture, standard
from tools.test_world200_xl_roster import xl_snapshot


MODE = ["--world-mode", "xl"]
PLAY = ["--launch", "--yes-launch"]


class CommandLine(Fixture):
    def setUp(self):
        super().setUp()
        root = self.session.run.parent
        self.output = root / "candidates"
        self.data = dict(settings.defaults(), hd_resolution="1280x720",
                         clash_dir=str(self.session.clash_dir), candidates_root=str(self.output))
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(settings, "load_settings", return_value=self.data))
        self.stack.enter_context(patch.object(settings, "settings_dir", return_value=root / "profile"))
        self.stack.enter_context(patch.object(settings, "save_settings", side_effect=AssertionError("settings")))
        self.launch = self.stack.enter_context(patch.object(core, "launch_game"))
        self.prepare = self.stack.enter_context(patch.object(game, "prepare"))
        self.stack.enter_context(patch.object(large_world, "prepare", side_effect=AssertionError("direct start")))
        self.stack.enter_context(patch.object(core, "check_environment", side_effect=AssertionError("retail access")))
        self.prepared = self.prepare.return_value
        self.prepared.plan.to_dict.return_value = {"candidate_dir": str(self.output)}
        self.prepared.candidate_sha256 = "1" * 64
        self.prepared.staging = xl_sessions.Staging(((0, 3),), ())
        self.prepared.finish.return_value = live_slots.Collection()
        self.launch.return_value.pid = 1234
        self.launch.return_value.wait.return_value = 23

    def cli(self, flags):
        output, error = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(error):
            code = run.main(MODE + flags)
        return code, output.getvalue(), error.getvalue()

    def test_explicit_mode_never_uses_saved_hd_size_or_changes_defaults(self):
        args = run.parse_args(MODE)
        self.assertEqual((args.stage, args.resolution, args.profile), (game.STAGE, "1920x1080", "completehd"))
        self.assertFalse(args.automatic)
        self.assertTrue(args.describe_plan)
        self.assertEqual(run.parse_args(["--dry-run"]).resolution, "1280x720")
        self.assertTrue(run.parse_args([]).automatic)

    def test_mixed_flags_do_not_build_or_launch(self):
        for flags in (["--import-save", "1.dat", "--import-row", "3"],
                      ["--world-mode", "large200", "--import-save", "1.dat", "--import-row", "3"],
                      MODE + ["--import-save", "1.dat"], MODE + ["--import-row", "0"],
                      MODE + ["--import-save", "1.dat", "--import-row", "10"],
                      MODE + ["--import-save", "1.dat", "--import-row", "-1"],
                      MODE + ["--seed", "0"], MODE + ["--resume-save", "test.chdsav"],
                      MODE + ["--profile", "framed"], MODE + ["--resolution", "1280x720"],
                      MODE + ["--stage", "classic"], MODE + ["--retail-fixes"], MODE + ["--autoscout"],
                      MODE + ["--hd-repairs"], MODE + ["--battle-hd"], MODE + ["--list-resolutions"],
                      MODE + ["--map-size", "200", "200", "--prepare"], MODE + ["--map-size", "200", "199"],
                      MODE + ["--yes-launch"], MODE + PLAY + ["--dry-run"], MODE + ["--package-selftest", "x"],
                      MODE + ["--gui-selftest"], MODE + PLAY + ["--prepare"], MODE + PLAY + ["--describe-plan"]):
            with self.subTest(flags=flags), self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                run.main(flags)
        self.assertEqual(self.cli(["--launch"])[0], 2)
        self.assertEqual(self.cli(["--scaling", "stretch"])[0], 1)
        self.prepare.assert_not_called()
        self.launch.assert_not_called()

    def test_only_the_two_complete_launch_flags_can_confirm_a_start(self):
        for mode in ([], ["--world-mode", "large200"], MODE):
            for flags in (["--laun", "--yes-launch"], ["--launch", "--yes-laun"], ["--laun", "--yes"]):
                with self.subTest(mode=mode, flags=flags), self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                    run.parse_args(mode + flags)
        self.launch.assert_not_called()

    def test_inspection_is_read_only_and_reports_actual_xl_source_inventory(self):
        code, raw, error = self.cli(["--describe-plan", "--map-size", "200", "200", "--client-size", "1920", "1080"])
        self.assertEqual(code, 0, error + raw)
        data = json.loads(raw)
        self.assertEqual(data["plan"]["stage"], game.STAGE)
        self.assertEqual(data["xl_world_plan"]["max_scroll"], [171, 184])
        self.assertEqual(data["xl_world_plan"]["full_tiles"], [29, 16])
        self.assertEqual(data["presentation_plan"]["content_rectangle"], [0, 0, 1920, 1080])
        self.assertTrue(data["source_preflight"]["passed"])
        self.assertEqual(data["source_preflight"]["candidate_sha256"], game._recipe().CANDIDATE_SHA256)
        self.assertFalse(data["game_runtime_executed"])
        self.assertFalse(self.output.exists())
        self.prepare.assert_not_called()
        self.launch.assert_not_called()

    def test_dry_run_and_prepare_never_start_game_or_collect_from_this_session(self):
        with patch.object(game, "inspect", return_value={"environment": {"ok": True}}):
            code, raw, _ = self.cli(["--dry-run"])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(raw)["environment"]["ok"])
        self.prepare.assert_not_called()
        code, raw, _ = self.cli(["--prepare"])
        self.assertEqual(code, 0)
        data = json.loads(raw)
        self.assertTrue(data["prepared"])
        self.assertFalse(data["game_runtime_executed"])
        self.assertEqual(data["staged_slots"], [[0, 3]])
        self.assertFalse(self.prepare.call_args.kwargs["play"])
        self.launch.assert_not_called()
        self.prepared.finish.assert_not_called()
        self.prepared.attach.assert_not_called()

    def test_external_save_uses_selected_view_and_slot_for_this_session_alone(self):
        dat, fac = standard(3)
        path = self.session.run / "old.dat"
        path.write_bytes(dat)
        flags = ["--import-row", "0", "--import-save", str(path), "--prepare"]
        self.assertEqual(self.cli(flags)[0], 1)
        self.prepare.assert_not_called()
        path.with_suffix(".fac").write_bytes(fac)
        code, raw, _ = self.cli(flags)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(raw)["plan"]["import_target"], "Standard slot 0 (row 1 from the top)")
        self.assertEqual(self.prepare.call_args.args[0].imported.read(), (dat, fac))
        other = self.session.run / "other.chdsav"
        other.write_bytes(persistence.encode_save(xl_snapshot()))
        code, raw, _ = self.cli(["--import-save", str(other), "--import-row", "9", "--prepare"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(raw)["plan"]["import_target"], "XL slot 9 (row 10 from the top)")
        self.assertEqual(self.cli(["--prepare"])[0], 0)
        self.assertIsNone(self.prepare.call_args.args[0].imported)
        self.launch.assert_not_called()

    def test_both_displays_wait_before_save_collection_even_after_a_display_error(self):
        panel = run.presentation.Monitor("desk", "Desk", -1920, 0, 1920, 1080)
        for display in ("windowed", "borderless"):
            events = []
            self.prepared.verify.side_effect = lambda *, release: events.append("verify" if release else "pending")
            self.launch.side_effect = lambda *a, **k: events.append("launch") or self.launch.return_value
            self.prepared.attach.side_effect = lambda pid, log: events.append(("pid", pid))
            self.launch.return_value.wait.side_effect = lambda: events.append("exit") or 23
            path = self.session.standard / "2.dat"
            self.prepared.finish.side_effect = lambda: events.append("collect") or live_slots.Collection((path,))
            with patch.object(core, "select_monitor", return_value=run.presentation.Selection(panel)), \
                    patch.object(core, "_physical_pixels", side_effect=OSError("test display error")) as manage:
                code, output, error = self.cli(["--display-mode", display, *PLAY])
            self.assertEqual(code, 23, error)
            self.assertIn(str(path), output)
            self.assertEqual(events, ["verify", "launch", ("pid", 1234), "exit", "collect"])
            self.assertEqual(manage.called, display == "borderless")
            self.assertTrue(self.prepare.call_args.kwargs["play"])
            self.launch.assert_called_once_with(self.prepared.plan, confirmed=True)
            self.launch.reset_mock()

    def test_monitor_too_small_or_lost_and_verification_error_never_start_game(self):
        panel = run.presentation.Monitor("desk", "Desk", 0, 0, 1920, 1080)
        good = run.presentation.Selection(panel)
        small = run.presentation.Selection(replace(panel, width=1366, height=768))
        flags = ["--display-mode", "borderless", *PLAY]
        with patch.object(core, "select_monitor", side_effect=[small, good, small]):
            self.assertEqual(self.cli(flags)[0], 1)
            self.prepare.assert_not_called()
            self.assertEqual(self.cli(flags)[0], 1)
        self.prepared.finish.assert_called_once()
        self.prepared.verify.side_effect = ValueError("changed candidate")
        self.assertEqual(self.cli(PLAY)[0], 1)
        self.launch.assert_not_called()

    def test_interruption_during_wait_preserves_the_private_run(self):
        self.launch.return_value.wait.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.cli(PLAY)
        self.prepared.attach.assert_called_once()
        self.prepared.finish.assert_not_called()

    def test_closed_console_cannot_interrupt_the_wait_or_collection(self):
        output = io.StringIO()

        def detach(*args, **kwargs):
            output.close()
            return self.launch.return_value

        self.launch.side_effect = detach
        with redirect_stderr(output), redirect_stdout(output):
            code = run.main(MODE + PLAY)
        self.assertEqual(code, 23)
        self.launch.return_value.wait.assert_called_once()
        self.prepared.finish.assert_called_once()


if __name__ == "__main__":
    unittest.main()
