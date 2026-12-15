"""Run player movement through both guarded poll sites and the inherited map presenter."""

from importlib.util import find_spec
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import test_complete_center_ai_present as prior
from src.patcher import battle_hd_complete_walk_batch as recipe
from src.patcher import complete_center_map_batch as player


class WalkRecipeTests(unittest.TestCase):
    def test_scoped_edits(self):
        self.assertEqual(recipe.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(recipe.STAGE, recipe.parent.STAGE.removesuffix("-validation") + "-walkbatch-validation")
        self.assertEqual(recipe.CALLS, (0x410DF5, 0x410C96))
        self.assertIn("src/patcher/battle_hd_complete_walk_batch.py", recipe.source_hashes())
        step, delay, guard, check = recipe.coordinate_edits()
        for address, old, new, purpose in (step, delay):
            self.assertEqual(old, struct.pack("<Bi", 0xE8, 0x40ADF0 - address - 5))
            self.assertEqual(new, struct.pack("<Bi", 0xE8, player.CODE - address - 5))
            self.assertTrue(purpose)
        start, _, body, _ = player.coordinate_edits()[-1]
        self.assertEqual(guard[1], body[guard[0]-start:guard[0]-start+6])
        self.assertEqual(guard[1][:2], b"\x0f\x85")
        self.assertEqual(guard[1][:2], guard[2][:2])
        self.assertEqual(check[1], bytes(len(check[2])))
        base, _, caption, _ = recipe.parent.coordinate_edits()[-1]
        self.assertGreaterEqual(check[0], base + len(caption))
        self.assertLessEqual(check[0]+len(check[2]), prior.ai.CODE)

    def test_requires_known_base_and_predecessor(self):
        with patch.object(recipe.parent, "build_candidate") as build, self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown", "1920x1080")
        build.assert_not_called()
        with self.assertRaises(ValueError):
            recipe._install(bytes(2093056))
        with patch.object(recipe, "source_hashes", return_value={}), patch.object(recipe.pe, "_identity"):
            with self.assertRaisesRegex(ValueError, "authenticated briefing footer"):
                recipe.issue(b"", b"", {}, "")


@unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
class MovementTests(prior.BatchTests):
    def exercise(self, *args, **kwargs):
        return super().exercise(*args, extra=(*player.coordinate_edits(), *recipe.coordinate_edits()), **kwargs)

    def move(self, site, mode="normal", **kwargs):
        return self.exercise(mode, player_loop=True, player_site=site, **kwargs)

    def test_player_and_both_delays_publish_once(self):
        for delta in (0, 0x12000000):
            for site in (player.CALL, *recipe.CALLS):
                with self.subTest(delta=delta, site=site):
                    self.assertEqual(self.move(site, delta=delta), [("present", prior.UNION)])
                    self.assertEqual(self.move(site, "army", delta=delta), [("present", prior.UNION)])
                    self.assertEqual(self.move(site, delta=delta, tiles=()), [])
                    self.assertEqual(self.move(site, "nested", delta=delta),
                                     [("present", prior.TILES[0]), ("present", prior.UNION)])

    def test_only_exact_player_contexts_collect(self):
        for site in recipe.CALLS:
            for mode in ("active", "computer", "foreign_view", "custom", "render_hook",
                         "suppressed", "invalid_army", "other_pc"):
                with self.subTest(site=site, mode=mode):
                    self.assertEqual(self.move(site, mode), [("present", t) for t in prior.TILES])

    def test_never_present_a_previous_scene(self):
        for site in recipe.CALLS:
            for mode in ("change_player", "change_game", "change_surface", "change_pixels",
                         "change_x", "change_y", "change_guard", "change_army", "change_selected",
                         "change_minimap", "change_controller", "change_owner"):
                with self.subTest(site=site, mode=mode):
                    self.assertEqual(self.move(site, mode), [])
            for shown in (0, 1):
                self.assertEqual(self.move(site, "retry", shown=shown),
                                 [("present", prior.UNION), ("copy", prior.UNION)] + ["show"] * shown)
            self.assertEqual(self.move(site, "invalid_retry"), [("present", prior.UNION)])


if __name__ == "__main__":
    unittest.main()
