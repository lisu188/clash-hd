from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import copy
from dataclasses import replace
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src/launcher")]
import presets
from src.display_plan import DisplayPlanError, resolve_display_plan


class ProfileRegistryTests(unittest.TestCase):
    def setUp(self):
        self.manifest = presets.load_manifest()

    def test_classic_status_is_not_inherited_by_framed(self):
        classic = {row.key: row for row in presets.load_options(self.manifest)}
        framed = {row.key: row for row in presets.load_options(self.manifest, "framed")}
        self.assertEqual(classic["800x600"].status, "stable")
        self.assertEqual(framed["800x600"].status, "experimental")
        self.assertTrue(all(option.evidence is None for option in framed.values()))
        self.assertTrue({"1366x768", "2560x1440", "3440x1440", "3840x2160"} <= framed.keys())
        self.assertEqual(self.manifest["resolutions"], self.manifest["profiles"]["classic"]["resolutions"])

    def test_legacy_schema_reads_without_promoting_framed(self):
        legacy = {key: copy.deepcopy(value) for key, value in self.manifest.items()
                  if key not in ("profiles", "default_renderer")}
        legacy["schema"] = 1
        presets.validate_manifest(legacy)
        self.assertEqual(presets.load_options(legacy)[0].status, "stable")
        self.assertTrue(all(option.is_experimental for option in presets.load_options(legacy, "framed")))
        self.assertEqual(presets.default_key(legacy), "800x600")

    def test_mismatched_evidence_scope_cannot_promote_another_profile(self):
        entry = copy.deepcopy(self.manifest["profiles"]["classic"]["resolutions"]["800x600"])
        self.manifest["profiles"]["framed"]["resolutions"]["800x600"] = entry
        with self.assertRaises(presets.ManifestError):
            presets.validate_manifest(self.manifest)

    def test_unknown_revision_wrong_feature_types_and_scope_are_rejected(self):
        for change in ({"recipe_revision": "future-unreviewed"}, {"features": {"minimap_viewport": 1}},
                       {"features": {"minimap_viewport": False}}, {"stage": None}):
            manifest = copy.deepcopy(self.manifest)
            manifest["profiles"]["framed"].update(change)
            with self.subTest(change=change), self.assertRaises(presets.ManifestError):
                presets.validate_manifest(manifest)
        manifest = copy.deepcopy(self.manifest)
        manifest["profiles"]["classic"]["resolutions"]["800x600"]["evidence_scope"]["features"]["minimap_viewport"] = 0
        manifest["resolutions"] = copy.deepcopy(manifest["profiles"]["classic"]["resolutions"])
        with self.assertRaises(presets.ManifestError):
            presets.validate_manifest(manifest)

    def test_projection_divergence_is_not_silently_ignored(self):
        self.manifest["resolutions"]["800x600"]["status"] = "experimental"
        with self.assertRaises(presets.ManifestError):
            presets.validate_manifest(self.manifest)

    def test_duplicate_json_keys_and_invalid_schemas_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "resolutions.json"
            path.write_text('{"schema": 1, "schema": 2}', encoding="utf-8")
            with self.assertRaises(presets.ManifestError):
                presets.load_manifest(path)
        for schema in (True, 2.0, "2", 3):
            with self.subTest(schema=schema), self.assertRaises(presets.ManifestError):
                presets.validate_manifest(self.manifest | {"schema": schema})

    def test_bad_entry_shapes_and_missing_evidence_fail(self):
        for change in ({"status": "stable"}, {"tiles": [True, 10]}, {"tiles": [10]},
                       {"evidence": []}, {"evidence": {"run": False}}):
            manifest = copy.deepcopy(self.manifest)
            manifest["profiles"]["framed"]["resolutions"]["1366x768"].update(change)
            with self.subTest(change=change), self.assertRaises(presets.ManifestError):
                presets.validate_manifest(manifest)

    def test_custom_policy_applies_before_recipe_access(self):
        manifest = self.manifest | {"custom_allowed": False}
        with self.assertRaises(DisplayPlanError) as error:
            presets.resolve_plan(renderer="framed", resolution="802x602", manifest=manifest)
        self.assertEqual(error.exception.code, "custom_disabled")
        self.assertTrue(presets.validate_custom_resolution(802, 602, manifest))
        self.assertTrue(presets.validate_custom_resolution(True, 720, self.manifest))
        self.assertTrue(presets.validate_custom_resolution(1367, 768, self.manifest))
        self.assertFalse(presets.validate_custom_resolution(1366, 768, self.manifest))

    def test_bounds_cannot_be_expanded_past_launcher_envelope(self):
        for bounds in ({"min": [800, 600], "max": [8192, 8192]}, {"min": [True, 600], "max": [3840, 2160]},
                       {"min": [800, 600], "max": None}):
            with self.subTest(bounds=bounds), self.assertRaises(presets.ManifestError):
                presets.validate_manifest(self.manifest | {"custom_bounds": bounds})

    def test_bad_custom_bounds_do_not_enable_the_entire_range(self):
        for bounds in (None, {}, [], False, "", {"min": [800, 600], "max": [3840, 2159]}):
            with self.subTest(bounds=bounds), self.assertRaisesRegex(presets.ManifestError, "custom_bounds"):
                presets.validate_custom_resolution(1918, 1078, self.manifest | {"custom_bounds": bounds})
        del self.manifest["custom_bounds"]
        with self.assertRaisesRegex(presets.ManifestError, "custom_bounds"):
            presets.validate_manifest(self.manifest)
        self.assertEqual(presets.custom_bounds({"schema": 1}), ((800, 600), (3840, 2160)))

    def test_disabling_custom_sizes_preserves_hd_only_presets(self):
        manifest = self.manifest | {"custom_allowed": False}
        for size in ("800x600", "802x602", "1280x720", "1920x1080"):
            with self.subTest(size=size):
                self.assertEqual(presets.hd_resolution({"hd_resolution": size}, manifest), size)
        self.assertEqual(presets.hd_resolution({"hd_resolution": "1918x1078"}, manifest), presets.HD_DEFAULT)

    def test_returned_evidence_is_not_mutable_registry_state(self):
        options = presets.load_options(self.manifest)
        options[0].evidence["normal_run"] = "different"
        self.assertNotEqual(presets.load_options(self.manifest)[0].evidence["normal_run"], "different")


