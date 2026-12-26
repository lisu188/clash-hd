"""Synthetic x86 checks for Framed custom sizes. No game files or captures."""
import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_startup_slots as slots
from src.patcher import complete_center_camera as camera
from src.patcher import complete_center_controls as controls
from src.patcher import complete_center_map_focus as focus
from src.patcher import framed_custom as custom
from src.patcher.framed_viewport import FramedViewport
import test_complete_center_camera as camera_fixture
import test_complete_center_map_focus as focus_fixture


SIZES = ((1918, 1078), (1370, 770), (900, 1182), (2050, 1082),
         (802, 604), (3840, 600), (800, 2160), (3838, 2158))


class CustomRecipe(unittest.TestCase):
    def test_authenticate_before_patching(self):
        with patch.object(custom.native, "predecessor") as build, self.assertRaises(ValueError):
            custom.build_candidate(b"invalid", "1918x1078")
        build.assert_not_called()
        with patch.object(custom, "NATIVE_SHA256", "0" * 64), self.assertRaisesRegex(ValueError, "guard"):
            custom.extra_sources()
        with self.assertRaises(ValueError):
            custom.coordinate_edits(639, 299, bytes(89))

    def test_match_original_1080p_camera_minimap_and_slot_geometry(self):
        payload, hooks = custom._camera(camera.CODE, camera.EXPANDED)
        expected = camera.coordinate_edits()
        self.assertEqual(payload, expected[-1][2])
        self.assertEqual(hooks, list(expected[:-1]))
        self.assertEqual(custom._focus(focus.CODE, camera.EXPANDED), focus._focus())
        # Row immediates and the unsigned hit test must remain identical. Only
        # the two relative calls and adapter storage have different addresses.
        self.assertEqual(custom.coordinate_edits(640, 300, bytes(90))[3:], slots.coordinate_edits()[3:])

    def test_full_pointer_bounds_survive_cursor_changes(self):
        pinned = dict(controls.control_edits())["relative-pointer"]
        for width, height in (*SIZES, (1920, 1080)):
            switch = bytes.fromhex("81faa0965100740c68e0010000b980020000eb0a") + struct.pack(
                "<BIBI", 0x68, height, 0xB9, width)
            edits = custom._pointer_edits(width, height, switch)
            self.assertEqual(edits[0][:3], pinned[-1][:3])
            self.assertEqual(edits[1][:2], pinned[1][:2])
            self.assertEqual(edits[2][:2], pinned[2][:2])
            if width == 1920:
                self.assertEqual([e[:3] for e in edits[1:]], [e[:3] for e in pinned[1:3]])
            for edit, value in zip(edits[1:], (height // 2, width // 2), strict=True):
                self.assertEqual(edit[2], edit[1][:1] + struct.pack("<I", value))
            for offset in (6, 7, 21, 26):
                bad = bytearray(switch)
                bad[offset] ^= 1
                with self.assertRaisesRegex(ValueError, "viewport switch"):
                    custom._pointer_edits(width, height, bad)

    def test_row_adapters_share_the_released_mouse_site_only(self):
        for width, height in SIZES:
            dx, dy = (width - 640) // 2, (height - 480) // 2
            old = bytes(range(90))
            records = custom.coordinate_edits(dx, dy, old)
            start, prior, data, _ = records[0]
            self.assertEqual((start, prior, len(data)), (0x4E9810, old, len(old)))
            code, copy = custom._code(dx, dy)
            self.assertEqual(data, code.ljust(len(data), b"\0"))
            for (at, _, call, _), target in zip(records[1:3], (start, copy), strict=True):
                self.assertEqual(call[0], 0xE8)
                self.assertEqual(at + 5 + struct.unpack("<i", call[1:])[0], target)
            spans = sorted((va, va + len(before)) for va, before, *_ in records)
            self.assertTrue(all(a[1] <= b[0] for a, b in zip(spans, spans[1:])))


@unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
class CustomCPU(unittest.TestCase):
    def test_saved_player_view_and_turn_round_trip(self):
        case = camera_fixture.CameraTests()
        entry = 0x576123
        for size in SIZES:
            tiles = FramedViewport(*size).full_tiles
            code, sites = custom._camera(entry, tiles)
            edits = [*sites, (entry, bytes(len(code)), code, "camera")]
            shift = tuple(n // 2 - old // 2 for n, old in zip(tiles, (9, 7)))
            with patch.object(camera, "coordinate_edits", return_value=edits):
                for delta in camera_fixture.BASES:
                    for origin in ((0, 0), (80, 64), (91, 93)):
                        with self.subTest(size=size, delta=delta, origin=origin):
                            def run(hook, at):
                                return case.exercise(delta, hook, 2, (100, 100), at)
                            expected = tuple(min(100 - n, max(0, value - step))
                                             for n, value, step in zip(tiles, origin, shift))
                            self.assertEqual(run(custom.LOAD, origin), expected)
                            self.assertEqual(run(custom.LOAD, run(custom.SAVE, expected)), expected)
                            self.assertEqual(run(custom.NEXT_PLAYER, run(custom.END_TURN, expected)), expected)

    def test_minimap_center_corners_no_motion_and_invalid_coordinates(self):
        case = focus_fixture.FocusCPU()
        entry = 0x576321
        for size in SIZES:
            tiles = FramedViewport(*size).full_tiles
            code = custom._focus(entry, tiles)
            jump = custom._branch(0xE9, custom.MINIMAP, entry) + b"\x90"
            for delta in camera_fixture.BASES:
                case.machine(delta, edits=[(custom.MINIMAP, None, jump, ""), (entry, None, code, "")])
                for at in ((0, 0), (50, 50), (99, 99), (0, 99), (99, 0)):
                    target = tuple(min(100 - n, max(0, value - n // 2)) for n, value in zip(tiles, at))
                    case.minimap(100, 100, *at, (7, 7), target)
                    case.minimap(100, 100, *at, target, target)
                for x, y in ((-1, 0), (0, -1), (10, 100), (100, 10)):
                    case.minimap(100, 100, x, y, (7, 7), (7, 7))


if __name__ == "__main__":
    unittest.main()
