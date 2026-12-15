"""Exercise minimap hover invalidation at two image bases without game files."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import test_complete_center_map_focus as prior
from src.patcher import battle_hd_complete_map_caption as recipe
from src.patcher import complete_center_map_batch as batch
from src.patcher import complete_center_map_focus as focus


class CaptionTests(unittest.TestCase):
    def test_scoped_stage_and_padding(self):
        self.assertEqual(recipe.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(recipe.STAGE, recipe.parent.STAGE.removesuffix("-validation") + "-mapcaption-validation")
        self.assertEqual(recipe.REVISION, "complete_hd_tactical_map_caption_1080_v1")
        self.assertIn("src/patcher/battle_hd_complete_map_caption.py", recipe.source_hashes())
        site, body, *_ = recipe.coordinate_edits()
        self.assertEqual((site[0], site[1].hex()), (0x40DCE7, "b801000000"))
        self.assertEqual(body[1], bytes(len(body[2])))
        self.assertGreaterEqual(body[0], max(va + len(old) for va, old, _, _ in batch.coordinate_edits()))
        self.assertLessEqual(body[0] + len(body[1]), focus.CODE)
        for _, old, new, purpose in (site, body):
            self.assertTrue(purpose)
            self.assertEqual(len(old), len(new))
            self.assertNotEqual(old, new)

    def test_authentication(self):
        with patch.object(recipe.parent, "build_candidate") as build, self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown", "1920x1080")
        build.assert_not_called()
        with self.assertRaises(ValueError):
            recipe._install(bytes(2093056))
        with patch.object(recipe, "source_hashes", return_value={}), patch.object(recipe.pe, "_identity"):
            with self.assertRaisesRegex(ValueError, "authenticated map animation"):
                recipe.issue(b"", b"", {}, "")

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_camera_changes_expire_only_hover_x(self):
        # Start at the inherited coordinate adapter. Stop at the native redraw
        # CALL or epilogue to verify its input registers and original stack.
        cases = (
            (100, 100, 65, 32, (35, 68), (51, 24)),
            (100, 100, 49, 76, (51, 24), (35, 68)),
            (100, 100, 65, 32, (51, 23), (51, 24)),
            (50, 50, 49, 49, (20, 34), (21, 34)),
            (50, 50, 49, 49, (21, 34), (21, 34)),
            (12, 9, 0, 0, (0, 0), (0, 0)),
            (100, 100, -1, 45, (21, 34), (21, 34)),
            (100, 100, 99, 100, (21, 34), (21, 34)),
            (101, 100, 0, 0, (21, 34), (21, 34)),
        )
        for delta in (0, 0x12000000):
            run = prior.FocusCPU()
            run.machine(delta, edits=focus.coordinate_edits() + recipe.coordinate_edits())
            for width, height, x, y, before, expected in cases:
                with self.subTest(delta=delta, before=before, target=(x, y)):
                    def region(origin):
                        return struct.pack("<6i", -888, width, height, *origin, -999)

                    def caption(last_x):
                        return struct.pack("<4i", 31415, last_x, 575, 1)

                    run.cpu.mem_write(run.GAME + 0x222DC, region(before))
                    run.cpu.mem_write(delta + 0x5202A4, caption(1092))
                    run.cpu.mem_write(run.STACK, b"sentinel")
                    moved = before != expected
                    regs, after = run.start(focus.MINIMAP, 0x40DCEC if moved else focus.DONE, y, x)
                    self.assertEqual(after, (1, *regs[1:]) if moved else regs)
                    self.assertEqual(run.cpu.mem_read(run.STACK, 8), b"sentinel")
                    self.assertEqual(run.cpu.mem_read(run.GAME + 0x222DC, 24), region(expected))
                    self.assertEqual(run.cpu.mem_read(delta + 0x5202A4, 16), caption(-1 if moved else 1092))


class MissionTests(unittest.TestCase):
    def test_only_request_and_first_paint_join_change(self):
        from src.patcher import complete_center_ai_present as ai
        from src.patcher import complete_center_cursor_restore as cursor
        from src.patcher import complete_center_mission as mission

        request, ready, body = mission.coordinate_edits()
        self.assertEqual((request[0], request[1].hex()), (0x40B817, "e8f4bd0300"))
        self.assertEqual((ready[0], ready[1].hex()), (0x563F63, "e92c79eaff"))
        self.assertEqual(body[1], bytes(len(body[2])))
        self.assertGreaterEqual(body[0], max(va + len(old) for va, old, _, _ in cursor.coordinate_edits()))
        self.assertLessEqual(body[0] + len(body[1]), ai.CODE)
        self.assertEqual(mission.STATE, ai.STATE + ai.STATE_SIZE)
        self.assertEqual(mission.SIZE, 8)
        self.assertEqual(recipe.coordinate_edits()[2:], (request, ready, body))

    def test_requires_distinct_writable_zeroed_words(self):
        from types import SimpleNamespace
        from src.patcher import complete_center_mission as mission

        base = 0x400000
        rva = mission.STATE - base
        region = SimpleNamespace(name=b".hdstate", rva=rva-64, virtual_size=256, characteristics=0xC0000040)
        view = SimpleNamespace(image_base=base, file_offset=lambda address, length: 64, sections=[region])

        def check(image, reloc):
            return mission.verify_scratch(recipe.pe, view, image, reloc)

        self.assertEqual(check(bytes(256), (rva-4, rva+8)), 64)
        for reloc in (rva-3, rva, rva+7):
            with self.assertRaises(ValueError):
                check(bytes(256), (reloc,))
        with self.assertRaises(ValueError):
            check(bytes(71) + b"\1", ())
        region.characteristics = 0x60000020
        with self.assertRaises(ValueError):
            check(bytes(256), ())

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_one_matching_first_day_request(self):
        import unicorn as uc
        from src.patcher import complete_center_mission as m

        def exercise(delta, mode):
            run = prior.FocusCPU()
            run.machine(delta, edits=m.coordinate_edits())
            cpu, game = run.cpu, run.GAME
            pending = m.STATE + delta
            original = struct.pack("<ii", game, 5)
            zero = bytes(m.SIZE)
            cpu.mem_write(pending-4, b"prev" + zero + b"next")
            cpu.mem_write(m.GAME + delta, struct.pack("<I", game))
            cpu.mem_write(game + m.MISSION, struct.pack("<i", -1 if mode == "free" else 5))
            cpu.mem_write(game + m.DAY, struct.pack("<H", 2 if mode == "late" else 1))
            cpu.mem_write(run.STACK, b"sentinel")
            cpu.mem_write(m.PROMPT + delta, bytes.fromhex("31c0 31c9 31d2 c3"))
            seen = []

            def observe(cpu, pc, size, state):
                if pc == m.PROMPT + delta:
                    seen.append(bytes(cpu.mem_read(pending, m.SIZE)))

            cpu.hook_add(uc.UC_HOOK_CODE, observe)

            def execute(start, end):
                before, after = run.start(start, end, 1, 0xDEAD)
                self.assertEqual(before, after)
                self.assertEqual(cpu.mem_read(run.STACK, 8), b"sentinel")

            if mode != "absent":
                execute(m.REQUEST, m.REQUEST + 5)
                queued = mode not in ("free", "late")
                self.assertEqual(cpu.mem_read(pending, m.SIZE), original if queued else zero)
            self.assertFalse(seen)
            if mode == "change":
                cpu.mem_write(game + m.MISSION, struct.pack("<i", 6))
            if mode == "change_day":
                cpu.mem_write(game + m.DAY, struct.pack("<H", 2))
            if mode in ("missing", "other"):
                cpu.mem_write(m.GAME + delta, struct.pack("<I", 0 if mode == "missing" else 0x10000))
            for _ in range(2):
                execute(m.READY, m.RESUME)
                self.assertEqual(cpu.mem_read(pending-4, 16), b"prev" + zero + b"next")
            self.assertEqual(seen, [zero] if mode == "valid" else [])

        for delta in (0, 0x12000000):
            for mode in ("valid", "absent", "change", "change_day", "missing", "other", "late", "free"):
                with self.subTest(delta=delta, mode=mode):
                    exercise(delta, mode)


if __name__ == "__main__":
    unittest.main()
