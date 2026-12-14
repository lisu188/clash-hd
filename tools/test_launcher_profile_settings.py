"""Per-profile settings migration and hidden launcher widget roundtrips.

No game, capture, foreground input or user settings are accessed.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/launcher"))
import settings
import run


class ProfileSettingsTests(unittest.TestCase):
    def test_legacy_settings_keep_classic_and_fresh_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            fresh = settings.load_settings(path)
            self.assertEqual(fresh["last_profile"], "classic")
            self.assertEqual(settings.resolution_for_profile(fresh, "classic"), "800x600")
            path.write_text(json.dumps({"schema": 1, "last_resolution": "1024x768"}))
            old = settings.load_settings(path)
            self.assertEqual(old["last_profile"], "classic")
            self.assertEqual(settings.resolution_for_profile(old, "classic"), "1024x768")
            self.assertEqual(settings.resolution_for_profile(old, "modalwidgets"), "800x600")

    def test_all_four_selections_roundtrip_independently_without_default_aliasing(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            data = settings.defaults()
            selected = dict(zip(settings.PROFILES, ("1024x768", "1920x1080", "2560x1440", "3840x2160")))
            for profile, resolution in selected.items():
                settings.remember_selection(data, profile, resolution)
                settings.save_settings(data, path)
                data = settings.load_settings(path)
                self.assertEqual(data["last_profile"], profile)
            for profile, resolution in selected.items():
                self.assertEqual(settings.resolution_for_profile(data, profile), resolution)
            self.assertEqual(data["last_resolution"], "1024x768")
            self.assertEqual(settings.defaults()["profile_resolutions"], dict.fromkeys(settings.PROFILES, "800x600"))

    def test_malformed_profile_map_and_unknown_profile_cannot_choose_a_recipe(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text(json.dumps({"schema": 1, "last_profile": "other",
                "profile_resolutions": {"framed": False, "modalwidgets": {}, "completehd": "", "other": "3840x2160"}}))
            data = settings.load_settings(path)
            self.assertEqual(data, settings.defaults())
            path.write_text(json.dumps({"schema": 1, "profile_resolutions": ["3840x2160"]}))
            self.assertEqual(settings.load_settings(path), settings.defaults())
            with self.assertRaises(ValueError):
                settings.remember_selection(data, "other", "1920x1080")

    def test_tactical_choice_requires_supported_matching_size_and_explicit_opt_in(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            data = settings.defaults()
            for profile, resolution in run.BATTLE_RECIPES:
                with self.subTest(profile=profile, resolution=resolution):
                    settings.remember_selection(data, profile, resolution, battle=True)
                    settings.save_settings(data, path)
                    data = settings.load_settings(path)
                    self.assertEqual(data["battle_resolutions"][profile], resolution)
            self.assertEqual(settings.defaults()["battle_resolutions"], {})
            settings.remember_selection(data, "classic", "1280x720", battle=1)
            settings.remember_selection(data, "framed", "1920x1080", battle=False)
            settings.remember_selection(data, "modalwidgets", "1920x1080", battle=True)
            self.assertEqual(data["battle_resolutions"], {"completehd": "1920x1080"})
            data.update(candidates_root=str(Path(directory) / "candidates"), clash_dir=str(Path(directory) / "game"))
            with patch.object(settings, "load_settings", return_value=data), patch.object(
                    run.completehd, "CANDIDATE_ROOT", Path(directory) / "candidates"):
                plan = run.build_plan(run.parse_args(["--profile", "completehd", "--dry-run"]))
                self.assertEqual(plan.resolution, "1920x1080")
                self.assertIsNone(run.battle_resolution(plan.renderer, plan.stage))
            settings.remember_selection(data, "completehd", "1280x720", battle=True)
            self.assertEqual(data["battle_resolutions"], {})

    def test_bad_settings_cannot_enable_tactical_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            data = settings.defaults()
            settings.remember_selection(data, "completehd", "1920x1080", battle=True)
            for change in (
                {"last_profile": "other"}, {"schema": True},
                {"profile_resolutions": {"completehd": "1280x720"}},
                {"battle_resolutions": ["1920x1080"]},
                {"battle_resolutions": {"completehd": True, "other": "1920x1080"}},
                {"battle_resolutions": {"completehd": run.battle_stage("completehd", "1920x1080")}},
                {"profile_resolutions": {"modalwidgets": "1920x1080"},
                 "battle_resolutions": {"modalwidgets": "1920x1080"}},
            ):
                with self.subTest(change=change):
                    path.write_text(json.dumps({**data, **change}))
                    self.assertEqual(settings.load_settings(path)["battle_resolutions"], {})

    def test_explicit_cli_profile_overrides_saved_gui_choice_and_headless_default_stays_classic(self):
        self.assertEqual(run.parse_args([]).profile, "classic")
        self.assertFalse(run.parse_args([]).profile_explicit)
        args = run.parse_args(["--profile", "framed"])
        self.assertTrue(args.profile_explicit)
        self.assertEqual(args.profile, "framed")
        with patch.dict(os.environ, {"LOCALAPPDATA": tempfile.gettempdir()}), patch.object(
                run.settings_mod, "load_settings", return_value={**settings.defaults(), "last_profile": "modalwidgets"}), patch(
                "gui.start_gui", return_value=0) as start:
            run._main(run.parse_args([]))
            start.assert_called_once_with(initial_profile=None)
            start.reset_mock()
            run._main(args)
            start.assert_called_once_with(initial_profile="framed")


class HiddenWidgetRoundtripTests(unittest.TestCase):
    def test_tactical_checkbox_restart_switch_size_and_opt_out(self):
        import tkinter as tk
        import gui
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"LOCALAPPDATA": directory}), patch.object(
                gui.LauncherApp, "refresh_environment"), patch.object(gui.core, "launch_game") as launch, patch.object(
                    run.completehd, "CANDIDATE_ROOT", Path(directory) / "candidates"):
            settings.save_settings(dict(settings.defaults(), candidates_root=str(Path(directory) / "candidates"),
                                        clash_dir=str(Path(directory) / "game")))
            try:
                root = tk.Tk()
            except tk.TclError as error:
                self.skipTest("Hidden Tk widget lane unavailable: " + str(error))
            root.withdraw()
            try:
                size = "1920x1080"
                stage = run.battle_stage("completehd", size)
                app = gui.LauncherApp(root, initial_profile="completehd")
                app.resolution_var.set(size)
                self.assertFalse(app.battle_var.get())
                self.assertIn("centered controls", app.battle_toggle.cget("text"))
                app.battle_toggle.invoke()
                self.assertEqual(app._selected_plan().stage, stage)
                app._save_settings()

                repairs = gui.LauncherApp(root, initial_repairs=True)
                self.assertFalse(repairs.battle_var.get())
                self.assertEqual(repairs._selected_plan().stage, run.latest_repair_stage("completehd"))
                app = gui.LauncherApp(root)
                self.assertTrue(app.battle_var.get())
                self.assertFalse(app.repairs_var.get())
                self.assertEqual(app._selected_plan().stage, stage)
                self.assertIn("disabled", app.repairs_toggle.state())

                app.profile_var.set("framed")
                app.on_profile_change()
                app.resolution_var.set(size)
                self.assertFalse(app.battle_var.get())
                app.battle_toggle.invoke()
                app.resolution_var.set("1280x720")
                self.assertFalse(app.battle_var.get())
                app.profile_var.set("completehd")
                app.on_profile_change()
                self.assertTrue(app.battle_var.get())
                self.assertEqual(app._selected_plan().stage, stage)
                app.battle_toggle.invoke()
                app._save_settings()
                reopened = gui.LauncherApp(root)
                self.assertFalse(reopened.battle_var.get())
                self.assertNotEqual(reopened._selected_plan().stage, stage)

                explicit = gui.LauncherApp(root, initial_battle=True, initial_resolution=size)
                self.assertTrue(explicit.battle_var.get())
                explicit.resolution_var.set("1280x720")
                self.assertFalse(explicit.battle_var.get())
                self.assertIn("disabled", explicit.battle_toggle.state())
                self.assertNotEqual(explicit._selected_plan().stage, stage)

                invalid = settings.load_settings()
                invalid["profile_resolutions"]["completehd"] = "invalid"
                invalid["battle_resolutions"]["completehd"] = size
                settings.save_settings(invalid)
                fallback = gui.LauncherApp(root)
                self.assertEqual(fallback.resolution_var.get(), "800x600")
                self.assertFalse(fallback.battle_var.get())
                self.assertNotEqual(fallback._selected_plan().stage, stage)
                self.assertFalse((Path(directory) / "candidates").exists())
                launch.assert_not_called()
            finally:
                root.destroy()

    def test_switch_and_reopen_restores_each_profile_without_starting_game(self):
        import tkinter as tk
        import gui
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"LOCALAPPDATA": directory}), patch.object(
                gui.LauncherApp, "refresh_environment"), patch.object(gui.core, "launch_game") as launch:
            try:
                root = tk.Tk()
            except tk.TclError as error:
                self.skipTest("Hidden Tk widget lane unavailable: " + str(error))
            root.withdraw()
            try:
                app = gui.LauncherApp(root)
                self.assertEqual(app.profile_var.get(), "classic")
                self.assertEqual(app.resolution_var.get(), "800x600")
                selected = dict(zip(settings.PROFILES, ("1024x768", "1920x1080", "2560x1440", "3840x2160")))
                for profile, resolution in selected.items():
                    app.profile_var.set(profile)
                    app.on_profile_change()
                    app.resolution_var.set(resolution)
                app._save_settings()
                reopened = gui.LauncherApp(root)
                self.assertEqual(reopened.profile_var.get(), "modalwidgets")
                self.assertEqual(reopened.resolution_var.get(), "3840x2160")
                for profile, resolution in selected.items():
                    reopened.profile_var.set(profile)
                    reopened.on_profile_change()
                    self.assertEqual(reopened.resolution_var.get(), resolution)
                explicit = gui.LauncherApp(root, initial_profile="framed")
                self.assertEqual(explicit.profile_var.get(), "framed")
                self.assertEqual(explicit.resolution_var.get(), "1920x1080")
                launch.assert_not_called()
            finally:
                root.destroy()


if __name__ == "__main__":
    unittest.main()