@unittest.skipUnless((ROOT / "src/patcher/patch_clash95_hd.py").is_file(), "complete repository source is required for launcher integration")
class LauncherDisplayIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import core
        import framed
        import run
        import gui
        cls.core, cls.framed, cls.cli_module, cls.gui = core, framed, run, gui

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="clash-display-integration-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manifest = presets.load_manifest()

    def command(self, *arguments):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = self.cli_module.main(list(arguments))
        return result, out.getvalue(), err.getvalue()

    def test_generated_custom_plans_cover_every_even_tile_remainder(self):
        # The odd multipliers permute all 32 possible even remainders.
        sizes = [(800, 2160), (3840, 600), (802, 604), (3838, 2158), (1918, 1078), (1920, 1082)]
        sizes.extend((64 * (13 + i * 17 % 47) + 2 * i, 32 + 64 * (9 + i * 7 % 24) + 2 * (i * 11 % 32))
                     for i in range(32))
        tails = [set(), set()]
        for width, height in sizes:
            key = f"{width}x{height}"
            with self.subTest(size=key):
                self.assertEqual(presets.hd_recipe(key), ("framed", None))
                self.assertFalse(presets.validate_custom_resolution(width, height, self.manifest))
                plan = presets.resolve_plan(renderer="framed", resolution=key, manifest=self.manifest)
                self.assertEqual(plan, resolve_display_plan(renderer="framed", resolution=key))
                self.assertEqual(plan.stage, self.framed.CUSTOM_STAGE)
                self.assertEqual(plan.recipe_revision, self.framed.framed_notices.REVISION)
                self.assertTrue(plan.bounded_world_renderer)
                small = plan.world_view(5, 6, 70, 50)
                self.assertFalse(small.native_full_loop_safe)
                small.require_world_rendering()
                self.assertEqual(small.scroll, (0, 0))
                ox, oy = (width-320)//2, (height-384)//2
                self.assertEqual(small.pixel_origin, (ox, oy))
                self.assertEqual(small.tile_at(ox, oy), (0, 0))
                self.assertEqual(small.tile_at(ox+319, oy+383), (4, 5))
                for x, y in ((ox-1, oy), (ox, oy-1), (ox+320, oy), (ox, oy+384)):
                    self.assertIsNone(small.tile_at(x, y))
                cells = small.cells()
                self.assertEqual(sum(c.in_world for c in cells), 30)
                self.assertEqual(sum((r-l+1)*(b-t+1) for l,t,r,b in (c.rect for c in cells)),
                                 (width-64)*(height-32))
                for c in cells:
                    self.assertEqual(small.tile_at(*c.rect[:2]), (c.world_x, c.world_y) if c.in_world else None)
                self.assertTrue(plan.minimap_viewport)
                self.assertEqual(plan.native_offset, ((width - 640) // 2, (height - 480) // 2))
                self.assertEqual(plan.terrain, (32, 16, width - 33, height - 17))
                for axis, pixels in enumerate((width - 64, height - 32)):
                    count, tail = divmod(pixels, 64)
                    tails[axis].add(tail)
                    self.assertEqual(plan.full_tiles[axis], count)
                    self.assertEqual(plan.coverage_tiles[axis], count + bool(tail))
                    self.assertEqual(plan.partial_pixels[axis], tail)

                cells = tuple((x, y, x + 63, y + 31) for y in (height - 80, height - 48)
                              for x in (width - 224, width - 160, width - 96))
                self.assertEqual(plan.action_cells, cells)
                self.assertEqual(plan.minimap_right_anchor, width - 32)
                minimap = (width - 246, 16, width - 33, 229)  # 214×214 on a 100×100 world.
                start = plan.world_view(100, 100, -1, -1)
                self.assertEqual(start.scroll, (0, 0))
                self.assertEqual(start.tile_at(32, 16), (0, 0))
                self.assertIsNone(start.tile_at(31, 16))
                for left, top, right, bottom in (*cells, minimap):
                    for x, y in ((left, top), (right, bottom)):
                        self.assertIsNotNone(start.tile_at(x, y))
                        self.assertIsNone(start.tile_at(x, y, excluded=(*cells, minimap)))
                end = plan.world_view(100, 100, 999, 999)
                self.assertEqual(end.scroll, tuple(100 - n for n in plan.full_tiles))
                self.assertEqual(end.tile_at(width - 33, height - 17),
                                 None if any(plan.partial_pixels) else (99, 99))
                single = plan.world_view(1, 1)
                single.require_world_rendering()
                self.assertEqual(sum(c.in_world for c in single.cells()), 1)
                with self.assertRaisesRegex(DisplayPlanError, "world tiles"):
                    single.require_native_full_loop()
        self.assertEqual(tails, [set(range(0, 64, 2))] * 2)

    def test_automatic_castle_presets_share_the_custom_builder_and_keep_the_old_recipes(self):
        import completehd
        import multires
        from src import display_plan
        from src.patcher import framed_custom, framed_notices, framed_pages, framed_shortcuts, framed_solo, framed_tabs

        stage = display_plan.notices_preset_stage()
        tabs = display_plan.tabs_preset_stage()
        shortcuts = display_plan.shortcuts_preset_stage()
        pages = display_plan.pages_preset_stage()
        solo = display_plan.solo_preset_stage()
        revision = display_plan.NOTICES_PRESET_REVISION
        self.assertTrue(stage.endswith("-turn-wasd-campaign-e-solo-pages-keys-tabs-notices-validation"))
        self.assertTrue(tabs.endswith("-turn-wasd-campaign-e-solo-pages-keys-tabs-validation"))
        self.assertTrue(shortcuts.endswith("-turn-wasd-campaign-e-solo-pages-keys-validation"))
        self.assertTrue(pages.endswith("-turn-wasd-campaign-e-solo-pages-validation"))
        self.assertTrue(solo.endswith("-turn-wasd-campaign-e-solo-validation"))
        previous = display_plan.castle_preset_stage()
        self.assertLess(framed_solo.extra_sources().items(), framed_pages.extra_sources().items())
        self.assertLess(framed_pages.extra_sources().items(), framed_shortcuts.extra_sources().items())
        self.assertIn("src/patcher/map_shortcuts.py", framed_shortcuts.extra_sources())
        self.assertIn("src/patcher/menu_start.py", framed_pages.extra_sources())
        self.assertLess(framed_shortcuts.extra_sources().items(), framed_tabs.extra_sources().items())
        self.assertLess(framed_tabs.extra_sources().items(), framed_notices.extra_sources().items())
        self.assertIn("src/patcher/complete_center_notices.py", framed_notices.extra_sources())
        self.assertIn("src/patcher/map_tabs.py", framed_tabs.extra_sources())
        self.assertTrue(previous.endswith("-turn-wasd-campaign-e-validation"))
        self.assertIn("src/patcher/map_wasd.py", framed_solo.extra_sources())
        self.assertIn("src/patcher/solo_turns.py", framed_solo.extra_sources())
        self.assertNotIn("src/patcher/solo_turns.py", framed_custom.extra_sources())
        self.assertIn("src/patcher/campaign_label.py", framed_solo.extra_sources())
        self.assertIn("src/patcher/campaign_label.py", framed_custom.extra_sources())
        self.assertIn("src/patcher/map_wasd.py", framed_custom.extra_sources())
        self.assertIn("src/patcher/map_end_turn.py", framed_custom.extra_sources())
        self.assertIn("src/patcher/map_end_turn.py", framed_solo.extra_sources())
        expected = ("802x602", "1024x768", "1280x720", "1280x960", "1366x768", "2560x1440", "3440x1440", "3840x2160")
        self.assertEqual(display_plan.CASTLE_PRESETS, expected)
        for key in expected:
            with self.subTest(key=key), patch.object(completehd, "CANDIDATE_ROOT", self.root.resolve()):
                profile = "modalwidgets"
                self.assertEqual(presets.hd_recipe(key), (profile, stage))
                kwargs = dict(profile=profile, resolution=key, clash_dir=self.root / "game",
                              candidates_root=self.root / "builds", manifest=self.manifest)
                plan = multires.plan_candidate(**kwargs, stage=stage)
                directory = self.root / "builds" / "multires" / revision / profile / key
                self.assertEqual(plan.candidate_dir, directory)
                self.assertEqual(self.core.display_for_plan(plan).recipe_revision, revision)
                display = self.core.display_for_plan(plan)
                self.assertTrue(display.bounded_world_renderer)
                view = display.world_view(50, 50)
                x = max(32, (display.width-3200)//2)
                self.assertEqual(view.to_dict()["pixel_origin"], [x, 16])
                self.assertEqual(view.tile_at(x, 16), (0, 0))
                self.assertIsNone(view.tile_at(x-1, 16))
                adapter = multires._builder(profile, stage)
                self.assertIs(adapter.build_candidate, framed_notices.build_preset)
                self.assertIs(adapter.source_hashes, framed_notices.extra_sources)
                for historic, module in ((tabs, framed_tabs), (shortcuts, framed_shortcuts), (pages, framed_pages),
                                         (solo, framed_solo), (previous, framed_custom)):
                    prior = multires.plan_candidate(**kwargs, stage=historic)
                    self.assertNotEqual(prior.candidate_dir, directory)
                    self.assertTrue(self.core.display_for_plan(prior).centers_small_maps)
                    self.assertIs(multires._builder(profile, historic).build_candidate, module.build_preset)
                    self.assertIs(multires._builder(profile, historic).source_hashes, module.extra_sources)
                self.assertEqual(adapter.RESOLUTIONS, expected)
                info = presets.resolution_info(key, renderer=profile, stage=stage, manifest=self.manifest)
                self.assertEqual(info["status"], "experimental")
                self.assertFalse(info["runtime_evidence_verified"])
                code, out, err = self.command("--describe-plan", "--resolution", key)
                self.assertEqual(code, 0, err)
                self.assertEqual(json.loads(out)["plan"]["display_plan"]["stage"], stage)
                if key != "802x602":
                    legacy = multires.plan_candidate(**kwargs, stage=display_plan.latest_repair_stage(profile))
                    self.assertNotEqual(legacy.candidate_dir, directory)
                    self.assertEqual(self.core.display_for_plan(legacy).world_view(1, 1).pixel_origin, (32, 16))
                    with self.assertRaises(self.core.LauncherError):
                        completehd._assert_plan(replace(legacy, stage=stage))
        for key in ("800x600", "1920x1080", "1918x1078"):
            with self.subTest(key=key):
                self.assertNotEqual(presets.hd_recipe(key)[1], stage)
                self.assertFalse(multires.selected("modalwidgets", key, stage, self.manifest))
                for module in (framed_solo, framed_pages, framed_shortcuts, framed_tabs, framed_notices):
                    with self.assertRaisesRegex(ValueError, "unsupported castle preset"):
                        module.build_preset(b"", key)
        for key in ("800x600", "1920x1080", *expected):
            for module in (framed_solo, framed_pages, framed_shortcuts, framed_tabs, framed_notices):
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, "reserved Framed size"):
                    module.build_candidate(b"", key)
        for profile in ("classic", "framed", "completehd"):
            self.assertFalse(multires.selected(profile, "1366x768", stage, self.manifest))
        with patch.object(framed_notices, "PRESET_REVISION", "foreign"), self.assertRaises(self.core.LauncherError):
            multires._builder("modalwidgets", stage)
        with patch.object(framed_notices, "PRESETS", expected[:-1]), self.assertRaises(self.core.LauncherError):
            multires._builder("modalwidgets", stage)
        self.assertFalse((self.root / "builds").exists())

    def test_custom_builds_and_frozen_framed_outputs_cannot_collide(self):
        kwargs = dict(resolution="1918x1078", clash_dir=self.root / "game",
                      candidates_root=self.root / "builds", manifest=self.manifest)
        custom = self.framed.plan_candidate(**kwargs)
        legacy = self.framed.plan_candidate(stage=self.framed.STAGE, **kwargs)
        self.assertEqual(custom.stage, self.framed.CUSTOM_STAGE)
        self.assertEqual(legacy.stage, self.framed.STAGE)
        previous = self.framed.plan_candidate(stage=self.framed.PREVIOUS_CUSTOM_STAGE, **kwargs)
        self.assertTrue(previous.stage.endswith("-turn-wasd-campaign-e-validation"))
        self.assertEqual(self.core.display_for_plan(previous).recipe_revision, self.framed.framed_custom.REVISION)
        self.assertEqual(previous.candidate_dir, self.root / "builds/framed-custom-canvas-haze-system-commands-groups-entry-edges-encounter-tactical-turn-wasd-campaign-e/1918x1078")
        solo = self.framed.plan_candidate(stage=self.framed.SOLO_CUSTOM_STAGE, **kwargs)
        self.assertEqual(self.core.display_for_plan(solo).recipe_revision, self.framed.framed_solo.REVISION)
        self.assertTrue(solo.stage.endswith("-turn-wasd-campaign-e-solo-validation"))
        self.assertEqual(solo.candidate_dir, self.root / "builds" / (self.framed.PREVIOUS_CUSTOM_DIRECTORY + "-solo") / "1918x1078")
        self.assertNotEqual(solo.candidate_dir, custom.candidate_dir)
        pages = self.framed.plan_candidate(stage=self.framed.PAGES_CUSTOM_STAGE, **kwargs)
        self.assertEqual(self.core.display_for_plan(pages).recipe_revision, self.framed.framed_pages.REVISION)
        self.assertTrue(pages.stage.endswith("-turn-wasd-campaign-e-solo-pages-validation"))
        self.assertEqual(pages.candidate_dir, self.root / "builds" / self.framed.PAGES_CUSTOM_DIRECTORY / "1918x1078")
        keys = self.framed.plan_candidate(stage=self.framed.SHORTCUTS_CUSTOM_STAGE, **kwargs)
        self.assertEqual(self.core.display_for_plan(keys).recipe_revision, self.framed.framed_shortcuts.REVISION)
        self.assertTrue(keys.stage.endswith("-turn-wasd-campaign-e-solo-pages-keys-validation"))
        self.assertEqual(keys.candidate_dir, self.root / "builds" / (self.framed.PAGES_CUSTOM_DIRECTORY + "-keys") / "1918x1078")
        tabs = self.framed.plan_candidate(stage=self.framed.TABS_CUSTOM_STAGE, **kwargs)
        self.assertEqual(self.core.display_for_plan(tabs).recipe_revision, self.framed.framed_tabs.REVISION)
        self.assertTrue(tabs.stage.endswith("-turn-wasd-campaign-e-solo-pages-keys-tabs-validation"))
        self.assertEqual(tabs.candidate_dir, self.root / "builds" / (self.framed.PAGES_CUSTOM_DIRECTORY + "-keys-tabs") / "1918x1078")
        self.assertTrue(custom.stage.endswith("-turn-wasd-campaign-e-solo-pages-keys-tabs-notices-validation"))
        self.assertEqual(custom.candidate_dir, self.root / "builds/framed-custom-notices-v21/1918x1078")
        self.assertEqual(len({pages.candidate_dir, keys.candidate_dir, tabs.candidate_dir, custom.candidate_dir}), 4)
        self.assertNotEqual(previous.candidate_dir, custom.candidate_dir)
        self.assertNotEqual(custom.candidate_dir, legacy.candidate_dir)
        self.assertFalse(self.core.display_for_plan(legacy).bounded_world_renderer)
        self.assertEqual(self.core.display_for_plan(custom).stage, custom.stage)
        with self.assertRaises(self.core.LauncherError):
            self.framed._assert_plan(replace(legacy, stage=custom.stage))
        for key in ("800x600", "802x602", "1280x720", "1920x1080"):
            with self.subTest(key=key), self.assertRaises(DisplayPlanError):
                resolve_display_plan(renderer="framed", resolution=key, stage=custom.stage)
        with self.assertRaises(DisplayPlanError):
            resolve_display_plan(renderer="framed", resolution=custom.resolution,
                                 stage=custom.stage, minimap_viewport=False)
        self.assertFalse((self.root / "builds").exists())

    def test_profile_plans_use_independent_geometry_and_preserve_paths(self):
        kwargs = dict(resolution="1366x768", clash_dir=self.root / "game", candidates_root=self.root / "candidates")
        # 1366x768 defaults to the successor; this compares the frozen recipes.
        classic, framed = self.core.plan_candidate(**kwargs), self.framed.plan_candidate(stage=self.framed.STAGE, **kwargs)
        self.assertEqual(classic.candidate_dir, self.root / "candidates/1366x768")
        self.assertEqual(framed.candidate_dir, self.root / "candidates/framed-minimap/1366x768")
        self.assertEqual(classic.renderer, "classic")
        self.assertEqual(framed.renderer, "framed")
        self.assertEqual(classic.to_dict()["display_plan"]["full_tiles"], [20, 11])
        self.assertEqual(framed.to_dict()["display_plan"]["coverage_tiles"], [21, 12])
        self.assertFalse((self.root / "candidates").exists())

    def test_default_resolution_recipe_rejection_reaches_core_and_cli(self):
        with patch.object(self.core.patch_clash95_hd, "select_patches_for",
                          side_effect=self.core.patch_clash95_hd.ResolutionError("fixture recipe rejected")):
            with self.assertRaises(self.core.LauncherError) as error:
                self.core.plan_candidate()
            code, _, errors = self.command("--describe-plan", "--resolution", "800x600")
        self.assertIn("fixture recipe rejected", str(error.exception))
        self.assertEqual(code, 1)
        self.assertIn("fixture recipe rejected", errors)

    def test_list_resolutions_needs_no_environment_probe_or_game(self):
        with (patch.object(self.core, "check_environment") as environment,
              patch.object(self.core, "ensure_candidate") as build,
              patch.object(self.core, "launch_game") as launch):
            code, out, errors = self.command("--profile", "framed", "--list-resolutions")
        self.assertEqual(code, 0, errors)
        data = json.loads(out)
        self.assertEqual(len(data["resolutions"]), 9)
        self.assertTrue(all(row["recipe_eligible"] and row["status"] == "experimental" for row in data["resolutions"]))
        self.assertFalse(data["game_runtime_executed"])
        environment.assert_not_called()
        build.assert_not_called()
        launch.assert_not_called()

    def test_describe_plan_reports_world_and_presentation_without_touching_game_paths(self):
        code, out, errors = self.command("--profile", "framed", "--describe-plan", "--resolution", "1280x720",
            "--map-size", "60", "60", "--client-size", "2560", "1600", "--clash-dir", str(self.root / "missing-game"),
            "--candidates-root", str(self.root / "candidates"))
        self.assertEqual(code, 0, errors)
        data = json.loads(out)
        self.assertEqual(data["presentation_plan"]["content_rectangle"], [0, 80, 2560, 1440])
        self.assertFalse(data["presentation_plan"]["observed_runtime_geometry"])
        self.assertEqual(data["plan"]["display_plan"]["resolution"], "1280x720")
        self.assertTrue(data["world_plan"]["native_full_loop_safe"])
        self.assertFalse((self.root / "candidates").exists())
        self.assertFalse((self.root / "missing-game").exists())

    def test_autoscout_requires_its_own_standard_1080p_build(self):
        from src.patcher import battle_hd_complete_autoscout as scout
        code, out, error = self.command("--autoscout", "--describe-plan")
        self.assertEqual(code, 0, error)
        plan = json.loads(out)["plan"]["display_plan"]
        self.assertEqual((plan["stage"], plan["recipe_revision"], plan["resolution"]),
                         (scout.STAGE, scout.REVISION, "1920x1080"))
        self.assertNotEqual(presets.hd_recipe("1920x1080")[1], scout.STAGE)
        for flags in (("--profile", "framed"), ("--resolution", "1280x720"), ("--world-mode", "large200"),
                      ("--battle-hd",), ("--retail-fixes",), ("--stage", scout.STAGE)):
            with self.subTest(flags=flags), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.cli_module.parse_args(["--autoscout", *flags])

    def test_inspection_does_not_construct_host_specific_candidate_paths(self):
        with patch.object(self.cli_module, "build_plan", side_effect=AssertionError("deployment path validation during geometry inspection")):
            for renderer in ("classic", "framed"):
                with self.subTest(renderer=renderer):
                    code, output, errors = self.command("--profile", renderer, "--describe-plan", "--resolution", "1280x720")
                    self.assertEqual(code, 0, errors)
                    data = json.loads(output)
                    self.assertFalse(data["candidate_paths_validated"])
                    self.assertEqual(data["plan"]["renderer"], renderer)
                    self.assertNotIn("candidate_exe", data["plan"])
                    self.assertIn("candidates_root", data["requested_paths"])

    def test_describe_small_world_fails_honestly_without_permission_to_run_it(self):
        code, out, _ = self.command("--profile", "framed", "--describe-plan", "--resolution", "3840x2160", "--stage", self.core.patch_clash95_hd.DEFAULT_STAGE+"-combinedui-partialtiles-initialpaint-framed-validation", "--map-size", "40", "30")
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertFalse(data["world_plan"]["native_full_loop_safe"])
        self.assertFalse(data["world_plan"]["bounded_renderer_installed"])
        self.assertIn("blocked_reason", data)

    def test_inspection_cannot_be_combined_with_process_start_or_ignored_geometry(self):
        for flags in (("--describe-plan", "--launch", "--yes-launch"), ("--list-resolutions", "--prepare"),
                      ("--describe-plan", "--dry-run"), ("--map-size", "3", "2", "--prepare"),
                      ("--client-size", "2560", "1440"), ("--map-size", "3", "2", "--list-resolutions")):
            with self.subTest(flags=flags), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.cli_module.parse_args(list(flags))

    def test_registry_status_does_not_cover_another_stage(self):
        row = presets.resolution_info("800x600", stage="display", manifest=self.manifest)
        self.assertTrue(row["recipe_eligible"])
        self.assertEqual(row["status"], "experimental")
        self.assertIsNone(row["evidence_references"])
        self.assertFalse(row["display_plan"]["map_geometry_available"])
        with self.assertRaises(DisplayPlanError):
            resolve_display_plan(stage="display").world_view(60, 60)

    def test_unknown_recipe_and_disabled_custom_are_not_mistaken_for_buildability(self):
        row = presets.resolution_info("1280x720", stage="display", manifest=self.manifest)
        self.assertFalse(row["recipe_eligible"])
        self.assertIn("legacy 800x600", row["error"])
        row = presets.resolution_info("802x602", renderer="framed", manifest=self.manifest | {"custom_allowed": False})
        self.assertFalse(row["recipe_eligible"])
        self.assertEqual(row["error_code"], "custom_disabled")

    def fixture(self):
        from test_launcher_framed import FramedLauncherTests
        fixture = FramedLauncherTests("test_preparation_builds_verified_artifacts_without_runtime_or_default_changes")
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        return fixture

    def test_preparation_and_deployment_bind_display_and_actual_source_hashes(self):
        fixture = self.fixture()
        first = fixture.deploy()
        manifest = self.core.read_candidate_manifest(fixture.plan)
        self.assertEqual(manifest["build_id"], first["build_id"])
        self.assertEqual(manifest["display_plan"], self.core.display_for_plan(fixture.plan).to_dict())
        self.assertEqual(manifest["deployment_id"], self.core.deployment_identity(first["build_id"],
            manifest["artifact_sha256"][self.core.WRAPPER_DLL_NAME], manifest["artifact_sha256"][self.core.DXCFG_NAME]))
        self.framed.verify_launch(fixture.plan)
        self.assertEqual(self.framed.ensure_candidate(fixture.plan)["build_id"], first["build_id"])

    def test_corrupt_display_build_or_deployment_identity_blocks_launch(self):
        fixture = self.fixture()
        fixture.deploy()
        manifest = self.core.read_candidate_manifest(fixture.plan)
        for changes in ({"display_plan": {}}, {"build_id": "0" * 64}, {"deployment_id": "0" * 64}):
            with self.subTest(changes=changes):
                fixture.plan.manifest_path.write_text(json.dumps(manifest | changes), encoding="utf-8")
                with self.assertRaises(self.core.LauncherError):
                    self.framed.verify_launch(fixture.plan)

    def test_wrapper_change_changes_only_deployment_identity(self):
        fixture = self.fixture()
        first = fixture.deploy()
        old = self.core.read_candidate_manifest(fixture.plan)["deployment_id"]
        fixture.plan.wrapper_source.write_bytes(b"second synthetic wrapper; never loaded")
        self.framed.deploy_runtime_files(fixture.plan, first)
        current = self.core.read_candidate_manifest(fixture.plan)
        self.assertEqual(current["build_id"], first["build_id"])
        self.assertNotEqual(current["deployment_id"], old)
        self.framed.verify_launch(fixture.plan)

    def test_classic_builder_retains_byte_gate_with_additive_display_identity(self):
        from test_launcher_core import BASE_BYTES, BASE_SHA
        game = self.root / "game"
        game.mkdir()
        (game / self.core.BASE_EXE_NAME).write_bytes(BASE_BYTES)
        plan = self.core.plan_candidate(resolution="1366x768", clash_dir=game,
                 candidates_root=self.root / "candidates", expected_base_sha=BASE_SHA)
        result = self.core.ensure_candidate(plan)
        self.assertEqual(result["byte_gate"]["unexpected"], 0)
        self.assertEqual(result["byte_gate"]["original"], 0)
        self.assertEqual(len(result["build_id"]), 64)
        self.assertEqual(result["display_plan"]["renderer"], "classic")
        self.assertEqual((game / self.core.BASE_EXE_NAME).read_bytes(), BASE_BYTES)

    def test_gui_preview_uses_profile_geometry_and_saved_directories_without_runtime(self):
        app = object.__new__(self.gui.LauncherApp)
        app.profile_var = SimpleNamespace(get=lambda: "framed")
        app.resolution_var = SimpleNamespace(get=lambda: "1366x768")
        app.automatic, app.explicit_stage = False, None
        app.scaling_var = SimpleNamespace(get=lambda: "integer")
        app.manifest = self.manifest
        app.settings = {"clash_dir": str(self.root / "game"), "candidates_root": str(self.root / "candidates")}
        app.display_label, app.play_button = Mock(), Mock()
        import completehd
        # Framed 1366x768 now previews its bounded successor; admit this
        # temporary candidates root for it as the bundle tests do.
        root_guard = patch.object(completehd, "CANDIDATE_ROOT", self.root / "candidates")
        root_guard.start()
        self.addCleanup(root_guard.stop)
        with patch.object(self.core, "launch_game") as launch:
            app.refresh_display_plan()
        text = app.display_label.configure.call_args.kwargs["text"]
        self.assertIn("framed 1366x768 [experimental]", text)
        self.assertIn("1302x736", text)
        self.assertIn("coverage 21x12", text)
        self.assertEqual(app._selected_plan().clash_dir, self.root / "game")
        normal_plan = app._selected_plan()
        app.explicit_stage = presets.latest_repair_stage("framed")
        repair_plan = app._selected_plan()
        self.assertTrue(repair_plan.stage.endswith("-hd-multires-repairs-minimap-bounds-validation"))
        old_stage = normal_plan.stage.removesuffix("-validation") + "-repairs-validation"
        previous = self.framed.plan_candidate(resolution="1366x768", stage=old_stage, manifest=self.manifest,
                    clash_dir=self.root / "game", candidates_root=self.root / "candidates")
        self.assertEqual(previous.stage, old_stage)
        self.assertEqual(previous.candidate_dir.parent.parent.name, "hd_multires_repairs_v1")
        self.assertEqual(repair_plan.candidate_dir.parent.parent.name, "hd_multires_minimap_bounds_v1")
        self.assertNotEqual(normal_plan.candidate_dir, repair_plan.candidate_dir)
        app.play_button.configure.assert_called_with(state="normal")
        self.assertFalse(app.experimental_warned)
        launch.assert_not_called()
        app.resolution_var = SimpleNamespace(get=lambda: "1367x768")
        app.refresh_display_plan()
        app.play_button.configure.assert_called_with(state="disabled")


class BorderlessCommandLine(unittest.TestCase):
    def setUp(self):
        import run
        self.run = run
        self.monitor = run.presentation.Monitor("desk", "Desk", 0, 0, 2560, 1440, True)
        self.selection = run.presentation.Selection(self.monitor)
        self.small = run.presentation.Selection(replace(self.monitor, width=1366, height=768))
        self.settings = dict(run.settings_mod.defaults(), display_mode="borderless", monitor="saved")
        self.launch = self.patched(run.core, "launch_game")
        self.select = self.patched(run.core, "select_monitor", return_value=self.selection)
        self.wait = self.patched(run.core, "wait_for_game", return_value=23)
        self.patched(run.settings_mod, "load_settings", return_value=self.settings)
        self.patched(run.core, "require_installation")
        self.patched(run.completehd, "preparation")
        self.build = self.patched(run.completehd, "ensure_candidate", return_value={})
        self.deploy = self.patched(run.completehd, "deploy_runtime_files", return_value={"wrapper": "copied"})
        self.verify = self.patched(run.completehd, "verify_launch")

    def patched(self, target, key, **kwargs):
        change = patch.object(target, key, **kwargs)
        self.addCleanup(change.stop)
        return change.start()

    def cli(self, *args):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            code = self.run.main(list(args))
        return code, output.getvalue()

    def test_explicit_opt_in_only_and_same_build_identity(self):
        self.assertEqual(self.cli("--launch")[0], 2)
        self.assertEqual(self.cli("--display-mode", "borderless", "--launch")[0], 2)
        self.launch.assert_not_called()
        for flags in (("--describe-plan", "--client-size", "3840", "2160"), ("--prepare",)):
            self.assertEqual(self.cli("--display-mode", "borderless", *flags)[0], 0)
        self.select.assert_not_called()
        self.launch.assert_not_called()
        self.assertEqual(self.cli("--launch", "--yes-launch")[0], 0)
        ordinary = self.launch.call_args.args[0]
        self.select.assert_not_called()
        self.wait.assert_not_called()
        self.assertEqual(self.cli("--display-mode", "borderless", "--launch", "--yes-launch")[0], 23)
        self.assertEqual(self.launch.call_args.args[0], ordinary)
        self.assertEqual(self.select.call_args_list[0].args[0], "saved")
        self.assertEqual(self.select.call_count, 2)
        self.assertEqual(self.wait.call_args.args[:3], (self.launch.return_value, self.monitor, "1920x1080"))

    def test_offer_or_fixed_requirement_precedes_any_output(self):
        self.select.return_value = self.small
        for flags in ((), ("--retail-fixes",), ("--autoscout",),
                      ("--profile", "completehd", "--resolution", "1920x1080", "--battle-hd")):
            code, output = self.cli("--display-mode", "borderless", "--launch", "--yes-launch", *flags)
            self.assertEqual(code, 1)
            if flags:
                self.assertNotIn("--resolution 1366x768", output)
                self.assertIn("1920x1080", output)
            else:
                self.assertIn("--resolution 1366x768", output)
                self.assertIn("Modal Widgets", output)
        self.build.assert_not_called()
        self.deploy.assert_not_called()
        self.launch.assert_not_called()

    def test_monitor_change_during_preparation_prevents_start(self):
        self.select.side_effect = [self.selection, self.small]
        code, output = self.cli("--display-mode", "borderless", "--launch", "--yes-launch")
        self.assertEqual(code, 1)
        self.assertIn("1366x768", output)
        self.verify.assert_called_once()
        self.launch.assert_not_called()
        self.wait.assert_not_called()

    def test_broken_status_pipe_after_start_cannot_abandon_window_management(self):
        output = Mock()

        def detach(*args, **kwargs):
            output.write.side_effect = BrokenPipeError("reader closed")
            return self.launch.return_value

        self.launch.side_effect = detach
        with redirect_stdout(output), redirect_stderr(io.StringIO()):
            code = self.run.main(["--display-mode", "borderless", "--launch", "--yes-launch"])
        self.launch.assert_called_once()
        self.wait.assert_called_once()
        self.assertEqual(code, 23)

    def test_cli_temporary_automatic_is_announced_without_saving(self):
        self.select.return_value = replace(self.selection, temporary=True)
        with patch.object(self.run.settings_mod, "save_settings") as save:
            code, output = self.cli("--display-mode", "borderless", "--launch", "--yes-launch")
        self.assertEqual(code, 23)
        self.assertIn("Automatic", output)
        self.assertEqual(self.settings["monitor"], "saved")
        save.assert_not_called()


if __name__ == "__main__":
    unittest.main()
