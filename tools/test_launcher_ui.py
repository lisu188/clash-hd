from __future__ import annotations

from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
import os
import struct
import sys
import tempfile
import threading
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src/launcher'))
import bootstrap
bootstrap.ensure_repo_paths()
from src.display_plan import shortcuts_preset_stage
import completehd
import core
import framed
import gui
import presentation
import presets
import settings

LAPTOP = presentation.Monitor('monitor-' + 'a' * 64, 'Laptop', 0, 0, 1366, 768, True)
STUDIO = presentation.Monitor('monitor-' + 'b' * 64, 'Studio', -3840, 0, 3840, 2160)


def synthetic_title():
    header = bytearray(128)
    header[:4] = b"\x0a\x05\x01\x08"
    struct.pack_into("<4H", header, 4, 0, 0, 639, 479)
    struct.pack_into("<BH", header, 65, 1, 640)
    return bytes(header) + b'\xe0\x01' * (20 * 480) + b'\x0c' + b'\x12\x34\x56' * 256


class LauncherArtTests(unittest.TestCase):
    def test_title_reader_requires_exact_member_and_creates_no_files(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            self.assertIsNone(gui.art.title(folder))
            archive = folder / 'DATA' / 'GFX3.RES'
            archive.parent.mkdir()
            image = synthetic_title()
            pin = (3, len(image), core.sha256_bytes(image))
            with patch.object(gui.art, '_TITLE', pin):
                for invalid in (image[:-1], image[:-1] + b'\x00'):
                    archive.write_bytes(b'abc' + invalid)
                    self.assertIsNone(gui.art.title(folder))
                contents = b'abc' + image + b'tail'
                archive.write_bytes(contents)
                pixels, palette = gui.art.title(folder)
                self.assertEqual(pixels, b'\x01' * (640 * 480))
                self.assertEqual(palette, (b'\x12\x34\x56',) * 256)
                self.assertEqual(archive.read_bytes(), contents)
                self.assertEqual(set(folder.rglob('*')), {archive, archive.parent})

    def test_decoder_rejects_bad_dimensions_run_lengths_and_palette(self):
        data = synthetic_title()
        for bad in (data[:90], data[:8] + bytes(2) + data[10:], data[:-769] + bytes(769),
                    data[:128] + b'\xc0' + data[129:], data[:128] + b'\xc1' + data[-769:],
                    data[:128] + data[130:], data[:-769] + b'x' + data[-769:]):
            with self.subTest(length=len(bad)), self.assertRaises(ValueError):
                gui.art._decode(bad)

    def test_missing_incomplete_or_corrupt_settings_cannot_confirm_a_folder(self):
        with tempfile.TemporaryDirectory() as name:
            saved = Path(name) / 'settings.json'
            self.assertFalse(settings.load_with_folder(saved)[1])
            for text in ('[', '{}', '{"schema": 1}', '{"schema": 1, "clash_dir": ""}',
                         '{"schema": 1, "clash_dir": 12}', '{"schema": 1, "clash_dir": "relative"}'):
                saved.write_text(text)
                self.assertFalse(settings.load_with_folder(saved)[1])
            settings.save_settings(dict(settings.defaults(), clash_dir=name), saved)
            loaded, chosen = settings.load_with_folder(saved)
            self.assertTrue(chosen)
            self.assertEqual(loaded, settings.load_settings(saved))


class SecondStartTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='clash-launcher-lock-')
        self.addCleanup(temp.cleanup)
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(settings, 'settings_dir', return_value=Path(temp.name)))
        self.window = self.stack.enter_context(patch.object(gui.tk, 'Tk'))
        self.app = self.stack.enter_context(patch.object(gui, 'LauncherApp'))
        self.info = self.stack.enter_context(patch.object(gui.messagebox, 'showinfo'))
        self.find = self.stack.enter_context(patch.object(core, 'window_of', return_value=77))
        self.front = self.stack.enter_context(patch.object(core, 'raise_window'))
        self.stack.enter_context(patch.object(gui, 'sleep'))
        self.lock = settings.lock_path()

    def test_second_start_shows_a_window_and_the_first_launcher(self):
        self.assertTrue(settings.acquire_lock())
        self.assertEqual(gui.start_gui(), 1)
        self.find.assert_called_once_with(os.getpid(), 'Clash HD Launcher')
        self.assertEqual(self.info.call_args.args[0], 'Clash HD is already open')
        self.front.assert_called_once_with(77)
        self.app.assert_not_called()
        self.assertEqual(settings.lock_owner(), os.getpid())

    def test_hidden_launcher_is_explained_and_never_raised(self):
        self.find.return_value = None
        self.assertTrue(settings.acquire_lock())
        self.assertEqual(gui.start_gui(), 1)
        self.assertIn('window is hidden', self.info.call_args.args[1])
        self.assertIn('windowed fullscreen', self.info.call_args.args[1].lower())
        self.front.assert_not_called()

    def test_lock_from_before_a_restart_does_not_block(self):
        # The same process number now belongs to a program that started later.
        for owner in (os.getpid(), 0, 2 ** 22 - 4):
            self.lock.write_text(f'{owner}\n')
            os.utime(self.lock, (1_000_000_000, 1_000_000_000))
            self.assertEqual(gui.start_gui(), 0)
            self.assertFalse(self.lock.exists())
        self.info.assert_not_called()
        self.assertEqual(self.app.call_count, 3)


class ProcessIdentityTests(unittest.TestCase):
    def test_number_and_start_time_identify_a_process(self):
        import subprocess
        import time
        now = time.time()
        child = subprocess.Popen([sys.executable, '-c', 'input()'], stdin=subprocess.PIPE)
        try:
            started = core.process_started(child.pid)
            self.assertLess(abs(started - now), 5)
            self.assertTrue(core.same_process(child.pid, started))
            self.assertFalse(core.same_process(child.pid, started - 60))
        finally:
            child.communicate(b'\n')
        self.assertIsNone(core.process_started(child.pid))
        self.assertFalse(core.same_process(child.pid, started))
        self.assertLess(core.process_started(os.getpid()), now)
        for wrong in (0, -1, '4', None):
            self.assertIsNone(core.process_started(wrong))


