"""Check the caption on entry to an ordinary map, including the queued path."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
from src.patcher import battle_hd_complete_entry_footer as recipe
from src.patcher import complete_center_mission as mission
from src.patcher import partial_tile_clip as clip
import test_complete_center_map_focus as focus


class EntryFooterTests(unittest.TestCase):
    def test_only_empty_request_and_unused_padding(self):
        self.assertEqual(recipe.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(recipe.STAGE, recipe.parent.STAGE.removesuffix("-validation") + "-entryfooter-validation")
        self.assertEqual(recipe.source_hashes().keys() - recipe.parent.source_hashes().keys(),
                         {"src/patcher/battle_hd_complete_entry_footer.py"})
        site, code = recipe.coordinate_edits()
        start, _, body, _ = mission.coordinate_edits()[-1]
        self.assertEqual(site[0], 0x63117D)
        self.assertEqual(site[1], body[site[0]-start:site[0]-start+6])
        for jump, target in ((site[1], 0x6311C3), (site[2], code[0])):
            self.assertEqual(jump, b"\x0f\x84" + struct.pack("<i", target - site[0] - 6))
        self.assertEqual(code[1], bytes(len(code[2])))
        movement, _, previous, _ = recipe.parent.coordinate_edits()[-1]
        self.assertGreaterEqual(code[0], movement + len(previous))
        self.assertLessEqual(code[0] + len(code[1]), mission.LIMIT)
        self.assertEqual(recipe.RESTORE, 0x422AC0)

    def test_authentication(self):
        with patch.object(recipe.parent, "build_candidate") as build, self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown", "1920x1080")
        build.assert_not_called()
        with self.assertRaises(ValueError):
            recipe._install(bytes(2093056))
        with patch.object(recipe, "source_hashes", return_value={}), patch.object(recipe.pe, "_identity"):
            with self.assertRaisesRegex(ValueError, "authenticated walk batch"):
                recipe.issue(b"", b"", {}, "")
        edits = mission.coordinate_edits()
        va, old, new, purpose = edits[-1]
        for pc in (recipe.EMPTY, recipe.RESUME):
            changed = bytearray(new)
            changed[pc-va] ^= 1
            with patch.object(mission, "coordinate_edits", return_value=((va, old, changed, purpose),)):
                with self.assertRaisesRegex(ValueError, "empty mission request"):
                    recipe.coordinate_edits()

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_restore_only_on_matching_surface_and_scene(self):
        for delta in (0, 0x12000000):
            for mode in ("ready", "original", "no_game", "menu", "wrong_screen", "no_primary_table",
                         "no_cache", "wrong_width", "wrong_height", "no_cache_table", "wrong_left",
                         "wrong_top", "wrong_right", "wrong_bottom", "queued", "stale", "later_day"):
                with self.subTest(delta=delta, mode=mode):
                    self.exercise(delta, mode)

    def exercise(self, delta, mode):
        import unicorn as uc

        run = focus.FocusCPU()
        edits = mission.coordinate_edits() + recipe.briefing.coordinate_edits() + recipe.parent.coordinate_edits()
        if mode != "original":
            edits += recipe.coordinate_edits()
        run.machine(delta, edits=edits)
        cpu, game = run.cpu, run.GAME
        pending = mission.STATE + delta
        cache = game + 0x100
        cpu.mem_write(run.STACK, b"sentinel")
        cpu.mem_write(game + mission.MISSION, struct.pack("<i", 1))
        cpu.mem_write(game + mission.DAY, struct.pack("<H", 2 if mode == "later_day" else 1))
        cpu.mem_write(mission.GAME + delta, struct.pack("<I", 0 if mode == "no_game" else game))
        cpu.mem_write(0x5199D8 + delta, struct.pack("<I", 0 if mode == "menu" else 0x40AD40 + delta))
        cpu.mem_write(0x51D4C0 + delta, struct.pack("<HH", 640 if mode == "wrong_screen" else 1920, 1080))
        if mode != "no_primary_table":
            cpu.mem_write(0x51D578 + delta, struct.pack("<I", run.TABLE))
        cpu.mem_write(clip.TOOLTIP_SURFACE_GLOBAL + delta, struct.pack("<I", 0 if mode == "no_cache" else cache))
        cpu.mem_write(cache, struct.pack("<HH", 314 - (mode == "wrong_width"), 14 - (mode == "wrong_height")))
        if mode != "no_cache_table":
            cpu.mem_write(cache + 0xB8, struct.pack("<I", run.TABLE))
        for field, va, value in zip(("left", "top", "right", "bottom"), clip.TOOLTIP_BOUNDS,
                                    (803, 1066, 1116, 1079), strict=True):
            cpu.mem_write(va + delta, struct.pack("<I", value + (mode == "wrong_" + field)))
        for va in (recipe.RESTORE, mission.PROMPT):
            cpu.mem_write(va + delta, bytes.fromhex("31c0 31db 31c9 31d2 31f6 31ff 31ed c3"))
        calls = []

        def observe(cpu, pc, size, state):
            if pc - delta in (recipe.CODE, recipe.RESTORE, mission.PROMPT):
                calls.append((pc - delta, bytes(cpu.mem_read(pending, 8))))

        cpu.hook_add(uc.UC_HOOK_CODE, observe)

        def execute(start, end):
            before, after = run.start(start, end, 0xDEAD, 0xCAFE, count=200)
            self.assertEqual(before, after)
            self.assertEqual(cpu.mem_read(run.STACK, 8), b"sentinel")

        if mode in ("queued", "stale"):
            execute(mission.REQUEST, mission.REQUEST + 5)
            self.assertEqual(cpu.mem_read(pending, 8), struct.pack("<II", game, 1))
            if mode == "stale":
                cpu.mem_write(game + mission.MISSION, struct.pack("<i", 7))
        self.assertEqual(calls, [])
        execute(mission.READY, mission.RESUME)
        self.assertEqual(cpu.mem_read(pending, 8), bytes(8))
        expected = [] if mode in ("original", "queued", "stale") else [recipe.CODE]
        if mode in ("ready", "later_day", "queued"):
            expected.append(recipe.RESTORE)
        if mode == "queued":
            expected.append(mission.PROMPT)
        self.assertEqual(calls, [(va, bytes(8)) for va in expected])


if __name__ == "__main__":
    unittest.main()
