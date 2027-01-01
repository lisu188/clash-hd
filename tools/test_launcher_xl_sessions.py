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
    snapshot = synthetic_snapshot()
    native = bytearray(snapshot.native_state)
    struct.pack_into("<II", native, 140000, 50, 40)
    struct.pack_into("<i", native, 140017, mission)
    struct.pack_into("<ii", native, 586374, -1, -1)
    native[556374:576374] = b"\xff" * 20000
    for army, (x, y) in enumerate(((49, 39), (10, 7))):
        struct.pack_into("<hh", native, persistence.ARMY_BASE + army * persistence.ARMY_STRIDE, x, y)
        struct.pack_into("<H", native, 556374 + (100 * x + y) * 2, army)
    return snapshot.label + native, snapshot.fac.replace(b"misja -1", f"misja {mission}".encode("ascii"))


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
    def test_checksum_cannot_admit_inconsistent_standard_saves(self):
        good = standard(1)
        sessions.stage_pair(self.folder, slots.STANDARD, 2, *good)
        binary, fac = good
        ai = persistence.PLAYER_BASE + persistence.PLAYER_STRIDE
        for offset, fmt, value in ((140008, "i", -1), (ai + 15, "i", 12435439),
                                   (ai + 19, "i", 40), (147139, "i", 4), (147143, "i", -1),
                                   (persistence.ARMY_BASE + 4, "B", 3),
                                   (persistence.ARMY_BASE + 8, "B", 1),
                                   (556374 + (4900 + 39) * 2, "H", 1),
                                   (576374 + 4900 + 39, "B", 4), (586374, "i", 50)):
            with self.subTest(offset=offset):
                data = bytearray(binary)
                struct.pack_into("<" + fmt, data, 16 + offset, value)
                self.put_bank(0, 2, 1, (bytes(data), fac))
                result = sessions.read_slot(self.folder, 0, 2)
                self.assertEqual(result.current.generation, 0)
                self.assertTrue(result.problems)

    def test_valid_campaign_and_free_game_use_native_stride_and_origins(self):
        for slot, mission in enumerate((-1, 0, 1, 19)):
            binary, fac = standard(mission)
            data = bytearray(binary)
            struct.pack_into("<ii", data, 16 + persistence.PLAYER_BASE + 15, 41, 33)
            sessions.stage_pair(self.folder, 0, slot, bytes(data), fac)
            self.assertEqual(sessions.read_slot(self.folder, 0, slot).current.binary, bytes(data))

    def test_campaign_can_start_with_player_one_and_retain_event_history(self):
        binary, fac = standard(15)
        data = bytearray(binary)
        start, size = 16 + persistence.PLAYER_BASE, persistence.PLAYER_STRIDE
        data[start + size:start + size * 3] = data[start:start + size * 2]
        data[start:start + size] = bytes(size)
        struct.pack_into("<ii", data, 16 + 147139, 1, 1)
        for army in range(2):
            pos = 16 + persistence.ARMY_BASE + army * persistence.ARMY_STRIDE
            data[pos + 4] = data[pos + 8] = army + 1
        fac = fac.replace(b"gracz 1", b"gracz 2").replace(b"gracz 0", b"gracz 1")
        fac += b"(wyznaczony gracz 2 15) (usunieto armie 499) (zbudowano zamek 99)"
        sessions.stage_pair(self.folder, 0, 0, bytes(data), fac)
        self.assertEqual(sessions.read_slot(self.folder, 0, 0).current.fac, fac)
        for event in (b"(wyznaczony gracz 0 15)", b"(wyznaczony zamek 1 4)",
                      b"(wyznaczony zamek 100 15)", b"(usunieto armie 500)"):
            with self.subTest(event=event), self.assertRaises(ValueError):
                sessions.stage_pair(self.folder, 0, 1, bytes(data), fac + event)

    def test_invalid_facts_never_stage_or_replace_a_completed_bank(self):
        binary, fac = standard(1)
        sessions.stage_pair(self.folder, 0, 8, binary, fac)
        for invalid in (standard(0)[1], fac.replace(b"chrzesc 0", b"chrzesc 1"),
                        fac + b"(misja 1)", fac + b"(gameinfo gracz 0 komputer 0 inteligencja 1 chrzesc 0)",
                        fac + b"(pulapka 49 40)", fac + b"(schemat 3 0 1)",
                        fac + b"(port 50 0)", fac + b"(zbudowano zamek 100)", fac + b"(",
                        fac.replace(b"(initial-fact)", b""), b"(initial-fact) (misja 1)"):
            with self.subTest(fac=invalid):
                self.put_bank(0, 8, 1, (binary, invalid))
                self.assertEqual(sessions.read_slot(self.folder, 0, 8).current.generation, 0)
                with self.assertRaises(ValueError):
                    sessions.stage_pair(self.folder, 0, 7, binary, invalid)
        self.assertFalse((self.folder / "s70.ok").exists())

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
    def test_mismatched_mission_and_broken_camera_are_skipped_not_empty(self):
        binary, fac = standard(1)
        changed = bytearray(binary)
        struct.pack_into("<i", changed, 16 + persistence.PLAYER_BASE + persistence.PLAYER_STRIDE + 15, 12435439)
        self.put_standard(1, (bytes(changed), fac))
        self.put_standard(2, (binary, standard(0)[1]))
        self.put_standard(3, (binary, fac.replace(b"chrzesc 0", b"chrzesc 1")))
        self.put_standard(4, (binary, fac))
        result = self.session.stage()
        self.assertEqual(result.staged, ((0, 4),))
        self.assertEqual([(mode, row) for mode, row, _ in result.skipped], [(0, 1), (0, 2), (0, 3)])
        for (_, row, reason), field in zip(result.skipped, ("camera", "mission", "players"), strict=True):
            self.assertIn(field, reason)
            self.assertEqual(self.session.baselines()[(0, row)], sessions.Baseline(None, None))
        self.assertEqual((self.session.standard / "1.dat").read_bytes(), changed)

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
