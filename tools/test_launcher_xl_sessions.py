"""Synthetic Standard and XL bank fixtures. No game or real save directory is opened."""

from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.launcher import xl_sessions as sessions
from src.world200 import live_slots as live, persistence, xl_slots as slots
from tools.test_world200_persistence import synthetic_snapshot


def standard(mission=-1):
    binary = bytearray(slots.DAT_BYTES)
    binary[:16] = b"synthetic-only!!"
    struct.pack_into("<II", binary, 140016, 100, 100)
    struct.pack_into("<i", binary, 140033, mission)
    return bytes(binary), f"(initial-fact)\n(misja {mission})\n".encode("ascii")


class Fixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.session = sessions.Session(root / "run", root / "game", root / "profile" / "saves" / "world200")
        self.session.run.mkdir()
        self.session.standard.mkdir(parents=True)
        self.session.saves.mkdir(parents=True)
        self.folder = self.session.directory
        self.sample = synthetic_snapshot()

    def put_standard(self, slot, pair):
        for ext, data in zip(("dat", "fac"), pair):
            (self.session.standard / f"{slot}.{ext}").write_bytes(data)

    def put_bank(self, mode, slot, generation, pair):
        name = slots.stem(mode, slot, generation & 1)
        marker = slots.encode_marker(mode, slot, generation, *pair)
        for ext, data in zip((slots.extension(mode), "fac", "ok"), (*pair, marker)):
            (self.folder / f"{name}.{ext}").write_bytes(data)


class BankTests(Fixture):
    def test_same_row_and_name_stay_separate_and_visible_in_both_banks(self):
        first = standard(19)
        large = live._pack(self.sample), self.sample.fac
        self.assertEqual(first[0][:16], large[0][:16])
        sessions.stage_pair(self.folder, slots.STANDARD, 9, *first)
        sessions.stage_pair(self.folder, slots.XL, 9, *large)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()),
                         ["s90.dat", "s90.fac", "s90.ok", "x90.bin", "x90.fac", "x90.ok"])
        for mode, pair in ((slots.STANDARD, first), (slots.XL, large)):
            result = sessions.read_slot(self.folder, mode, 9)
            self.assertEqual(result.problems, ())
            self.assertEqual(result.current.generation, 0)
            self.assertEqual((result.current.binary, result.current.fac), pair)
            with self.assertRaises(FileExistsError):
                sessions.stage_pair(self.folder, mode, 9, *pair)

    def test_newest_generation_wins_even_with_an_older_timestamp(self):
        self.folder.mkdir()
        self.put_bank(0, 0, 1, standard(1))
        self.put_bank(0, 0, 2, standard(2))
        os.utime(self.folder / "s00.ok", (50, 50))
        current = sessions.read_slot(self.folder, 0, 0).current
        self.assertEqual((current.generation, current.saved), (2, 50_000_000_000))
        self.assertEqual((current.binary, current.fac), standard(2))

    def test_interruption_or_swapped_facts_preserves_the_previous_complete_bank(self):
        self.folder.mkdir()
        self.put_bank(0, 3, 1, standard(1))
        for ext, damaged in (("dat", b"short"), ("fac", standard(3)[1]), ("ok", b"short"), ("ok", None)):
            self.put_bank(0, 3, 2, standard(2))
            path = self.folder / ("s30." + ext)
            if damaged is None:
                path.rename(self.folder / "s30.tmp")
            else:
                path.write_bytes(damaged)
            with self.subTest(ext=ext, absent=damaged is None):
                result = sessions.read_slot(self.folder, 0, 3)
                self.assertEqual(result.current.generation, 1)
                self.assertTrue(result.problems)
        (self.folder / "s31.fac").unlink()
        self.assertIsNone(sessions.read_slot(self.folder, 0, 3).current)

    def test_a_valid_checksum_does_not_override_invalid_xl_facts(self):
        pair = live._pack(self.sample), self.sample.fac
        sessions.stage_pair(self.folder, slots.XL, 0, *pair)
        self.put_bank(slots.XL, 0, 1, (pair[0], b"(misja 1)\n"))
        result = sessions.read_slot(self.folder, slots.XL, 0)
        self.assertEqual(result.current.generation, 0)
        self.assertIn("FAC", result.problems[0])

    def test_no_restage_into_occupied_bank_or_partial_marker(self):
        self.folder.mkdir()
        (self.folder / "s41.tmp").write_bytes(b"partial")
        with self.assertRaises(FileExistsError):
            sessions.stage_pair(self.folder, 0, 4, *standard())
        with self.assertRaisesRegex(OSError, "interrupted"), \
                patch.object(live.os, "fsync", side_effect=[None, None, OSError("interrupted")]):
            sessions.stage_pair(self.folder, 0, 0, *standard())
        self.assertEqual([p.name for p in self.folder.iterdir()], ["s41.tmp"])


