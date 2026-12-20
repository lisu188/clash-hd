"""Exercise the queued briefing with and without a ready map caption."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_briefing_footer as recipe
from src.patcher import complete_center_mission as mission
from src.patcher import partial_tile_clip as clip
import test_complete_center_map_focus as focus


class BriefingFooterTests(unittest.TestCase):
    def test_only_delayed_prompt_and_free_padding(self):
        self.assertEqual(recipe.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(recipe.STAGE, recipe.parent.STAGE.removesuffix("-validation") + "-briefingfooter-validation")
        self.assertIn("src/patcher/battle_hd_complete_briefing_footer.py", recipe.source_hashes())
        site, code = recipe.coordinate_edits()
        start, _, body, _ = mission.coordinate_edits()[-1]
        self.assertEqual(site[0], 0x6311BE)
        self.assertEqual(site[1], body[site[0]-start:site[0]-start+5])
        self.assertEqual(site[1], b"\xe8" + struct.pack("<i", mission.PROMPT - site[0] - 5))
        self.assertEqual(code[1], bytes(len(code[2])))
        self.assertGreaterEqual(code[0], start + len(body))
        self.assertLessEqual(code[0] + len(code[1]), mission.LIMIT)
        self.assertEqual(recipe.RESTORE, 0x422AC0)

    def test_authentication(self):
        with patch.object(recipe.parent, "build_candidate") as build, self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown", "1920x1080")
        build.assert_not_called()
        with self.assertRaises(ValueError):
            recipe._install(bytes(2093056))
        with patch.object(recipe, "source_hashes", return_value={}), patch.object(recipe.pe, "_identity"):
            with self.assertRaisesRegex(ValueError, "authenticated menu backing"):
                recipe.issue(b"", b"", {}, "")

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_restore_precedes_only_the_matching_briefing(self):
        for delta in (0, 0x12000000):
            for mode in ("ready", "original", "unallocated", "missing", "changed", "later", "no_request",
                         "wrong_left", "wrong_top", "wrong_right", "wrong_bottom"):
                with self.subTest(delta=delta, mode=mode):
                    self.exercise(delta, mode)

    def exercise(self, delta, mode):
        import unicorn as uc

        run = focus.FocusCPU()
        edits = mission.coordinate_edits()
        if mode != "original":
            edits += recipe.coordinate_edits()
        run.machine(delta, edits=edits)
        cpu, game = run.cpu, run.GAME
        pending = mission.STATE + delta
        cpu.mem_write(game + mission.MISSION, struct.pack("<i", 1))
        cpu.mem_write(game + mission.DAY, struct.pack("<H", 1))
        cpu.mem_write(mission.GAME + delta, struct.pack("<I", game))
        cpu.mem_write(run.STACK, b"sentinel")
        cache = 0 if mode == "unallocated" else game + 0x100
        cpu.mem_write(clip.TOOLTIP_SURFACE_GLOBAL + delta, struct.pack("<I", cache))
        for field, va, value in zip(("left", "top", "right", "bottom"), clip.TOOLTIP_BOUNDS,
                                    (803, 1066, 1116, 1079), strict=True):
            cpu.mem_write(va + delta, struct.pack("<I", value + (mode == "wrong_" + field)))

        # Clobber registers and arithmetic flags as an adversarial native call.
        for va in (recipe.RESTORE, mission.PROMPT):
            cpu.mem_write(va + delta, bytes.fromhex("31c0 31db 31c9 31d2 31f6 31ff 31ed c3"))
        calls = []
        entry = []

        def observe(cpu, pc, size, state):
            if pc in (recipe.DELIVER + delta, mission.PROMPT + delta):
                entry.append(tuple(cpu.reg_read(reg) for reg in run.regs))
            if pc in (recipe.RESTORE + delta, mission.PROMPT + delta):
                calls.append((pc - delta, bytes(cpu.mem_read(pending, 8))))

        cpu.hook_add(uc.UC_HOOK_CODE, observe)

        def execute(start, end):
            before, after = run.start(start, end, 1, 0xDEAD, count=200)
            self.assertEqual(before, after)
            self.assertEqual(cpu.mem_read(run.STACK, 8), b"sentinel")

        if mode != "no_request":
            execute(mission.REQUEST, mission.REQUEST + 5)
        self.assertEqual(calls, [])
        if mode == "changed":
            cpu.mem_write(game + mission.MISSION, struct.pack("<i", 7))
        if mode == "later":
            cpu.mem_write(game + mission.DAY, struct.pack("<H", 2))
        if mode == "missing":
            cpu.mem_write(mission.GAME + delta, bytes(4))
        for _ in range(2):
            execute(mission.READY, mission.RESUME)
            self.assertEqual(cpu.mem_read(pending, 8), bytes(8))

        expected = [recipe.RESTORE] if mode == "ready" else []
        if mode not in ("missing", "changed", "later", "no_request"):
            expected.append(mission.PROMPT)
            self.assertEqual(len(entry), 2)
            before, after = entry
            self.assertEqual(after, (*before[:7], before[7] - 4, before[8]))
        self.assertEqual(calls, [(va, bytes(8)) for va in expected])


if __name__ == "__main__":
    unittest.main()
