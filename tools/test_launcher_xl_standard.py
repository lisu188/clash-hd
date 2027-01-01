"""Publish synthetic DAT and FAC pairs without starting a game."""

from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.launcher import xl_sessions as sessions, xl_standard as saves
from src.world200 import live_slots as live
from tools.test_launcher_xl_sessions import Fixture, standard


def interrupt(root, row):
    session = sessions.Session(root / "run", root / "game", root / "profile" / "saves" / "world200")
    turn = sessions.read_slot(session.directory, 0, row).current
    move = saves._move
    steps = 0

    def stop_after_move(source, target):
        nonlocal steps
        move(source, target)
        if target.suffix in (".dat", ".fac"):
            steps += 1
            if steps == row + 1:
                os._exit(51)

    with live.collection_lock(session.saves), patch.object(saves, "_move", stop_after_move):
        saves.publish_locked(session, row, turn, lambda _: None)


class StandardTests(Fixture):
    def setUp(self):
        super().setUp()
        self.old = standard(1)
        self.new = standard(2)
        self.receipts = []
        self.install = self.session.standard

    def seed(self, rows=(0,)):
        for row in rows:
            self.put_standard(row, self.old)
        self.session.stage()
        for row in rows:
            self.put_bank(0, row, 1, self.new)

    def publish(self, row=0, record=None):
        turn = sessions.read_slot(self.folder, 0, row).current
        with live.collection_lock(self.session.saves):
            return saves.publish_locked(self.session, row, turn, record or self.receipts.append)

    def pair_at(self, directory, stem):
        return tuple(path.read_bytes() for path in saves._paths(directory, str(stem)))

    def test_existing_pair_is_kept_until_recorded_and_dat_appears_last(self):
        self.seed()
        sequence = []
        move = saves._move

        def watch(source, target):
            move(source, target)
            if source.suffix in (".dat", ".fac"):
                sequence.append(target.name)
                if (self.install / "0.dat").exists():
                    self.assertEqual(self.pair_at(self.install, 0), self.new)

        def confirm(result):
            self.assertEqual(self.pair_at(self.install / "0.tmp", "old"), self.old)
            self.assertEqual(self.pair_at(self.install, 0), self.new)
            self.receipts.append(result)

        with patch.object(saves, "_move", watch):
            result = self.publish(record=confirm)
        self.assertEqual(sequence, ["old.dat", "old.fac", "0.fac", "0.dat"])
        self.assertEqual(result, saves.Published(self.install / "0.dat", False))
        self.assertEqual(self.receipts, [result])
        self.assertFalse((self.install / "0.tmp").exists())
        self.assertEqual(self.publish(), result)

    def test_crash_after_each_move_is_resumable_in_a_new_process(self):
        self.seed(range(4))
        for row in range(4):
            with self.subTest(row=row):
                result = subprocess.run([sys.executable, "-B", __file__, "--interrupt",
                                         str(self.session.run.parent), str(row)], timeout=25, cwd=ROOT)
                self.assertEqual(result.returncode, 51)
                self.assertTrue((self.install / f"{row}.tmp").is_dir())
                if row < 3:
                    self.assertFalse((self.install / f"{row}.dat").exists())
                self.assertFalse(self.publish(row).recovered)
                self.assertEqual(sessions._standard(self.install, row), self.new)

    def test_missing_empty_destination_is_created_only_after_game_exit(self):
        self.install.rmdir()
        self.session.stage()
        self.put_bank(0, 9, 1, self.new)
        self.assertFalse(self.install.exists())
        self.assertFalse(self.publish(9).recovered)
        self.assertEqual(sessions._standard(self.install, 9), self.new)

    def test_failed_record_restores_original_or_empty_pair(self):
        self.seed()
        self.put_bank(0, 1, 1, self.new)
        for row in (0, 1):
            with self.subTest(row=row), self.assertRaisesRegex(OSError, "record failed"):
                self.publish(row, record=lambda _: self.fail_record())
            self.assertEqual(sessions._standard(self.install, row), self.old if row == 0 else None)
            self.assertFalse(self.publish(row).recovered)

    @staticmethod
    def fail_record():
        raise OSError("record failed")

    def test_write_failure_before_the_first_move_never_claims_the_slot(self):
        self.seed()
        with patch.object(live, "_write", side_effect=OSError("write failed")), self.assertRaises(OSError):
            self.publish()
        self.assertEqual(sessions._standard(self.install, 0), self.old)
        self.assertFalse(self.publish().recovered)

    def test_external_change_during_preparation_keeps_both_pairs(self):
        self.seed((0, 1))
        move = saves._move

        def intervene(source, target):
            if target == self.install / "0.tmp":
                self.put_standard(0, standard(3))
            if target == self.install / "1.tmp":
                target.mkdir()
            move(source, target)

        with patch.object(saves, "_move", intervene):
            for slot in (0, 1):
                result = self.publish(slot)
                self.assertTrue(result.recovered)
                self.assertEqual(self.pair_at(result.path.parent, slot), self.new)
        self.assertEqual(sessions._standard(self.install, 0), standard(3))
        self.assertEqual(self.pair_at(self.install, 1), self.old)
        self.assertTrue((self.install / "1.tmp").is_dir())

    def test_failed_rename_rolls_back_without_overwriting_a_foreign_receipt(self):
        self.seed()
        move = saves._move

        def fail_fac(source, target):
            if source.name == "new.fac":
                raise OSError("FAC move failed")
            move(source, target)

        with patch.object(saves, "_move", fail_fac), self.assertRaisesRegex(OSError, "FAC move failed"):
            self.publish()
        self.assertEqual(sessions._standard(self.install, 0), self.old)

        def busy(_):
            raise FileExistsError("receipt occupied")

        with self.assertRaisesRegex(FileExistsError, "receipt occupied"):
            self.publish(record=busy)
        self.assertEqual(sessions._standard(self.install, 0), self.old)
        self.assertFalse((self.session.saves.parent / "standard").exists())

    def test_pending_transaction_with_altered_backups_is_preserved(self):
        self.seed()

        def stop(_):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.publish(record=stop)
        pending = self.install / "0.tmp"
        (pending / "old.fac").unlink()
        with self.assertRaisesRegex(ValueError, "changed"):
            self.publish()
        self.assertEqual((pending / "old.dat").read_bytes(), self.old[0])
        self.assertEqual(self.pair_at(self.install, 0), self.new)
        self.assertFalse(self.receipts)

    def test_busy_changed_deleted_and_skipped_pairs_are_recovered(self):
        self.put_standard(0, (self.old[0], standard(0)[1]))
        for row in (1, 2, 3):
            self.put_standard(row, self.old)
        self.session.stage()
        self.put_standard(1, standard(3))
        for path in saves._paths(self.install, "2"):
            path.unlink()
        pending = self.install / "3.tmp"
        pending.mkdir()
        (pending / "new.dat").write_bytes(b"other writer")
        for row in range(4):
            self.put_bank(0, row, 1, self.new)
            result = self.publish(row)
            self.assertTrue(result.recovered)
            self.assertTrue(result.path.parent.is_relative_to(self.session.saves.parent / "standard"))
            self.assertEqual(sessions._standard(result.path.parent, row), self.new)
            self.assertEqual(self.publish(row), result)
        self.assertEqual(self.pair_at(self.install, 0), (self.old[0], standard(0)[1]))
        self.assertEqual(sessions._standard(self.install, 1), standard(3))
        self.assertIsNone(sessions._standard(self.install, 2))
        self.assertEqual(self.pair_at(self.install, 3), self.old)
        self.assertEqual((pending / "new.dat").read_bytes(), b"other writer")
        self.assertEqual(len(list((self.session.saves.parent / "standard").iterdir())), 4)

    def test_conflicting_recovery_name_and_changed_private_pair_are_never_overwritten(self):
        self.seed()
        self.put_standard(0, standard(3))
        turn = sessions.read_slot(self.folder, 0, 0).current
        folder = saves.recovery_folder(self.session, 0, turn)
        folder.mkdir(parents=True)
        for path, data in zip(saves._paths(folder, "0"), self.old):
            path.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "occupies"):
            self.publish()
        self.assertEqual(sessions._standard(folder, 0), self.old)
        with live.collection_lock(self.session.saves), self.assertRaisesRegex(ValueError, "changed"):
            saves.publish_locked(self.session, 0, replace(turn, saved=0), self.receipts.append)
        self.assertEqual(self.receipts, [])


if __name__ == "__main__":
    if sys.argv[1:2] == ["--interrupt"]:
        interrupt(Path(sys.argv[2]), int(sys.argv[3]))
    else:
        unittest.main()
