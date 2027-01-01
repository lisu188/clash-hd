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
from src.display_plan import shortcuts_preset_stage


class ProfileSettingsTests(unittest.TestCase):
    def test_display_preferences_are_independent_and_survive_a_disconnected_monitor(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            device = "monitor-" + "a" * 64
            for mode, monitor, expected in (
                    ("borderless", device, ("borderless", device)),
                    ("windowed", device, ("windowed", device)),
                    ("invalid", device, ("windowed", device)),
                    ("borderless", "DISPLAY1", ("borderless", "auto")),
                    ("borderless", 2, ("borderless", "auto")),
                    (None, {}, ("windowed", "auto"))):
                with self.subTest(mode=mode, monitor=monitor):
                    saved = dict(settings.defaults(), display_mode=mode, monitor=monitor,
                                 hd_resolution="1918x1078", clash_dir=directory)
                    settings.remember_selection(saved, "completehd", "1920x1080", battle=True)
                    settings.save_settings(saved, path)
                    restored, folder = settings.load_with_folder(path)
                    self.assertEqual((restored["display_mode"], restored["monitor"]), expected)
                    self.assertTrue(folder)
                    self.assertEqual(restored["hd_resolution"], "1918x1078")
                    self.assertEqual(restored["battle_resolutions"], {"completehd": "1920x1080"})
            path.write_text('{"schema": 1}', encoding="utf-8")
            restored = settings.load_settings(path)
            self.assertEqual((restored["display_mode"], restored["monitor"]), ("windowed", "auto"))

    def test_native_defaults_plan_full_hd_outside_the_checkout(self):
        from src.world200 import publication
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            fresh = settings.load_settings(path)
            game, output = Path(fresh["clash_dir"]), Path(fresh["candidates_root"])
            self.assertTrue(game.is_absolute() and output.is_absolute())
            self.assertEqual((game, output), (run.core.DEFAULT_CLASH_DIR, run.core.DEFAULT_CANDIDATES_ROOT))
            if os.name == "nt":
                self.assertEqual((game, output), (Path("C:/Clash"), Path("C:/ClashTests/launcher")))
            else:
                self.assertEqual(game, Path.home().resolve() / "GOG Games/Clash")
                self.assertEqual(output, Path.home().resolve() / ".local/share/ClashHD/builds/launcher")
            self.assertEqual(output.parent, run.completehd.CANDIDATE_ROOT)
            self.assertEqual(output.parent, publication.OUTPUT)
            profile, stage = run.presets.hd_recipe("1920x1080")
            plan = run.completehd.plan_candidate(profile=profile, stage=stage, resolution="1920x1080",
                                                  clash_dir=game, candidates_root=output)
            self.assertTrue(plan.candidate_exe.is_relative_to(output))
            self.assertFalse(run.core.is_under(plan.candidate_dir, ROOT))
            self.assertFalse(run.core.is_under(plan.candidate_dir, game))
            self.assertFalse(path.exists())

    def test_old_default_locations_migrate_independently_without_rewriting_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            for game, output in ((r"C:\Clash", r"C:\ClashTests\launcher"),
                                 ("c:/Clash/", "C:/ClashTests/launcher/"),
                                 (str(path.parent / "My game"), "C:/ClashTests/launcher"),
                                 ("C:/Clash", str(path.parent / "My builds")),
                                 ("D:/Custom", r"D:\ClashTests\launcher")):
                with self.subTest(game=game, output=output):
                    saved = dict(settings.defaults(), clash_dir=game, candidates_root=output, hd_resolution="1280x720")
                    path.write_text(json.dumps(saved), encoding="utf-8")
                    before = path.read_bytes()
                    data = settings.load_settings(path)
                    for key in ("clash_dir", "candidates_root"):
                        expected = saved[key]
                        if os.name != "nt" and expected.lower().startswith("c:"):
                            expected = settings.DEFAULT_SETTINGS[key]
                        self.assertEqual(data[key], expected)
                    self.assertEqual(data["hd_resolution"], "1280x720")
                    self.assertEqual(path.read_bytes(), before)

    def test_checkout_and_game_paths_stay_blocked(self):
        with tempfile.TemporaryDirectory() as directory:
            game = Path(directory) / "game"
            for target in (ROOT / "builds", game / "builds"):
                with self.subTest(target=target), self.assertRaises(run.core.FolderError) as error:
                    run.core.plan_candidate(clash_dir=game, candidates_root=target)
                self.assertNotIn("allow_repo_candidates", str(error.exception))
                self.assertIn(str(settings.BUILD_ROOT), str(error.exception))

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

    def test_automatic_launch_is_hd_by_default_and_explicit_profiles_are_reproducible(self):
        default = run.parse_args([])
        self.assertTrue(default.automatic)
        self.assertFalse(default.profile_explicit)
        self.assertEqual(default.profile, "completehd")
        self.assertEqual(default.stage, run.battle_stage("completehd", "1920x1080"))
        with patch.object(run.settings_mod, "load_settings", return_value={**settings.defaults(),
                "last_profile": "modalwidgets"}), patch("gui.start_gui", return_value=0) as start:
            run._main(default)
            start.assert_called_once_with(initial_resolution=None)
            for mode in ("windowed", "borderless"):
                start.reset_mock()
                run._main(run.parse_args(["--display-mode", mode]))
                start.assert_called_once_with(initial_resolution=None, initial_display_mode=mode)
            start.reset_mock()
            args = run.parse_args(["--profile", "framed"])
            self.assertTrue(args.profile_explicit)
            self.assertFalse(args.automatic)
            run._main(args)
            start.assert_called_once_with(initial_profile="framed", initial_stage=None, initial_resolution=None)
            start.reset_mock()
            run._main(run.parse_args(["--profile", "completehd", "--battle-hd"]))
            start.assert_called_once_with(initial_profile="completehd", initial_resolution="1920x1080",
                                          initial_stage=default.stage)
        self.assertEqual(run.parse_args(["--profile", "classic"]).profile, "classic")
        self.assertFalse(run.parse_args(["--stage", "explicit"]).automatic)
        self.assertFalse(run.parse_args(["--hd-repairs"]).automatic)

    def test_all_automatic_commands_share_the_same_selection(self):
        with tempfile.TemporaryDirectory() as directory:
            data = dict(settings.defaults(), candidates_root=str(Path(directory) / "candidates"),
                        clash_dir=str(Path(directory) / "game"))
            with patch.object(settings, "load_settings", return_value=data), patch.object(
                    run.completehd, "CANDIDATE_ROOT", Path(directory) / "candidates"):
                for size in ("1920x1080", "800x600", "1280x720", "1366x768", "802x602"):
                    data["hd_resolution"] = "" if size == "1920x1080" else size
                    for flag in ("--dry-run", "--prepare", "--launch", "--describe-plan"):
                        with self.subTest(resolution=size, flag=flag):
                            args = run.parse_args([flag])
                            plan = run.build_plan(args)
                            self.assertTrue(args.automatic)
                            self.assertEqual(plan.resolution, size)
                            self.assertEqual(plan.renderer, run.presets.hd_recipe(size)[0])
                            other = run.build_plan(run.parse_args([flag, "--resolution", "1920x1080"]))
                            self.assertEqual(other.stage, run.battle_stage("completehd", "1920x1080"))
            self.assertFalse((Path(directory) / "candidates").exists())

    def test_damaged_saved_resolution_restores_hd_without_rewriting_other_settings(self):
        for size in (None, {}, "invalid", "800X600", "803x602", "9000x8000", False, 1):
            with self.subTest(size=size):
                saved = dict(settings.defaults(), hd_resolution=size, last_resolution="1024x768")
                self.assertEqual(run.presets.hd_resolution(saved), "1920x1080")
                self.assertEqual(saved["last_resolution"], "1024x768")


class HiddenWidgetRoundtripTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        import gui
        self.gui = gui
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.out = self.directory / "candidates"
        for guard in (patch.dict(os.environ, {"LOCALAPPDATA": temp.name}),
                      patch.object(gui.LauncherApp, "refresh_environment"),
                      patch.object(run.completehd, "CANDIDATE_ROOT", self.out)):
            guard.start()
            self.addCleanup(guard.stop)
        launch = patch.object(gui.core, "launch_game")
        self.launch = launch.start()
        self.addCleanup(launch.stop)
        self.data = dict(settings.defaults(), candidates_root=str(self.out), clash_dir=str(self.directory / "game"))
        settings.save_settings(self.data)
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest("Hidden Tk widget lane unavailable: " + str(error))
        self.root.withdraw()
        self.addCleanup(self.root.destroy)

    def tearDown(self):
        self.assertFalse(self.out.exists())
        self.launch.assert_not_called()

    def test_one_selector_picks_one_build_and_remembers_the_new_size(self):
        app = self.gui.LauncherApp(self.root)
        self.assertEqual(app.resolution_var.get(), "1920x1080")
        stage = run.battle_stage("completehd", "1920x1080")
        self.assertEqual(app._selected_plan().stage, stage)
        self.assertIn("Centered battle controls", app.component_list.cget("text"))
        self.assertEqual(set(app.resolution_combo.cget("values")),
                         {"800x600", "802x602", *run.HD_MULTIRES_RESOLUTIONS, "custom"})
        for size in ("800x600", "802x602", *run.HD_MULTIRES_RESOLUTIONS):
            with self.subTest(size=size):
                app.resolution_var.set(size)
                self.assertTrue(app._plan_valid)
                plan = app._selected_plan()
                self.assertEqual(plan.resolution, size)
                self.assertEqual("WASD" in app.component_list.cget("text"), size != "800x600")
                self.assertEqual("E to end turn" in app.component_list.cget("text"), size != "800x600")
                for hint in ("Tab next army", "Space center", "N next building", "B build", "F5 save menu", "F9 load menu"):
                    self.assertEqual(hint in app.component_list.cget("text"), size != "800x600")
                if size == "800x600":
                    self.assertEqual(plan.renderer, "classic")
                    self.assertEqual(plan.stage, run.core.patch_clash95_hd.DEFAULT_STAGE)
                elif size == "1920x1080":
                    self.assertEqual(plan.stage, stage)
                else:
                    self.assertEqual(plan.renderer, "modalwidgets")
                    self.assertEqual(plan.stage, shortcuts_preset_stage())
                    self.assertIn("Shaded map behind the castle", app.component_list.cget("text"))
                    self.assertIn("Centered Save, Load and Options", app.component_list.cget("text"))
                    self.assertIn("Battles open over the shaded map", app.display_hint.cget("text"))
        app.resolution_var.set("1280x720")
        app._save_settings()
        reopened = self.gui.LauncherApp(self.root)
        self.assertEqual(reopened.resolution_var.get(), "1280x720")
        self.assertEqual(reopened._selected_plan().stage, shortcuts_preset_stage())
        reopened.resolution_var.set("1920x1080")
        self.assertEqual(reopened._selected_plan().stage, stage)
        reopened.resolution_var.set("custom")
        reopened.custom_width_var.set("804")
        reopened.custom_height_var.set("602")
        reopened._save_settings()
        custom = self.gui.LauncherApp(self.root)
        self.assertEqual(custom._selected_plan().resolution, "804x602")
        self.assertEqual(custom._selected_plan().renderer, "framed")
        self.assertIn("WASD", custom.component_list.cget("text"))
        self.assertIn("E to end turn", custom.component_list.cget("text"))
        self.assertIn("Tab next army", custom.component_list.cget("text"))
        self.assertEqual(custom.display_hint.cget("text"), "Battles open over the shaded map.")
        custom.custom_width_var.set("803")
        self.assertFalse(custom._plan_valid)
        custom._save_settings()
        self.assertEqual(settings.load_settings()["hd_resolution"], "804x602")

    def test_old_profile_preferences_are_preserved_but_cannot_turn_off_hd(self):
        selected = dict(zip(settings.PROFILES, ("1024x768", "1280x720", "2560x1440", "3840x2160")))
        for profile, resolution in selected.items():
            settings.remember_selection(self.data, profile, resolution, battle=profile == "framed")
        settings.save_settings(self.data)
        app = self.gui.LauncherApp(self.root)
        self.assertEqual(app._selected_plan().stage, run.battle_stage("completehd", "1920x1080"))
        app._save_settings()
        loaded = settings.load_settings()
        for key in ("profile_resolutions", "battle_resolutions", "last_profile", "last_resolution",
                    "scaling_mode", "candidates_root", "clash_dir"):
            self.assertEqual(loaded[key], self.data[key])
        for profile, resolution in selected.items():
            explicit = self.gui.LauncherApp(self.root, initial_profile=profile)
            self.assertFalse(explicit.automatic)
            self.assertEqual(explicit._selected_plan().resolution, resolution)
            self.assertIsNone(run.battle_resolution(profile, explicit._selected_plan().stage))
        special = self.gui.LauncherApp(self.root, initial_profile="completehd",
            initial_stage=run.latest_repair_stage("completehd"), initial_resolution="1920x1080")
        self.assertEqual(special._selected_plan().stage, run.latest_repair_stage("completehd"))
        special._save_settings()
        self.assertEqual(settings.load_settings()["hd_resolution"], "1920x1080")
        self.assertEqual(self.gui.LauncherApp(self.root)._selected_plan().stage, app._selected_plan().stage)


if __name__ == "__main__":
    unittest.main()
