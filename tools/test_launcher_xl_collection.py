"""Exit and startup collection of synthetic integrated sessions."""

from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import sys
from unittest.mock import patch
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.launcher import xl_collection as collection, xl_sessions as sessions, xl_standard
from src.world200 import live_slots as live, persistence
from tools.test_launcher_xl_sessions import Fixture, standard
from tools.test_world200_xl_roster import xl_snapshot


class CollectionTests(Fixture):
    def setUp(self):
        super().setUp()
        self.xl = xl_snapshot()
        self.public = self.session.saves / "4.chdsav"
        self.native = self.session.standard / "4.dat"

    def large(self, seed):
        return live._pack(replace(self.xl, seed=seed)), self.xl.fac

    def save_both(self, slot=4):
        self.put_bank(0, slot, 1, standard(3))
        self.put_bank(1, slot, 1, self.large(73))

    def settled(self, session=None):
        with live.collection_lock(self.session.saves):
            return collection.settled_locked(session or self.session)

    def test_publish_both_modes_once_and_recheck_before_cleanup(self):
        self.session.stage()
        self.assertTrue(self.settled())
        self.save_both()
        self.assertFalse(self.settled())
        report = collection.collect(self.session)
        self.assertEqual(report, live.Collection((self.native, self.public)))
        self.assertEqual(sessions._standard(self.session.standard, 4), standard(3))
        self.assertEqual(persistence.load_save(self.public), replace(self.xl, seed=73))
        self.assertTrue(self.settled())
        self.assertEqual(collection.collect(self.session), live.Collection())
        for path in (self.native, self.native.with_suffix(".fac"), self.public):
            path.unlink()
        self.assertFalse(self.settled())
        copies = collection.collect(self.session)
        self.assertEqual(len(copies.recovered), 2)
        self.assertFalse(self.native.exists() or self.public.exists())
        self.assertTrue(self.settled())
        self.assertEqual(collection.collect(self.session), live.Collection())
        self.assertEqual(sessions._standard(copies.recovered[0][1].parent, 4), standard(3))
        self.assertEqual(persistence.load_save(copies.recovered[1][1]), replace(self.xl, seed=73))

    def test_unchanged_inputs_never_recreate_the_originals(self):
        self.put_standard(4, standard(5))
        self.public.write_bytes(persistence.encode_save(self.sample))
        self.session.stage()
        self.public.unlink()
        self.put_standard(4, standard(6))
        self.assertEqual(collection.collect(self.session), live.Collection())
        self.assertFalse(self.public.exists())
        self.assertEqual(sessions._standard(self.session.standard, 4), standard(6))
        self.assertTrue(self.settled())
        (self.folder / "s40.dat").unlink()
        self.assertFalse(self.settled())
        self.assertTrue(collection.collect(self.session).problems)

    def test_noop_v2_resave_records_the_exact_existing_file(self):
        source = persistence.encode_save(self.sample)
        self.public.write_bytes(source)
        self.session.stage()
        self.put_bank(1, 4, 1, (live._pack(self.sample), self.sample.fac))
        self.assertEqual(collection.collect(self.session), live.Collection())
        self.assertEqual(self.public.read_bytes(), source)
        self.assertTrue(self.settled())
        self.public.write_bytes(persistence.encode_save(self.xl))
        self.assertFalse(self.settled())
        result = collection.collect(self.session)
        self.assertEqual(len(result.recovered), 1)
        self.assertEqual(persistence.load_save(result.recovered[0][1]), live._for_game(self.sample))
        self.assertEqual(persistence.load_save(self.public), self.xl)
        self.assertTrue(self.settled())

    def test_receipt_write_failure_restores_standard_and_can_retry_both_modes(self):
        self.put_standard(4, standard(1))
        self.session.stage()
        self.save_both()
        move = xl_standard._move

        def block_receipt(source, target):
            if target.suffix == ".numbered":
                raise OSError("no receipt space")
            move(source, target)

        with patch.object(xl_standard, "_move", block_receipt):
            report = collection.collect(self.session)
        self.assertEqual(len(report.problems), 2)
        self.assertFalse(list(self.folder.glob(".xl-copy-*")))
        self.assertEqual(sessions._standard(self.session.standard, 4), standard(1))
        self.assertEqual(persistence.load_save(self.public), replace(self.xl, seed=73))
        self.assertFalse(self.settled())
        self.assertEqual(collection.collect(self.session), live.Collection((self.native,)))
        self.assertTrue(self.settled())

    def test_older_inactive_run_wins_only_its_newer_row(self):
        other = replace(self.session, run=self.session.run.with_name("second"))
        other.run.mkdir()
        for index, session in enumerate((self.session, other)):
            self.folder = session.directory
            session.stage()
            self.put_bank(0, 4, 1, standard(index))
            self.put_bank(1, 4, 1, self.large(index))
            early, late = 100 + index * 10, 300 - index * 100
            os.utime(self.folder / "s41.ok", (late, late))
            os.utime(self.folder / "x41.ok", (early, early))
        with live.collection_lock(self.session.saves):
            results = collection.collect_locked([other, self.session], self.session.saves)
        self.assertEqual(results[self.session.run].written, (self.native,))
        self.assertEqual(results[other.run].written, (self.public,))
        self.assertEqual(sessions._standard(self.session.standard, 4), standard(0))
        self.assertEqual(persistence.load_save(self.public), replace(self.xl, seed=1))
        self.assertEqual(self.native.stat().st_mtime, 300)
        self.assertEqual(self.public.stat().st_mtime, 110)
        self.assertEqual(sessions._standard(results[other.run].recovered[0][1].parent, 4), standard(1))
        self.assertEqual(persistence.load_save(results[self.session.run].recovered[0][1]), replace(self.xl, seed=0))
        self.assertTrue(self.settled(self.session))
        self.assertTrue(self.settled(other))

    def test_direct_skirmish_and_integrated_game_compete_by_turn_in_each_xl_row(self):
        session = self.session
        legacy = session.run.parent / "legacy"
        live.prepare_slots(legacy, session.saves)
        session.stage()
        for slot in (3, 4):
            live.stage_slot(legacy, slot, replace(self.sample, seed=100 + slot))
            self.put_bank(1, slot, 1, self.large(200 + slot))
            earlier, later = (500, 200) if slot == 3 else (250, 600)
            os.utime(legacy / f"{slot}.ok", (earlier, earlier))
            os.utime(self.folder / f"x{slot}1.ok", (later, later))
        with live.collection_lock(session.saves):
            games, old = collection.collect_together_locked([session], session.saves, [legacy])
            self.assertTrue(live.settled(legacy, session.saves))
            self.assertTrue(collection.settled_locked(session))
        self.assertEqual(old[legacy].written, (session.saves / "3.chdsav",))
        self.assertEqual(games[session.run].written, (self.public,))
        self.assertEqual([persistence.load_save(session.saves / f"{slot}.chdsav").seed for slot in (3, 4)],
                         [103, 204])
        self.assertEqual(persistence.load_save(old[legacy].recovered[0][1]).seed, 104)
        self.assertEqual(persistence.load_save(games[session.run].recovered[0][1]).seed, 203)

    def test_skipped_rows_and_receipt_retry_protect_files(self):
        self.public.write_bytes(b"malformed XL input")
        self.put_standard(4, (standard(1)[0], standard(0)[1]))
        self.assertEqual(len(self.session.stage().skipped), 2)
        self.save_both()
        with patch.object(collection._Receipt, "write", side_effect=OSError("interruption")):
            self.assertEqual(len(collection.collect(self.session).problems), 2)
        self.assertFalse(self.settled())
        first = set(self.session.saves.parent.rglob("recovered-slot-*"))
        self.assertEqual(len(first), 2)
        self.assertEqual(len(collection.collect(self.session).recovered), 2)
        self.assertEqual(set(self.session.saves.parent.rglob("recovered-slot-*")), first)
        self.assertEqual(self.public.read_bytes(), b"malformed XL input")
        self.assertEqual(self.native.read_bytes(), standard(1)[0])
        self.assertEqual(self.native.with_suffix(".fac").read_bytes(), standard(0)[1])
        self.assertTrue(self.settled())

    def test_a_partial_bank_does_not_hide_the_earlier_turn_or_release_the_session(self):
        self.session.stage()
        self.save_both()
        self.put_bank(0, 4, 2, standard(5))
        (self.folder / "s40.ok").rename(self.folder / "s40.tmp")
        (self.folder / "x41.fac").unlink()
        report = collection.collect(self.session)
        self.assertEqual(report.written, (self.native,))
        self.assertEqual(sessions._standard(self.session.standard, 4), standard(3))
        self.assertFalse(self.public.exists())
        self.assertTrue(any("XL row 4" in line for line in report.problems))
        self.assertTrue(any("Standard row 4" in line for line in report.problems))
        self.assertFalse(self.settled())

    def test_a_receipt_before_cleanup_finishes_only_its_own_transaction(self):
        self.put_standard(4, standard(1))
        self.session.stage()
        self.put_bank(0, 4, 1, standard(2))
        with patch.object(xl_standard._Transaction, "_discard", side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            collection.collect(self.session)
        pending = self.session.standard / "4.tmp"
        self.assertTrue((pending / "old.dat").is_file())
        self.assertFalse(self.settled())
        self.assertFalse(collection.collect(self.session).problems)
        self.assertFalse(pending.exists())
        self.assertTrue(self.settled())

    def test_a_modified_receipt_cannot_authorize_cleanup_or_another_write(self):
        self.session.stage()
        self.put_bank(0, 4, 1, standard(2))
        self.assertFalse(collection.collect(self.session).problems)
        path = self.folder / ".s4.numbered"
        path.write_bytes(path.read_bytes()[:-1])
        self.put_standard(4, standard(5))
        self.assertFalse(self.settled())
        report = collection.collect(self.session)
        self.assertTrue(report.problems)
        self.assertFalse(report.recovered)
        self.assertEqual(sessions._standard(self.session.standard, 4), standard(5))

    def test_session_binding_and_bank_variation_during_collection(self):
        self.session.stage()
        self.put_bank(0, 4, 1, standard(2))
        real_read = sessions.read_slot
        iterations = 0

        def intervene(directory, mode, slot):
            nonlocal iterations
            if (mode, slot) == (0, 4):
                iterations += 1
                if iterations == 2:
                    self.put_bank(0, 4, 2, standard(3))
            return real_read(directory, mode, slot)

        with patch.object(sessions, "read_slot", intervene):
            self.assertTrue(collection.collect(self.session).problems)
        self.assertFalse(self.native.exists())
        with self.assertRaises(ValueError):
            collection.collect_locked([self.session], self.session.saves.with_name("other"))
        record = self.folder / sessions._INITIAL
        record.write_bytes(record.read_bytes()[:-1])
        self.assertTrue(collection.collect(self.session).problems)
        self.assertFalse(self.native.exists())
        self.assertFalse(self.settled())


if __name__ == "__main__":
    unittest.main()
