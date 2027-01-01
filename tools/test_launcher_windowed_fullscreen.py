"""Physical-pixel display choices and session behavior without desktop access."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src/launcher")]
import presentation as display
import presets
import core


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.main = display.Monitor("a", "Studio", 0, 0, 2560, 1440, True)
        self.left = display.Monitor("b", "Studio", -2563, -300, 2563, 1603)

    def test_same_model_reordered_automatic_and_reconnection(self):
        monitors = [self.left, self.main]
        for order in (monitors, monitors[::-1]):
            self.assertEqual(display.choose_monitor(order, "b").monitor, self.left)
            self.assertEqual(display.choose_monitor(order, "auto").monitor, self.main)
            self.assertEqual(display.choose_monitor(order, "auto", (-410, 0, 300, 580)).monitor, self.left)
            self.assertEqual(display.choose_monitor(order, "auto", (-120, 0, 590, 580)).monitor, self.main)
        for order in ([self.main], [self.main, self.left, replace(self.left, left=2560)]):
            fallback = display.choose_monitor(order, "b")
            self.assertTrue(fallback.temporary)
            self.assertEqual(fallback.monitor, self.main)
        self.assertFalse(display.choose_monitor(monitors, "b").temporary)
        with self.assertRaisesRegex(display.DisplayError, "monitor"):
            display.choose_monitor([], "auto")

    def test_full_monitor_and_odd_margins_use_physical_pixels(self):
        for size, panel, bounds in (
                ("1920x1080", (1920, 1080), (0, 0, 1920, 1080)),
                ("1920x1080", (2560, 1440), (320, 180, 2240, 1260)),
                ("1920x1080", (3840, 2160), (0, 0, 3840, 2160)),
                ("1280x720", (2560, 1600), (0, 80, 2560, 1520)),
                ("1918x1078", (3840, 2160), (2, 2, 3838, 2158)),
                ("800x600", (1920, 1080), (560, 240, 1360, 840))):
            with self.subTest(size=size, panel=panel):
                monitor = replace(self.main, width=panel[0], height=panel[1])
                self.assertEqual(monitor.picture(size), bounds)
        self.assertEqual(self.left.picture("1280x720"), (-2562, -219, -2, 1221))
        with self.assertRaisesRegex(display.DisplayError, "1920x1080"):
            replace(self.main, width=1366, height=768).picture("1920x1080")


class OfferTests(unittest.TestCase):
    def setUp(self):
        self.manifest = presets.load_manifest()
        self.monitor = display.Monitor("a", "Laptop", 0, 0, 1366, 768, True)

    def test_automatic_selects_largest_eligible_named_size_and_matching_stage(self):
        offer = display.compatible_size(self.monitor, self.manifest)
        self.assertEqual(offer.resolution, "1366x768")
        self.assertEqual((offer.profile, offer.stage), presets.hd_recipe("1366x768"))
        self.assertTrue(offer.experimental)
        self.assertIn("Complete HD", offer.describe("completehd"))
        self.assertIn("Modal Widgets", offer.describe("completehd"))
        self.assertIn("experimental", offer.describe("completehd").lower())
        classic = display.compatible_size(replace(self.monitor, width=800, height=600), self.manifest)
        self.assertEqual((classic.profile, classic.resolution, classic.experimental), ("classic", "800x600", False))
        self.assertIsNone(display.compatible_size(replace(self.monitor, height=599), self.manifest))

    def test_explicit_profile_or_stage_cannot_turn_into_automatic_hd(self):
        offer = display.compatible_size(self.monitor, self.manifest, profile="classic")
        self.assertEqual((offer.profile, offer.resolution), ("classic", "1366x768"))
        stage = presets.hd_recipe("1920x1080")[1]
        self.assertIsNone(display.compatible_size(self.monitor, self.manifest, profile="completehd", stage=stage))


class FakeDesktop:
    """One entry per observation. Never call a desktop or cursor API."""
    def __init__(self, process, frames):
        self.process, self.frames, self.index = process, frames, 0
        self.actions = []
        self.clipped = None
        self.backgrounds = []
        self.monitors = [PANEL]
        self.time = 0

    def observe(self):
        frame = self.frames[self.index]
        if isinstance(frame, Exception):
            raise frame
        return frame

    def displays(self):
        return self.monitors

    def place(self, window, bounds):
        self.actions.append(("place", window.handle, bounds))

    def restore(self, window, monitor):
        self.actions.append(("restore", window.handle, monitor.bounds))

    def confine(self, window, picture):
        if self.clipped != picture:
            self.actions.append(("clip", window.handle, picture))
            self.clipped = picture

    def release(self):
        if self.clipped:
            self.actions.append(("release",))
        self.clipped = None

    def show_margins(self, window, bounds):
        self.backgrounds.append((window.handle, bounds))

    def pause(self):
        self.index += 1
        self.time += .1
        if self.index == len(self.frames):
            self.process.poll.return_value = 23


PANEL = display.Monitor("a", "Desktop", 0, 0, 2560, 1440, True)
PICTURE = (320, 180, 2240, 1260)
GAME = display.GameWindow(10, 123, PICTURE, True, True, False)


class SessionTests(unittest.TestCase):
    def desktop(self, *frames):
        process = Mock(pid=123)
        process.poll.return_value = None
        return FakeDesktop(process, frames)

    def follow(self, desktop):
        display.follow_game(desktop.process, PANEL, "1920x1080", desktop, clock=lambda: desktop.time)

    def test_explicit_black_margins_leave_the_client_exactly_integer_sized(self):
        # A wrapper that stretches to its client must never receive fractional extents.
        desktop = self.desktop(replace(GAME, client=PANEL.bounds), replace(GAME, client=PICTURE),
                               replace(GAME, client=PICTURE, focused=False))
        self.follow(desktop)
        self.assertEqual(desktop.actions, [("place", 10, PICTURE), ("clip", 10, PICTURE), ("release",)])
        self.assertEqual(desktop.backgrounds, [(10, PANEL.bounds)])

    def test_only_the_launched_game_is_managed_and_only_when_measured(self):
        windowed = replace(GAME, frameless=False, client=(100, 64, 2020, 1144))
        desktop = self.desktop(None, replace(GAME, pid=456), windowed, GAME, GAME,
                               replace(GAME, focused=False), GAME, replace(GAME, minimized=True),
                               None, replace(GAME, handle=22))
        self.follow(desktop)
        self.assertEqual(desktop.actions, [
            ("place", 10, PICTURE), ("clip", 10, PICTURE), ("release",),
            ("clip", 10, PICTURE), ("release",), ("clip", 22, PICTURE), ("release",)])
        self.assertIsNone(desktop.clipped)

    def test_release_precedes_window_replacement_resize_and_exceptions(self):
        desktop = self.desktop(GAME, replace(GAME, handle=11),
                               replace(GAME, handle=11, client=(0, 0, 1920, 1080)),
                               GAME, OSError("denied"))
        with self.assertRaisesRegex(OSError, "denied"):
            self.follow(desktop)
        self.assertEqual(desktop.actions, [("clip", 10, PICTURE), ("release",),
            ("clip", 11, PICTURE), ("release",), ("place", 11, PICTURE),
            ("clip", 10, PICTURE), ("release",)])
        self.assertIsNone(desktop.clipped)

    def test_missing_window_and_uncooperative_placement_time_out(self):
        for frame in (None, replace(GAME, frameless=False)):
            desktop = self.desktop(*([frame] * 400))
            with self.assertRaises(display.DisplayError):
                self.follow(desktop)
            self.assertIsNone(desktop.clipped)
            self.assertLess(len(desktop.actions), 20)
            desktop.process.terminate.assert_not_called()

    def test_slow_initial_display_setup_is_not_mistaken_for_a_refused_resize(self):
        # The real wrapper can take several seconds to dispatch the first size message.
        starting = replace(GAME, client=(0, 0, 5760, 3240))
        desktop = self.desktop(*([starting] * 60), GAME)
        self.follow(desktop)
        self.assertIn(("clip", 10, PICTURE), desktop.actions)
        self.assertLessEqual(len([a for a in desktop.actions if a[0] == "place"]), 5)

    def test_placement_clears_the_games_initial_maximized_flag(self):
        desktop = object.__new__(core._GameDesktop)
        desktop._owned = Mock(return_value=True)
        desktop._style = Mock(side_effect=[0x95000000, 0])
        desktop._original = None
        desktop._position = Mock()
        desktop.place(GAME, PICTURE)
        self.assertEqual(desktop._position.call_args.args[1], 0x94000000)

    def test_monitor_change_releases_before_relocating_and_restores_if_too_small(self):
        second = replace(PANEL, identity="second", left=-3840, width=3840, height=2160)
        desktop = self.desktop(GAME, GAME, replace(GAME, client=second.bounds),
                               replace(GAME, client=second.bounds))
        small = replace(PANEL, width=1366, height=768)
        desktop.displays = Mock(side_effect=[[PANEL], [second], [second], [small]])
        with self.assertRaisesRegex(display.DisplayError, "1920x1080"):
            self.follow(desktop)
        self.assertEqual(desktop.actions, [("clip", 10, PICTURE), ("release",),
            ("place", 10, second.bounds), ("clip", 10, second.bounds), ("release",),
            ("restore", 10, small.bounds)])
        self.assertIsNone(desktop.clipped)
        desktop.process.terminate.assert_not_called()

    def test_hot_unplug_prefers_a_remaining_monitor_that_can_fit_the_picture(self):
        primary = replace(PANEL, identity="small", width=1366, height=768)
        other = replace(PANEL, identity="large", left=-1920, width=1920, height=1080, primary=False)
        desktop = self.desktop(GAME, GAME, replace(GAME, client=other.bounds))
        desktop.displays = Mock(side_effect=[[PANEL], [primary, other], [primary, other]])
        self.follow(desktop)
        self.assertIn(("place", 10, other.bounds), desktop.actions)
        self.assertIn(("clip", 10, other.bounds), desktop.actions)


class DesktopBoundaryTests(unittest.TestCase):
    def setUp(self):
        # Skip native initialization. All measurements and writes use a private fake.
        self.desktop = object.__new__(core._GameDesktop)
        self.desktop._clip = None
        self.desktop._margins = None
        self.user = self.desktop._user = Mock()
        self.user.GetForegroundWindow.return_value = GAME.handle
        self.user.IsIconic.return_value = False
        self.desktop._owned = Mock(return_value=True)
        self.desktop._client = Mock(return_value=GAME.client)
        self.desktop._restriction = Mock(return_value=PANEL.bounds)

    def test_release_is_idempotent_and_respects_another_apps_restriction(self):
        self.desktop.confine(GAME, PICTURE)
        self.desktop._restriction.return_value = PICTURE
        self.desktop.confine(GAME, PICTURE)
        self.user.ClipCursor.assert_called_once()
        self.desktop.release()
        self.desktop.release()
        self.assertEqual(self.user.ClipCursor.call_count, 2)
        self.user.ClipCursor.assert_called_with(None)
        self.desktop._restriction.return_value = PANEL.bounds
        self.desktop.confine(GAME, PICTURE)
        self.desktop._restriction.return_value = (10, 20, 200, 300)
        self.desktop.release()
        self.assertEqual(self.user.ClipCursor.call_count, 3)
        self.assertIsNone(self.desktop._clip)

    def test_startup_wait_is_bounded_and_a_disabled_main_window_is_left_to_its_dialog(self):
        self.desktop.process = Mock(pid=GAME.pid, _handle=99)
        self.desktop.process.poll.return_value = None
        self.desktop._last = GAME.handle
        del self.desktop._owned
        self.user.GetWindowThreadProcessId.side_effect = lambda handle, ptr: setattr(ptr._obj, "value", GAME.pid)
        self.user.GetWindow.return_value = None
        self.user.IsWindowEnabled.return_value = False
        self.user.GetClassNameW.side_effect = lambda handle, ptr, size: setattr(ptr, "value", "Clash")
        self.assertFalse(self.desktop._owned(GAME.handle))
        self.user.IsWindowEnabled.return_value = True
        self.assertTrue(self.desktop._owned(GAME.handle))
        self.desktop.wait_for_startup()
        self.user.WaitForInputIdle.assert_called_once_with(99, 5000)

    def test_skip_wrapper_owned_clip_and_recheck_ownership_geometry_and_focus_at_write(self):
        self.desktop._restriction.return_value = PICTURE
        self.desktop.confine(GAME, PICTURE)
        self.desktop.release()
        self.desktop._restriction.return_value = PANEL.bounds
        self.user.GetForegroundWindow.return_value = None
        self.desktop.confine(GAME, PICTURE)
        self.user.GetForegroundWindow.return_value = GAME.handle
        self.desktop._owned.return_value = False
        self.desktop.confine(GAME, PICTURE)
        self.desktop._owned.return_value = True
        self.desktop._client.return_value = (0, 0, 640, 480)
        self.desktop.confine(GAME, PICTURE)
        self.user.ClipCursor.assert_not_called()

    def test_focus_changes_during_confinement(self):
        self.user.GetForegroundWindow.side_effect = [GAME.handle, None]
        self.desktop._restriction.side_effect = [PANEL.bounds, PICTURE]
        self.desktop.confine(GAME, PICTURE)
        self.assertIsNone(self.desktop._clip)
        self.user.ClipCursor.assert_called_with(None)

    def test_persistent_window_paint_cannot_starve_release(self):
        self.desktop._focus_changed = True
        self.desktop._clip = PICTURE
        self.desktop._restriction.return_value = PICTURE
        self.user.PeekMessageW.side_effect = [True, AssertionError("Repeated paint notification")]
        self.desktop.pause()
        self.user.ClipCursor.assert_called_once_with(None)

    def test_display_failure_still_waits_for_child_exit(self):
        process, notify = Mock(), Mock()
        process.wait.return_value = 23
        with patch.object(core, "_physical_pixels", side_effect=OSError("denied")) as native:
            self.assertEqual(core.wait_for_game(process, PANEL, "1920x1080", notify), 23)
            self.assertIn("denied", notify.call_args.args[0])
            process.wait.assert_called_once_with()
            self.assertEqual(core.wait_for_game(process, None, "1920x1080", notify), 23)
            native.assert_called_once_with()
        process.terminate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
