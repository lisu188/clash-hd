"""Synthetic x86 checks for Framed custom sizes. No game files or captures."""
import struct
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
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
        with patch.object(custom, "_castle_layers") as build, self.assertRaises(ValueError):
            custom.build_candidate(b"invalid", "1918x1078")
        build.assert_not_called()
        with patch.object(custom, "NATIVE_SHA256", "0" * 64), self.assertRaisesRegex(ValueError, "guard"):
            custom.extra_sources()
        with self.assertRaises(ValueError):
            custom.coordinate_edits(639, 299, bytes(89))

    def test_only_the_intended_primary_hook_replaces_a_previous_hook(self):
        def hook(va, offset, old, new):
            return {"hooks": [dict(va=va, offset=offset, old_hex=old, new_hex=new)]}

        first = hook(0x401E30, 12, "ee", "11")
        last = hook(0x401E30, 12, "11", "33")
        self.assertEqual(custom._active_hooks([first, last]), last["hooks"])
        for layers in ([first], [first, hook(0x401E30, 12, "10", "33")],
                       [first, hook(0x401E30, 14, "11", "33")],
                       [first, last, hook(0x401E30, 12, "33", "44")],
                       [hook(1, 10, "ee", "11"), hook(1, 10, "11", "33")]):
            with self.assertRaises(ValueError):
                custom._active_hooks(layers)

    def test_castle_controls_follow_the_drawn_canvas_and_keep_owned_hooks(self):
        owner = {"state_va": 0x620000, "modal_entry_vas": {"is_active": 0x600600}}
        for w, h in SIZES:
            dx, dy = (w - 640) // 2, (h - 480) // 2
            start = 0x6A56D3
            # This fixture checks the emitted layout. No retail image is read.
            with self.subTest(width=w, height=h), patch.object(custom.entry, "_read", return_value=b"same"):
                payload, edits = custom._rooms(b"original", b"parent", FramedViewport(w, h), owner, start)
                self.assertEqual(len(edits), 84)
                self.assertGreater(len(payload), 256)
                table = {}
                end = 0
                for va, old, new, purpose in sorted(edits):
                    self.assertGreaterEqual(va, end, purpose)
                    self.assertEqual(len(old), len(new), purpose)
                    self.assertNotEqual(old, new, purpose)
                    end = va + len(old)
                    table[va] = new
                for va in (0x432C0B, 0x432F94, 0x432F99, 0x432F5C, 0x4331D5, 0x432C66, 0x433273):
                    self.assertNotIn(va, table)
                for va in (0x40ADB2, 0x421740, 0x422516, 0x4339B1, 0x433E27, 0x44FE5C, 0x45037C, 0x43D9F8):
                    target = va + 5 + struct.unpack_from("<i", table[va], 1)[0]
                    self.assertLessEqual(start, target)
                    self.assertLess(target, start + len(payload))
                for i, x in enumerate((39, 155, 272, 385, 503)):
                    self.assertEqual(struct.unpack("<II", table[0x514FC0 + 53 * i]), (x + dx, 426 + dy))
                self.assertEqual(struct.unpack("<II", table[0x518DC8 + 53 * 9]), (5 + dx, 58 + dy))
                self.assertEqual(struct.unpack("<II", table[0x515A90]), (39 + dx, 426 + dy))
                self.assertEqual(struct.unpack("<4h", table[0x515100]), (533 + dx, 20 + dy, 625 + dx, 99 + dy))
                for va in (0x433FA7, 0x433FB1, 0x433FBB):
                    self.assertEqual(struct.unpack("<BI", table[va]), (0xB8, w + dx))
        with patch.object(custom.entry, "_read", side_effect=[b"changed", b"expected"]):
            with self.assertRaisesRegex(ValueError, "widget owner"):
                custom._rooms(b"original", b"parent", FramedViewport(1918, 1078), owner, start)

    def test_selected_army_meter_and_caption_follow_the_frame(self):
        for w, h in SIZES:
            dx = (w - 640) // 2
            with self.subTest(width=w, height=h):
                rows = custom._meter_edits(dx, h - 480)
                self.assertEqual(len(rows), 6)
                values = {va: struct.unpack("<BI", new)[1] for va, _, new, _ in rows}
                self.assertEqual(values, {0x406A1F: 343 + dx, 0x406A2C: 503 + dx,
                                          0x406A36: h - 4, 0x406A45: h - 12,
                                          0x406B7C: h - 12, 0x406B81: 363 + dx})
                self.assertEqual([old for _, old, _, _ in rows],
                                 [old for _, old, _, _ in custom.army_footer.coordinate_edits()[:6]])

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_capture_admits_only_the_map_caption_at_the_active_size(self):
        import unicorn as uc
        from unicorn import x86_const as x

        base, painter, surface, sp = 0x600000, 0x580000, 0x810000, 0x812000
        footer = custom.army_footer
        for delta in (0, 0x12000000):
            cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
            cpu.mem_map(0x400000 + delta, 0x210000)
            cpu.mem_map(surface, 0x4000)
            cpu.mem_write(footer.MAP_SURFACE + delta, struct.pack("<I", surface))
            cpu.mem_write(painter + delta, bytes.fromhex("b8 01000000 c3"))
            for w, h in SIZES:
                code = custom._caption(base, painter, FramedViewport(w, h))
                cpu.mem_write(base + delta, code)
                cpu.ctl_remove_cache(base + delta, base + delta + len(code))
                left = 160 + (w - 640) // 2
                for caller in (*footer.MAP_RETURNS, 0x400000):
                    for inset in (0, 1):
                        cpu.reg_write(x.UC_X86_REG_EAX, 0)
                        cpu.reg_write(x.UC_X86_REG_EBX, left + inset)
                        cpu.reg_write(x.UC_X86_REG_ECX, h - 14)
                        cpu.reg_write(x.UC_X86_REG_EDX, surface + 256)
                        cpu.reg_write(x.UC_X86_REG_ESP, sp)
                        args = struct.pack("<11I", 1, left + 313, h - 1, 0, 0, 0, 0, 0, 0, 0, caller + delta)
                        cpu.mem_write(sp, args)
                        cpu.emu_start(base + delta, footer.BLIT + delta, count=100)
                        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), footer.BLIT + delta)
                        self.assertEqual(cpu.mem_read(sp, len(args)), args)
                        expected = surface if caller in footer.MAP_RETURNS and inset == 0 else 0
                        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EAX), expected)

    def test_custom_castles_do_not_change_other_builds(self):
        owner = {"state_va": 0x620000, "modal_entry_vas": {"is_active": 0x600600}}
        baseline = (custom.barracks.coordinate_edits(), custom.court.coordinate_edits(),
                    custom.overlays.emit(), custom.click.map_return())

        def issue(size):
            return custom._rooms(b"original", b"parent", FramedViewport(*size), owner, 0x6A56D3)

        with patch.object(custom.entry, "_read", return_value=b"same"):
            sizes = [(802, 604), (1918, 1078), (3840, 600), (800, 2160)]
            expected = [issue(size) for size in sizes]
            self.assertEqual(len({code for code, _ in expected}), len(sizes))
            with ThreadPoolExecutor(4) as executor:
                self.assertEqual(list(executor.map(issue, sizes * 4)), expected * 4)
        self.assertEqual(baseline, (custom.barracks.coordinate_edits(), custom.court.coordinate_edits(),
                                    custom.overlays.emit(), custom.click.map_return()))
        with self.assertRaisesRegex(ValueError, "geometry"):
            custom._at(custom.court.coordinate_edits, UNKNOWN=1)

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
