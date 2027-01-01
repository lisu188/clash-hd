"""Twelve-cell launcher routing and deterministic provenance, without a game."""
from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src/launcher")]
import bootstrap
bootstrap.ensure_repo_paths()
import classic
import completehd
import core
import framed
import modalwidgets
import multires
import presets
from src import display_plan
from src.patcher import complete_hd_candidate as writer

BACKENDS = {"classic": classic, "framed": framed, "completehd": completehd, "modalwidgets": modalwidgets}


class MultiresLauncherTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="hd-multires-launcher-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.game = self.root / "game"
        self.game.mkdir()
        self.original = b"synthetic original; never executed"
        (self.game / core.BASE_EXE_NAME).write_bytes(self.original)
        (self.game / core.WRAPPER_DLL_NAME).write_bytes(b"synthetic wrapper; never loaded")
        self.pins = {"src/launcher/multires.py": core.sha256_bytes((ROOT / "src/launcher/multires.py").read_bytes())}
        self.capabilities = {name: name != "classic" for name in BACKENDS}
        self.component = SimpleNamespace(REVISION=display_plan.HD_MULTIRES_REVISION,
            RESOLUTIONS=display_plan.HD_MULTIRES_RESOLUTIONS,
            stage=display_plan.multires_stage, bounded_small_world=lambda name: self.capabilities[name])
        self.builder_calls = []
        self.metadata_changes = {}
        for guard in (
                patch.dict(sys.modules, {"src.patcher.hd_multires_candidate": self.component}),
                patch.object(multires, "_builder", side_effect=self.adapter),
                patch.object(completehd, "CANDIDATE_ROOT", self.root / "candidates"),
                patch.object(core, "launch_game", side_effect=AssertionError("no runtime in source fixtures"))):
            guard.start()
            self.addCleanup(guard.stop)

    def adapter(self, profile, stage=None):
        self.assertIn(stage, (None, display_plan.multires_stage(profile)))
        def build(original, resolution):
            self.builder_calls.append((original, profile, resolution))
            image = original + f"|{profile}/{resolution}".encode()
            probe = f"synthetic {profile}/{resolution}\n"
            metadata = dict(profile=profile, stage=display_plan.multires_stage(profile),
                recipe_revision=display_plan.HD_MULTIRES_REVISION, resolution=resolution,
                candidate_sha256=core.sha256_bytes(image), probe_sha256=core.sha256_bytes(probe.encode()),
                source_hashes=self.pins.copy(), patch_records=[{"synthetic": True}],
                bounded_small_world_integrated=self.capabilities[profile], runtime_verified=False,
                manual_input_proof=False, promotion_ready=False)
            metadata.update(self.metadata_changes)
            return image, metadata, probe
        return SimpleNamespace(BASE_SHA256=core.sha256_bytes(self.original),
            STAGE=display_plan.multires_stage(profile), RESOLUTIONS=display_plan.HD_MULTIRES_RESOLUTIONS,
            build_candidate=build, source_hashes=lambda: self.pins.copy(),
            _write_bundle=writer._write_bundle, __file__=str(ROOT / "src/launcher/multires.py"))

    def plan(self, profile, resolution="1920x1080"):
        return BACKENDS[profile].plan_candidate(resolution=resolution, clash_dir=self.game,
            candidates_root=self.root / "candidates", expected_base_sha=core.sha256_bytes(self.original))

    def test_long_1366_output_error_suggests_a_shorter_candidates_folder_only_on_windows(self):
        plan = self.plan("modalwidgets", "1366x768")
        suffix = "/" + plan.candidate_exe.with_suffix(".candidate.json").name
        for system, size, hint in (("nt", 260, True), ("nt", 259, False), ("posix", 260, False)):
            with self.subTest(system=system, size=size), patch.object(completehd, "os", SimpleNamespace(name=system)):
                folder = Path("C:/ClashTests/launcher") / "preset"
                target = plan.in_directory(folder / ("x" * (size - len(str(folder)) - 1 - len(suffix))))
                path = target.candidate_exe.with_suffix(".candidate.json")
                self.assertEqual(len(str(path)), size)
                error = FileNotFoundError(2, "No such file or directory", str(path))
                with patch.object(completehd, "_expected", side_effect=error):
                    with self.assertRaises(core.LauncherError) as caught:
                        completehd.ensure_candidate(target)
                self.assertIs(caught.exception.__cause__, error)
                self.assertEqual("shorter Candidates folder" in str(caught.exception), hint)

    def test_every_successor_cell_has_isolated_identity_and_preserves_default(self):
        directories = set()
        for profile in BACKENDS:
            for resolution in display_plan.HD_MULTIRES_RESOLUTIONS:
                plan = self.plan(profile, resolution)
                display = core.display_for_plan(plan)
                self.assertEqual(display.recipe_revision, "hd_multires_v1")
                self.assertEqual(plan.candidate_dir.parts[-4:], ("multires", "hd_multires_v1", profile, resolution))
                self.assertEqual(display.minimap_viewport, profile != "classic")
                self.assertEqual(presets.resolution_info(resolution, renderer=profile)["status"], "experimental")
                self.assertFalse(display.to_dict()["game_runtime_executed"])
                directories.add(plan.candidate_dir)
        self.assertEqual(len(directories), len(BACKENDS) * len(display_plan.HD_MULTIRES_RESOLUTIONS))
        self.assertEqual(len(directories), 32)
        self.assertNotIn("800x600", display_plan.HD_MULTIRES_RESOLUTIONS)
        self.assertFalse((self.root / "candidates").exists())
        self.assertFalse(self.builder_calls)
        fallback = classic.plan_candidate(resolution="800x600", clash_dir=self.game, candidates_root=self.root / "candidates")
        self.assertEqual(fallback.stage, core.patch_clash95_hd.DEFAULT_STAGE)
        self.assertEqual(presets.default_key(), "800x600")

    def test_every_backend_builds_and_reverifies_its_exact_bundle_without_runtime(self):
        for profile in BACKENDS:
            for resolution in display_plan.HD_MULTIRES_RESOLUTIONS:
                with self.subTest(profile=profile, resolution=resolution):
                    backend, plan = BACKENDS[profile], self.plan(profile, resolution)
                    record = backend.ensure_candidate(plan)
                    backend.deploy_runtime_files(plan, record)
                    backend.verify_launch(plan)
                    self.assertTrue(backend.ensure_candidate(plan)["reused"])
                    self.assertEqual(record["profile"], profile)
                    self.assertEqual(record["source_sha256"], self.pins)
                    self.assertFalse(record["game_runtime_executed"])
                    self.assertFalse(record["manual_input_proof"])
                    self.assertFalse(record["promotion_ready"])
        self.assertEqual((self.game / core.BASE_EXE_NAME).read_bytes(), self.original)
        self.assertEqual({(p, r) for _, p, r in self.builder_calls},
                         {(p, r) for p in BACKENDS for r in display_plan.HD_MULTIRES_RESOLUTIONS})

    def test_prepare_and_play_reconstruct_once_then_release_the_bundle(self):
        for profile, backend in BACKENDS.items():
            with self.subTest(profile=profile):
                plan = self.plan(profile)
                before = len(self.builder_calls)
                with completehd.preparation(plan):
                    result = backend.ensure_candidate(plan)
                    backend.deploy_runtime_files(plan, result)
                    backend.verify_launch(plan)
                    self.assertEqual(len(self.builder_calls), before + 1)
                backend.verify_launch(plan)
                self.assertEqual(len(self.builder_calls), before + 2)

    def test_reuse_rechecks_base_sources_files_and_returned_record(self):
        plan = self.plan("completehd")
        with completehd.preparation(plan):
            result = completehd.ensure_candidate(plan)
            with patch.dict(result["source_sha256"], {"extraneous": "a" * 64}):
                with self.assertRaises(core.LauncherError):
                    completehd.deploy_runtime_files(plan, result)
            with patch.dict(self.pins, {"changed.py": "b" * 64}):
                with self.assertRaises(core.LauncherError):
                    completehd.deploy_runtime_files(plan, result)
            plan.base_exe.write_bytes(b"modified")
            with self.assertRaises(core.LauncherError):
                completehd.deploy_runtime_files(plan, result)
            plan.base_exe.write_bytes(self.original)
            completehd.deploy_runtime_files(plan, result)
            plan.candidate_exe.write_bytes(b"changed")
            manifest = core.read_candidate_manifest(plan)
            manifest["artifact_sha256"][plan.candidate_exe.name] = core.sha256_bytes(b"changed")
            plan.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(core.LauncherError):
                completehd.verify_launch(plan)
            self.assertEqual(len(self.builder_calls), 1)

    def test_preparation_does_not_leak_across_plans_or_errors(self):
        plan, other = self.plan("completehd"), self.plan("framed")
        with self.assertRaisesRegex(RuntimeError, "aborted"):
            with completehd.preparation(plan):
                completehd.ensure_candidate(plan)
                framed.ensure_candidate(other)
                with completehd.preparation(other):
                    framed.ensure_candidate(other)
                completehd.ensure_candidate(plan)
                self.assertEqual(len(self.builder_calls), 3)
                raise RuntimeError("aborted")
        completehd.ensure_candidate(plan)
        self.assertEqual(len(self.builder_calls), 4)

    def test_rehashed_tampering_and_cross_cell_metadata_cannot_replace_reconstruction(self):
        plan = self.plan("framed")
        record = framed.ensure_candidate(plan)
        framed.deploy_runtime_files(plan, record)
        for path in completehd._paths(plan)[:5]:
            original = path.read_bytes()
            path.write_bytes(original + b"tamper")
            with self.subTest(path=path.name), self.assertRaises(core.LauncherError):
                framed.verify_launch(plan)
            path.write_bytes(original)
        plan.candidate_exe.write_bytes(b"forged")
        manifest = core.read_candidate_manifest(plan)
        manifest["output_sha256"] = core.sha256_bytes(b"forged")
        manifest["artifact_sha256"][plan.candidate_exe.name] = manifest["output_sha256"]
        plan.manifest_path.write_text(json.dumps(manifest))
        with self.assertRaises(core.LauncherError):
            framed.verify_launch(plan)
        with self.assertRaises(core.LauncherError):
            completehd.ensure_candidate(replace(plan, renderer="completehd"))

    def test_changed_recipe_sources_capability_or_acceptance_reject_before_writes(self):
        plan = self.plan("modalwidgets")
        cases = ({"profile": "completehd"}, {"source_hashes": {"wrong.py": "a" * 64}},
                 {"bounded_small_world_integrated": False}, {"runtime_verified": True},
                 {"recipe_revision": "complete_hd_v1"}, {"resolution": "3840x2160"})
        for change in cases:
            self.metadata_changes = change
            with self.subTest(change=change), self.assertRaises(core.LauncherError):
                modalwidgets.ensure_candidate(plan)
            self.assertFalse(plan.candidate_dir.exists())
        self.metadata_changes = {}
        plan.base_exe.write_bytes(b"unknown")
        count = len(self.builder_calls)
        with self.assertRaises(core.LauncherError):
            modalwidgets.ensure_candidate(plan)
        self.assertEqual(len(self.builder_calls), count)

    def test_small_world_capability_is_per_profile_and_does_not_promote_legacy(self):
        for profile in BACKENDS:
            plan = core.display_for_plan(self.plan(profile, "3840x2160"))
            world = plan.world_view(1, 1, 99, 99)
            self.assertFalse(world.native_full_loop_safe)
            self.assertEqual(world.scroll, (0, 0))
            self.assertEqual(world.to_dict()["bounded_renderer_installed"], self.capabilities[profile])
            with self.assertRaises(display_plan.DisplayPlanError):
                world.require_native_full_loop()
            if self.capabilities[profile]:
                world.require_world_rendering()
            else:
                with self.assertRaises(display_plan.DisplayPlanError):
                    world.require_world_rendering()
            legacy_stage = presets.load_manifest()["profiles"][profile]["stage"]
            legacy = display_plan.resolve_display_plan(renderer=profile, resolution="1920x1080", stage=legacy_stage)
            self.assertFalse(legacy.bounded_world_renderer)
            with self.assertRaises(display_plan.DisplayPlanError):
                legacy.world_view(1, 1).require_native_full_loop()

    def test_classic_bounded_partial_cells_retain_its_native_ui_and_geometry(self):
        self.capabilities["classic"] = True
        for resolution in display_plan.HD_MULTIRES_RESOLUTIONS:
            display = core.display_for_plan(self.plan("classic", resolution))
            width, height = map(int, resolution.split("x"))
            self.assertEqual(display.terrain, (32, 16, width - 1, height - 1))
            self.assertEqual(display.coverage_tiles, ((width - 32 + 63) // 64, (height - 16 + 63) // 64))
            self.assertEqual(display.partial_pixels, ((width - 32) % 64, (height - 16) % 64))
            self.assertEqual(display.frame_bands, ())
            self.assertEqual(display.action_cells, ())
            self.assertFalse(display.minimap_viewport)
            self.assertIn("native Classic UI", display.to_dict()["coverage_policy"])
            display.world_view(1, 1).require_world_rendering()

    def test_manifest_successor_recipe_is_closed_and_cannot_inherit_stable_badges(self):
        manifest = presets.load_manifest()
        for profile in BACKENDS:
            for field, value in (("stage", "unknown"), ("recipe_revision", "unknown"),
                                 ("resolutions", ["1920x1080"])):
                bad = copy.deepcopy(manifest)
                bad["profiles"][profile]["multires_recipe"][field] = value
                with self.subTest(profile=profile, field=field), self.assertRaises(presets.ManifestError):
                    presets.validate_manifest(bad)
        self.assertEqual(presets.resolution_info("800x600")["status"], "stable")
        for profile in BACKENDS:
            self.assertIsNone(presets.resolution_info("1920x1080", renderer=profile)["evidence_references"])


class PreparedEntryFooterTests(unittest.TestCase):
    """The published pin, never a locally recomputed manifest, permits replay."""

    from src.patcher import battle_hd_complete_entry_footer as module
    metadata_hash = multires.ENTRY_FOOTER_METADATA_SHA256

    def setUp(self):
        recipe = self.module

        tmp = tempfile.TemporaryDirectory(prefix="hd-roster-replay-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        game, out = root / "install", root / "output"
        game.mkdir()
        self.base = b"synthetic retail"
        self.image = b"Synthetic retail+"
        self.probe = "synthetic probe\r\n"
        (game / core.BASE_EXE_NAME).write_bytes(self.base)
        (game / core.WRAPPER_DLL_NAME).write_bytes(b"synthetic wrapper")
        view = SimpleNamespace(headers_size=64, image_base=0x400000, sections=())
        self.pins = {"fixture.py": "a" * 64}
        digest = core.sha256_bytes
        self.meta = dict(profile="completehd", stage=recipe.STAGE, resolution="1920x1080",
                         recipe_revision=recipe.REVISION, candidate_sha256=digest(self.image),
                         probe_sha256=digest(self.probe.encode()), source_hashes=dict(self.pins),
                         patch_records=recipe.generic.records.byte_records(self.base, self.image, view),
                         bounded_small_world_integrated=True, runtime_verified=False,
                         manual_input_proof=False, promotion_ready=False)
        self.build = Mock(return_value=(self.image, self.meta, self.probe))
        self.inspect = Mock(return_value=view)
        self.revision = recipe.REVISION
        self.assertEqual(self.metadata_hash, completehd._REPLAY_1080[self.revision])
        for guard in (
                patch.object(completehd, "CANDIDATE_ROOT", out),
                patch.multiple(recipe, BASE_SHA256=digest(self.base), build_candidate=self.build,
                               CANDIDATE_SHA256=digest(self.image), PROBE_SHA256=digest(self.probe.encode()),
                               source_hashes=lambda: self.pins.copy()),
                patch.object(recipe.pe, "inspect_pe", self.inspect),
                patch.dict(completehd._REPLAY_1080, {self.revision: digest(completehd._json_bytes(self.meta))}),
                patch.object(core, "launch_game", side_effect=AssertionError("no runtime"))):
            guard.start()
            self.addCleanup(guard.stop)
        self.plan = multires.plan_candidate(profile="completehd", stage=recipe.STAGE, resolution="1920x1080",
                                            clash_dir=game, candidates_root=out, expected_base_sha=digest(self.base))
        self.exe, self.details, self.script = completehd._paths(self.plan)[:3]
        with completehd.preparation(self.plan):
            self.record = completehd.ensure_candidate(self.plan)
            completehd.deploy_runtime_files(self.plan, self.record)
        self.assertEqual(self.build.call_count, 1)
        self.assertFalse(self.record["reused"])
        self.assertEqual(self.record["patch_count"], 2)

    def test_bundled_list_scope_only_for_first_build_of_this_exact_selection(self):
        import package_resources

        def building(data, size):
            return package_resources._source_lists.get() is not None

        builder = SimpleNamespace(build_candidate=building)
        self.assertIsNone(package_resources._source_lists.get())
        with patch.object(sys, "frozen", True, create=True):
            with patch.object(package_resources, "checking_1080_sources", side_effect=AssertionError):
                self.assertEqual(completehd._construct(self.plan, self.base, builder, self.revision)[0], self.image)
            with patch.object(completehd, "_replay_1080", return_value=None):
                self.assertTrue(completehd._construct(self.plan, self.base, builder, self.revision))
                self.assertIsNone(package_resources._source_lists.get())
                for attr, value in (("stage", "prior"), ("renderer", "framed"), ("resolution", "1280x720")):
                    changed = replace(self.plan, **{attr: value})
                    self.assertFalse(completehd._construct(changed, self.base, builder, self.revision))
                self.assertFalse(completehd._construct(self.plan, self.base, builder, "prior"))
                # A checkout shares the lists of this selection in the same way.
                with patch.object(sys, "frozen", False):
                    self.assertTrue(completehd._construct(self.plan, self.base, builder, self.revision))

    def test_upgrade_keeps_the_older_deployment_separate(self):
        older = self.plan.candidates_root / "battle" / self.revision / "1920x1080"
        nested = "bundle-" + self.metadata_hash[:16]
        self.assertEqual(self.plan.candidate_dir, older.parent / nested / older.name)
        older.mkdir(parents=True)
        other = older / self.details.name
        other.write_bytes(b"earlier metadata")
        plan = multires.plan_candidate(profile="completehd", stage=self.plan.stage, resolution="1920x1080",
                                       clash_dir=self.plan.clash_dir, candidates_root=self.plan.candidates_root,
                                       expected_base_sha=self.plan.expected_base_sha)
        self.assertEqual(plan, self.plan)
        self.assertTrue(completehd.ensure_candidate(plan)["reused"])
        completehd.verify_launch(plan)
        self.assertEqual(self.build.call_count, 1)
        self.assertEqual(list(older.iterdir()), [other])
        self.assertEqual(other.read_bytes(), b"earlier metadata")
        redirected = replace(plan, candidate_dir=older, candidate_exe=older / self.exe.name,
                             wrapper_target=older / plan.wrapper_target.name,
                             dxcfg_target=older / plan.dxcfg_target.name,
                             manifest_path=older / plan.manifest_path.name)
        with self.assertRaises(core.LauncherError):
            completehd.ensure_candidate(redirected)
        self.assertEqual(list(older.iterdir()), [other])
        self.assertEqual(other.read_bytes(), b"earlier metadata")

    def test_repeat_reconstructs_with_the_pinned_records(self):
        with completehd.preparation(self.plan):
            repeated = completehd.ensure_candidate(self.plan)
            self.assertEqual(repeated, dict(self.record, reused=True))
            completehd.deploy_runtime_files(self.plan, repeated)
            completehd.verify_launch(self.plan)
        self.assertEqual(self.build.call_count, 1)
        self.inspect.assert_called_once_with(self.image)
        completehd.verify_launch(self.plan)
        self.assertEqual(self.inspect.call_count, 2)

    def test_other_revisions_and_partial_output_still_use_normal_builder(self):
        self.assertIsNone(completehd._replay_1080(self.plan, self.base, "different-revision"))
        for attr, value in (("stage", "other"), ("resolution", "1280x720"), ("renderer", "framed")):
            plan = replace(self.plan, **{attr: value})
            self.assertIsNone(completehd._replay_1080(plan, self.base, self.revision))
        for path in (self.script, self.exe, self.details):
            before = path.read_bytes()
            path.unlink()
            self.assertFalse(completehd.ensure_candidate(self.plan)["reused"])
            self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.build.call_count, 4)
        self.inspect.assert_not_called()

    def test_rehashed_artifacts_cannot_authorize_reuse(self):
        clean = self.plan.manifest_path.read_bytes()
        for path in (self.exe, self.details, self.script):
            with self.subTest(path=path.name):
                before = path.read_bytes()
                bad = b"!" + before[1:]
                path.write_bytes(bad)
                manifest = core.read_candidate_manifest(self.plan)
                manifest["artifact_sha256"][path.name] = core.sha256_bytes(bad)
                self.plan.manifest_path.write_bytes(completehd._json_bytes(manifest))
                with self.assertRaises(core.LauncherError):
                    completehd.verify_launch(self.plan)
                with self.assertRaises(core.LauncherError):
                    completehd.ensure_candidate(self.plan)
                self.assertEqual(path.read_bytes(), bad)
                path.write_bytes(before)
                self.plan.manifest_path.write_bytes(clean)
        self.inspect.assert_not_called()

    def test_replay_reads_at_most_the_pinned_size_plus_one(self):
        limits = multires.REPLAY_1080_METADATA_BYTES
        self.assertEqual(set(limits), set(multires.REPLAY_1080_MODULES))
        self.assertEqual(set(limits), set(multires.REPLAY_1080_HASHES))
        self.assertTrue(all(0 < size < 19 << 20 for size in limits.values()))
        # Keep the fixture small while checking the same size boundary for
        # every revision. Its digest stays valid for both reads.
        length = self.details.stat().st_size
        with patch.dict(limits, {self.revision: length}):
            self.assertEqual(completehd._replay_1080(self.plan, self.base, self.revision)[0], self.image)
        with patch.dict(limits, {self.revision: length - 1}):
            self.assertIsNone(completehd._replay_1080(self.plan, self.base, self.revision))
        self.assertEqual(self.build.call_count, 1)

    def test_unrecognized_metadata_only_permits_a_full_rebuild(self):
        # Even valid, byte-identical inputs need a trusted metadata pin.
        with patch.dict(completehd._REPLAY_1080, {self.revision: "0" * 64}):
            self.assertTrue(completehd.ensure_candidate(self.plan)["reused"])
        self.assertEqual(self.build.call_count, 2)
        self.inspect.assert_not_called()

    def test_replay_checks_old_bytes_and_whole_result(self):
        for key, value in (("old_hex", "ff"), ("new_hex", "ff"), ("va", -1)):
            with self.subTest(key=key):
                altered = copy.deepcopy(self.meta)
                altered["patch_records"][0][key] = value
                data = completehd._json_bytes(altered)
                self.details.write_bytes(data)
                with patch.dict(completehd._REPLAY_1080, {self.revision: core.sha256_bytes(data)}):
                    with self.assertRaises(core.LauncherError):
                        completehd.ensure_candidate(self.plan)
        self.assertEqual(self.inspect.call_count, 3)

    def test_repeat_still_checks_original_and_live_sources(self):
        with patch.dict(self.pins, {"fixture.py": "b" * 64}):
            with self.assertRaisesRegex(core.LauncherError, "source"):
                completehd.ensure_candidate(self.plan)
        self.plan.base_exe.write_bytes(b"wrong original")
        with self.assertRaisesRegex(core.LauncherError, "base executable"):
            completehd.ensure_candidate(self.plan)
        self.assertEqual(self.build.call_count, 1)

    def assert_separate_bundle(self, previous):
        older = previous.module
        self.assertNotEqual(self.metadata_hash, previous.metadata_hash)
        self.assertIsNone(completehd._replay_1080(self.plan, self.base, older.REVISION))
        self.assertIsNone(completehd._replay_1080(replace(self.plan, stage=older.STAGE), self.base, self.revision))
        self.assertEqual(self.build.call_count, 1)


class PreparedControlsTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_controls as module
    metadata_hash = multires.CONTROLS_METADATA_SHA256

    def test_predecessor_cannot_use_controls_metadata(self):
        self.assert_separate_bundle(PreparedEntryFooterTests)


class PreparedBackdropTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_backdrop as module
    metadata_hash = multires.BACKDROP_METADATA_SHA256

    def test_controls_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedControlsTests)


class PreparedTrimTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_trim as module
    metadata_hash = multires.TRIM_METADATA_SHA256

    def test_backdrop_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedBackdropTests)


class PreparedCastleClickTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_castle_click as module
    metadata_hash = multires.CASTLE_CLICK_METADATA_SHA256

    def test_framed_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedTrimTests)


class PreparedKeepReturnTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_keep_return as module
    metadata_hash = multires.KEEP_RETURN_METADATA_SHA256

    def test_castle_click_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedCastleClickTests)


class PreparedMapMenuTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_map_menu as module
    metadata_hash = multires.MAP_MENU_METADATA_SHA256

    def test_keep_return_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedKeepReturnTests)


class PreparedLightningTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_lightning as module
    metadata_hash = multires.LIGHTNING_METADATA_SHA256

    def test_map_menu_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedMapMenuTests)


class PreparedPagesTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_pages as module
    metadata_hash = multires.PAGES_METADATA_SHA256

    def test_lightning_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedLightningTests)


class PreparedCastleBuildTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_castle_build as module
    metadata_hash = multires.CASTLE_BUILD_METADATA_SHA256

    def test_pages_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedPagesTests)


class PreparedUnitTableTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_unit_table as module
    metadata_hash = multires.UNIT_TABLE_METADATA_SHA256

    def test_castle_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedCastleBuildTests)


class PreparedWindowTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_window as module
    metadata_hash = multires.WINDOW_METADATA_SHA256

    def test_unit_table_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedUnitTableTests)


class PreparedChoiceTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_choice as module
    metadata_hash = multires.CHOICE_METADATA_SHA256

    def test_window_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedWindowTests)


class PreparedWasdTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_wasd as module
    metadata_hash = multires.WASD_METADATA_SHA256

    def test_choice_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedChoiceTests)


class PreparedShortcutsTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_shortcuts as module
    metadata_hash = multires.SHORTCUTS_METADATA_SHA256

    def test_menu_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedNoticesTests)


class PreparedRetailShortcutsTests(PreparedEntryFooterTests):
    from src.patcher import retail_shortcuts as module
    metadata_hash = multires.RETAIL_SHORTCUTS_METADATA_SHA256

    def test_retail_and_standard_bundles_remain_separate(self):
        self.assert_separate_bundle(PreparedRetailMenuTests)
        self.assert_separate_bundle(PreparedShortcutsTests)


class PreparedTabsTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_tabs as module
    metadata_hash = multires.TABS_METADATA_SHA256

    def test_shortcut_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedShortcutsTests)


class PreparedRetailTabsTests(PreparedEntryFooterTests):
    from src.patcher import retail_tabs as module
    metadata_hash = multires.RETAIL_TABS_METADATA_SHA256

    def test_other_bundles_remain_separate(self):
        self.assert_separate_bundle(PreparedRetailShortcutsTests)
        self.assert_separate_bundle(PreparedTabsTests)


class PreparedNoticesTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_notices as module
    metadata_hash = multires.NOTICES_METADATA_SHA256

    def test_end_turn_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedEndTurnTests)


class PreparedEndTurnTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_end_turn as module
    metadata_hash = multires.END_TURN_METADATA_SHA256

    def test_campaign_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedCampaignTests)


class PreparedAutoscoutTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_autoscout as module
    metadata_hash = multires.AUTOSCOUT_METADATA_SHA256

    def test_shortcut_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedShortcutsTests)

    def test_end_turn_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedEndTurnTests)


class PreparedSoloTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_solo as module
    metadata_hash = multires.SOLO_METADATA_SHA256

    def test_wasd_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedWasdTests)


class PreparedCampaignTests(PreparedEntryFooterTests):
    from src.patcher import battle_hd_complete_campaign as module
    metadata_hash = multires.CAMPAIGN_METADATA_SHA256

    def test_solo_bundle_remains_separate(self):
        self.assert_separate_bundle(PreparedSoloTests)


class PreparedRetailFixesTests(PreparedEntryFooterTests):
    from src.patcher import retail_fixes as module
    metadata_hash = multires.PREVIOUS_RETAIL_FIXES_METADATA_SHA256

    def test_gameplay_fixes_keep_their_own_bundle(self):
        self.assert_separate_bundle(PreparedWindowTests)
        self.assert_separate_bundle(PreparedChoiceTests)
        self.assert_separate_bundle(PreparedEndTurnTests)
        self.assert_separate_bundle(PreparedNoticesTests)


class PreparedRetailMenuTests(PreparedEntryFooterTests):
    from src.patcher import retail_main_menu as module
    metadata_hash = multires.RETAIL_MENU_METADATA_SHA256

    def test_retail_and_standard_bundles_remain_separate(self):
        self.assert_separate_bundle(PreparedRetailFixesTests)
        self.assert_separate_bundle(PreparedRetailSoloTests)
        self.assert_separate_bundle(PreparedNoticesTests)


class PreparedRetailSoloTests(PreparedEntryFooterTests):
    from src.patcher import retail_fixes_solo as module
    metadata_hash = multires.RETAIL_FIXES_METADATA_SHA256

    def test_updated_gameplay_fixes_keep_their_own_bundle(self):
        self.assert_separate_bundle(PreparedRetailFixesTests)
        self.assert_separate_bundle(PreparedSoloTests)


if __name__ == "__main__":
    unittest.main(verbosity=2)
