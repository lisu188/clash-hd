"""Synthetic skirmish launcher checks. Never start a game or inspect a retail install."""

from __future__ import annotations

from contextlib import ExitStack, redirect_stderr, redirect_stdout
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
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
import skirmish_sessions as sessions
from src.world200 import live_slots, persistence
from tools.test_world200_persistence import synthetic_snapshot


MODE = ["--world-mode", "large200"]
RESOURCES = assets.ARCHIVES + assets.PRIVATE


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

    def test_borderless_display_error_does_not_skip_wait_or_resume_collection(self):
        item = synthetic_snapshot()
        file = self.root / "turn.chdsav"
        persistence.save_atomic(file, item)
        sequence = []
        session = self.prepare.return_value
        session.started.side_effect = lambda: sequence.append("record")
        self.launch.return_value.wait.side_effect = lambda: sequence.append("exit") or 23
        session.collect.side_effect = lambda: sequence.append("collect") or live_slots.Collection((file,))
        session.finish.side_effect = lambda: sequence.append("finish")
        monitor = run.presentation.Monitor("desk", "Desk", -1920, 0, 1920, 1080)
        with patch.object(core, "select_monitor", return_value=run.presentation.Selection(monitor)), \
                patch.object(core, "_physical_pixels", side_effect=OSError("test display error")):
            code, _ = self.cli(["--resume-save", str(file), "--display-mode", "borderless", "--launch", "--yes-launch"])
        self.assertEqual(self.prepare.call_args.args[0].describe()["resume_slot"], 10)
        self.assertEqual((code, sequence), (23, ["record", "exit", "collect", "finish"]))
        self.launch.assert_called_once_with(session.plan, confirmed=True)
        session.collect.assert_called_once_with()

    def test_borderless_skirmish_requires_1080p_before_build_and_again_before_start(self):
        panel = run.presentation.Monitor("desk", "Desk", 0, 0, 1920, 1080)
        good = run.presentation.Selection(panel)
        small = run.presentation.Selection(replace(panel, width=1366, height=768))
        flags = ["--seed", "13", "--display-mode", "borderless", "--launch", "--yes-launch"]
        with patch.object(core, "select_monitor", side_effect=[small, good, small]):
            self.assertEqual(self.cli(flags)[0], 1)
            self.prepare.assert_not_called()
            self.assertEqual(self.cli(flags)[0], 1)
        self.prepare.assert_called_once()
        self.prepare.return_value.started.assert_not_called()
        self.prepare.return_value.finish.assert_called_once()
        self.launch.assert_not_called()

    def test_closed_console_during_display_failure_still_collects_saves(self):
        monitor = run.presentation.Monitor("desk", "Desk", 0, 0, 1920, 1080)
        output = io.StringIO()
        sequence = []
        session = self.prepare.return_value

        def detach(*args, **kwargs):
            output.close()
            return self.launch.return_value

        self.launch.side_effect = detach
        self.launch.return_value.wait.side_effect = lambda: sequence.append("exit") or 23
        session.collect.side_effect = lambda: sequence.append("collect") or live_slots.Collection((self.root / "1.chdsav",))
        session.finish.side_effect = lambda: sequence.append("finish")
        with redirect_stderr(output), redirect_stdout(output), \
                patch.object(core, "select_monitor", return_value=run.presentation.Selection(monitor)), \
                patch.object(core, "_physical_pixels", side_effect=OSError("test display error")) as display:
            code = run.main(MODE + ["--seed", "13", "--display-mode", "borderless", "--launch", "--yes-launch"])
        self.launch.assert_called_once()
        display.assert_called_once()
        self.assertEqual((code, sequence), (23, ["exit", "collect", "finish"]))

    def test_double_flag_waits_for_exit_before_collecting_even_on_nonzero_exit(self):
        item = synthetic_snapshot()
        file = self.root / "turn.chdsav"
        persistence.save_atomic(file, item)
        sequence = []
        session = self.prepare.return_value
        self.launch.return_value.wait.side_effect = lambda: sequence.append("exit") or 23
        session.started.side_effect = lambda: sequence.append("record")
        session.collect.side_effect = lambda: sequence.append("collect") or live_slots.Collection((file,))
        code, output = self.cli(["--resume-save", str(file), "--launch", "--yes-launch"])
        self.assertEqual((code, sequence), (23, ["record", "exit", "collect"]))
        self.assertTrue(self.prepare.call_args.kwargs["play"])
        self.assertIn(str(file), output)
        self.launch.assert_called_once_with(session.plan, confirmed=True)
        request = self.prepare.call_args.args[0]
        self.assertEqual(request.snapshot.seed, item.seed)
        self.assertEqual(request.seed, item.seed)
        self.assertEqual(request.describe()["resume_slot"], 10)


