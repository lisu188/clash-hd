"""Verify battle option isolation, native-input composition and expected ancestry."""
from pathlib import Path
from contextlib import redirect_stderr
from io import StringIO
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"src/launcher")]
import run
from src.patcher import battle_hd_edge_input as battle
from src.patcher import battle_hd_edge_controls as edge
from src.patcher import battle_hd_framed as framed_battle


class BattleSelection(unittest.TestCase):
    def test_selected_stage_and_isolated_directory(self):
        args = run.parse_args(["--battle-hd","--dry-run"])
        plan = run.build_plan(args)
        self.assertEqual((plan.renderer, plan.resolution, plan.stage), ("classic","1280x720",battle.STAGE))
        self.assertEqual(plan.candidate_dir.relative_to(plan.candidates_root).parts,
                         ("battle", battle.REVISION, "1280x720"))
        default = run.build_plan(run.parse_args(["--dry-run","--resolution","1280x720"]))
        self.assertNotEqual(default.stage, plan.stage)
        self.assertNotEqual(default.candidate_dir, plan.candidate_dir)
        framed = run.build_plan(run.parse_args(["--battle-hd", "--profile", "framed", "--dry-run"]))
        self.assertEqual((framed.renderer, framed.resolution, framed.stage), ("framed", "1280x720", framed_battle.STAGE))
        self.assertEqual(framed.candidate_dir.relative_to(framed.candidates_root).parts,
                         ("battle", framed_battle.REVISION, "1280x720"))
        self.assertTrue(run.core.display_for_plan(framed).bounded_world_renderer)
        self.assertNotEqual(framed.candidate_dir, plan.candidate_dir)
        hd = run.build_plan(run.parse_args(["--battle-hd", "--profile", "framed", "--resolution", "1920x1080", "--dry-run"]))
        self.assertEqual(hd.candidate_dir.relative_to(hd.candidates_root).parts,
                         ("battle", "expanded_battle_framed_1080_v1", "1920x1080"))
        self.assertNotEqual(hd.stage, framed.stage)
        self.assertTrue(run.core.display_for_plan(hd).bounded_world_renderer)
        complete = run.build_plan(run.parse_args(["--battle-hd", "--profile", "completehd", "--dry-run"]))
        from src.patcher import battle_hd_complete_facilities_list as facilities, battle_hd_complete_v2
        self.assertEqual((complete.renderer, complete.resolution, complete.stage),
                         ("completehd", "1920x1080", facilities.STAGE))
        self.assertEqual(complete.candidate_dir.relative_to(complete.candidates_root).parts,
                         ("battle", facilities.REVISION, "1920x1080"))
        legacy = run.build_plan(run.parse_args(["--stage", battle_hd_complete_v2.STAGE,
            "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
        self.assertEqual(legacy.candidate_dir.relative_to(legacy.candidates_root).parts,
                         ("battle", battle_hd_complete_v2.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(legacy).recipe_revision, battle_hd_complete_v2.REVISION)
        self.assertTrue(run.core.display_for_plan(complete).bounded_world_renderer)
        for invalid in (["--resolution","1920x1080"], ["--profile","completehd","--resolution","1280x720"],
                        ["--profile","modalwidgets"], ["--hd-repairs"]):
            with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
                run.parse_args(["--battle-hd", *invalid])

    @unittest.skipUnless(Path("C:/Clash/clash95.exe").is_file(), "local supported game required")
    def test_exact_input_and_unaffected_battle_code(self):
        original = Path("C:/Clash/clash95.exe").read_bytes()
        frozen, _, _ = edge.build_candidate(original)
        new, metadata, probe = battle.build_candidate(original,"1280x720")
        restored = bytearray(new)
        for e in edge.PREDECESSOR_RESTORATIONS:
            self.assertEqual(new[e.offset:e.offset+len(e.old)], e.old)
            self.assertEqual(frozen[e.offset:e.offset+len(e.new)], e.new)
            restored[e.offset:e.offset+len(e.old)] = e.new
        self.assertEqual(restored, frozen)
        self.assertEqual(metadata["candidate_sha256"], "d4c95f68f21396f4b818d3e8f077944a6715c424b870e04b6a1810b00c03af98")
        self.assertIn(battle.STAGE, probe)
        self.assertNotIn("stage="+edge.STAGE+" ", probe)


if __name__ == "__main__":
    unittest.main()
