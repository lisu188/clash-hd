"""Source checks for explicit tactical-battle release candidates and their bundle boundary.

The optional original-backed check runs only when CLASH_HD_BATTLE_1080_ORIGINAL names a local
original executable; it rebuilds in memory and writes nothing.
"""
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import hd_multires_battle_recipe as battle
import hd_multires_qualification as qualification
from src import display_plan


FRAMED_1080 = ("framed", "1920x1080")


class BattleIdentityTests(unittest.TestCase):
    def test_only_admitted_battle_cells_with_their_exact_stage_and_revision(self):
        stage = display_plan.battle_stage(*FRAMED_1080)
        revision = display_plan.BATTLE_FRAMED_1080_REVISION
        self.assertTrue(battle.is_battle_identity(*FRAMED_1080, stage, revision))
        self.assertFalse(battle.is_battle_identity(*FRAMED_1080, display_plan.multires_stage("framed"), revision))
        self.assertFalse(battle.is_battle_identity(*FRAMED_1080, stage, display_plan.HD_MULTIRES_REVISION))
        self.assertFalse(battle.is_battle_identity("completehd", "1920x1080", stage, revision))
        self.assertFalse(battle.is_battle_identity("framed", "2560x1440", stage, revision))
        # The launcher's 1280x720 tactical options are selections, not admitted release identities.
        for profile, resolution in (("classic", "1280x720"), ("framed", "1280x720")):
            recipe = display_plan.BATTLE_RECIPES[(profile, resolution)]
            self.assertFalse(battle.is_battle_identity(profile, resolution,
                                                       display_plan.battle_stage(profile, resolution), recipe[1]))
        for bad in ([], None, 1):
            self.assertFalse(battle.is_battle_identity(bad, "1920x1080", stage, revision))
            self.assertFalse(battle.is_battle_identity("framed", bad, stage, revision))
            self.assertFalse(battle.is_battle_identity("framed", "1920x1080", stage, bad))

    def test_rebuild_rejects_unadmitted_cells_before_building(self):
        for profile, resolution in (("framed", "1280x720"), ("completehd", "2560x1440"), ([], "1920x1080")):
            with self.assertRaisesRegex(ValueError, "unregistered expanded-battle release recipe"):
                battle.rebuild(b"unused", resolution, profile=profile)

    def test_public_constructor_alias_cannot_select_the_release_build(self):
        from src.patcher import battle_hd_1080
        with patch.object(battle_hd_1080, "build_candidate", side_effect=AssertionError("public alias called")):
            with self.assertRaises(ValueError):
                battle.rebuild(b"unknown original", "1920x1080", profile="framed")

    @unittest.skipUnless(os.environ.get("CLASH_HD_BATTLE_1080_ORIGINAL"), "set CLASH_HD_BATTLE_1080_ORIGINAL to an original")
    def test_original_backed_rebuild_keeps_the_pinned_candidate_and_issues_the_canonical_probe(self):
        original = Path(os.environ["CLASH_HD_BATTLE_1080_ORIGINAL"]).read_bytes()
        image, metadata, probe = battle.rebuild(original, "1920x1080", profile="framed")
        from src.patcher import battle_hd_1080
        self.assertEqual(hashlib.sha256(image).hexdigest(), battle_hd_1080.CANDIDATE_SHA256)
        contract = metadata["probe_contract"]
        self.assertTrue(contract["acceptance_marker"].startswith("HDMULTI_LOADED_BYTES_OK profile=framed resolution=1920x1080 "))
        self.assertTrue(contract["acceptance_marker"].endswith(" revision=" + display_plan.BATTLE_FRAMED_1080_REVISION))
        self.assertEqual(probe.count(contract["acceptance_marker"]), 1)
        self.assertGreater(contract["required_chunks"], 0)
        self.assertEqual(metadata["probe_sha256"], hashlib.sha256(probe.encode("ascii")).hexdigest())
        self.assertNotEqual(metadata["constructor_probe_sha256"], metadata["probe_sha256"])
        self.assertIs(metadata["expanded_battle_installed"], True)
        self.assertIs(metadata["launcher_registered"], True)
        for source in (battle.SOURCE, battle.PROBE_SOURCE, "src/patcher/battle_hd_1080.py"):
            self.assertEqual(metadata["source_hashes"][source], hashlib.sha256((ROOT / source).read_bytes()).hexdigest())


class BattleBundleTests(unittest.TestCase):
    def test_battle_bundle_compares_real_stage_and_all_three_artifacts(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source = battle.SOURCE
            original, image, probe = b"fixture original", b"fixture tactical", "fixture canonical probe\r\n"
            stage = display_plan.battle_stage(*FRAMED_1080)
            metadata = dict(profile="framed", resolution="1920x1080", stage=stage, launcher_registered=True,
                recipe_revision=display_plan.BATTLE_FRAMED_1080_REVISION, bounded_small_world_integrated=True,
                expanded_battle_installed=True, source_hashes={source: qualification.sha((ROOT / source).read_bytes())})
            refs = {}
            for name, data in dict(base_executable=original, executable=image, metadata=qualification.encode(metadata),
                                   probe=probe.encode()).items():
                path = folder / name
                path.write_bytes(data)
                refs[name] = qualification.reference(path)
            bundle = folder / "bundle.json"

            def save_bundle(schema, cell="framed/1920x1080"):
                bundle.write_bytes(qualification.encode(dict(schema=schema, cell_id=cell, artifacts=refs)))

            def run(**kwargs):
                return qualification._authenticate_bundle(bundle, lambda *args, **kw: (image, metadata, probe),
                                                          qualification.sha(original), **kwargs)

            save_bundle(qualification.BATTLE_SCHEMA)
            context = run(battle=True)
            self.assertEqual(context["identity"]["stage"], stage)
            self.assertEqual(context["identity"]["recipe_revision"], display_plan.BATTLE_FRAMED_1080_REVISION)
            self.assertIs(context["expanded_battle_installed"], True)
            for name in ("executable", "metadata", "probe"):
                with self.subTest(name=name):
                    target = folder / name
                    old = target.read_bytes()
                    target.write_bytes(b"{}" if name == "metadata" else old + b"bad")
                    refs[name] = qualification.reference(target)
                    save_bundle(qualification.BATTLE_SCHEMA)
                    with self.assertRaises(ValueError):
                        run(battle=True)
                    target.write_bytes(old)
                    refs[name] = qualification.reference(target)
            # A battle bundle is never accepted under another schema, and vice versa.
            for schema in (qualification.SCHEMA, qualification.CURRENT_SCHEMA):
                save_bundle(schema)
                with self.assertRaises(ValueError):
                    run(battle=True)
            save_bundle(qualification.BATTLE_SCHEMA)
            with self.assertRaises(ValueError):
                run()
            with self.assertRaisesRegex(ValueError, "either the latest map repair or a tactical-battle stage"):
                run(battle=True, latest_repair=True)
            # A cell without an admitted tactical recipe has no battle bundle.
            save_bundle(qualification.BATTLE_SCHEMA, cell="completehd/2560x1440")
            with self.assertRaisesRegex(ValueError, "no admitted tactical-battle release recipe"):
                run(battle=True)

    def test_prepare_refuses_conflicting_or_unadmitted_battle_selections(self):
        with self.assertRaisesRegex(ValueError, "either the latest map repair or a tactical-battle stage"):
            qualification.prepare_bundle(Path("C:/Clash/clash95.exe"), Path("C:/ClashTests/unused"), "framed/1920x1080",
                                         latest_repair=True, battle=True)


if __name__ == "__main__":
    unittest.main()