class LauncherInteractionTests(unittest.TestCase):
    def setUp(self):
        self.app = object.__new__(gui.LauncherApp)
        self.app._plan_valid = True
        self.app._busy = False
        self.app._close_requested = False
        self.app.environment = SimpleNamespace(ready_to_patch=True, wrapper_dll=SimpleNamespace(passed=True),
                                               running_processes=SimpleNamespace(passed=True))
        self.app.play_button = Mock()
        self.app.prepare_button = Mock()
        self.app.status_label = Mock()
        self.app.log = Mock()
        self.app._with_progress = lambda operation, show=False: operation(self.app.log)
        self.app.collect_earlier = Mock()
        self.app.refresh_environment = Mock()
        self.app.refresh_display_plan = Mock()
        self.app.manifest = presets.load_manifest()
        self.backend = Mock()
        self.backend.deploy_runtime_files.return_value = {'wrapper': 'copied'}
        self.app._backend = Mock(return_value=self.backend)
        self.app._selected_plan = Mock(return_value=SimpleNamespace(renderer='framed', resolution='1280x720',
                                                              stage=framed.STAGE, clash_dir=Path('fixture'),
                                                              candidate_exe=Path('fixture/clash95_hd_1280x720.exe')))
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.confirm = self.stack.enter_context(patch.object(gui.messagebox, 'askokcancel', return_value=True))
        self.error = self.stack.enter_context(patch.object(gui.messagebox, 'showerror'))
        self.launch = self.stack.enter_context(patch.object(core, 'launch_game'))
        self.installation = self.stack.enter_context(patch.object(core, 'require_installation'))
        self.stack.enter_context(patch.object(core, 'launcher_in_front', return_value=True))

    def test_create_hd_exe_uses_existing_backend_without_launching(self):
        self.app.on_prepare()
        self.installation.assert_called_once_with(Path('fixture'))
        self.backend.ensure_candidate.assert_called_once_with(self.app._selected_plan.return_value, progress=self.app.log)
        self.backend.deploy_runtime_files.assert_called_once()
        self.launch.assert_not_called()
        self.assertFalse(self.app._busy)
        self.assertIn('No game was launched', self.app.status_label.configure.call_args.kwargs['text'])

    def fullscreen(self, monitor=LAPTOP):
        app = self.app
        app.automatic, app.explicit_stage = True, None
        app.root = Mock()
        app.root.winfo_id.return_value = 41
        app._monitor_id = monitor.identity
        app.display_mode_var = SimpleNamespace(get=lambda: 'Windowed fullscreen')
        app.environment.base_exe = SimpleNamespace(passed=True)
        app.profile_var = SimpleNamespace(get=lambda: 'completehd')
        app._selected_option = Mock(return_value=SimpleNamespace(is_experimental=True))
        app._save_settings = Mock()
        app.experimental_warned = True
        plan = app._selected_plan.return_value
        plan.renderer, plan.stage = presets.hd_recipe('1920x1080')
        plan.resolution, plan.scaling_mode = '1920x1080', 'integer'
        plan.candidates_root = Path('candidates')
        plan.candidate_exe = plan.candidates_root / 'original' / 'game.exe'
        self.ask = self.stack.enter_context(patch.object(gui, 'ask_choice', return_value='cancel'))
        self.notice = self.stack.enter_context(patch.object(gui.messagebox, 'showinfo'))
        self.monitor = self.stack.enter_context(patch.object(core, 'select_monitor',
                                                              return_value=presentation.Selection(monitor)))
        self.wait = self.stack.enter_context(patch.object(core, 'wait_for_game', return_value=0))
        return plan

    def test_fullscreen_cancel_precedes_deployment_and_prepare_ignores_the_monitor(self):
        plan = self.fullscreen()
        self.app.on_play()
        self.assertIn('1366x768', self.ask.call_args.args[2])
        self.assertIn('Complete HD to Modal Widgets', self.ask.call_args.args[2])
        self.assertIn('experimental', self.ask.call_args.args[2])
        self.assertEqual(self.ask.call_args.args[3], (('once', 'Use once'), ('cancel', 'Cancel')))
        self.backend.ensure_candidate.assert_not_called()
        self.app._save_settings.assert_not_called()
        self.launch.assert_not_called()
        self.app.on_prepare()
        self.monitor.assert_called_once_with(LAPTOP.identity, 41)
        self.backend.ensure_candidate.assert_called_once_with(plan, progress=self.app.log)
        self.launch.assert_not_called()

    def test_fullscreen_uses_one_matching_backend_then_the_original_plan_on_next_play(self):
        plan = self.fullscreen()
        self.ask.return_value = 'once'
        temporary = Mock()
        temporary.deploy_runtime_files.return_value = {'wrapper': 'copied'}
        size = '1366x768'
        profile, stage = presets.hd_recipe(size)
        one = temporary.plan_candidate.return_value
        one.resolution, one.renderer, one.scaling_mode, one.stage = size, profile, 'integer', stage
        one.candidate_exe = plan.candidates_root / 'temporary' / 'game.exe'
        self.app._backend.side_effect = lambda name=None: temporary if name == profile else self.backend
        self.app.on_play()
        self.error.assert_not_called()
        temporary.plan_candidate.assert_called_once_with(resolution=size, stage=stage, scaling_mode='integer',
            manifest=self.app.manifest, clash_dir=plan.clash_dir, candidates_root=plan.candidates_root)
        temporary.ensure_candidate.assert_called_once_with(one, progress=self.app.log)
        temporary.deploy_runtime_files.assert_called_once_with(one, temporary.ensure_candidate.return_value,
                                                             progress=self.app.log)
        temporary.verify_launch.assert_called_once_with(one)
        self.backend.ensure_candidate.assert_not_called()
        self.launch.assert_called_once_with(one, confirmed=True)
        self.wait.assert_called_once_with(self.launch.return_value, LAPTOP, size, self.app.log)
        self.monitor.return_value = presentation.Selection(STUDIO, temporary=True)
        self.app.on_play()
        self.notice.assert_called()
        self.assertEqual(self.app._monitor_id, LAPTOP.identity)
        self.assertEqual(self.ask.call_count, 1)
        self.backend.verify_launch.assert_called_once_with(plan)
        self.launch.assert_called_with(plan, confirmed=True)
        self.wait.assert_called_with(self.launch.return_value, STUDIO, '1920x1080', self.app.log)

    def test_fullscreen_rechecks_the_target_after_preparing_and_before_starting(self):
        self.fullscreen(STUDIO)
        self.monitor.side_effect = [presentation.Selection(STUDIO), presentation.Selection(LAPTOP, True)]
        self.app.on_play()
        self.backend.verify_launch.assert_called_once()
        self.notice.assert_called_once()
        self.assertIn('cannot fit', self.error.call_args.args[1])
        self.launch.assert_not_called()
        self.wait.assert_not_called()

    def test_fullscreen_preserves_retail_fixes_and_world200_on_a_small_display(self):
        import large_world
        plan = self.fullscreen()
        plan.stage = gui.retail_fixes_stage()
        self.app.on_play()
        self.assertIn('Gameplay and save fixes', self.error.call_args.args[1])
        self.assertIn('requires 1920x1080', self.error.call_args.args[1])
        self.backend.ensure_candidate.assert_not_called()
        with patch.object(gui, 'SkirmishDialog') as dialog, patch.object(large_world, 'prepare') as prepare:
            dialog.return_value.show.return_value = SimpleNamespace(seed=14), True
            self.app.on_skirmish()
            self.assertIn('World200 requires 1920x1080', self.error.call_args.args[1])
            prepare.assert_not_called()
        self.ask.assert_not_called()
        self.launch.assert_not_called()

    def test_world200_monitor_loss_after_prepare_finishes_without_recording_a_start(self):
        import large_world
        self.fullscreen(STUDIO)
        self.monitor.side_effect = [presentation.Selection(STUDIO), presentation.Selection(LAPTOP, True)]
        with patch.object(gui, 'SkirmishDialog') as dialog, patch.object(large_world, 'prepare') as prepare:
            dialog.return_value.show.return_value = SimpleNamespace(seed=14), True
            self.app.on_skirmish()
            prepare.return_value.finish.assert_called_once()
            prepare.return_value.started.assert_not_called()
            prepare.return_value.collect.assert_not_called()
            self.notice.assert_called_once()
            self.launch.assert_not_called()

    def test_fullscreen_world200_keeps_the_lock_and_collects_once_after_exit(self):
        import large_world
        self.fullscreen(STUDIO)
        events = []
        def watch(process, target, resolution, log):
            self.assertEqual((process, target, resolution), (self.launch.return_value, STUDIO, '1920x1080'))
            self.app.on_close()
            self.app.root.withdraw.assert_called_once()
            unlock.assert_not_called()
            log('Windowed fullscreen stopped.')
            return process.wait()
        self.wait.side_effect = watch
        self.launch.return_value.wait.side_effect = lambda: events.append('exit') or 23
        with patch.object(gui, 'SkirmishDialog') as dialog, patch.object(large_world, 'prepare') as prepare, \
                patch.object(settings, 'release_lock') as unlock:
            dialog.return_value.show.return_value = SimpleNamespace(seed=13), True
            session = prepare.return_value
            session.started.side_effect = lambda: events.append('record')
            session.collect.side_effect = lambda: events.append('save') or large_world.live_slots.Collection(())
            session.finish.side_effect = lambda: events.append('finish')
            self.app.on_skirmish()
            self.wait.assert_called_once()
            self.launch.assert_called_once_with(session.plan, confirmed=True)
            self.assertEqual(events, ['record', 'exit', 'save', 'finish'])
            unlock.assert_called_once()
            self.app.root.destroy.assert_called_once()

    def test_game_removed_after_refresh_stops_preparation(self):
        self.installation.side_effect = core.LauncherError("Missing GOG installation")
        self.app.on_prepare()
        self.backend.ensure_candidate.assert_not_called()
        self.launch.assert_not_called()
        self.error.assert_called_once()

    def test_unreadable_save_folder_still_allows_a_new_map(self):
        import large_world
        self.app.root = Mock()
        with patch.object(gui, 'SkirmishDialog') as dialog, \
                patch.object(large_world, 'saved_games', side_effect=OSError('access denied')) as listing:
            dialog.return_value.show.return_value = None
            self.app.on_skirmish()
            dialog.assert_called_once_with(self.app, ())
            self.assertIn('access denied', self.error.call_args.args[1])
            self.assertFalse(self.app._busy)

            def close(*_):
                self.assertTrue(self.app._busy)
                self.app._close_requested = True
                return ()

            # Closing the window while the list is read ends the launcher instead of opening the dialog.
            listing.side_effect = close
            self.app.on_close = Mock()
            self.app.on_skirmish()
            dialog.assert_called_once()
            self.app.on_close.assert_called_once_with()

    def test_skirmish_cancel_and_prepare_are_inert_and_play_collects_after_exit(self):
        import large_world
        self.app.root = Mock()
        request = SimpleNamespace(seed=42)
        with patch.object(gui, 'SkirmishDialog') as dialog, patch.object(large_world, 'prepare') as prepare:
            dialog.return_value.show.return_value = None
            self.app.on_skirmish()
            prepare.assert_not_called()
            dialog.return_value.show.return_value = request, False
            self.app.on_skirmish()
            self.launch.assert_not_called()
            prepare.return_value.collect.assert_not_called()
            self.assertFalse(self.app._busy)
            dialog.return_value.show.return_value = request, True
            self.confirm.return_value = False
            self.app.on_skirmish()
            self.launch.assert_not_called()
            self.confirm.return_value = True
            events = []
            self.launch.return_value.wait.side_effect = lambda: events.append('exit') or 0
            prepare.return_value.started.side_effect = lambda: events.append('record')
            kept = large_world.live_slots.Collection((Path('3.chdsav'),))
            prepare.return_value.collect.side_effect = lambda: events.append('save') or kept
            self.app.on_skirmish()
            self.launch.assert_called_once_with(prepare.return_value.plan, confirmed=True)
            self.assertEqual(events, ['record', 'exit', 'save'])
            self.assertIn('1 new save is in the Resume list', self.app.status_label.configure.call_args.kwargs['text'])
            self.assertEqual([call.kwargs['play'] for call in prepare.call_args_list], [False, True])
            self.assertEqual(self.app.collect_earlier.call_count, 4)
            self.assertFalse(self.app._busy)
            self.error.assert_not_called()

    def test_skirmish_close_during_preparation_cancels_play(self):
        import large_world
        self.app.root = Mock()
        self.app.on_close = Mock()
        with patch.object(gui, 'SkirmishDialog') as dialog, patch.object(large_world, 'prepare') as prepare:
            dialog.return_value.show.return_value = SimpleNamespace(seed=13), True
            def close(*args, **kwargs):
                self.app._close_requested = True
                return Mock()
            prepare.side_effect = close
            self.app.on_skirmish()
            self.launch.assert_not_called()
            self.app.on_close.assert_called_once_with()

    def test_cancel_experimental_preparation_does_not_build(self):
        self.confirm.return_value = False
        self.app.on_prepare()
        self.backend.ensure_candidate.assert_not_called()
        self.backend.deploy_runtime_files.assert_not_called()
        self.launch.assert_not_called()
        self.assertFalse(self.app._busy)

    def test_preparation_requires_valid_original_and_output_checks(self):
        self.app.environment.ready_to_patch = False
        self.app.on_prepare()
        self.backend.ensure_candidate.assert_not_called()
        self.error.assert_called_once()
        self.launch.assert_not_called()

    def running(self, *names):
        self.app.root = Mock()
        self.app.environment.running_processes = core.CheckResult(
            'running_processes', False, {'matches': [{'image_name': name, 'pid': '1'} for name in names]})

    def test_running_game_stops_only_the_replacement_of_its_own_files(self):
        self.running('clash95_hd_1280x720.exe', 'cdb.exe', '<snapshot-error>')
        build = self.backend.ensure_candidate
        with patch.object(gui, 'ask_choice') as ask, patch.object(core, 'in_use', return_value=False) as used:
            self.app.on_prepare()
            ask.assert_not_called()
            self.assertEqual(build.call_count, 1)
            used.side_effect, ask.side_effect = [True, True, False], ['again', 'again']
            self.app.on_prepare()
            self.assertEqual((build.call_count, ask.call_count), (2, 2))
            self.assertIn('clash95_hd_1280x720.exe is still running', ask.call_args.args[2])
            self.assertEqual([key for key, _ in ask.call_args.args[3]], ['again', 'cancel'])
            used.side_effect, used.return_value, ask.side_effect = None, True, ['cancel']
            self.app.on_prepare()
            self.assertEqual(build.call_count, 2)
        self.launch.assert_not_called()
        self.error.assert_not_called()

    def test_another_running_game_is_named_and_a_debugger_is_not_a_game(self):
        with patch.object(gui, 'ask_choice') as ask:
            self.running('cdb.exe', '<snapshot-error>')
            self.assertTrue(self.app._may_continue(None, play=True))
            ask.assert_not_called()
            self.running('CLASH95.EXE', 'cdb.exe')
            ask.side_effect = ['again', 'go', 'cancel']
            self.assertTrue(self.app._may_continue(None, play=True))
            self.assertEqual(self.app.refresh_environment.call_count, 1)
            self.assertIn('running: CLASH95.EXE.', ask.call_args.args[2])
            self.assertFalse(self.app._may_continue(None, play=True))

    def test_experimental_question_comes_once_per_launcher_start(self):
        import large_world
        self.app.root = Mock()
        self.confirm.side_effect = [False, True]
        self.app.on_prepare()
        self.backend.ensure_candidate.assert_not_called()
        self.app.on_prepare()
        self.app.on_prepare()
        with patch.object(gui, 'SkirmishDialog') as dialog, patch.object(large_world, 'prepare') as prepare:
            dialog.return_value.show.return_value = SimpleNamespace(seed=1), True
            prepare.return_value.collect.return_value = large_world.live_slots.Collection()
            self.launch.return_value.wait.return_value = 0
            self.app.on_skirmish()
        self.launch.assert_called_once()
        self.assertEqual(self.confirm.call_count, 2)
        self.assertEqual(self.backend.ensure_candidate.call_count, 2)

    def test_game_starts_only_from_the_front_or_after_a_click(self):
        import large_world
        self.app.root = Mock()
        with patch.object(gui, 'SkirmishDialog') as dialog, patch.object(large_world, 'prepare') as prepare, \
                patch.object(core, 'launcher_in_front', return_value=False), \
                patch.object(gui, 'ask_choice', side_effect=['cancel', 'go']) as ask:
            session = prepare.return_value
            session.collect.return_value = large_world.live_slots.Collection()
            self.launch.return_value.wait.return_value = 0
            dialog.return_value.show.return_value = SimpleNamespace(seed=1), True
            self.app.on_skirmish()
            self.launch.assert_not_called()
            session.started.assert_not_called()
            session.finish.assert_called_once_with()
            self.app.on_skirmish()
            self.launch.assert_called_once_with(session.plan, confirmed=True)
            self.assertEqual([call.args[1] for call in ask.call_args_list], ['Clash HD is ready'] * 2)

    def test_missing_wrapper_is_reported_after_preparation_without_launch(self):
        self.backend.deploy_runtime_files.return_value = {'wrapper': 'missing'}
        self.app.on_prepare()
        self.assertIn('Add a DirectDraw wrapper', self.app.status_label.configure.call_args.kwargs['text'])
        self.launch.assert_not_called()

    def test_backend_failure_is_reported_and_busy_state_is_restored(self):
        self.backend.ensure_candidate.side_effect = core.LauncherError('source mismatch')
        self.app.on_prepare()
        self.error.assert_called_once_with('Clash HD Launcher', 'source mismatch')
        self.app.status_label.configure.assert_called_with(text='Preparation failed. See Diagnostics.')
        self.backend.deploy_runtime_files.assert_not_called()
        self.assertFalse(self.app._busy)
        self.launch.assert_not_called()

    def test_action_states_distinguish_missing_game_missing_wrapper_and_busy(self):
        self.app._set_action_state()
        self.app.play_button.configure.assert_called_with(state='normal')
        self.app.environment.wrapper_dll.passed = False
        self.app._set_action_state()
        self.app.play_button.configure.assert_called_with(state='disabled')
        self.app.prepare_button.configure.assert_called_with(state='normal')
        self.app.environment.ready_to_patch = False
        self.app._set_action_state()
        self.app.prepare_button.configure.assert_called_with(state='disabled')
        self.app.environment.ready_to_patch = True
        self.app.environment.wrapper_dll.passed = True
        self.app._busy = True
        self.app._set_action_state()
        self.app.play_button.configure.assert_called_with(state='disabled')
        self.app.prepare_button.configure.assert_called_with(state='disabled')

    def test_reentrant_prepare_and_play_do_not_start_another_operation(self):
        self.app._busy = True
        self.app._play_sequence = Mock()
        self.app.on_prepare()
        self.app.on_play()
        self.app._play_sequence.assert_not_called()
        self.backend.ensure_candidate.assert_not_called()
        self.launch.assert_not_called()

    def test_play_button_preserves_existing_sequence(self):
        self.app._play_sequence = Mock()
        self.app.on_play()
        self.app._play_sequence.assert_called_once()
        self.assertFalse(self.app._busy)
        self.launch.assert_not_called()

    def test_confirmed_play_launches_the_exact_plan_after_verification(self):
        self.app.environment.base_exe = SimpleNamespace(passed=True)
        self.app.experimental_warned = True
        self.app.profile_var = SimpleNamespace(get=lambda: 'framed')
        self.app._selected_option = Mock(return_value=SimpleNamespace(is_experimental=True))
        self.app._save_settings = Mock()
        plan = self.app._selected_plan.return_value
        plan.scaling_mode, plan.candidate_exe = 'integer', Path('owned/candidate.exe')
        sequence = Mock()
        sequence.attach_mock(self.backend.verify_launch, 'verify')
        sequence.attach_mock(self.launch, 'launch')
        self.app.on_play()
        self.assertEqual([item[0] for item in sequence.mock_calls if item[0] in ('verify', 'launch')],
                         ['verify', 'launch'])
        self.backend.verify_launch.assert_called_once_with(plan)
        self.launch.assert_called_once_with(plan, confirmed=True)
        self.app._save_settings.assert_called_once()
        self.app.status_label.configure.assert_called_with(text='Started Clash HD at 1280x720.')

    def test_play_reports_missing_wrapper_or_failed_verification(self):
        self.app.environment.base_exe = SimpleNamespace(passed=True)
        self.app.experimental_warned = True
        self.app.profile_var = SimpleNamespace(get=lambda: 'framed')
        self.app._selected_option = Mock(return_value=SimpleNamespace(is_experimental=True))
        self.app._selected_plan.return_value.scaling_mode = 'integer'
        self.backend.deploy_runtime_files.return_value = {'wrapper': 'missing'}
        with patch.object(gui.messagebox, 'showwarning') as warning:
            self.app.on_play()
        warning.assert_called_once()
        self.app.status_label.configure.assert_called_with(text='DirectDraw wrapper missing. See Diagnostics.')
        self.backend.verify_launch.assert_not_called()
        self.backend.deploy_runtime_files.return_value = {'wrapper': 'copied'}
        self.backend.verify_launch.side_effect = core.LauncherError('changed bytes')
        self.app.on_play()
        self.error.assert_called_once()
        self.app.status_label.configure.assert_called_with(text='Could not start Clash HD. See Diagnostics.')
        self.assertFalse(self.app._busy)
        self.launch.assert_not_called()

    def test_apply_folders_preserves_saved_classic_resolution(self):
        self.use_folder_planner()
        self.app.settings = dict(settings.DEFAULT_SETTINGS, last_resolution='1024x768')
        self.app.game_dir_var = SimpleNamespace(get=lambda: 'C:/Games/Clash')
        self.app.candidates_dir_var = SimpleNamespace(get=lambda: 'C:/ClashTests/launcher')
        self.app.scaling_var = SimpleNamespace(get=lambda: 'integer')
        self.app._current_resolution_key = Mock(return_value='1280x720')
        with patch.object(settings, 'save_settings') as save:
            self.app.on_apply_folders()
        self.assertEqual(save.call_args.args[0]['last_resolution'], '1024x768')
        self.assertEqual(self.app.settings['clash_dir'], 'C:/Games/Clash')
        self.assertEqual(self.backend.plan_candidate.call_args.kwargs['clash_dir'], Path('C:/Games/Clash'))
        self.assertEqual(self.backend.plan_candidate.call_args.kwargs['candidates_root'], Path('C:/ClashTests/launcher'))
        self.backend.plan_candidate.assert_called_once()
        self.launch.assert_not_called()

    def test_apply_folders_rejection_does_not_persist_or_change_settings(self):
        self.use_folder_planner()
        self.app.settings = dict(settings.DEFAULT_SETTINGS)
        before = dict(self.app.settings)
        self.app.game_dir_var = SimpleNamespace(get=lambda: 'C:/Clash')
        self.app.candidates_dir_var = SimpleNamespace(get=lambda: 'C:/Clash/candidates')
        self.app.scaling_var = SimpleNamespace(get=lambda: 'integer')
        self.app._current_resolution_key = Mock(return_value='800x600')
        self.backend.plan_candidate.side_effect = core.LauncherError('Refusing candidates root inside the game directory')
        with patch.object(settings, 'save_settings') as save:
            self.app.on_apply_folders()
        save.assert_not_called()
        self.assertEqual(self.app.settings, before)
        self.error.assert_called_once()

    def use_folder_planner(self):
        del self.app._selected_plan
        self.app.profile_var = SimpleNamespace(get=lambda: 'framed')
        self.app.automatic, self.app.explicit_stage = False, None

    def test_retail_fixes_only_affect_the_selected_1080p_session(self):
        self.use_folder_planner()
        self.app.automatic = True
        self.app.manifest = presets.load_manifest()
        self.app.settings = dict(settings.DEFAULT_SETTINGS)
        self.app.profile_var = Mock()
        self.app.retail_fixes_var = Mock()
        self.app.scaling_var = Mock()
        for resolution, opt_in in [('1920x1080', True), ('1280x720', True), ('1920x1080', False)]:
            self.app._current_resolution_key = Mock(return_value=resolution)
            self.app.retail_fixes_var.get.return_value = opt_in
            self.app._selected_plan()
            profile, stage = presets.hd_recipe(resolution)
            if opt_in and resolution == '1920x1080':
                stage = gui.retail_fixes_stage()
            self.app.profile_var.set.assert_called_with(profile)
            self.assertEqual(self.backend.plan_candidate.call_args.kwargs['stage'], stage)

    def test_empty_folder_and_cancelled_browse_are_no_ops(self):
        self.app.game_dir_var = SimpleNamespace(get=lambda: '')
        self.app.candidates_dir_var = SimpleNamespace(get=lambda: 'C:/ClashTests')
        with patch.object(settings, 'save_settings') as save:
            self.app.on_apply_folders()
        save.assert_not_called()
        self.backend.plan_candidate.assert_not_called()
        variable = Mock()
        self.app.root = Mock()
        with patch.object(gui.filedialog, 'askdirectory', return_value=''):
            self.app._browse_folder(variable)
        variable.set.assert_not_called()


