"""Exercise the original Load and Save handlers without launching a game."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.world200 import xl_dialogs as ui, xl_flow, xl_pairs, native_end
from tools.test_world200_native_start import RecordingPlan, word, LABEL, GAME, STACK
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
        self.notice_styles = []
        def message(cpu, ip, length, user):
            menu = ip == self.sym["xl_menu_message"]
            if not menu:
                assert self.reg("dx") == native_end.SCROLL
            self.notice_styles.append("menu" if menu else "scroll")
            self.notices.append(self.string(self.reg("ax")))
            self.returned(0)
        for address in (native_end.MESSAGE + delta, self.sym["xl_menu_message"]):
            self.cpu.hook_add(unicorn.UC_HOOK_CODE, message, begin=address, end=address)

    def put(self, va, value):
        self.write(va + self.delta, word(value))

    def get(self, va):
        return self.dword(va + self.delta)

    def state(self, name):
        return self.dword(self.sym["xl_" + name])

    def drawing(self):
        """Use the original row/click code. Model the last renderer calls."""
        import unicorn
        self.blits, self.texts, self.pointer = [], [], []
        self.double = 0
        self.ink = None
        self.put(ui.DEVICE, 0x1234)
        self.put(ui.BACKING, 0xBACC)

        def capture(cpu, ip, length, user):
            def arg(n):
                return self.dword(self.reg("sp") + 4 * (n + 1))

            va = ip - self.delta
            if va == ui.COPY:
                assert self.reg("ax") == 0xBACC and self.reg("dx") == 0
                self.blits.append((self.reg("bx"), self.reg("cx"), arg(0), arg(1), arg(2), arg(3)))
                self.returned(0, 16)
            elif va == ui.CENTER:
                assert self.reg("cx") == 3 and self.get(ui.DEVICE) == ui.SCREEN + self.delta
                self.texts.append((self.reg("ax"), self.reg("dx"), self.reg("bx"),
                                   self.ink, self.string(arg(0))))
                self.returned(0, 4)
            elif va == 0x460BB0:
                self.returned(0, 4)
            elif va == 0x460950:
                self.double += 1
                self.returned(1)
            else:
                if va == ui.COLOR:
                    self.ink = self.reg("ax")
                if va in (ui.HIDE, ui.SHOW):
                    self.pointer.append(va)
                    self.put(ui.VISIBLE, int(va == ui.SHOW))
                self.returned(0)
        for va in (ui.COPY, ui.CENTER, ui.HIDE, ui.SHOW, ui.COLOR, 0x460BB0, 0x460950, 0x40C430):
            self.cpu.hook_add(unicorn.UC_HOOK_CODE, capture, begin=va + self.delta, end=va + self.delta)

    def click(self, kind, x, y, *, shift=0, alternate=False):
        menu = kind in (ui.MAIN, ui.SECONDARY)
        start, end = ((0x44A3EB, 0x44A45E) if kind == ui.SECONDARY else
                      (0x448A70, 0x448AEE) if menu else
                      (0x4449E4, 0x444AA0) if alternate else (0x444F71, 0x445036))
        self.put(0x544CFC, x << shift)
        self.put(0x544D00, y << shift)
        self.write(0x54512C + self.delta, bytes([shift]))
        self.set("sp", STACK)
        self.set("si", 22)
        self.cpu.emu_start(start + self.delta, end + self.delta, count=2_000_000)
        assert self.reg("ip") == end + self.delta and self.reg("sp") == STACK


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

    def test_selectors_own_only_their_two_rectangles_and_repaint_all_ten_rows(self):
        for delta in DELTAS:
            m = DialogSession(self.plan, delta, self.image)
            m.drawing()
            m.files.update(published(1))
            for kind, dx, dy, top, alternate in (
                    (ui.PLAY, 640, 300, 137, False), (ui.MAIN, 640, 300, 155, False),
                    (ui.PLAY, 0, 0, 137, True), (ui.SECONDARY, 0, 0, 155, True)):
                row = ui.GAME_ROW if kind == ui.PLAY else ui.MENU_ROW
                m.call("begin_dialog", kind)
                m.put(ui.GAME_WRITING, 0)
                m.put(row, 6)
                m.texts.clear()
                y = dy + top - 26
                for x, offset in ((352, 4), (349, 10), (411, 0), (410, -1), (355, 24), (244, 5)):
                    m.click(kind, dx + x, y + offset, alternate=alternate)
                self.assertEqual((m.get(row), m.state("view"), m.texts), (6, 0, []))
                m.click(kind, dx + 410, y + 23, shift=1, alternate=alternate)
                self.assertEqual((m.get(row), m.state("view")), (0xFFFFFFFF, 1))
                self.assertEqual(len(m.texts), 12)
                self.assertEqual(m.texts[3][-1], payload(1)[0].split(b"\0", 1)[0][:16])
                self.assertEqual(m.texts[-2:], [(884, 988, top + 275, 21, b"Standard"),
                                                (993, 1050, top + 275, 18, b"XL")])
                m.click(kind, dx + 244, y, alternate=alternate)
                self.assertEqual(m.state("view"), 0)
                self.assertEqual(m.texts[-2:][0][3:], (18, b"Standard"))
                self.assertEqual(m.texts[-1][3:], (21, b"XL"))
                self.assertEqual(m.texts[-9][-1], b"---")
                self.assertEqual(m.double, 0)
                self.assertEqual(m.state("mode"), 0)
                self.assertEqual(m.state("pending_slot"), 0xFFFFFFFF)

    def test_rows_include_the_first_and_last_painted_pixel_but_no_separator(self):
        for delta in DELTAS:
            m = DialogSession(self.plan, delta, self.image)
            m.drawing()
            for kind, top in ((ui.PLAY, 437), (ui.MAIN, 455)):
                row = ui.GAME_ROW if kind == ui.PLAY else ui.MENU_ROW
                m.call("begin_dialog", kind)
                m.put(ui.GAME_WRITING, 0)
                for i in range(10):
                    for y in (top, top + 20):
                        m.put(row, 0xFFFFFFFF)
                        m.click(kind, 884, y + 22 * i)
                        self.assertEqual(m.get(row), i)
                    m.click(kind, 1050, top + 21 + 22 * i)
                    self.assertEqual(m.double, 0)
                m.click(kind, 1050, top - 1)
                m.click(kind, 1050, top + 220)
                self.assertEqual(m.get(row), 9)
                m.click(kind, 970, top + 22 * 8)
                self.assertEqual(m.double, 0)
                m.click(kind, 970, top + 22 * 8)
                self.assertEqual(m.double, 1)
                self.assertEqual(m.state("pending_slot"), 0xFFFFFFFF)
                m.double = 0

    def test_draw_preserves_device_visibility_and_literal_edited_name(self):
        for delta in DELTAS:
            m = DialogSession(self.plan, delta, self.image)
            m.drawing()
            for active in (0, 1):
                m.install_data(active)
                for kind, count, top in ((ui.PLAY, 2, 137), (ui.MAIN, 2, 155), (ui.SAVE, 1, 137)):
                    m.call("begin_dialog", kind)
                    m.put(ui.VISIBLE, active)
                    m.pointer.clear()
                    m.blits.clear()
                    m.texts.clear()
                    m.call("draw_views")
                    self.assertEqual(len(m.texts), count)
                    self.assertEqual(m.pointer, [ui.HIDE, ui.SHOW] if active else [])
                    self.assertEqual(m.get(ui.DEVICE), 0x1234)
                    self.assertEqual(len(m.blits), count * 2)
                    for left, right, y, ink, caption in m.texts:
                        tiles = [b for b in m.blits if left <= b[4] <= right]
                        self.assertEqual(len(tiles), 2)
                        self.assertEqual(tiles[0][4], left)
                        self.assertEqual(tiles[1][4] + tiles[1][2] - tiles[1][0], right)
                        for xs, ys, xe, ye, xd, yd in tiles:
                            self.assertEqual((ys, ye, yd), (top + 21, top + 44, y - 1))
                    if kind == ui.SAVE:
                        self.assertEqual(m.texts[0][-1], [b"Standard", b"XL"][active])
                        m.click(kind, 1030 if not active else 900, 420)
                        self.assertEqual(m.state("view"), active)
                        m.put(ui.GAME_ROW, 3)
                        m.put(ui.GAME_WRITING, 1)
                        m.write(ui.ROW_TEXT + delta, b"100% native\0")
                        m.call(ui.ROW_GAME, 3)
                        self.assertEqual(m.texts[-1], (884, 1050, 503, 18, b"100% native"))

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
            self.assertEqual(m.notice_styles, ["menu", "scroll", "menu"])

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
                m.failure = "move", path(mode, 1, "tmp")
                m.call(0x444950)
                self.assertEqual(m.get(ui.GAME_DONE), 0)
                self.assertEqual(m.string(ui.ROW_TEXT + delta), b"my new game")
                self.assertEqual(len(m.notices), 1)
                self.assertEqual(m.notice_styles, ["scroll"])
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