class EarlierGames(unittest.TestCase):
    """Saves of games whose launcher was killed or whose computer lost power."""

    @classmethod
    def setUpClass(cls):
        cls.item = synthetic_snapshot()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.output, self.saves = self.root / "out" / "world200", self.root / "profile" / "saves"
        trusted = patch.object(sessions.publication, "checked_directory", side_effect=lambda path: path)
        trusted.start()
        self.addCleanup(trusted.stop)

    def game(self, name, *, record=True, state="started", saves=None):
        folder = self.output / "sessions" / f"seed-13-{name:_<8}"
        run = folder / "0123456789ab"
        run.mkdir(parents=True)
        (run / world.candidate.FILENAME).write_bytes(b"synthetic program")
        if record:
            sessions.create(folder, seed=13, play=True)
            sessions.update(folder, state=state)
        live_slots.prepare_slots(run / "world200", saves or self.saves)
        return run

    def save(self, run, slot, seed, when):
        item = replace(self.item, seed=seed)
        for name, data in (("bin", live_slots._pack(item)), ("fac", item.fac), ("ok", item.label + b"W2OK")):
            path = run / "world200" / f"{slot}.{name}"
            path.write_bytes(data)
            os.utime(path, (when, when))

    def sweep(self):
        return sessions.collect(self.output, self.saves)

    def seeds(self):
        return {path.name: persistence.load_save(path).seed for path in self.saves.glob("*.chdsav")}

    def test_next_start_keeps_a_finished_save_once_with_its_own_date(self):
        run = self.game("a")
        self.save(run, 3, 5, 1_700_000_000)
        found = self.sweep()
        self.assertEqual(found.written, [self.saves / "3.chdsav"])
        self.assertEqual(found.sentence(), "Kept 1 save from an earlier 200 × 200 game.")
        self.assertEqual((self.saves / "3.chdsav").stat().st_mtime, 1_700_000_000)
        self.assertFalse(run.parent.exists())
        self.assertEqual(self.sweep(), sessions.Sweep())
        # The player removes the save on purpose. It must not come back.
        (self.saves / "3.chdsav").unlink()
        self.assertEqual(self.sweep(), sessions.Sweep())
        self.assertEqual(self.seeds(), {})

    def test_newest_save_gets_the_number_and_older_ones_stay_separate_once(self):
        for name, seed, when in (("a", 20, 1_700_000_200), ("b", 30, 1_700_000_300), ("c", 10, 1_700_000_100)):
            self.save(self.game(name), 3, seed, when)
        found = self.sweep()
        self.assertEqual((len(found.written), len(found.recovered), found.problems), (1, 2, []))
        seeds = self.seeds()
        self.assertEqual(seeds.pop("3.chdsav"), 30)
        self.assertEqual(sorted(seeds.values()), [10, 20])
        self.assertTrue(all(name.startswith("recovered-slot-3-") for name in seeds))
        self.assertEqual(self.sweep(), sessions.Sweep())
        self.assertEqual(len(self.seeds()), 3)

    def test_a_newer_save_in_the_save_folder_is_never_replaced(self):
        run = self.game("a")
        self.save(run, 3, 5, 1_700_000_000)
        persistence.save_atomic(self.saves / "3.chdsav", replace(self.item, seed=77))
        self.assertEqual(len(self.sweep().recovered), 1)
        self.assertEqual(self.seeds()["3.chdsav"], 77)
        self.assertIn(5, self.seeds().values())

    def test_newest_turn_is_decided_independently_for_each_slot(self):
        first, second = self.game("a"), self.game("b")
        for run, slot, seed, when in ((first, 3, 13, 30), (first, 4, 14, 10),
                                      (second, 3, 23, 20), (second, 4, 24, 25)):
            self.save(run, slot, seed, 1_700_000_000 + when)
        found = self.sweep()
        self.assertEqual((len(found.written), len(found.recovered), found.problems), (2, 2, []))
        turns = self.seeds()
        self.assertEqual((turns.pop("3.chdsav"), turns.pop("4.chdsav")), (13, 24))
        self.assertEqual(sorted(turns.values()), [14, 23])
        self.assertEqual(found.removed, 2)
        self.assertEqual(self.sweep(), sessions.Sweep())

    def test_integrated_and_direct_start_sweep_use_the_same_slot_order(self):
        from src.launcher import xl_sessions
        from src.world200 import xl_slots
        direct = self.game("old")
        current = xl_sessions.Session(self.output.parent / "new", self.root / "game", self.saves)
        current.run.mkdir()
        current.clash_dir.mkdir()
        current.stage()
        for row, old_time, new_time in ((3, 500, 200), (4, 250, 600)):
            self.save(direct, row, 100 + row, old_time)
            binary, fac = live_slots._pack(replace(self.item, seed=200 + row)), self.item.fac
            marker = xl_slots.encode_marker(1, row, 1, binary, fac)
            for ext, data in zip(("bin", "fac", "ok"), (binary, fac, marker)):
                path = current.directory / f"x{row}1.{ext}"
                path.write_bytes(data)
                os.utime(path, (new_time, new_time))
        with live_slots.collection_lock(self.saves):
            found = sessions._collect_locked(self.output, self.saves, None, lambda _: None, integrated=[current])
        self.assertEqual((len(found.written), len(found.recovered), found.problems), (2, 2, []))
        self.assertEqual(found.removed, 1)
        self.assertEqual(found.integrated[current.run].written, (self.saves / "4.chdsav",))
        self.assertEqual(found.sentence(), "Kept 4 saves from an earlier game.")
        values = self.seeds()
        self.assertEqual([values.pop("3.chdsav"), values.pop("4.chdsav")], [103, 204])
        self.assertEqual(sorted(values.values()), [104, 203])

    def test_missing_recovery_blocks_cleanup_and_another_sweep_can_restore_it(self):
        run = self.game("retry")
        self.save(run, 4, 14, 1_700_000_000)
        numbered = self.saves / "4.chdsav"
        persistence.save_atomic(numbered, replace(self.item, seed=24))
        session = world.Session(SimpleNamespace(candidate_dir=run), self.saves, "", (), ())
        (_, copy), = session.collect().recovered
        copy.unlink()
        self.assertFalse(session.finish())
        self.assertTrue(run.exists())
        found = self.sweep()
        self.assertEqual(found.recovered, [copy])
        self.assertEqual(persistence.load_save(copy).seed, 14)
        self.assertEqual(persistence.load_save(numbered).seed, 24)
        self.assertEqual(found.removed, 1)

    def test_running_game_and_living_launcher_keep_their_folders(self):
        run = self.game("a")
        self.save(run, 3, 5, 1_700_000_000)
        with patch.object(sessions, "in_use", return_value=True):
            self.assertEqual(self.sweep(), sessions.Sweep(running=1))
        record = json.loads((run.parent / sessions.RECORD).read_text())
        sessions._write(run.parent, {**record, "launcher_pid": os.getpid() + 1})
        with patch.object(core, "same_process", return_value=True) as alive:
            self.assertEqual(self.sweep(), sessions.Sweep(running=1))
        alive.assert_called_once_with(os.getpid() + 1, record["launcher_started"])
        self.assertEqual(self.seeds(), {})
        with patch.object(core, "same_process", return_value=False):
            self.assertEqual(len(self.sweep().written), 1)

    @unittest.skipUnless(os.name == "nt", "A running program keeps its file on Windows")
    def test_program_file_shows_that_the_game_runs(self):
        program = self.root / world.candidate.FILENAME
        shutil.copyfile(Path(os.environ["SystemRoot"]) / "System32" / "PING.EXE", program)
        self.assertFalse(sessions.in_use(program))
        process = subprocess.Popen([program, "-n", "30", "127.0.0.1"], stdout=subprocess.DEVNULL,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            self.assertTrue(sessions.in_use(program))
        finally:
            process.kill()
            process.wait()
        self.assertFalse(sessions.in_use(program))
        self.assertFalse(sessions.in_use(self.root / "missing.exe"))

    def test_folders_of_older_launchers_count_but_foreign_ones_do_not(self):
        older = self.game("a", record=False)
        self.save(older, 1, 5, 1_700_000_000)
        elsewhere = self.game("b", saves=self.root / "other profile")
        self.save(elsewhere, 2, 6, 1_700_000_000)
        broken = self.game("c")
        self.save(broken, 4, 7, 1_700_000_000)
        (broken / "world200" / ".world200.session").write_bytes(b"synthetic")
        stranger = self.game("d")
        self.save(stranger, 5, 8, 1_700_000_000)
        stranger.parent.rename(self.output / "sessions" / "my copy")
        self.assertEqual(self.sweep(), sessions.Sweep(written=[self.saves / "1.chdsav"]))
        self.assertFalse((self.root / "other profile" / "2.chdsav").exists())

    def test_interrupted_and_damaged_saves_stay_where_they_are(self):
        run = self.game("a")
        for slot in (1, 2, 3):
            self.save(run, slot, slot, 1_700_000_000)
        (run / "world200" / "1.ok").write_bytes(b"")
        (run / "world200" / "2.bin").write_bytes(b"synthetic")
        found = self.sweep()
        self.assertEqual((self.seeds(), len(found.problems)), ({"3.chdsav": 3}, 1))
        self.assertIn("could not be kept", found.sentence())
        self.assertFalse(live_slots.settled(run / "world200", self.saves))
        self.assertTrue((run / "world200" / "1.bin").exists())

    def archive(self, run, name="DATA/MAPS.RES"):
        """One read-only pool file with a hard link in the play folder, like a real one."""
        pool = self.output / "archives" / "digest" / name
        if not pool.exists():
            pool.parent.mkdir(parents=True)
            pool.write_bytes(b"synthetic archive")
            pool.chmod(stat.S_IREAD)
        link = run / name
        link.parent.mkdir(parents=True, exist_ok=True)
        os.link(pool, link)
        return pool, link

    def test_finished_folders_go_and_shared_archives_stay_protected(self):
        saved, unsaved, running = (self.game(name) for name in "abc")
        for run in (saved, unsaved, running):
            pool, link = self.archive(run)
            (run / "GFX" / "CACHE").mkdir(parents=True)
            (run / "GFX" / "CACHE" / "0571e64b.s32").write_bytes(b"synthetic")
            (run / "save").mkdir()
        self.save(saved, 3, 5, 1_700_000_000)
        with patch.object(sessions, "in_use", side_effect=lambda exe: exe.parent == running):
            self.assertEqual(self.sweep(), sessions.Sweep(written=[self.saves / "3.chdsav"], running=1, removed=2))
        self.assertEqual(list((self.output / "sessions").iterdir()), [running.parent])
        for path in (pool, link):
            self.assertEqual(path.read_bytes(), b"synthetic archive")
            self.assertFalse(path.stat().st_mode & stat.S_IWRITE)
        self.assertEqual(pool.stat().st_nlink, 2)
        self.assertEqual(self.sweep().removed, 1)
        self.assertFalse(pool.stat().st_mode & stat.S_IWRITE)
        pool.chmod(stat.S_IREAD | stat.S_IWRITE)

    def test_a_folder_stays_when_anything_speaks_against_its_removal(self):
        def stranger(run):
            (run / "save").mkdir()
            (run / "save" / "my notes.txt").write_text("synthetic")

        def link(run):
            target = self.root / "elsewhere"
            target.mkdir()
            (target / "keep.txt").write_text("synthetic")
            if os.name == "nt":
                import _winapi
                _winapi.CreateJunction(str(target), str(run / "DATA"))
            else:
                (run / "DATA").symlink_to(target, target_is_directory=True)

        def unfinished(run):
            self.save(run, 3, 5, 1_700_000_000)
            (run / "world200" / "3.ok").unlink()

        cases = {"file": stranger, "folder": lambda run: (run / "screenshots").mkdir(), "link": link, "save": unfinished,
                 "record": lambda run: (run.parent / sessions.RECORD).unlink(),
                 "only": lambda run: sessions._write(run.parent, {**sessions.read(run.parent), "play": False})}
        for name, change in cases.items():
            run = self.game(name)
            change(run)
            before = sorted(self.output.rglob("*"))
            with self.subTest(name=name):
                self.assertEqual(self.sweep(), sessions.Sweep())
                self.assertEqual(sorted(self.output.rglob("*")), before)
        self.assertEqual((self.root / "elsewhere" / "keep.txt").read_text(), "synthetic")
        run = self.game("nosaves")
        self.saves.rename(self.saves.with_name("moved"))
        self.assertFalse(sessions.remove(sessions.Earlier(run.parent, run, None), self.saves))
        self.assertTrue(run.exists())

    def test_interrupted_removal_continues_at_the_next_start(self):
        run = self.game("a")
        original, calls = core.unlink_name, []

        def fail_later(path):
            calls.append(path)
            if len(calls) == 2:
                raise OSError("interrupted")
            original(path)

        with patch.object(core, "unlink_name", side_effect=fail_later):
            self.assertEqual(self.sweep().removed, 0)
        self.assertEqual(sessions.read(run.parent)["state"], "removing")
        self.assertEqual(self.sweep(), sessions.Sweep(removed=1))
        self.assertFalse(run.parent.exists())

    def test_preparations_without_a_game_go_unless_the_player_asked_for_them(self):
        early = self.output / "sessions" / "seed-13-early___"
        early.mkdir(parents=True)
        sessions.create(early, seed=13, play=True)
        self.game("ready", state="prepared")
        asked = self.game("asked", state="prepared")
        sessions._write(asked.parent, {**sessions.read(asked.parent), "play": False})
        self.assertEqual(self.sweep(), sessions.Sweep(removed=2))
        self.assertEqual(list((self.output / "sessions").iterdir()), [asked.parent])

    def test_changed_options_reach_the_next_game_and_nothing_else(self):
        kept = self.root / "profile" / "world200-options.cfg"
        first, second = bytes(27), b"\1" * 27

        def game(name, now, when, state="started"):
            run = self.game(name, state="prepared")
            sessions.update(run.parent, state=state, options_size=27,
                            options_sha256=core.sha256_bytes(first))
            (run / "options.cfg").write_bytes(now)
            os.utime(run / "options.cfg", (when, when))
            return run

        for name, now, when, state in (("same", first, 50, "started"), ("cut", b"", 50, "started"),
                                       ("long", second + b"1", 50, "started"), ("unused", second, 50, "prepared")):
            game(name, now, when, state)
        self.assertEqual(sessions.collect(self.output, self.saves, options=kept).removed, 4)
        self.assertFalse(kept.exists())
        run = game("new", second, 100)
        session = world.Session(SimpleNamespace(candidate_dir=run), self.saves, "", (), ())
        with patch.object(world, "options_file", return_value=kept), \
                patch.object(world, "save_folder", return_value=self.saves):
            self.assertEqual(session.collect(), live_slots.Collection())
            self.assertTrue(session.finish())
            self.assertFalse(run.exists())
            self.assertEqual((kept.read_bytes(), kept.stat().st_mtime), (second, 100))
            # A game that ended earlier but is found later must not win.
            game("late", b"\2" * 27, 60)
            self.assertEqual(world.collect_earlier(self.output.parent).removed, 1)
            self.assertEqual(kept.read_bytes(), second)
            folder = self.root / "next"
            folder.mkdir()
            rows = (assets.Resource("options.cfg", 27, core.sha256_bytes(first)), assets.Resource("CLASH.CFG", 1, "1"))
            changed = world._with_options(rows, folder)
            self.assertEqual(changed, (assets.Resource("options.cfg", 27, core.sha256_bytes(second)), rows[1]))
            self.assertEqual((folder / "options.cfg").read_bytes(), second)
            other = (assets.Resource("options.cfg", 28, "1"),)
            self.assertIs(world._with_options(other, folder)[0], other[0])

    def test_record_belongs_to_exactly_one_folder(self):
        run = self.game("a")
        folder = run.parent
        self.assertEqual(sessions.read(folder)["state"], "started")
        copy = folder.with_name("seed-13-copied__")
        shutil.copytree(folder, copy)
        self.assertIsNone(sessions.read(copy))
        for text in ("[]", "{}", "x", json.dumps({**sessions.read(folder), "seed": "13"})):
            (folder / sessions.RECORD).write_text(text)
            self.assertIsNone(sessions.read(folder))
            with self.assertRaisesRegex(ValueError, "record"):
                sessions.update(folder, state="started")


class ResumeList(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        folder = patch.object(settings, "settings_dir", return_value=self.root)
        folder.start()
        self.addCleanup(folder.stop)

    def write(self, name, when, **changes):
        path = world.save_folder() / name
        path.parent.mkdir(parents=True, exist_ok=True)
        persistence.save_atomic(path, replace(synthetic_snapshot(), **changes))
        os.utime(path, (when, when))
        return path

    def test_list_shows_name_day_seed_date_and_layout_newest_first(self):
        self.assertEqual(world.saved_games(), ())
        native = bytearray(synthetic_snapshot().native_state)
        native[world._DAY:world._DAY + 2] = (51).to_bytes(2, "little")
        # An old container without native orders and with the first layout.
        self.write("3.chdsav", 100, label="Zamek ś".encode("cp1250").ljust(16, b"\0"), native_state=bytes(native))
        current = live_slots._for_game(synthetic_snapshot())
        self.write("7.chdsav", 200, label=bytes(16), seed=0xFFFFFFFF, native_state=current.native_state,
                   routes=current.routes, native_routes=current.native_routes,
                   generator_revision=world.landscape.REVISION)
        newest, oldest = world.saved_games()
        self.assertEqual((oldest.name, oldest.day, oldest.saved, oldest.layout, oldest.problem),
                         ("Zamek ś", 51, 100, "2 (older)", ""))
        self.assertEqual((newest.name, newest.seed, newest.layout), ("7.chdsav", 0xFFFFFFFF, "3 (older)"))
        for game in (newest, oldest):
            r = world.request(clash_dir=self.root, candidates_root=self.root, scaling_mode="integer", resume_save=game.path)
            self.assertEqual((r.seed, r.snapshot.seed), (game.seed, game.seed))
            # Every listed layout must reach the slot that a new game starts from.
            stage = self.root / game.path.stem
            live_slots.prepare_slots(stage, world.save_folder(), external=r.snapshot)
            self.assertEqual(live_slots.read_slot(stage, world.RESUME_SLOT).generator_revision, r.snapshot.generator_revision)

    def test_unusable_saves_say_why_in_plain_words(self):
        data = self.write("0.chdsav", 100).read_bytes()
        cases = {"1.chdsav": (data[:-1], "damaged"), "2.chdsav": (data[:-40] + bytes(40), "damaged"),
                 "3.chdsav": (b"CLHD200\0" + b"\x09" + data[9:], "newer Clash HD"), "4.chdsav": (b"", "damaged"),
                 "5.sav": (data, "ending .chdsav")}
        for name, (content, words) in cases.items():
            path = world.save_folder() / name
            path.write_bytes(content)
            with self.subTest(name=name):
                game = world.saved_game(path)
                self.assertTrue(game.problem.startswith(f"{name} cannot be resumed. "), game.problem)
                self.assertIn(words, game.problem)
                with self.assertRaisesRegex(ValueError, words):
                    world.request(clash_dir=self.root, candidates_root=self.root, scaling_mode="integer", resume_save=path)
        self.assertIn("no longer exists", world.saved_game(self.root / "gone.chdsav").problem)
        self.assertEqual([bool(game.problem) for game in world.saved_games()].count(False), 1)

    def test_legacy_resume_reports_that_an_xl_save_needs_the_new_build(self):
        from tools.test_world200_xl_roster import xl_snapshot

        path = world.save_folder() / "extra.chdsav"
        path.parent.mkdir(parents=True)
        persistence.save_atomic(path, xl_snapshot())
        self.assertIn("XL", world.saved_game(path).problem)
        with self.assertRaisesRegex(ValueError, "XL"):
            world.request(clash_dir=self.root, candidates_root=self.root, scaling_mode="integer", resume_save=path)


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

    def test_lost_write_protection_is_restored_only_for_right_contents(self):
        assets.deploy(self.rows, self.pool, self.game, self.run)
        cached = self.rows[0].pool_file(self.pool)
        for contents, trusted in ((cached.read_bytes(), True), (b"changed", False)):
            # Explorer does this to the pool when a play folder is deleted.
            (self.run / self.archive).chmod(stat.S_IREAD | stat.S_IWRITE)
            cached.write_bytes(contents)
            with self.subTest(trusted=trusted):
                if trusted:
                    second = self.root / "second"
                    assets.deploy(self.rows, self.pool, self.game, second)
                    for path in (cached, second / self.archive):
                        self.assertFalse(path.stat().st_mode & stat.S_IWRITE)
                else:
                    with self.assertRaisesRegex(ValueError, "Delete this file"):
                        assets.required(self.rows, self.pool, self.game)
                    self.assertEqual(cached.read_bytes(), b"changed")
                    self.assertTrue(cached.stat().st_mode & stat.S_IWRITE)

    def test_a_newer_layout_shows_its_number_in_the_list(self):
        self.assertEqual(world._layout("world200_generator_v2"), "2 (older)")
        self.assertEqual(world._layout(world.landscape_v4.REVISION), "4")
        self.assertEqual(world._layout("world200_generator_v9"), "9")

    def test_one_preparation_reads_an_unchanged_archive_once(self):
        checked = {}
        with patch.object(assets, "measure", wraps=assets.measure) as measure:
            assets.deploy(self.rows, self.pool, self.game, self.run, checked)
            # Copy, first check after the copy, no further reading of the pool.
            self.assertEqual([call.args[1] for call in measure.call_args_list].count(self.archive), 2)
            self.assertEqual(assets.required(self.rows[:1], self.pool, self.game, checked), 0)
            self.assertEqual([call.args[1] for call in measure.call_args_list].count(self.archive), 2)
            assets.required(self.rows[:1], self.pool, self.game, {})
            self.assertEqual([call.args[1] for call in measure.call_args_list].count(self.archive), 3)
        cached = self.rows[0].pool_file(self.pool)
        cached.chmod(stat.S_IREAD | stat.S_IWRITE)
        cached.write_bytes(b"changed")
        cached.chmod(stat.S_IREAD)
        with self.assertRaisesRegex(ValueError, "failed verification"):
            assets.required(self.rows, self.pool, self.game, checked)

    def test_files_outside_the_gog_package_are_optional(self):
        self.assertLessEqual(assets.OPTIONAL, set(RESOURCES))
        (self.game / "CLASH.CFG").unlink()
        rows = assets.inventory(self.game, "ddraw.dll")
        self.assertEqual({row.name for row in self.rows} - {row.name for row in rows}, {"CLASH.CFG"})
        assets.deploy(rows, self.pool, self.game, self.run)
        self.assertFalse((self.run / "CLASH.CFG").exists())
        (self.game / self.archive).unlink()
        with self.assertRaisesRegex(ValueError, "Repair the installation"):
            assets.inventory(self.game, "ddraw.dll")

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
