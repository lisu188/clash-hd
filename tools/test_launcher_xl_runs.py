"""Synthetic private run ownership, process checks and recovery after exit."""

from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/launcher"))
import bootstrap

bootstrap.ensure_repo_paths()
import core
import xl_runs as runs
from src.launcher import xl_sessions as sessions
from src.world200 import publication
from tools.test_launcher_xl_sessions import Fixture, standard


class RunTests(Fixture):
    def setUp(self):
        super().setUp()
        self.trusted = self.session.run.parent
        self.candidates = self.trusted / "output"
        check = publication.checked_directory
        stub = patch.object(publication, "checked_directory", side_effect=lambda p: check(p, root=self.trusted))
        stub.start()
        self.addCleanup(stub.stop)
        self.game = self.session.clash_dir
        self.saves = self.session.saves

    def prepare(self, play=True):
        self.session = runs.new(self.candidates, self.game, self.saves, play=play)
        self.folder = self.session.directory
        for name in runs._STATIC:
            (self.session.run / name).write_bytes(b"fixture" + name.encode("ascii"))
        self.session.stage()
        runs.register(self.session)
        if play:
            runs.release(self.session)
        return self.session

    def sweep(self, finished=None):
        return runs.collect(self.candidates, self.game, self.saves, finished=finished)

    def test_running_launcher_or_game_prevents_collection(self):
        item = self.prepare()
        self.put_bank(0, 0, 1, standard(2))
        self.assertEqual(self.sweep().running, 1)
        runs.attach(item, os.getpid())
        with self.assertRaisesRegex(ValueError, "wait"):
            self.sweep(item)
        with patch.object(core, "same_process", return_value=False), patch.object(core, "in_use", return_value=True):
            self.assertEqual(self.sweep().running, 1)
        self.assertIsNone(sessions._standard(item.standard, 0))
        self.assertTrue(item.run.is_dir())
        with patch.object(core, "same_process", return_value=False):
            result = self.sweep()
        self.assertEqual((result.running, result.removed, result.problems), (0, 1, []))
        self.assertEqual(sessions._standard(item.standard, 0), standard(2))
        self.assertFalse(item.run.exists())

    def test_child_identity_prevents_collection_until_wait_returns(self):
        item = self.prepare()
        self.put_bank(0, 0, 1, standard(3))
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        with subprocess.Popen([sys.executable, "-B", "-c", "import sys; sys.stdin.buffer.read(1)"],
                              stdin=subprocess.PIPE, creationflags=flags) as child:
            try:
                runs.attach(item, child.pid)
                self.assertEqual(runs.read(item)["game"][0], child.pid)
                with self.assertRaisesRegex(ValueError, "wait"):
                    self.sweep(item)
                self.assertIsNone(sessions._standard(item.standard, 0))
            finally:
                child.communicate(input=b"x", timeout=15)
        self.assertEqual(child.returncode, 0)
        self.assertEqual(self.sweep(item).removed, 1)
        self.assertEqual(sessions._standard(item.standard, 0), standard(3))

    def test_actual_exit_collects_once_and_second_run_gets_new_turn(self):
        a = self.prepare()
        self.put_bank(0, 4, 1, standard(2))
        self.assertEqual(self.sweep(a).removed, 1)
        self.assertFalse(a.run.exists())
        b = self.prepare()
        self.assertNotEqual(a.run, b.run)
        self.assertEqual(sessions.read_slot(b.directory, 0, 4).current.binary, standard(2)[0])
        self.assertEqual(self.sweep(b).written, [])
        self.assertFalse(b.run.exists())
        self.assertEqual(self.sweep().removed, 0)

    def test_prepared_only_output_is_never_collected_or_cleaned(self):
        item = self.prepare(play=False)
        self.put_bank(0, 1, 1, standard(3))
        with patch.object(core, "same_process", return_value=False):
            self.assertEqual(self.sweep().removed, 0)
        self.assertTrue(item.run.exists())
        self.assertIsNone(sessions._standard(item.standard, 1))
        with self.assertRaises(ValueError):
            self.sweep(item)

    def test_existing_run_record_before_pending_flag_remains_recoverable(self):
        item = self.prepare()
        record = runs.read(item)
        del record["pending"]
        (item.run / runs.RECORD).write_bytes(runs._encode(record))
        self.put_bank(0, 7, 1, standard(4))
        with patch.object(core, "same_process", return_value=False):
            self.assertEqual(self.sweep().removed, 1)
        self.assertEqual(sessions._standard(item.standard, 7), standard(4))

    def test_unknown_files_hard_links_and_changed_program_survive_cleanup(self):
        a = self.prepare()
        keep = a.run / "outside.txt"
        keep.write_bytes(b"keep")
        self.put_bank(0, 2, 1, standard())
        self.assertEqual(self.sweep(a).removed, 0)
        self.assertEqual(keep.read_bytes(), b"keep")
        self.assertEqual(sessions._standard(a.standard, 2), standard())
        keep.unlink()
        alias = self.trusted / "alias"
        os.link(a.run / runs.EXE, alias)
        self.assertEqual(self.sweep().removed, 0)
        self.assertTrue(alias.exists())
        alias.unlink()
        (a.run / runs.EXE).write_bytes(b"modified")
        self.assertEqual(self.sweep().removed, 0)
        self.assertTrue(a.run.exists())

    def test_incomplete_save_or_failed_receipt_keeps_private_files(self):
        a = self.prepare()
        self.put_bank(0, 3, 1, standard(4))
        marker = self.folder / "s31.ok"
        marker.rename(marker.with_suffix(".tmp"))
        report = self.sweep(a)
        self.assertTrue(report.problems)
        self.assertTrue(a.run.exists())
        marker.with_suffix(".tmp").rename(marker)
        self.assertEqual(self.sweep().removed, 1)
        self.assertEqual(sessions._standard(a.standard, 3), standard(4))

    def test_changed_copy_between_receipt_and_cleanup_keeps_private_turn(self):
        a = self.prepare()
        self.put_bank(0, 4, 1, standard(3))
        remove = runs._remove

        def intervene(*args):
            self.put_standard(4, standard(9))
            return remove(*args)

        with patch.object(runs, "_remove", intervene):
            self.assertEqual(self.sweep(a).removed, 0)
        self.assertTrue(a.run.exists())
        report = self.sweep()
        self.assertEqual((len(report.recovered), report.removed), (1, 1))
        self.assertEqual(sessions._standard(a.standard, 4), standard(9))
        self.assertEqual(sessions._standard(report.recovered[0].parent, 4), standard(3))
        self.assertFalse(a.run.exists())

    def test_corrupt_moved_or_missing_record_cannot_authorize_publish(self):
        a = self.prepare()
        self.put_bank(0, 3, 1, standard(5))
        record = a.run / runs.RECORD
        original = record.read_bytes()
        record.write_bytes(original[:-4])
        self.assertTrue(self.sweep().problems)
        record.unlink()
        self.assertTrue(self.sweep().problems)
        other = self.prepare()
        record.write_bytes((other.run / runs.RECORD).read_bytes())
        self.assertTrue(self.sweep().problems)
        with self.assertRaises(ValueError):
            self.sweep(replace(a, clash_dir=self.trusted))
        self.assertIsNone(sessions._standard(a.standard, 3))
        self.assertTrue(a.run.exists())

    def test_output_must_be_separate_before_any_directory_is_created(self):
        for output in (self.game / "bad", self.saves.parent / "bad"):
            with self.subTest(output=output), self.assertRaises(ValueError):
                runs.new(output, self.game, self.saves, play=True)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
