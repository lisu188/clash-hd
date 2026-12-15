"""Public fixtures. No original executable or saves needed."""
import struct
import unittest
from unittest.mock import patch

import completehd_fog_entry as fog


class EntryFogTests(unittest.TestCase):
    def test_all_player_combinations_and_column_padding(self):
        for mask in range(32):
            with self.subTest(mask=mask):
                before = fog.synthetic(mask)
                after = fog.expected(before)
                self.assertEqual(len(after), 586414)
                for player in range(5):
                    a, b = fog.banks(before)[player], fog.banks(after)[player]
                    if mask & (1 << player):
                        self.assertEqual(a, b)
                    else:
                        self.assertEqual(fog.counts(after)[player], 10000)
                        for x in range(100):
                            last = x*13 + 12
                            self.assertEqual(b[last-12:last], b"\xff"*12)
                            self.assertEqual(b[last], (a[last] & 0xF0) | 15)

    def test_nonzero_controller_and_empty_bank(self):
        data = bytearray(fog.synthetic(0))
        struct.pack_into("<I", data, 16+140051+3*1423, 0x100)
        offset = 16+140081+3*1423
        data[offset:offset+1300] = bytes(1300)
        self.assertEqual(fog.counts(fog.expected(data)), [10000, 10000, 10000, 0, 10000])

    def test_single_bit_on_any_player_or_in_padding_is_rejected(self):
        start = fog.synthetic(5)
        after = fog.expected(start)
        for i in range(5):
            for bit in (1, 8, 128):
                changed = bytearray(after)
                changed[16+140081+i*1423+1299] ^= bit
                with self.assertRaisesRegex(ValueError, "original fog differs"):
                    fog.compare_saves(start, changed, after)
                with self.assertRaisesRegex(ValueError, "HD fog differs"):
                    fog.compare_saves(start, after, changed)

    def test_both_outputs_cannot_agree_on_an_incorrect_mask(self):
        start = fog.synthetic(1)
        with self.assertRaisesRegex(ValueError, "original fog differs"):
            fog.compare_saves(start, start, start)
        after = bytearray(fog.expected(start))
        after[16+140051] = 0
        with self.assertRaisesRegex(ValueError, "changed a controller"):
            fog.compare_saves(start, after, after)

    def test_camera_is_separate_from_fog(self):
        start = fog.synthetic(13)
        original = fog.expected(start)
        hd = bytearray(original)
        struct.pack_into("<II", hd, 16+140008, 51, 23)
        result = fog.compare_saves(start, original, hd)
        self.assertEqual(result["matching_fog_bytes"], 6500)
        self.assertNotEqual(result["dat_sha256"][1], result["dat_sha256"][2])

    def test_single_use_images_are_still_checked_after_authentication(self):
        images = (b"original", b"hd")
        with patch.object(fog, "IMAGES", tuple(map(fog.digest, images))), \
                patch.object(fog.recipe.pe, "inspect_pe", side_effect=ValueError("not a PE")) as inspect:
            with self.assertRaisesRegex(ValueError, "not a PE"):
                fog.audit(iter(images))
            inspect.assert_called_once_with(images[0])

    def test_malformed_inputs_fail_before_execution(self):
        with self.assertRaisesRegex(ValueError, "pinned"):
            fog.audit([b"wrong", b"wrong"])
        for value in (True, -1, 32):
            with self.assertRaises(ValueError):
                fog.synthetic(value)
        data = bytearray(fog.synthetic(0))
        struct.pack_into("<I", data, 16+140004, 99)
        for wrong in (data, data[:-1]):
            with self.assertRaisesRegex(ValueError, "100x100 DAT"):
                fog.expected(wrong)


if __name__ == "__main__":
    unittest.main()
