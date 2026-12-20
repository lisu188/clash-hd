"""Synthetic, source-only guards for the optional local waypoint CPU probe."""
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import completehd_waypoint_probe as probe


class WaypointGuards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probe.synthetic()

    def change(self, save, offset, value):
        inputs = list(self.data)
        buf = bytearray(inputs[save])
        buf[probe.RECORD + offset] = value
        inputs[save] = bytes(buf)
        return inputs

    def test_synthetic_paths(self):
        self.assertEqual(probe.verify_saves(*self.data), list(range(332, 720)))
        self.assertEqual(probe.RECORD, 147190)
        for data, route, start in ((self.data[1], probe.SOUTH, (66, 32)),
                                   (self.data[3], probe.NORTH, (65, 34))):
            for i, step in enumerate((*route, (*start, 0))):
                self.assertEqual(struct.unpack_from("<BBH", data, probe.RECORD + 320 + i*4), step)

    def test_rejects_nonempty_or_damaged_records(self):
        with self.assertRaisesRegex(ValueError, "full native DAT"):
            probe.army_state(self.data[0][:-1])
        for i in range(4):
            with self.subTest(save=i), self.assertRaisesRegex(ValueError, "empty queues"):
                probe.verify_saves(*self.change(i, 316, 1))
            for offset in (0, 2, 14, 45, 76, 107):
                with self.subTest(save=i, offset=offset), self.assertRaisesRegex(ValueError, "army"):
                    probe.verify_saves(*self.change(i, offset, 0xFE))

    def test_prefix_and_last_inactive_byte(self):
        for offset in range(320, 332):
            with self.subTest(offset=offset), self.assertRaisesRegex(ValueError, "prefix"):
                probe.verify_saves(*self.change(2, offset, 0xFE))
        start, first, _, last = self.data
        changed = self.change(1, 719, 1)[1]
        self.assertEqual(probe.verify_saves(start, first, changed, last), [719])
        with self.assertRaisesRegex(ValueError, "prefix"):
            probe.verify_saves(start, first, first, last)

    def test_column_storage_and_edge_padding(self):
        mask = bytearray(1300)
        mask[0] = 2
        mask[13 * 99 + 12] = 0xF8  # y=99 plus four padding bits
        mask[13 * 5 + 2] = 1 << 3
        cells = probe.explored(mask)
        self.assertEqual(len(cells), 10000)
        self.assertEqual([i for i, seen in enumerate(cells) if seen], [100, 1905, 9999])
        for bad in (mask[:-1], mask + b"x"):
            with self.assertRaisesRegex(ValueError, "exploration mask"):
                probe.explored(bad)
        totals = [sum(probe.explored(data[16 + 0x22331:16 + 0x22331 + 1300])) for data in self.data]
        self.assertEqual(totals, [0, 37, 37, 37])

    def test_identity_checks_precede_image_loading(self):
        inputs = (b"one", b"two", b"three")
        with patch.object(probe.recipe.pe, "inspect_pe") as inspect:
            with self.assertRaisesRegex(ValueError, "game images"):
                probe.audit(inputs)
            with patch.object(probe, "IMAGES", tuple(map(probe.digest, inputs))):
                with self.assertRaisesRegex(ValueError, "game images"):
                    probe.audit(inputs[::-1])
                with self.assertRaisesRegex(ValueError, "DAT inputs"):
                    probe.audit(inputs, self.data)
            inspect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
