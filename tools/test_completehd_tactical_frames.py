"""Synthetic tests for the comparison of two Complete HD battle entries."""

import unittest
from pathlib import Path

import numpy as np

import battle_cursor_audit as cursors
import completehd_tactical_frames as frames


W, H = cursors.WIDTH, cursors.HEIGHT
SWORD = {(0, 0): 117, (1, 0): 119, (29, 28): 121}
POINTER = {(0, 0): 51, (28, 26): 55}
CONTROLS = {970 * W + 1778: 43, 1063 * W + 1903: 44}


def with_cursor(data, sprite, x, y):
    result = bytearray(data)
    for (dx, dy), value in sprite.items():
        result[(y + dy) * W + x + dx] = value
    return bytes(result)


def board(width=16):
    data = np.zeros((H, W), np.uint8)
    data[316:764, 896 - 32 * width:896 + 32 * width] = 10
    return data.tobytes()


def entry(data):
    out = bytearray(with_cursor(data, SWORD, 896, 540))
    for pos, index in CONTROLS.items():
        out[pos] = index
    out[1072 * W + 960] = 42
    return bytes(out)


def corrupt(data, x, y):
    result = bytearray(data)
    result[y * W + x] ^= 1
    return bytes(result)


class TacticalFrames(unittest.TestCase):
    def test_both_centered_widths(self):
        for width, x0, x1 in ((16, 384, 1407), (20, 256, 1535)):
            backing = board(width)
            result = frames.battle_entry(backing, entry(backing), CONTROLS, SWORD, width)
            self.assertEqual(result["bounds"], [x0, 316, x1, 763])
            self.assertEqual(result["sword"], [896, 540])
            self.assertEqual(result["caption_changes"], 1)

    def test_invalid_width_and_missing_row(self):
        original = board()
        for width in (0, True, 21, 17):
            with self.assertRaises(ValueError):
                frames.board_bounds(original, width)
        rows = np.frombuffer(original, np.uint8).reshape((H, W)).copy()
        rows[500, :] = 0
        with self.assertRaisesRegex(ValueError, "vertical"):
            frames.board_bounds(rows.tobytes(), 16)

    def test_misplaced_field_and_nonempty_padding(self):
        shifted = np.roll(np.frombuffer(board(), np.uint8), 1).tobytes()
        for backing in (shifted, corrupt(board(), 33, 330), corrupt(board(), 420, 765)):
            with self.assertRaisesRegex(ValueError, "field extent"):
                frames.battle_entry(backing, entry(backing), CONTROLS, SWORD, 16)

    def test_rejects_stray_pixel_wrong_button_and_missing_caption(self):
        data = board()
        primary = entry(data)
        for x, y in ((0, 0), (575, 420), (1800, 750), (1778, 970), (1919, 1079)):
            with self.subTest(x=x, y=y), self.assertRaises(ValueError):
                frames.battle_entry(data, corrupt(primary, x, y), CONTROLS, SWORD, 16)

        missing = bytearray(primary)
        missing[1072 * W + 960] = 0
        with self.assertRaisesRegex(ValueError, "missing battle caption"):
            frames.battle_entry(data, bytes(missing), CONTROLS, SWORD, 16)

    def test_full_sword_must_be_inside_field(self):
        data = board()
        with self.assertRaisesRegex(ValueError, "incomplete"):
            frames.battle_entry(data, corrupt(entry(data), 925, 568), CONTROLS, SWORD, 16)
        with self.assertRaisesRegex(ValueError, "outside field"):
            frames.battle_entry(data, with_cursor(data, SWORD, 1400, 540), CONTROLS, SWORD, 16)

    def test_exact_map_redraw_and_pointer(self):
        backing = board()
        image = with_cursor(backing, POINTER, 960, 466)
        self.assertEqual(frames.map_return(backing, image, image, POINTER), [960, 466])
        wrong = corrupt(image, 700, 500)
        with self.assertRaisesRegex(ValueError, "changed between"):
            frames.map_return(backing, image, wrong, POINTER)
        with self.assertRaisesRegex(ValueError, "outside its pointer"):
            frames.map_return(backing, wrong, wrong, POINTER)
        duplicate = with_cursor(image, POINTER, 896, 540)
        with self.assertRaisesRegex(ValueError, "more than one"):
            frames.map_return(backing, duplicate, duplicate, POINTER)

    def test_sword_must_not_wrap_into_another_row(self):
        good = with_cursor(board(), SWORD, W - 30, H - 29)
        self.assertEqual(cursors.find_cursor(good, SWORD)[0], (W - 30, H - 29))
        wrapped = with_cursor(board(), SWORD, W - 29, 450)
        self.assertIsNone(cursors.find_cursor(wrapped, SWORD)[0])
        partial = with_cursor(board(), {(0, 0): 117, (1, 0): 119}, 100, H - 28)
        self.assertIsNone(cursors.find_cursor(partial, SWORD)[0])
        with self.assertRaises(ValueError):
            cursors.find_cursor(good[:-1], SWORD)

    def test_pair_exposes_cursors_and_rejects_even_one_changed_label_pixel(self):
        first = dict(sword=[896, 540], map_pointer=[896, 540])
        second = dict(sword=[960, 466], map_pointer=[960, 466])
        text = bytes((0, 42, 0))
        frames._check_pair([first, second], [text, text])
        with self.assertRaisesRegex(ValueError, "different battle captions"):
            frames._check_pair([first, second], [text, bytes((0, 43, 0))])
        for field in ("sword", "map_pointer"):
            bad = dict(second)
            bad[field] = [897, 540]
            with self.assertRaisesRegex(ValueError, "overlapping " + field):
                frames._check_pair([first, bad], [text, text])

    def test_duplicate_directory_and_unknown_resources(self):
        with self.assertRaisesRegex(ValueError, "different capture"):
            frames.compare(Path("."), Path("."), b"", 16)
        with self.assertRaisesRegex(ValueError, "unknown artwork"):
            frames.compare(Path("."), Path("tools"), b"", 16)


if __name__ == "__main__":
    unittest.main()
