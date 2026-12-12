"""Source-only checks for in-game Save and Load at 1920x1080."""

import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import complete_center_slots as slots


class CenterSlots(unittest.TestCase):
    def setUp(self):
        self.edits = {va: new for va, _, new, _ in slots.coordinate_edits()}

    def test_exactly_one_translation_of_visible_coordinates(self):
        end = 0
        self.assertEqual(len(slots.coordinate_edits()), 15)
        for va, old, new, purpose in sorted(slots.coordinate_edits()):
            self.assertGreaterEqual(va, end, purpose)
            self.assertEqual(len(old), len(new), purpose)
            self.assertNotEqual(old, new, purpose)
            end = va + len(old)
        # Native offscreen scroll must stay at the original origin.
        self.assertFalse(any(0x444E00 <= va < 0x444E4A for va in self.edits))

        def value(address):
            return int.from_bytes(self.edits[address][-4:], "little")

        self.assertEqual((value(0x444E82) + 278 // 2, value(0x444E75) + 378 // 2), (960, 540))
        self.assertEqual((value(0x517E00), value(0x517E04)), (862, 663))
        self.assertEqual((value(0x517E35), value(0x517E39)), (917, 662))
        self.assertEqual((value(0x444861), value(0x44485C), value(0x444856)), (884, 1050, 437))
        self.assertEqual((value(0x444F7E), value(0x444F89), value(0x444F9C)), (884, 1050, 442))
        self.assertEqual(self.edits[0x444FA9], bytes.fromhex("31d2f7f190"))

    def test_calls_reuse_installed_cursor_and_copy_code(self):
        for va, expected in ((0x444807, 0x643760), (0x444826, 0x643781)):
            opcode, displacement = struct.unpack("<Bi", self.edits[va])
            self.assertEqual(opcode, 0xE8)
            self.assertEqual(va + 5 + displacement, expected)


if __name__ == "__main__":
    unittest.main()
