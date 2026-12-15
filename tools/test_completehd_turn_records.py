"""Source-only checks for the turn copy model. No local runtime is used."""

import unittest
from unittest.mock import patch

import completehd_turn_records as turn


def dat(lead=30):
    value = bytearray(turn.fog.synthetic(1))
    start = turn.fog.HEADER + turn.ARMY
    for i in range(500):
        at = start + i*725
        value[at+6:at+8] = b"\xff\xff"
    at = start + 499*725
    value[at:at+725] = turn.synthetic(2)
    value[at+6] = lead
    return value, at


class TurnRecordTests(unittest.TestCase):
    def test_fill_difference_is_exact_for_all_ten_slots(self):
        record = turn.synthetic(1)
        low, high = turn.copied(record, 0), turn.copied(record, 255)
        for i in range(725):
            unit, offset = divmod(i-6, 31)
            lost = {12: 128, 13: 240, 14: 255, 15: 255, 16: 255, 17: 248, 22: 254}
            mask = lost.get(offset, 0) if 0 <= unit < 10 else 0
            self.assertEqual(low[i], record[i] & ~mask)
            self.assertEqual(high[i], record[i] | mask)
        self.assertEqual(len(high), 725)

    def test_full_roster_does_not_read_waypoints_as_an_eleventh_unit(self):
        record = turn.synthetic(10)
        self.assertEqual(turn.copied(record, 85)[316:], record[316:])

    def test_zero_field_and_empty_roster_are_not_a_copy_only_case(self):
        for n in (1, 10):
            data = bytearray(turn.synthetic(n))
            data[6+(n-1)*31+11] = 0
            with self.assertRaisesRegex(ValueError, "random event"):
                turn.copied(data, 0)
        data = bytearray(turn.synthetic(1))
        data[6:8] = b"\xff\xff"
        with self.assertRaisesRegex(ValueError, "inactive"):
            turn.copied(data, 0)

    def test_mixed_byte_is_never_counted_as_temporary_only(self):
        a, start = dat()
        b = a.copy()
        b[start+23] ^= 12
        b[start+24] ^= 1
        b[start+6+9*31+22] ^= 2
        b[16] ^= 1
        roster, info = turn.compare([a, a, a, b])
        self.assertEqual(len(roster), 1)
        self.assertFalse(info["after_dat_identical"])
        self.assertEqual(info["changed_bytes"], 4)
        self.assertEqual(info["outside_armies"], 1)
        self.assertEqual(info["army_bytes"], dict(temporary_only=1, idle_phase=0,
                                                 mixed_phase=1, idle_tick=1, fact_bytes=0))

    def test_phase_and_tick_exception_only_applies_to_the_lead_dragon(self):
        for lead, slot in ((1, 0), (30, 1)):
            a, start = dat(lead)
            for offset in (17, 18, 19, 20, 21):
                b = a.copy()
                b[start+6+31*slot+offset] ^= 1
                with self.assertRaisesRegex(ValueError, "copied field"):
                    turn.compare([a, a, a, b])

    def test_equal_but_incorrect_results_are_rejected(self):
        a, start = dat()
        for ix in (0, 5, 6, 6+12, 6+13, 6+22, 6+31*9+22, 316, 719, 720, 721):
            b = a.copy()
            b[start+ix] ^= 1
            with self.assertRaisesRegex(ValueError, "copied field|fact handle"):
                turn.compare([a, a, b, b])

    def test_entry_mismatch_inactive_record_and_fog_are_rejected(self):
        a, start = dat()
        for ix, expected in ((start+9, "entry"), (start-1, "inactive"),
                             (16+140081+1423*4+12, "fog"), (16+140051, "controller")):
            b = a.copy()
            b[ix] ^= 1
            with self.assertRaisesRegex(ValueError, expected):
                turn.compare([a, b, a, b])

    def test_fact_bytes_are_counted_across_processes(self):
        a, start = dat()
        b = a.copy()
        b[start+724] ^= 8
        _, report = turn.compare([a, b, a, b])
        self.assertEqual(report["army_bytes"]["fact_bytes"], 1)
        self.assertEqual(report["changed_bytes"], 1)
        self.assertFalse(report["after_dat_identical"])

    def test_invalid_images_and_saves_fail_before_cpu_setup(self):
        with patch.object(turn, "replay") as run:
            with self.assertRaisesRegex(ValueError, "pinned"):
                turn.audit([b"bad", b"bad"])
            with patch.object(turn.fog, "IMAGES", ()):
                with self.assertRaisesRegex(ValueError, "100x100 DAT"):
                    turn.audit([], [b""]*4)
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
