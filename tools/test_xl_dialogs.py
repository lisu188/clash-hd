"""Exercise the original Load and Save handlers without launching a game."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.world200 import xl_dialogs as ui, xl_flow, xl_pairs, native_end
from tools.test_world200_native_start import RecordingPlan, word, LABEL, GAME
from tools.test_xl_pairs import Session, published, payload, path, DELTAS

ORIGINAL = PARENT = None


class Source(unittest.TestCase):
    def test_requires_both_verified_files_and_session_flow(self):
        plan = RecordingPlan(None)
        with self.assertRaisesRegex(ValueError, "dialog dependency"):
            ui.install(plan)
        self.assertFalse(plan.symbols)
        for group in ui.ERRORS:
            self.assertEqual(len(group), 3)
            for message in group:
                self.assertLess(len(message.translate(native_end.LETTERS).encode("latin-1")), 128)


class DialogSession(Session):
    def __init__(self, plan, delta, image):
        import unicorn
        super().__init__(plan, delta, image)
        self.notices = []
        def message(cpu, ip, length, user):
            assert self.reg("dx") == native_end.SCROLL
            self.notices.append(self.string(self.reg("ax")))
            self.returned(0)
        self.cpu.hook_add(unicorn.UC_HOOK_CODE, message, begin=native_end.MESSAGE + delta,
                          end=native_end.MESSAGE + delta)

    def put(self, va, value):
        self.write(va + self.delta, word(value))

    def get(self, va):
        return self.dword(va + self.delta)

    def state(self, name):
        return self.dword(self.sym["xl_" + name])


class Dialogs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if PARENT is None:
            raise unittest.SkipTest("local --original and --parent required")
        p = cls.plan = xl_pairs.prepare(ORIGINAL.read_bytes(), PARENT.read_bytes())
        p.stage = "complete-hd-map-keys-1920x1080-xl-dialog-test-validation"
        # This fixture never starts New Game. Reject rather than fake a start.
        p.code("xl_create_game", lambda va: bytes.fromhex("31c0c3"))
        xl_flow.install(p)
        ui.install(p)
        cls.image = p.build()

    def test_only_xl_present_and_same_row_confirmed_in_both_handlers(self):
        for delta in DELTAS:
            m = DialogSession(self.plan, delta, self.image)
            self.assertEqual(m.call(0x4446A0), 0)
            m.files.update(published(1))
            self.assertEqual(m.call(0x4446A0), 1)
            m.call("begin_dialog", ui.MAIN)
            m.call(0x4446E0, 3, LABEL)
            self.assertEqual(m.string(LABEL), b"---")
            m.files.update(published(0))
            for kind, active, selected in ((ui.MAIN, 0, 1), (ui.PLAY, 1, 0), (ui.SECONDARY, 0, 1)):
                m.install_data(active)
                m.call("begin_dialog", kind)
                self.assertEqual(m.state("view"), active)
                row, ok, done = ((ui.GAME_ROW, 0x444950, ui.GAME_DONE) if kind == ui.PLAY
                                 else (ui.MENU_ROW, 0x44A110, ui.MENU_DONE))
                m.put(done, 0)
                m.put(row, 3)
                self.assertEqual(m.call("choose_view", selected), 1)
                self.assertEqual(m.get(row), 0xFFFFFFFF)
                self.assertEqual(m.call("choose_view", selected), 0)
                self.assertEqual(m.call("choose_view", 2), 0)
                m.put(row, 3)
                m.call(0x4446E0, 3, LABEL)
                self.assertEqual(m.read(LABEL, 17), payload(selected)[0][:16] + b"\0")
                m.call(ok)
                self.assertEqual(m.get(done), 1)
                self.assertEqual(m.state("mode"), active)
                self.assertEqual((m.state("pending_slot"), m.state("pending_mode")), (3, selected))
                self.assertEqual(m.state("frozen_valid"), 1)
                self.assertEqual(m.dword(m.sym["xl_frozen"] + 20), selected)
                self.assertEqual(m.get(ui.GAME_RETURN) if kind == ui.PLAY else m.get(ui.MENU_ACCEPTED),
                                 3 if kind == ui.PLAY else 1)
                self.assertFalse(m.notices)

    def test_rejected_load_does_not_close_or_change_match(self):
        for delta in DELTAS:
            m = DialogSession(self.plan, delta, self.image)
            m.install_data(0)
            m.files.update(published(1))
            m.files[path(1, 0, "fac")] = b"("
            for kind in (ui.MAIN, ui.PLAY, ui.SECONDARY):
                m.call("begin_dialog", kind)
                m.call("choose_view", 1)
                row, ok, done = ((ui.GAME_ROW, 0x444950, ui.GAME_DONE) if kind == ui.PLAY
                                 else (ui.MENU_ROW, 0x44A110, ui.MENU_DONE))
                m.put(done, 0)
                m.put(row, 3)
                before = m.read(GAME, 586398)
                m.call(ok)
                self.assertEqual(m.get(done), 0)
                self.assertEqual(m.get(row), 3)
                self.assertEqual(m.state("mode"), 0)
                self.assertEqual(m.read(GAME, 586398), before)
                self.assertEqual(m.state("frozen_valid"), 0)
                self.assertEqual(m.state("pending_slot"), 0xFFFFFFFF)
            self.assertEqual(len(m.notices), 3)

    def test_browse_and_cancel_then_save_only_the_active_mode(self):
        for delta in DELTAS:
            for mode in (0, 1):
                m = DialogSession(self.plan, delta, self.image)
                m.install_data(mode)
                m.files = published(1 - mode)
                m.call("begin_dialog", ui.PLAY)
                m.call("choose_view", 1 - mode)
                m.call(0x444920)
                self.assertEqual(m.get(ui.GAME_RETURN), 0xFFFFFFFF)
                self.assertEqual(m.state("pending_mode"), 0xFFFFFFFF)
                m.call("begin_dialog", ui.SAVE)
                self.assertEqual(m.state("view"), mode)
                self.assertEqual(m.call("choose_view", 1 - mode), 0)
                m.put(ui.GAME_WRITING, 1)
                m.put(ui.GAME_DONE, 0)
                m.put(ui.GAME_ROW, 3)
                m.write(ui.ROW_TEXT + delta, b"my new game".ljust(17, b"\0"))
                m.failure = "move", path(mode, 0, "tmp")
                m.call(0x444950)
                self.assertEqual(m.get(ui.GAME_DONE), 0)
                self.assertEqual(m.string(ui.ROW_TEXT + delta), b"my new game")
                self.assertEqual(len(m.notices), 1)
                self.assertTrue(all(m.files[k] == v for k, v in published(1 - mode).items()))
                m.failure = None
                m.call(0x444950)
                self.assertEqual(m.get(ui.GAME_DONE), 1)
                self.assertEqual(m.verified(mode)[1][:16], b"my new game".ljust(16, b"\0"))
                self.assertTrue(all(m.files[k] == v for k, v in published(1 - mode).items()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--original", type=Path)
    parser.add_argument("--parent", type=Path)
    args, rest = parser.parse_known_args()
    if bool(args.parent) != bool(args.original):
        parser.error("--original and --parent are required together")
    ORIGINAL, PARENT = args.original, args.parent
    unittest.main(argv=[sys.argv[0], *rest])