class StagingTests(Fixture):
    def test_native_paths_use_the_ansi_byte_limit_and_roundtrip_without_replacement(self):
        prefix = str(self.session.run) + os.sep
        with patch.object(sessions, "_ANSI", "utf-8"):
            path = Path(prefix + "ś" + "a" * (238 - len(prefix.encode())))
            sessions.check_executable_path(path)
            with self.assertRaisesRegex(ValueError, "240 bytes"):
                sessions.check_executable_path(Path(str(path) + "b"))
        with patch.object(sessions, "_ANSI", "cp1252"):
            with self.assertRaisesRegex(ValueError, "ANSI"):
                sessions.check_executable_path(self.session.run / "ś.exe")
        for path in (Path("relative.exe"), self.session.run / ".." / "game.exe"):
            with self.assertRaisesRegex(ValueError, "absolute"):
                sessions.check_executable_path(path)

    def test_one_private_set_for_both_modes_and_no_managed_changes(self):
        self.put_standard(3, standard(8))
        xl = self.session.saves / "3.chdsav"
        persistence.save_atomic(xl, self.sample)
        for name in ("10.chdsav", "recovered-slot-3-a.chdsav"):
            (xl.parent / name).write_bytes(xl.read_bytes())
        original = xl.read_bytes()
        self.assertEqual(self.session.stage(), sessions.Staging(((0, 3), (1, 3)), ()))
        self.assertEqual(len(self.session.baselines()), 20)
        self.assertEqual(self.session.baselines()[(1, 8)], sessions.Baseline((), None))
        self.assertEqual(self.session.baselines()[(0, 3)].destination, sessions._digests(*standard(8)))
        self.assertEqual(self.session.baselines()[(1, 3)].destination, sessions._digests(original))
        self.assertEqual(self.session.baselines()[(1, 3)].staged,
                         sessions.read_slot(self.folder, 1, 3).current.digest)
        self.put_bank(0, 3, 1, standard(9))
        with self.assertRaises(FileExistsError):
            self.session.stage()
        self.assertEqual(sessions.read_slot(self.folder, 0, 3).current.generation, 1)
        self.assertEqual(sessions._standard(self.session.standard, 3), standard(8))
        self.assertEqual(xl.read_bytes(), original)

    def test_invalid_missing_linked_and_pending_pairs_never_become_empty_targets(self):
        self.put_standard(0, standard(20))
        self.put_standard(1, standard())
        (self.session.standard / "1.fac").unlink()
        self.put_standard(2, standard())
        (self.session.standard / "2.tmp").mkdir()
        self.put_standard(3, standard())
        os.link(self.session.standard / "3.fac", self.session.run / "linked")
        (self.session.saves / "9.chdsav").write_bytes(b"damaged")
        staged = self.session.stage()
        self.assertEqual(staged.staged, ())
        blocked = [(0, 0), (0, 1), (0, 2), (0, 3), (1, 9)]
        self.assertEqual([(mode, slot) for mode, slot, _ in staged.skipped], blocked)
        for row in blocked:
            self.assertEqual(self.session.baselines()[row], sessions.Baseline(None, None))

    def test_reject_corrupt_partial_or_redirected_launch_records(self):
        self.session.stage()
        record = self.folder / sessions._INITIAL
        with self.assertRaisesRegex(ValueError, "destination"):
            replace(self.session, saves=self.session.saves.with_name("other")).baselines()
        data = bytearray(record.read_bytes())
        data[-33] ^= 1
        for blob in (data, data[:-1]):
            record.write_bytes(blob)
            with self.assertRaisesRegex(ValueError, "fingerprint"):
                self.session.baselines()
        record.unlink()
        with self.assertRaises(FileNotFoundError):
            self.session.baselines()

    def test_reject_overlapping_installation_and_private_outputs(self):
        for other in (replace(self.session, run=self.session.standard),
                      replace(self.session, saves=self.session.clash_dir / "saves" / "xl"),
                      replace(self.session, saves=self.session.run / "saves" / "xl")):
            with self.assertRaisesRegex(ValueError, "separate"):
                other.stage()
        self.assertFalse(self.folder.exists())


if __name__ == "__main__":
    unittest.main()
