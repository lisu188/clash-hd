"""Private slot framing, file pairing and alternating writes on synthetic data."""
from __future__ import annotations

from pathlib import Path
import struct
import sys
import unittest
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.world200 import xl_slots as slots


def binary(mode, *, width=None, height=None, mission=-1):
    raw = bytearray(slots.SIZES[mode])
    raw[:16] = b"an identical row"
    size = 200 if mode else 100
    struct.pack_into("<II", raw, 140016, width if width is not None else size,
                     height if height is not None else size)
    struct.pack_into("<i", raw, 140033, mission)
    return bytes(raw)


class SlotTests(unittest.TestCase):
    def test_equal_titles_and_lengths_do_not_let_another_turn_replace_the_facts(self):
        for mode in (0, 1):
            data = binary(mode)
            fac = b"(initial-fact)\n(tura 26)\n"
            other = fac.replace(b"26", b"42")
            marker = slots.encode_marker(mode, 3, 5, data, fac)
            self.assertEqual(len(marker), 52)
            self.assertEqual(slots.check_marker(marker, mode, 3, 1, data, fac), 5)
            self.assertEqual(struct.unpack("<16s4s8I", marker), (
                data[:16], b"XLS1", mode, 3, 5, len(data), zlib.crc32(data),
                len(fac), zlib.crc32(fac), zlib.crc32(marker[:48])))
            for pair in ((data, other), (data[:-1] + b"X", fac), (data[1:], fac),
                         (data + b"X", fac), (data, b""), (data, fac + b"\0")):
                with self.assertRaises(ValueError):
                    slots.check_marker(marker, mode, 3, 1, *pair)
            for i in range(len(marker)):
                damaged = bytearray(marker)
                damaged[i] ^= 2
                with self.assertRaises(ValueError):
                    slots.check_marker(bytes(damaged), mode, 3, 1, data, fac)

    def test_twenty_distinct_rows_and_two_banks_each(self):
        self.assertEqual({slots.stem(m, s, b) for m in range(2) for s in range(10) for b in range(2)},
                         {f"{kind}{s}{b}" for kind in "sx" for s in range(10) for b in range(2)})
        self.assertEqual([slots.extension(i) for i in range(2)], ["dat", "bin"])
        data, fac = binary(0, width=50, height=25, mission=19), b"(initial-fact)"
        for generation in (0, 1, 2, 0xFFFFFFFF):
            marker = slots.encode_marker(0, 0, generation, data, fac)
            bank = generation & 1
            self.assertEqual(slots.check_marker(marker, 0, 0, bank, data, fac), generation)
            for key in ((0, 0, 1 - bank), (0, 1, bank), (1, 0, bank)):
                with self.assertRaises(ValueError):
                    slots.check_marker(marker, *key, data, fac)
            for bad in (marker[1:], marker + b"\0", bytearray(marker)):
                with self.assertRaises(ValueError):
                    slots.check_marker(bad, 0, 0, bank, data, fac)

    def test_invalid_framing_is_rejected(self):
        for args in ((True, 0, 1), (2, 0, 1), (-1, 0, 1), (1, 10, 0),
                     (0, -1, 1), (0, 9.0, 0), (1, 1, 2)):
            with self.assertRaises(ValueError):
                slots.stem(*args)
        for mode, changes in ((0, {"width": 0}), (0, {"height": 101}), (0, {"mission": 20}),
                              (1, {"width": 100}), (1, {"height": 201}), (1, {"mission": 0})):
            with self.assertRaises(ValueError):
                slots.encode_marker(mode, 0, 1, binary(mode, **changes), b"(initial-fact)")
        for bad in (-1, 1 << 32, True):
            with self.assertRaises(ValueError):
                slots.encode_marker(1, 0, bad, binary(1), b"(initial-fact)")
        with self.assertRaises(ValueError):
            slots.encode_marker(1, 0, 1, binary(1), b"A" * (slots.MAX_FAC_BYTES + 1))


if __name__ == "__main__":
    unittest.main()
