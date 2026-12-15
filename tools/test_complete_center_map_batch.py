"""Exercise player animation and the inherited AI presenter on synthetic x86."""

from importlib.util import find_spec
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import test_complete_center_ai_present as prior
from src.patcher import battle_hd_complete_map_batch as recipe
from src.patcher import complete_center_map_batch as player


class MapBatchRecipeTests(unittest.TestCase):
    def test_scoped_stage_and_preimages(self):
        self.assertEqual(recipe.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(recipe.STAGE, recipe.parent.STAGE.removesuffix("-validation") + "-mapbatch-validation")
        self.assertEqual(recipe.REVISION, "complete_hd_tactical_map_batch_1080_v1")
        self.assertIn("src/patcher/complete_center_map_batch.py", recipe.source_hashes())
        with patch.object(recipe.parent, "build_candidate") as build, self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown", "1920x1080")
        build.assert_not_called()
        with self.assertRaises(ValueError):
            recipe._install(bytes(2093056))
        call, scene, pad = recipe.coordinate_edits()
        self.assertEqual((call[0], call[1].hex()), (0x40B0DB, "e810fdffff"))
        start, _, old_code, _ = prior.ai.coordinate_edits()[-1]
        self.assertEqual(scene[0], 0x631601)
        self.assertEqual(scene[1], old_code[scene[0]-start:scene[0]-start+5])
        self.assertEqual(pad[1], bytes(len(pad[2])))
        self.assertGreaterEqual(pad[0], start + len(old_code))
        self.assertLessEqual(pad[0] + len(pad[1]), 0x631800)
        for va, old, new, purpose in (call, scene, pad):
            self.assertTrue(purpose)
            self.assertEqual(len(old), len(new))
            self.assertNotEqual(old, new)


@unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
class PlayerAndAI(prior.BatchTests):
    # Also run the original AI tests with the player hook installed.
    def exercise(self, *args, **kwargs):
        return super().exercise(*args, extra=player.coordinate_edits(), **kwargs)

    def play(self, *args, **kwargs):
        return self.exercise(*args, player_loop=True, **kwargs)

    def test_player_batches_and_restores_native_result(self):
        for delta in (0, 0x12000000):
            self.assertEqual(self.play(delta=delta), [("present", prior.UNION)])
            self.assertEqual(self.play("army", delta=delta), [("present", prior.UNION)])
            self.assertEqual(self.play(delta=delta, tiles=()), [])
            self.assertEqual(self.play("nested", delta=delta),
                             [("present", prior.TILES[0]), ("present", prior.UNION)])

    def test_player_guard_preserves_immediate_drawing(self):
        for mode in ("foreign_view", "active", "computer", "render_hook", "suppressed",
                     "custom", "invalid_army", "other_pc"):
            with self.subTest(mode=mode):
                self.assertEqual(self.play(mode), [("present", tile) for tile in prior.TILES])

    def test_changes_invalidate_old_tiles(self):
        for mode in ("change_player", "change_game", "change_surface", "change_pixels",
                     "change_x", "change_y", "change_guard", "change_army", "change_selected",
                     "change_minimap", "change_controller", "change_owner"):
            with self.subTest(mode=mode):
                self.assertEqual(self.play(mode), [])

    def test_player_flush_retries_only_the_same_scene(self):
        for shown in (0, 1):
            self.assertEqual(self.play("retry", shown=shown),
                             [("present", prior.UNION), ("copy", prior.UNION)] + ["show"] * shown)
        self.assertEqual(self.play("invalid_retry"), [("present", prior.UNION)])


if __name__ == "__main__":
    unittest.main()
