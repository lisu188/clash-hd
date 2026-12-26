"""Synthetic fixtures only. No game, desktop or physical input."""
import io
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

import numpy as np
import png

from frame_image import Frame, grab, read_png


def encoded(image):
    stream = io.BytesIO()
    image.save(stream)
    return stream.getvalue()


class FrameTests(unittest.TestCase):
    def test_pitch_and_duplicate_colors_keep_distinct_indices(self):
        palette = bytes([6, 8, 11] * 2 + [1, 2, 3])
        frame = Frame.indexed((2, 2), bytes([1, 2, 99, 2, 0, 98]), palette, pitch=3)
        actual = read_png(encoded(frame), expected=(2, 2))
        self.assertEqual(actual.tobytes(), bytes([1, 2, 2, 0]))
        self.assertEqual(actual.palette, palette)
        self.assertEqual(actual.rgb()[1, 1].tolist(), [6, 8, 11])
        self.assertEqual(actual.rgb()[0, 0].tolist(), [6, 8, 11])
        with self.assertRaises(ValueError):
            Frame.indexed((2, 2), bytes(3), palette)
        with self.assertRaises(ValueError):
            Frame.indexed((1, 1), b"\x03", palette)

    def test_palette_transparency_cannot_hide_a_difference(self):
        stream = io.BytesIO()
        png.Writer(2, 1, bitdepth=1, palette=[(5, 6, 7, 255), (8, 9, 10, 0)]).write(stream, [[0, 1]])
        with self.assertRaisesRegex(ValueError, "transparent"):
            read_png(stream.getvalue())
        with self.assertRaisesRegex(ValueError, "transparency"):
            read_png(stream.getvalue(), no_transparency=True)

    def test_rgb_rgba_and_grayscale(self):
        for color in ((77, 99, 5), (77, 99, 5, 255), 35):
            with self.subTest(color=color):
                image = Frame.solid((7, 3), color)
                actual = read_png(encoded(image))
                np.testing.assert_array_equal(actual.pixels, image.pixels)
                self.assertEqual(actual.rgb().shape, (3, 7, 3))
        with self.assertRaises(ValueError):
            Frame(np.zeros((1, 1), np.int32))
        with self.assertRaises(ValueError):
            Frame.solid((0, 1))

    def test_reject_wrong_size_corruption_animation_and_trailing_data(self):
        raw = encoded(Frame.solid((2, 3)))
        with self.assertRaisesRegex(ValueError, "3x2"):
            read_png(raw, expected=(3, 2))
        chunk = b"acTL" + struct.pack(">II", 2, 1)
        animated = raw[:33] + struct.pack(">I", 8) + chunk + struct.pack(">I", zlib.crc32(chunk)) + raw[33:]
        corrupt = bytearray(raw)
        corrupt[31] ^= 1
        for data in (animated, bytes(corrupt), raw[:-10], raw + raw, b"wrong format"):
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                read_png(data)

    def test_bounded_png_stream_and_interlaced_input(self):
        raw = encoded(Frame.solid((1, 1)))

        def idat(data):
            chunk = b"IDAT" + data
            return struct.pack(">I", len(data)) + chunk + struct.pack(">I", zlib.crc32(chunk))

        good = zlib.compress(bytes(4))
        split = raw[:33] + idat(good[:3]) + idat(good[3:]) + raw[-12:]
        self.assertEqual(read_png(split, expected=[1, 1]).tobytes(), bytes(3))
        for bad in (good[:-1], good + good, zlib.compress(bytes(4096))):
            with self.assertRaises(ValueError):
                read_png(raw[:33] + idat(bad) + raw[-12:])
        stream = io.BytesIO()
        png.Writer(9, 7, interlace=True, greyscale=False).write(stream, [list(range(27))] * 7)
        self.assertEqual(read_png(stream.getvalue()).tobytes(), bytes(range(27)) * 7)

    def test_client_region_and_channel_order_without_a_display(self):
        with patch("mss.MSS") as backend:
            region = backend.return_value.__enter__.return_value.grab
            region.return_value.size = (2, 1)
            region.return_value.bgra = bytes([1, 2, 3, 0, 6, 5, 4, 255])
            image = grab(bbox=(-2, 50, 0, 51))
            region.assert_called_once_with((-2, 50, 0, 51))
            self.assertEqual(image.tobytes(), bytes([3, 2, 1, 4, 5, 6]))
            with self.assertRaises(OSError):
                grab(bbox=(0, 0, 1, 2))

    def test_top_down_windows_capture(self):
        from real_exe_smoke import render

        header = struct.pack("<IiiHHIIiiII", 40, 1, -2, 1, 32, 0, 8, 0, 0, 0, 0)
        raw = struct.pack("<2sIHHI", b"BM", 62, 0, 0, 54) + header + bytes([7, 8, 9, 0, 0, 1, 2, 0])
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "window-01.bmp"
            source.write_bytes(raw)
            render(source.parent)
            self.assertEqual(read_png(source.with_suffix(".png")).tobytes(), bytes([9, 8, 7, 2, 1, 0]))
            source.write_bytes(raw[:-1])
            with self.assertRaises(ValueError):
                render(source.parent)

    def test_indexed_castle_background(self):
        from castle_facility_artwork import background_indices

        header = bytearray(128)
        struct.pack_into("<4B4H", header, 0, 10, 5, 1, 8, 0, 0, 639, 479)
        struct.pack_into("<BH", header, 65, 1, 640)
        trailer = b"\x0c" + bytes(768)
        rows = (bytes([0xe0, 201]) * 20) * 480
        self.assertEqual(background_indices(header + rows + trailer).tobytes(), bytes([201]) * (640 * 480))
        for bad in (rows[:-1], rows + b"\x01", b"\xc0\x01", b""):
            with self.assertRaises(ValueError):
                background_indices(header + bad + trailer)


if __name__ == "__main__":
    unittest.main()