@unittest.skipUnless(os.environ.get('CLASH_LAUNCHER_UI_TESTS') == '1', 'opt-in isolated Tk UI lane required')
class LauncherWidgetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='clash-launcher-ui-')
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.env_patch = patch.dict(os.environ, {'LOCALAPPDATA': str(self.directory / 'settings')})
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        settings.save_settings(dict(settings.DEFAULT_SETTINGS, clash_dir=str(self.directory / 'game-not-installed'),
                                    candidates_root=str(self.directory / 'candidates')))
        # Successor and complete-HD plans only accept outputs under their fixed
        # external root; isolate it to this test's candidates folder.
        self.root_patch = patch.object(completehd, 'CANDIDATE_ROOT', self.directory / 'candidates')
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)
        self.root = None
        self.create_app()
        self.addCleanup(lambda: self.root.destroy() if self.root is not None else None)

    def create_app(self, dpi=96):
        if self.root is not None:
            self.root.destroy()
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.tk.call('tk', 'scaling', dpi / 72)
        self.app = gui.LauncherApp(self.root)
        self.root.deiconify()
        self.root.update()

    def assert_visible_bounds(self, widget):
        for child in widget.winfo_children():
            if child.winfo_ismapped():
                with self.subTest(widget=str(child), kind=child.winfo_class()):
                    self.assertGreaterEqual(child.winfo_x(), 0)
                    self.assertGreaterEqual(child.winfo_y(), 0)
                    self.assertLessEqual(child.winfo_x() + child.winfo_width(), widget.winfo_width() + 1)
                    self.assertLessEqual(child.winfo_y() + child.winfo_height(), widget.winfo_height() + 1)
                    if child.winfo_class() in ('TLabel', 'TButton', 'TEntry', 'TCombobox'):
                        self.assertGreaterEqual(child.winfo_height() + 1, child.winfo_reqheight())
                self.assert_visible_bounds(child)

    def test_compact_tabbed_layout_and_primary_actions(self):
        self.assertEqual(tuple(self.app.notebook.tab(tab, 'text') for tab in self.app.notebook.tabs()), gui.TAB_NAMES)
        self.assertEqual(self.app.prepare_button.cget('text'), 'Create HD exe')
        self.assertEqual(self.app.play_button.cget('text'), 'Play')
        self.assertIn('1920 × 1080', self.app.selection_heading.cget('text'))
        self.assertEqual(self.app.resolution_combo.get(), '1920x1080')
        self.assertEqual(self.app._selected_plan().stage, presets.battle_stage('completehd', '1920x1080'))
        self.assertEqual(self.app.notebook.select(), str(self.app.tabs['Main settings']))
        self.assertLessEqual(self.root.winfo_width(), 735)
        self.assertLessEqual(self.root.winfo_height(), 595)
        for attribute in ('renderer_combo', 'battle_toggle', 'repairs_toggle', 'executable_combo'):
            self.assertFalse(hasattr(self.app, attribute))

    def test_display_mode_monitor_preference_and_reconnection_use_real_widgets(self):
        displays = [LAPTOP, STUDIO]
        def select(identity, launcher):
            return presentation.choose_monitor(displays, identity)
        with patch.object(core, 'monitors', return_value=displays), \
                patch.object(core, 'select_monitor', side_effect=select):
            app = self.app
            app.show_settings()
            self.root.update()
            self.assertEqual(app.display_mode_combo.get(), 'Windowed')
            self.assertFalse(app.monitor_combo.winfo_ismapped())
            app.display_mode_combo.current(1)
            self.root.update()
            self.assertEqual(app.display_mode_combo.get(), 'Windowed fullscreen')
            self.assertTrue(app.monitor_combo.winfo_ismapped())
            self.assertEqual(app.monitor_combo.get(), 'Automatic')
            self.assertIn('1366x768', app.scale_preview.cget('text'))
            self.assertIn('fit', app.scale_preview.cget('text'))
            app.monitor_combo.current(2)
            app.monitor_combo.event_generate('<<ComboboxSelected>>')
            self.root.update()
            self.assertIn('Studio', app.monitor_combo.get())
            self.assertIn('3840x2160', app.monitor_combo.get())
            self.assertIn('2×', app.scale_preview.cget('text'))
            self.assertIn('No margins', app.mode_note.cget('text'))
            self.assertIn('Experimental', app.mode_note.cget('text'))
            app.display_mode_combo.current(0)
            app._save_settings()
            self.assertEqual(settings.load_settings()['monitor'], STUDIO.identity)
            app.display_mode_combo.current(1)
            app._save_settings()
            displays.pop()
            self.create_app()
            self.assertEqual(self.app.display_mode_combo.get(), 'Windowed fullscreen')
            self.assertIn('Automatic', self.app.monitor_combo.get())
            self.assertIn('unavailable', self.app.monitor_combo.get().lower())
            self.app._save_settings()
            self.assertEqual(settings.load_settings()['monitor'], STUDIO.identity)
            displays.insert(0, STUDIO)
            self.create_app()
            self.assertIn('Studio', self.app.monitor_combo.get())
            self.app.monitor_combo.current(0)
            self.app.monitor_combo.event_generate('<<ComboboxSelected>>')
            self.app._save_settings()
            self.assertEqual(settings.load_settings()['monitor'], 'auto')

    def test_matching_monitors_show_positions_and_keep_the_selected_device_after_reordering(self):
        primary = replace(LAPTOP, name='Generic PnP Monitor', width=1920, height=1080)
        other = replace(primary, identity=STUDIO.identity, primary=False, left=-1920)
        displays = [other, primary]
        app = self.app
        with patch.object(core, 'monitors', return_value=displays), \
                patch.object(core, 'select_monitor', side_effect=lambda key, _: presentation.choose_monitor(displays, key)):
            app.show_settings()
            app.display_mode_combo.current(1)
            self.root.update()
            self.assertIn('Primary', app.monitor_combo.cget('values')[2])
            app.monitor_combo.current(1)
            app.monitor_combo.event_generate('<<ComboboxSelected>>')
            self.assertIn('Left', app.monitor_combo.get())
            for x, y, label in ((1920, 0, 'Right'), (-200, -1080, 'Above'), (0, 1080, 'Below')):
                displays[:] = [primary, replace(other, left=x, top=y)]
                app._refresh_monitors()
                self.assertIn(label, app.monitor_combo.get())
                self.assertEqual(app._play_monitor().identity, other.identity)
            displays[:] = [replace(m, name='Studio') for m in displays]
            app._refresh_monitors()
            self.assertIn('Below', app.monitor_combo.get())
            self.assertIn('Studio', app.monitor_combo.get())

    def test_play_once_uses_a_separate_actual_plan_and_saves_the_original_settings(self):
        app = self.app
        original = app._selected_plan()
        app.environment = SimpleNamespace(base_exe=SimpleNamespace(passed=True), ready_to_patch=True,
                                          wrapper_dll=SimpleNamespace(passed=True),
                                          running_processes=SimpleNamespace(passed=True))
        app.experimental_warned = True
        with patch.object(core, 'monitors', return_value=[LAPTOP]), \
                patch.object(core, 'select_monitor', return_value=presentation.Selection(LAPTOP)), \
                patch.object(core, 'in_use', return_value=False), patch.object(app, 'refresh_environment'), \
                patch.object(app, '_ready_to_start', return_value=True), patch.object(gui, 'ask_choice', return_value='once'), \
                patch.object(app, '_prepare_deployment', return_value={'wrapper': 'copied'}) as prepare, \
                patch.object(core, 'launch_game') as launch, patch.object(core, 'wait_for_game', return_value=0) as wait, \
                patch.object(gui.messagebox, 'showerror') as error:
            app.display_mode_combo.current(1)
            app.on_play()
            error.assert_not_called()
            plan = prepare.call_args.args[0]
            self.assertNotEqual(original.candidate_dir, plan.candidate_dir)
            self.assertEqual((plan.resolution, plan.renderer), ('1366x768', 'modalwidgets'))
            launch.assert_called_once_with(plan, confirmed=True)
            wait.assert_called_once()
            self.assertEqual(app._selected_plan(), original)
            saved = settings.load_settings()
            self.assertEqual((saved['hd_resolution'], saved['display_mode']), ('1920x1080', 'borderless'))

    def test_pending_monitor_refresh_is_cancelled_when_the_window_is_destroyed(self):
        with patch.object(core, 'monitors', return_value=[LAPTOP]), \
                patch.object(core, 'select_monitor', return_value=presentation.Selection(LAPTOP)):
            self.app.display_mode_combo.current(1)
            self.app._launcher_moved(SimpleNamespace(widget=self.root))
            timer = self.app._preview_timer
            self.assertIsNotNone(timer)
            root = self.root
            root.destroy()
            self.root = None
            self.assertNotIn(timer, root.tk.call('after', 'info'))

    def test_fullscreen_with_custom_dimensions_fits_short_and_high_dpi_desktops(self):
        with patch.object(core, 'monitors', return_value=[STUDIO]), \
                patch.object(core, 'select_monitor', return_value=presentation.Selection(STUDIO)):
            for width, height, dpi in ((800, 600, 96), (1280, 720, 120), (1920, 1080, 192)):
                with patch.object(tk.Tk, 'winfo_screenwidth', return_value=width), \
                        patch.object(tk.Tk, 'winfo_screenheight', return_value=height):
                    self.create_app(dpi)
                self.app.show_settings()
                self.app.display_mode_combo.current(1)
                self.app.resolution_var.set('custom')
                self.app.custom_width_var.set('1280')
                self.app.custom_height_var.set('720')
                self.root.update()
                self.assertIn('3×', self.app.scale_preview.cget('text'))
                self.assert_visible_bounds(self.app.shell)
                for widget in (self.app.monitor_combo, self.app.custom_row, self.app.retail_toggle,
                               self.app.autoscout_toggle,
                               self.app.scale_preview, self.app.validation_label):
                    self.assertTrue(widget.winfo_ismapped())
                self.app._show_home(self.directory)
                self.app.show_settings(False)
                self.root.update()
                self.assertTrue(self.app.play_button.winfo_ismapped())
                self.assert_visible_bounds(self.app.shell)

    def test_gameplay_option_follows_the_menu_and_play_for_one_session(self):
        from launcher_gog_fixture import installation
        game = self.directory / 'Clash'
        game.mkdir()
        (game / core.BASE_EXE_NAME).write_bytes(b'synthetic')
        (game / core.WRAPPER_DLL_NAME).write_bytes(b'wrapper')
        with (installation(game, b'synthetic'), patch.object(core, 'launch_game') as launch,
              patch.object(gui.filedialog, 'askdirectory', return_value=str(game)),
              patch.object(gui.messagebox, 'showerror') as error):
            self.app.choose_game_button.invoke()
            self.root.update()
            self.app.settings_button.invoke()
            self.root.update()
            self.assertTrue(self.app.retail_toggle.winfo_ismapped())
            self.assertFalse(self.app.retail_fixes_var.get())
            self.assertTrue(self.app.autoscout_toggle.winfo_ismapped())
            self.assertFalse(self.app.autoscout_var.get())
            self.app.autoscout_toggle.invoke()
            self.assertEqual(self.app._selected_plan().stage, gui.autoscout_stage())
            self.assertIn('hold Shift', self.app.display_hint.cget('text'))
            self.app.retail_toggle.invoke()
            self.assertFalse(self.app.autoscout_var.get())
            enabled = self.app._selected_plan()
            self.assertEqual(enabled.stage, gui.retail_fixes_stage())
            self.app.settings_button.invoke()
            self.root.update()
            self.assertTrue(self.app.play_button.winfo_ismapped())
            self.assertIn('Fixes on', self.app.home_label.cget('text'))
            self.assertIn('WASD or arrows', self.app.component_list.cget('text'))
            self.assertIn('E to end turn', self.app.component_list.cget('text'))
            self.assertIn('Tab next army', self.app.component_list.cget('text'))
            self.assertIn('F9 load menu', self.app.component_list.cget('text'))
            with (patch.object(self.app, '_accept_experimental', return_value=True),
                  patch.object(self.app, '_may_continue', return_value=False) as confirm):
                self.app.play_button.invoke()
                confirm.assert_called_once_with(enabled.candidate_exe, play=True)
            error.assert_not_called()
            launch.assert_not_called()
            self.app.home_size.set('1280x720')
            self.assertIn('disabled', self.app.retail_toggle.state())
            self.assertIn('disabled', self.app.autoscout_toggle.state())
            self.assertNotIn('Fixes on', self.app.home_label.cget('text'))
            self.assertEqual(self.app._selected_plan().stage, presets.hd_recipe('1280x720')[1])
            self.app.home_size.set('1920x1080')
            self.assertEqual(self.app._selected_plan().stage, enabled.stage)
            self.app.autoscout_toggle.invoke()
            self.assertFalse(self.app.retail_fixes_var.get())
            self.assertEqual(self.app._selected_plan().stage, gui.autoscout_stage())
            self.app._save_settings()
            self.create_app()
            self.assertFalse(self.app.retail_fixes_var.get())
            self.assertFalse(self.app.autoscout_var.get())
            self.assertEqual(self.app._selected_plan().stage, presets.hd_recipe('1920x1080')[1])

    def test_preparation_keeps_tk_dispatching_and_logs_on_the_ui_thread(self):
        release = threading.Event()
        gui_thread = threading.get_ident()
        def verify(progress):
            progress('Checking candidate bytes')
            self.assertTrue(release.wait(10))
            return threading.get_ident()

        observed = []
        with patch.object(self.app, 'log', side_effect=lambda line: observed.append((line, threading.get_ident()))):
            self.root.after(25, release.set)
            worker = self.app._with_progress(verify)
        self.assertNotEqual(worker, gui_thread)
        self.assertEqual(observed, [('Checking candidate bytes', gui_thread)])
        self.assertFalse(self.root.tk.getboolean(self.root.tk.call('tk', 'busy', 'status', self.root)))

    def test_elapsed_activity_is_shown_only_for_the_worker(self):
        self.assertFalse(self.app.activity.winfo_ismapped())
        release = threading.Event()
        observed = []

        def observe():
            # The worker's timeout bounds both Tk layout and its first progress update.
            mapped = self.app.activity_bar.winfo_ismapped()
            elapsed = self.app.elapsed_label.cget('text')
            if not mapped or elapsed == 'Elapsed 0:00':
                self.root.after(10, observe)
                return
            observed.append((mapped, elapsed))
            release.set()

        readings = iter([100.0])
        with patch.object(gui, 'monotonic', side_effect=lambda: next(readings, 162.4)):
            self.root.after(0, observe)
            self.assertTrue(self.app._with_progress(lambda log: release.wait(5)))
        self.root.update()
        self.assertEqual(observed, [(True, 'Elapsed 1:02')])
        self.assertFalse(self.app.activity.winfo_ismapped())
        self.assertFalse(self.root.tk.getboolean(self.root.tk.call('tk', 'busy', 'status', self.root)))

    def test_window_names_the_current_step_only_when_asked(self):
        def steps(log):
            log('First step…\nfolder of the step')
        self.app.status_label.configure(text='Before')
        self.app._with_progress(steps)
        self.assertEqual(str(self.app.status_label.cget('text')), 'Before')
        self.app._with_progress(steps, show=True)
        self.assertEqual(str(self.app.status_label.cget('text')), 'First step…')

    def test_exception_stops_activity_and_unlocks_window(self):
        def fail(progress):
            raise core.LauncherError('could not prepare')
        with self.assertRaisesRegex(core.LauncherError, 'could not prepare'):
            self.app._with_progress(fail)
        self.root.update()
        self.assertFalse(self.app.activity.winfo_ismapped())
        self.assertFalse(self.root.tk.getboolean(self.root.tk.call('tk', 'busy', 'status', self.root)))

    def test_close_during_play_finishes_deployment_without_starting_game(self):
        release = threading.Event()
        started = threading.Event()
        plan = SimpleNamespace(renderer='classic', resolution='800x600', stage='test', scaling_mode='integer',
                               clash_dir=self.directory, candidate_exe=self.directory / 'clash95_none.exe')
        backend = Mock()
        def prepare(*args, **kwargs):
            started.set()
            self.assertTrue(release.wait(10))
            return {'prepared': True}
        backend.ensure_candidate.side_effect = prepare
        backend.deploy_runtime_files.return_value = {'wrapper': 'copied'}
        self.app.environment = SimpleNamespace(base_exe=SimpleNamespace(passed=True),
                                               running_processes=SimpleNamespace(passed=True))
        def close_when_started():
            if not started.is_set():
                self.root.after(20, close_when_started)
                return
            self.app.on_close()
            release.set()
        with patch.object(core, 'require_installation'), \
                patch.object(self.app, 'refresh_environment'), patch.object(self.app, '_backend', return_value=backend), \
                patch.object(self.app, '_selected_plan', return_value=plan), patch.object(core, 'launch_game') as launch, \
                patch.object(gui.messagebox, 'askokcancel', return_value=True), \
                patch.object(settings, 'release_lock') as unlock:
            self.root.after(0, close_when_started)
            self.app.on_play()
        self.root = None  # The close handler already destroyed it.
        backend.deploy_runtime_files.assert_called_once()
        launch.assert_not_called()
        unlock.assert_called_once()
        self.assertFalse(self.app._busy)

    def test_missing_game_disables_create_and_play_without_claiming_readiness(self):
        self.assertIn('disabled', self.app.play_button.state())
        self.assertIn('disabled', self.app.prepare_button.state())
        self.assertIn('disabled', self.app.skirmish_button.state())
        self.assertIn('missing or unrecognized', self.app.status_label.cget('text'))
        self.assertFalse(self.app.environment.base_exe.passed)
        self.assertFalse((self.directory / 'candidates').exists())

    def test_choose_game_with_original_output_default_uses_native_full_hd_plan(self):
        from launcher_gog_fixture import installation
        game = self.directory / 'My GOG games' / 'Clash'
        game.mkdir(parents=True)
        (game / core.BASE_EXE_NAME).write_bytes(b'synthetic')
        (game / core.WRAPPER_DLL_NAME).write_bytes(b'wrapper')
        settings.save_settings(dict(settings.defaults(), clash_dir=str(self.directory / 'missing'),
                                    candidates_root=r'C:\ClashTests\launcher'))
        with (patch.object(completehd, 'CANDIDATE_ROOT', core.DEFAULT_CANDIDATES_ROOT.parent),
              installation(game, b'synthetic'), patch.object(core, 'launch_game') as launch,
              patch.object(gui.filedialog, 'askdirectory', return_value=str(game)),
              patch.object(gui.messagebox, 'showerror') as error):
            self.create_app()
            self.assertIn('1920 × 1080', self.app.selection_heading.cget('text'))
            self.app.choose_game_button.invoke()
            self.root.update()
            error.assert_not_called()
            launch.assert_not_called()
            self.assertEqual(self.app._selected_plan().candidates_root, core.DEFAULT_CANDIDATES_ROOT)
            self.assertEqual(settings.load_settings()['clash_dir'], str(game))
            self.assertEqual(settings.load_settings()['candidates_root'], str(core.DEFAULT_CANDIDATES_ROOT))
            self.assertNotIn('disabled', self.app.play_button.state())

    def test_unsafe_folder_reports_folder_instead_of_bad_resolution(self):
        self.app.settings['candidates_root'] = str(ROOT / 'unsafe-builds')
        self.app.refresh_display_plan()
        self.assertIn('folder', self.app.selection_heading.cget('text'))
        self.assertIn('inside the repository', self.app.validation_label.cget('text'))
        self.assertIn('disabled', self.app.play_button.state())

    def test_choose_game_cancellation_or_invalid_folder_keeps_existing_settings(self):
        before = settings.settings_path().read_bytes()
        self.assertTrue(self.app.choose_game_button.winfo_ismapped())
        with (patch.object(gui.filedialog, 'askdirectory', side_effect=['', str(self.directory)]),
              patch.object(gui.messagebox, 'showerror') as error, patch.object(core, 'launch_game') as launch):
            self.app.choose_game_button.invoke()
            error.assert_not_called()
            self.app.choose_game_button.invoke()
            error.assert_called_once()
            self.assertIn('clash95.exe and the DATA folder', error.call_args.args[1])
            (self.directory / core.BASE_EXE_NAME).write_bytes(b'wrong game')
            with patch.object(gui.filedialog, 'askdirectory', return_value=str(self.directory)):
                self.app.choose_game_button.invoke()
            self.assertEqual(error.call_count, 2)
            self.assertIn('GOG version', error.call_args.args[1])
            self.assertNotIn('SHA-256', error.call_args.args[1])
            self.assertIn('SHA-256', self.app.log_text.get('1.0', 'end'))
            launch.assert_not_called()
        self.assertEqual(settings.settings_path().read_bytes(), before)
        self.assertIn('disabled', self.app.play_button.state())

    def test_choose_game_accepts_data_subfolder_and_enables_play_without_launching(self):
        from launcher_gog_fixture import installation
        game = self.directory / 'My GOG games' / 'Clash'
        game.mkdir(parents=True)
        (game / core.BASE_EXE_NAME).write_bytes(b'synthetic')
        (game / core.WRAPPER_DLL_NAME).write_bytes(b'wrapper')
        self.app.candidates_dir_var.set(str(self.directory / 'unapplied'))
        with (installation(game, b'synthetic'), patch.object(core, 'launch_game') as launch,
              patch.object(gui.filedialog, 'askdirectory', return_value=str(game / 'DATA')),
              patch.object(core.process_hygiene_guard, 'process_snapshot_rows', return_value=([], 0, '')) as snapshot,
              patch.object(gui.messagebox, 'showerror') as error):
            self.app.choose_game_button.invoke()
            self.root.update()
            error.assert_not_called()
            launch.assert_not_called()
            self.assertEqual(self.app.game_dir_var.get(), str(game))
            self.assertEqual(settings.load_settings()['clash_dir'], str(game))
            self.assertEqual(settings.load_settings()['candidates_root'], str(self.directory / 'candidates'))
            self.assertFalse(self.app.choose_game_button.winfo_ismapped())
            self.assertTrue(self.app.play_button.winfo_ismapped())
            self.assertTrue(self.app.skirmish_button.winfo_ismapped())
            self.assertTrue(self.app.home_size.winfo_ismapped())
            self.assertFalse(self.app.notebook.winfo_ismapped())
            self.app.settings_button.invoke()
            self.root.update()
            self.assertTrue(self.app.notebook.winfo_ismapped())
            self.assertTrue(self.app.prepare_button.winfo_ismapped())
            self.assertTrue(self.app.folder_button.winfo_ismapped())
            self.app.settings_button.invoke()
            self.root.update()
            self.assertTrue(self.app.play_button.winfo_ismapped())
            self.assertNotIn('disabled', self.app.play_button.state())
            self.assertNotIn('disabled', self.app.skirmish_button.state())
            self.assertIn('Play prepares HD', self.app.status_label.cget('text'))
            snapshot.return_value = ([{'image_name': 'clash95_hd_session.exe', 'pid': '123'}], 0, '')
            self.app.refresh_environment()
            self.assertIn('Clash is running: clash95_hd_session.exe', self.app.status_label.cget('text'))
            launch.assert_not_called()
            self.assertFalse((self.directory / 'candidates').exists())

    def test_discovered_game_waits_for_confirmation_then_restores_only_verified_artwork(self):
        from launcher_gog_fixture import installation
        game = self.directory / 'My Game'
        game.mkdir()
        (game / core.BASE_EXE_NAME).write_bytes(b'synthetic')
        (game / core.WRAPPER_DLL_NAME).write_bytes(b'wrapper')
        settings.settings_path().unlink()
        data = synthetic_title()
        digest = core.sha256_bytes(data)
        with (patch.dict(settings.DEFAULT_SETTINGS, candidates_root=str(self.directory / 'candidates')),
              installation(game, b'synthetic'), patch.object(core.gog, 'FRAME_SHA256', digest),
              patch.object(gui.art, '_TITLE', (0, len(data), digest)),
              patch.object(core.gog, 'find_installation', return_value=game) as discover,
              patch.object(gui.filedialog, 'askdirectory', return_value=str(game)),
              patch.object(gui.messagebox, 'showerror') as error, patch.object(core, 'launch_game') as launch):
            archive = game / 'DATA' / 'GFX3.RES'
            archive.write_bytes(data)
            with patch.object(gui.art, 'title', wraps=gui.art.title) as read:
                self.create_app()
                self.assertTrue(self.app.environment.base_exe.passed)
                self.assertTrue(self.app.choose_game_button.winfo_ismapped())
                for button in (self.app.play_button, self.app.skirmish_button, self.app.prepare_button):
                    self.assertFalse(button.winfo_ismapped())
                    self.assertIn('disabled', button.state())
                    button.invoke()
                read.assert_not_called()
                self.assertFalse(settings.settings_path().exists())
                self.app.choose_game_button.invoke()
                self.root.update()
                error.assert_not_called()
                read.assert_called_once_with(game)
                self.assertEqual(self.app.banner.photo.get(10, 10), (18, 52, 86))
                cached = self.app.banner.photo
                self.app._draw_banner()
                self.assertIs(self.app.banner.photo, cached)
                self.assertTrue(self.app.play_button.winfo_ismapped())
                self.assertNotIn('disabled', self.app.play_button.state())
            self.create_app()
            discover.assert_called_once()
            self.assertIsNotNone(self.app.banner.photo)
            archive.write_bytes(data[:-1])
            self.app.refresh_environment()
            self.root.update()
            self.assertTrue(self.app.choose_game_button.winfo_ismapped())
            self.assertIsNone(self.app.banner.photo)
            self.assertIsNone(self.app.banner.source)
            self.assertFalse(self.app.play_button.winfo_ismapped())
            self.assertIn('disabled', self.app.play_button.state())
            error.assert_not_called()
            launch.assert_not_called()

    def test_discovery_only_runs_without_saved_settings(self):
        game = self.directory / 'first-run'
        with patch.object(core.gog, 'find_installation', return_value=game) as discover:
            self.create_app()
            discover.assert_not_called()
            settings.settings_path().unlink()
            self.create_app()
            discover.assert_called_once()
            self.assertEqual(self.app.game_dir_var.get(), str(game))
            self.assertFalse(settings.settings_path().exists())

    def test_size_alone_changes_labels_geometry_and_components(self):
        self.assertIn('Expanded tactical battles', self.app.component_list.cget('text'))
        for size, pixels, tiles in (('1366x768', '1302 x 736', '21 x 12'), ('1280x720', '1216 x 688', '19 x 11')):
            with self.subTest(size=size):
                self.app.resolution_var.set(size)
                self.root.update()
                self.assertEqual(self.app.profile_var.get(), 'modalwidgets')
                self.assertEqual(self.app._selected_plan().stage, shortcuts_preset_stage())
                self.assertIn('Experimental', self.app.profile_badge.cget('text'))
                self.assertIn(pixels, self.app.viewport_label.cget('text'))
                self.assertIn(tiles, self.app.viewport_label.cget('text'))
                self.assertIn('Barracks', self.app.component_list.cget('text'))
                self.assertIn('shaded map', self.app.display_hint.cget('text'))
                self.assertNotIn('Expanded tactical battles', self.app.component_list.cget('text'))
                self.assertNotIn('Centered battle controls', self.app.component_list.cget('text'))

    def test_native_stable_status_does_not_transfer_to_hd(self):
        self.assertIn('Experimental', self.app.profile_badge.cget('text'))
        self.app.resolution_var.set('800x600')
        self.assertIn('Stable', self.app.profile_badge.cget('text'))
        self.assertIn('Classic adventure map', self.app.component_list.cget('text'))
        self.app.resolution_var.set('1920x1080')
        self.assertIn('Experimental', self.app.profile_badge.cget('text'))
        self.assertIn('Centered battle controls', self.app.component_list.cget('text'))

    def test_custom_resolution_fields_validate_and_hide_again(self):
        self.app.resolution_var.set('custom')
        self.app.home_size.event_generate('<<ComboboxSelected>>')
        self.app.custom_width_var.set('802')
        self.app.custom_height_var.set('602')
        self.root.update()
        self.assertTrue(self.app.custom_row.winfo_ismapped())
        self.assertTrue(self.app._plan_valid)
        self.assertEqual(self.app.home_label.cget('text'), '802 × 602')
        self.assertIn('738 x 570', self.app.viewport_label.cget('text'))
        self.assert_visible_bounds(self.app.tabs['Main settings'])
        self.app.custom_width_var.set('803')
        self.assertFalse(self.app._plan_valid)
        self.assertIn('disabled', self.app.play_button.state())
        self.assertIn('even', self.app.validation_label.cget('text'))
        for invalid in ('9' * 5000, '²'):
            self.app.custom_width_var.set(invalid)
            self.assertFalse(self.app._plan_valid)
            self.assertIn('disabled', self.app.prepare_button.state())
            self.assertFalse(self.app.component_list.cget('text'))
        self.app.resolution_var.set('1280x720')
        self.root.update()
        self.assertFalse(self.app.custom_row.winfo_ismapped())
        self.assertTrue(self.app._plan_valid)

    def test_all_tabs_fit_at_default_size(self):
        self.assert_visible_bounds(self.app.shell)
        self.app.settings_button.invoke()
        for name, tab in self.app.tabs.items():
            self.app.notebook.select(tab)
            self.root.update()
            with self.subTest(tab=name):
                self.assert_visible_bounds(self.app.shell)

    def test_skirmish_dialog_seed_and_resume_at_all_dpi(self):
        from launcher_gog_fixture import installation
        game = self.directory / 'Clash'
        game.mkdir()
        (game / core.BASE_EXE_NAME).write_bytes(b'synthetic')
        (game / core.WRAPPER_DLL_NAME).write_bytes(b'wrapper')
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(installation(game, b'synthetic'))
        settings.save_settings(dict(self.app.settings, clash_dir=str(game)))
        for dpi in (96, 144, 192):
            self.create_app(dpi)
            self.assertTrue(self.app.skirmish_button.winfo_ismapped())
            self.assert_visible_bounds(self.app.shell)
            import large_world
            good = large_world.SavedGame(Path('3.chdsav'), 'My castle', 1_700_000_000.0, 19, 13, '3')
            other = large_world.SavedGame(Path('4.chdsav'), 'Older', 1_600_000_000.0, 5, 4294967295, '2 (older)')
            bad = large_world.SavedGame(Path('5.chdsav'), '5.chdsav', 1_800_000_000.0, problem='5.chdsav is damaged.')
            box = gui.SkirmishDialog(self.app, (bad, good, other))
            box.window.deiconify()
            self.root.update()
            self.assertEqual((box.mode.get(), box._game()), ('resume', good))
            rows = box.list.get_children()
            self.assertEqual(box.list.item(rows[1], 'values')[:2], ('My castle', '19'))
            with patch.object(gui.messagebox, 'showerror') as error, patch.object(large_world, 'request') as request:
                box.list.selection_set(rows[0])
                self.root.update()
                self.assertEqual(box.about.cget('text'), bad.problem)
                box.play.invoke()
                self.assertEqual(error.call_args.args[1], bad.problem)
                request.assert_not_called()
            box.window.destroy()
            with patch.object(large_world, 'request', return_value='map') as request:
                chosen = gui.SkirmishDialog(self.app, (good, other))
                chosen.list.selection_set(chosen.list.get_children()[1])
                chosen.play.invoke()
                self.assertEqual(chosen.result, ('map', True))
                self.assertEqual(request.call_args.kwargs['resume_save'], other.path)
                self.assertIsNone(request.call_args.kwargs['seed'])
            box = gui.SkirmishDialog(self.app)
            box.window.deiconify()
            self.root.update()
            with self.subTest(dpi=dpi):
                self.assert_visible_bounds(box.window)
                self.assertTrue(box.seed_entry.instate(['!disabled']))
                self.assertEqual(box.mode.get(), 'new')
                self.assertIn('no saved', box.about.cget('text'))
                with patch.object(gui.messagebox, 'showerror') as error:
                    box.resume_radio.invoke()
                    box.play.invoke()
                    self.assertIn('Choose a saved game', error.call_args.args[1])
                with patch.object(gui.filedialog, 'askopenfilename', return_value='test.chdsav'):
                    box.browse.invoke()
                self.assertEqual(box._game().path, Path('test.chdsav'))
                self.assertIn('no longer exists', box.about.cget('text'))
                self.assertTrue(box.seed_entry.instate(['disabled']))
                box.new_radio.invoke()
                self.assertIsNone(box._game())
                with patch.object(gui.messagebox, 'showerror') as error:
                    box.seed.set('4294967296')
                    box.prepare.invoke()
                    error.assert_called_once()
                    self.assertIsNone(box.result)
                box.seed.set('0')
                box.prepare.invoke()
                request, play = box.result
                self.assertFalse(play)
                self.assertEqual(request.seed, 0)
                self.assertIsNone(request.resume_save)

    def test_choice_window_returns_the_named_button_and_closing_means_the_last_one(self):
        buttons = (('again', 'Check again'), ('go', 'Start anyway'), ('cancel', 'Cancel'))
        for dpi in (96, 192):
            self.create_app(dpi)
            for label, expected in (('Check again', 'again'), ('Start anyway', 'go'), (None, 'cancel')):
                def press():
                    top = next(child for child in self.root.winfo_children() if child.winfo_class() == 'Toplevel')
                    self.root.update_idletasks()
                    self.assert_visible_bounds(top)
                    row = top.winfo_children()[0].winfo_children()[1].winfo_children()
                    self.assertEqual([button.cget('text') for button in row], [text for _, text in buttons])
                    if label is None:
                        top.destroy()
                    else:
                        row[[text for _, text in buttons].index(label)].invoke()
                self.root.after(100, press)
                self.assertEqual(gui.ask_choice(self.root, 'Clash is already running', 'Clash is running. ' * 12, buttons), expected)

    def test_escape_from_the_size_offer_cancels(self):
        # Invoke Tk's bound callback in this test interpreter without sending desktop input.
        bind = tk.Toplevel.bind
        def capture_escape(top, sequence=None, func=None, add=None):
            if sequence == '<Escape>':
                top.after(30, lambda: func(None))
            return bind(top, sequence, func, add)
        with patch.object(tk.Toplevel, 'bind', capture_escape):
            answer = gui.ask_choice(self.root, 'Choose a resolution', 'Use 1366x768 for this game?',
                                    (('once', 'Use once'), ('cancel', 'Cancel')))
            self.assertEqual(answer, 'cancel')

    def test_short_desktops_keep_the_whole_menu_after_a_monitor_change(self):
        for width, height, dpi in ((800, 600, 96), (1280, 720, 120), (1920, 1080, 192)):
            with self.subTest(screen=(width, height), dpi=dpi):
                saved = dict(self.app.settings, window_geometry='1460x1180+2300+400')
                settings.save_settings(saved)
                with patch.object(tk.Tk, 'winfo_screenwidth', return_value=width), \
                     patch.object(tk.Tk, 'winfo_screenheight', return_value=height):
                    self.create_app(dpi)
                self.assertLessEqual(self.root.winfo_width() + self.root.winfo_x(), width)
                self.assertLessEqual(self.root.winfo_height() + self.root.winfo_y(), height)
                self.assertLessEqual(self.root.winfo_height(), height - round(80 * dpi / 96))
                self.assert_visible_bounds(self.app.shell)
                dialog = gui.SkirmishDialog(self.app)
                dialog.window.deiconify()
                self.root.update()
                self.assert_visible_bounds(dialog.window)
                for pos, size in (('winfo_x', 'winfo_width'), ('winfo_y', 'winfo_height')):
                    mid = getattr(self.root, pos)() + getattr(self.root, size)() / 2
                    actual = getattr(dialog.window, pos)() + getattr(dialog.window, size)() / 2
                    self.assertAlmostEqual(mid, actual, delta=2)
                dialog.window.destroy()
                self.app.settings_button.invoke()
                self.app.resolution_var.set('custom')
                for tab in self.app.tabs.values():
                    self.app.notebook.select(tab)
                    self.root.update()
                    self.assert_visible_bounds(self.app.shell)

    def test_minimum_size_and_high_dpi_keep_controls_inside_tabs(self):
        for dpi in (96, 144, 192):
            self.create_app(dpi)
            self.assert_visible_bounds(self.app.shell)
            canvas = self.app.banner
            left, top, right, bottom = canvas.bbox("instructions")
            self.assertGreaterEqual(left, canvas.winfo_width() // 2 - self.app._px(214))
            self.assertLessEqual(right, canvas.winfo_width() // 2 + self.app._px(214))
            self.assertGreater(top, canvas.bbox("heading")[3])
            self.assertLess(bottom, self.app.choose_game_button.winfo_y())
            self.app.settings_button.invoke()
            self.app.resolution_var.set('custom')
            self.app.custom_width_var.set('1366')
            self.app.custom_height_var.set('768')
            width, height = self.root.minsize()
            self.root.geometry(f'{width}x{height}')
            self.app.status_label.configure(text='Preparing Clash HD at 1920x1080…')
            self.app.elapsed_label.configure(text='Elapsed 123:45')
            self.app.activity.grid()
            for name, tab in self.app.tabs.items():
                self.app.notebook.select(tab)
                self.root.update()
                with self.subTest(dpi=dpi, tab=name):
                    self.assert_visible_bounds(self.app.shell)

    def test_diagnostics_button_opens_details_not_a_process(self):
        self.app.show_settings()
        self.root.update()
        buttons = []
        def collect(parent):
            for child in parent.winfo_children():
                if child.winfo_class() == 'TButton':
                    buttons.append(child)
                collect(child)
        collect(self.app.tabs['Main settings'])
        button = next(b for b in buttons if b.cget('text') == 'View diagnostics')
        with patch.object(core, 'launch_game') as launch:
            button.invoke()
        self.assertEqual(self.app.notebook.select(), str(self.app.tabs['Diagnostics']))
        launch.assert_not_called()
        self.assertEqual(len(self.app.env_labels), 4)

    def test_banner_is_original_vector_ui_and_redraw_does_not_accumulate_items(self):
        self.app._draw_banner()
        first = len(self.app.banner.find_all())
        self.app._draw_banner()
        self.assertEqual(first, len(self.app.banner.find_all()))
        titles = [self.app.banner.itemcget(item, 'text') for item in self.app.banner.find_all()
                  if self.app.banner.type(item) == 'text']
        self.assertIn('CLASH HD', titles)
        self.assertNotIn('HEROES', ' '.join(titles))
        self.assertFalse(any(self.app.banner.type(item) == 'image' for item in self.app.banner.find_all()))

    def test_frozen_launcher_requires_verified_hd_sources(self):
        self.root.destroy()
        self.root = None
        with patch.object(sys, 'frozen', True, create=True):
            with patch.object(gui.bootstrap, 'bundled_sources_verified', return_value=False):
                with self.assertRaisesRegex(core.LauncherError, 'verified bundled sources'):
                    self.create_app()
            with patch.object(gui.bootstrap, 'require_bundled_sources', return_value=ROOT):
                self.create_app()
                self.assertEqual(self.app._selected_plan().stage, presets.battle_stage('completehd', '1920x1080'))


if __name__ == '__main__':
    unittest.main()
