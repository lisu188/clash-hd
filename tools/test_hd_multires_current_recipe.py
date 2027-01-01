"""Source-only checks for explicit launcher map recipes and their bundle boundary."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import hd_multires_current_recipe as current
import hd_multires_qualification as qualification
from src import display_plan


class CurrentRecipeTests(unittest.TestCase):
    def test_framed_preset_requires_exact_launcher_selection_in_the_matrix(self):
        from src.launcher import presets
        for size in (*display_plan.HD_MULTIRES_RESOLUTIONS, "802x602", "1918x1078", "800x600"):
            profile, stage = presets.hd_recipe(size)
            eligible = size in display_plan.HD_MULTIRES_RESOLUTIONS and profile == "modalwidgets"
            args = ("modalwidgets", size, display_plan.notices_preset_stage(), display_plan.NOTICES_PRESET_REVISION)
            with self.subTest(size=size):
                self.assertEqual(current.is_preset_identity(*args), eligible)
                self.assertFalse(current.is_latest_identity(*args))
                if eligible:
                    self.assertEqual(stage, args[2])
                else:
                    with self.assertRaisesRegex(ValueError, "unregistered Framed preset"):
                        current.rebuild_preset(b"", size, profile="modalwidgets")
        fixed = ("modalwidgets", "1366x768", display_plan.notices_preset_stage(), display_plan.NOTICES_PRESET_REVISION)
        for i, bad in enumerate(("framed", "1920x1080", fixed[2] + "-old", fixed[3] + "-old")):
            for value in (bad, []):
                self.assertFalse(current.is_preset_identity(*fixed[:i], value, *fixed[i+1:]))
        for old_stage, (_, old_revision) in display_plan.framed_presets().items():
            if old_stage != fixed[2]:
                self.assertFalse(current.is_preset_identity(*fixed[:2], old_stage, old_revision))
        with patch.object(presets, "hd_recipe", return_value=("modalwidgets", fixed[2] + "-unknown")):
            self.assertFalse(current.is_preset_identity(*fixed))
            with self.assertRaisesRegex(ValueError, "unregistered Framed preset"):
                current.rebuild_preset(b"", fixed[1], profile=fixed[0])
        from src.patcher import framed_notices
        with patch.object(framed_notices, "build_preset", side_effect=AssertionError("public alias called")):
            with self.assertRaises(ValueError):
                current.rebuild_preset(b"unknown original", fixed[1], profile=fixed[0])

    def test_exact_identity_for_every_current_map_cell(self):
        for profile in display_plan.RECIPE_REVISION:
            stage = display_plan.latest_repair_stage(profile)
            revision = display_plan.multires_revision(profile, stage)
            for resolution in display_plan.HD_MULTIRES_RESOLUTIONS:
                self.assertTrue(current.is_latest_identity(profile, resolution, stage, revision))
                self.assertFalse(current.is_latest_identity(profile, resolution, display_plan.multires_stage(profile), revision))
                self.assertFalse(current.is_latest_identity(profile, resolution, stage, display_plan.HD_MULTIRES_REVISION))
            self.assertFalse(current.is_latest_identity(profile, "800x600", stage, revision))
        self.assertFalse(current.is_latest_identity([], "1920x1080", "", ""))
        with patch.object(display_plan, "latest_repair_stage", side_effect=AssertionError("not a current recipe")):
            self.assertFalse(current.is_latest_identity("classic", "1920x1080", "", display_plan.HD_MULTIRES_REVISION))
            self.assertFalse(current.is_latest_identity("classic", "1920x1080", "", []))

    def test_current_bundle_compares_real_stage_and_all_three_artifacts(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source = "tools/hd_multires_current_recipe.py"
            original, image, probe = b"fixture original", b"fixture repaired", "fixture probe\r\n"
            stage = display_plan.latest_repair_stage("framed")
            metadata = dict(profile="framed", resolution="1920x1080", stage=stage, launcher_registered=True,
                recipe_revision=display_plan.MINIMAP_BOUNDS_REVISION, bounded_small_world_integrated=True,
                expanded_battle_installed=False, source_hashes={source: qualification.sha((ROOT / source).read_bytes())})
            refs = {}
            for name, data in dict(base_executable=original, executable=image, metadata=qualification.encode(metadata),
                                   probe=probe.encode()).items():
                path = folder / name
                path.write_bytes(data)
                refs[name] = qualification.reference(path)
            bundle = folder / "bundle.json"
            def save_bundle(schema):
                bundle.write_bytes(qualification.encode(dict(schema=schema, cell_id="framed/1920x1080", artifacts=refs)))
            def run():
                return qualification._authenticate_bundle(bundle, lambda *args, **kwargs: (image, metadata, probe),
                    qualification.sha(original), latest_repair=True)
            save_bundle(qualification.CURRENT_SCHEMA)
            self.assertEqual(run()["identity"]["stage"], stage)
            for name in ("executable", "metadata", "probe"):
                with self.subTest(name=name):
                    target = folder / name
                    old = target.read_bytes()
                    target.write_bytes(b"{}" if name == "metadata" else old + b"bad")
                    refs[name] = qualification.reference(target)
                    save_bundle(qualification.CURRENT_SCHEMA)
                    with self.assertRaises(ValueError):
                        run()
                    target.write_bytes(old)
                    refs[name] = qualification.reference(target)
            save_bundle(qualification.SCHEMA)
            with self.assertRaises(ValueError):
                run()

    def test_public_producer_alias_cannot_select_current_issuer(self):
        from src.patcher import hd_multires_minimap_bounds as bounds
        with patch.object(bounds, "build_candidate", side_effect=AssertionError("public alias called")):
            with self.assertRaises(ValueError):
                current.rebuild(b"unknown original", "1920x1080", profile="framed")


if __name__ == "__main__":
    unittest.main()
