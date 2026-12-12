"""Source checks for the explicit Complete HD tactical release candidate and its bundle boundary.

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


COMPLETE_1080 = ("completehd", "1920x1080")


def selection():
    return display_plan.battle_stage(*COMPLETE_1080), display_plan.BATTLE_RECIPES[COMPLETE_1080][1]


class BattleIdentityTests(unittest.TestCase):
    def test_only_the_complete_hd_1080_cell_with_its_exact_stage_and_revision(self):
        stage, revision = selection()
        self.assertTrue(battle.is_battle_identity(*COMPLETE_1080, stage, revision))
        self.assertFalse(battle.is_battle_identity(*COMPLETE_1080, display_plan.multires_stage("completehd"), revision))
        self.assertFalse(battle.is_battle_identity(*COMPLETE_1080, stage, display_plan.HD_MULTIRES_REVISION))
        self.assertFalse(battle.is_battle_identity("completehd", "2560x1440", stage, revision))
        # Every other launcher tactical option is a selection, not an admitted release identity.
        for profile, resolution in display_plan.BATTLE_RECIPES:
            if (profile, resolution) == COMPLETE_1080:
                continue
            with self.subTest(cell=f"{profile}/{resolution}"):
                recipe = display_plan.BATTLE_RECIPES[(profile, resolution)]
                self.assertFalse(battle.is_battle_identity(profile, resolution,
                                                           display_plan.battle_stage(profile, resolution), recipe[1]))
        for bad in ([], None, 1):
            self.assertFalse(battle.is_battle_identity(bad, "1920x1080", stage, revision))
            self.assertFalse(battle.is_battle_identity("completehd", bad, stage, revision))
            self.assertFalse(battle.is_battle_identity("completehd", "1920x1080", bad, revision))
            self.assertFalse(battle.is_battle_identity("completehd", "1920x1080", stage, bad))

    def test_the_selected_revision_names_exactly_one_constructor(self):
        _, revision = selection()
        name = battle.constructor(revision)
        module = __import__(f"src.patcher.{name}", fromlist=["REVISION"])
        self.assertEqual(module.REVISION, revision)
        self.assertEqual(module.STAGE, display_plan.battle_stage(*COMPLETE_1080))
        for unknown in ("complete_hd_tactical_unknown_1080_v1", display_plan.BATTLE_FRAMED_1080_REVISION):
            with self.assertRaisesRegex(ValueError, "no unique constructor"):
                battle.constructor(unknown)

    def test_a_duplicate_revision_literal_is_ambiguous(self):
        _, revision = selection()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            patcher = root / "src" / "patcher"
            patcher.mkdir(parents=True)
            for stem in ("battle_hd_complete_one", "battle_hd_complete_two"):
                (patcher / f"{stem}.py").write_text(f'REVISION = "{revision}"\n', encoding="ascii")
            # A REVISION inside a function never counts.
            (patcher / "battle_hd_complete_nested.py").write_text(f'def f():\n    REVISION = "{revision}"\n',
                                                                  encoding="ascii")
            with patch.object(battle, "ROOT", root):
                with self.assertRaisesRegex(ValueError, "no unique constructor"):
                    battle.constructor(revision)
                (patcher / "battle_hd_complete_two.py").unlink()
                self.assertEqual(battle.constructor(revision), "battle_hd_complete_one")

    def test_rebuild_rejects_unadmitted_cells_before_building(self):
        for profile, resolution in (("framed", "1920x1080"), ("framed", "1280x720"), ("completehd", "2560x1440"),
                                    ([], "1920x1080")):
            with self.subTest(cell=(profile, resolution)):
                with self.assertRaisesRegex(ValueError, "unregistered expanded-battle release recipe"):
                    battle.rebuild(b"unused", resolution, profile=profile)

    def test_public_constructor_alias_cannot_select_the_release_build(self):
        _, revision = selection()
        module = __import__(f"src.patcher.{battle.constructor(revision)}", fromlist=["build_candidate"])
        with patch.object(module, "build_candidate", side_effect=AssertionError("public alias called")):
            with self.assertRaises(ValueError):
                battle.rebuild(b"unknown original", "1920x1080", profile="completehd")

    @unittest.skipUnless(os.environ.get("CLASH_HD_BATTLE_1080_ORIGINAL"), "set CLASH_HD_BATTLE_1080_ORIGINAL to an original")
    def test_original_backed_rebuild_keeps_the_pinned_candidate_and_canonical_probe(self):
        original = Path(os.environ["CLASH_HD_BATTLE_1080_ORIGINAL"]).read_bytes()
        stage, revision = selection()
        name = battle.constructor(revision)
        module = __import__(f"src.patcher.{name}", fromlist=["CANDIDATE_SHA256", "PROBE_SHA256"])
        image, metadata, probe = battle.rebuild(original, "1920x1080", profile="completehd")
        candidate = hashlib.sha256(image).hexdigest()
        self.assertEqual(candidate, module.CANDIDATE_SHA256)
        contract = metadata["probe_contract"]
        self.assertEqual(contract["acceptance_marker"],
                         f"HDMULTI_LOADED_BYTES_OK profile=completehd resolution=1920x1080 stage={stage} "
                         f"candidate_sha256={candidate} revision={revision}")
        self.assertEqual(probe.count(contract["acceptance_marker"]), 1)
        self.assertGreater(contract["required_chunks"], 0)
        self.assertEqual(metadata["probe_sha256"], hashlib.sha256(probe.encode("ascii")).hexdigest())
        self.assertEqual(metadata["probe_sha256"], module.PROBE_SHA256)
        self.assertIs(metadata["expanded_battle_installed"], True)
        self.assertIs(metadata["launcher_registered"], True)
        for source in (battle.SOURCE, f"src/patcher/{name}.py"):
            self.assertEqual(metadata["source_hashes"][source], hashlib.sha256((ROOT / source).read_bytes()).hexdigest())


class BattleBundleTests(unittest.TestCase):
    def test_battle_bundle_compares_real_stage_and_all_three_artifacts(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source = battle.SOURCE
            original, image, probe = b"fixture original", b"fixture tactical", "fixture canonical probe\r\n"
            stage, revision = selection()
            metadata = dict(profile="completehd", resolution="1920x1080", stage=stage, launcher_registered=True,
                recipe_revision=revision, bounded_small_world_integrated=True,
                expanded_battle_installed=True, source_hashes={source: qualification.sha((ROOT / source).read_bytes())})
            refs = {}
            for name, data in dict(base_executable=original, executable=image, metadata=qualification.encode(metadata),
                                   probe=probe.encode()).items():
                path = folder / name
                path.write_bytes(data)
                refs[name] = qualification.reference(path)
            bundle = folder / "bundle.json"

            def save_bundle(schema, cell="completehd/1920x1080"):
                bundle.write_bytes(qualification.encode(dict(schema=schema, cell_id=cell, artifacts=refs)))

            def run(**kwargs):
                return qualification._authenticate_bundle(bundle, lambda *args, **kw: (image, metadata, probe),
                                                          qualification.sha(original), **kwargs)

            save_bundle(qualification.BATTLE_SCHEMA)
            context = run(battle=True)
            self.assertEqual(context["identity"]["stage"], stage)
            self.assertEqual(context["identity"]["recipe_revision"], revision)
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
            qualification.prepare_bundle(Path("C:/Clash/clash95.exe"), Path("C:/ClashTests/unused"),
                                         "completehd/1920x1080", latest_repair=True, battle=True)


if __name__ == "__main__":
    unittest.main()
