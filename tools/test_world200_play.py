"""Check the hand of the hidden game without a game: steering, shared memory and the display patch."""

import ast
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PLAY = ROOT / "tools/world200_play"
sys.path[:0] = [str(PLAY), str(ROOT)]

import hidden_game
import tactical
from hidden_game import FIELDS, Game


class Clock:
    now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Screen(Game):
    """A pointer that follows the relative steps as the game does: scaled and kept on the screen."""

    def __init__(self, speed, start=(960, 540), dead=False):
        self.map, self.job, self.handle = bytearray(4 * len(FIELDS)), self, 1
        self.speed, self.at, self.seen, self.dead, self.said = speed, list(start), [0, 0], dead, []

    def read(self, handle, va, size):
        for i, name in enumerate(("move_x", "move_y")):
            wanted = self.get(name)
            if not self.dead:
                self.at[i] = min((1919, 1079)[i], max(0, self.at[i] + (wanted - self.seen[i]) * self.speed))
            self.seen[i] = wanted
        return struct.pack("<i", int(self.at[(0x544CFC, 0x544D00).index(va)] * 64))

    def alive(self, handle):
        return True

    def say(self, **row):
        self.said.append(row)


class LateScreen(Screen):
    """A busy game: a step moves the pointer only after a while."""

    def __init__(self, speed, clock, delay):
        super().__init__(speed)
        self.clock, self.delay, self.steps = clock, delay, [(0.0, 0, 0)]

    def move(self, dx, dy):
        super().move(dx, dy)
        self.steps.append((self.clock.now + self.delay, self.x, self.y))

    def get(self, name):
        return [row for row in self.steps if row[0] <= self.clock.now][-1][1 + ("move_x", "move_y").index(name)]


class Hand(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.addCleanup(patch.stopall)
        patch.object(hidden_game, "time", self.clock).start()

    def test_the_hand_reaches_every_part_of_the_screen(self):
        for speed in (0.5, 1, 2, 3.5):
            for goal in ((0, 0), (1919, 1079), (863, 450), (1696, 1000), (3, 700)):
                with self.subTest(speed=speed, goal=goal):
                    at, reached = Screen(speed).aim(*goal)
                    self.assertTrue(reached)
                    self.assertLessEqual(max(abs(a - b) for a, b in zip(at, goal)), 2)

    def test_the_hand_waits_for_a_pointer_that_answers_late(self):
        for speed in (0.5, 1, 2, 3.5):
            for delay in (0.1, 0.25, 0.4, 0.8):
                for goal in ((1071, 567), (0, 0), (1696, 1000)):
                    with self.subTest(speed=speed, delay=delay, goal=goal):
                        self.assertTrue(LateScreen(speed, self.clock, delay).aim(*goal)[1])

    def test_a_goal_between_two_steps_ends_at_the_time_limit(self):
        at, reached = Screen(8, start=(960, 540)).aim(964, 540)
        self.assertFalse(reached)
        self.assertIn(at[0], range(944, 985))
        self.assertLess(self.clock.now, 45)

    def test_a_dead_pointer_is_reported(self):
        at, reached = Screen(1, dead=True).aim(100, 100)
        self.assertEqual((at, reached), ((960, 540), False))
        self.assertLess(self.clock.now, 10)

    def test_unknown_steps_are_refused(self):
        with self.assertRaises(ValueError):
            Screen(1).run([["wait", 1], ["jump", 5, 5]])


class Tactical(unittest.TestCase):
    def setUp(self):
        self.board = 0x10000
        self.words = {tactical.BOARD: self.board, tactical.SELECTED: 3, 0x5199D8: 0x42E8B0,
                      0x51D4C0: (1080 << 16) | 1920, self.board + 0x324: 14, self.board + 0x320: 7}
        self.unit = dict(k=3, kind=9, side=0, at=(1, 5), ap=24, left=100)
        self.landing = (3, 5)
        self.clicks = []
        self.ready = True
        timer = patch.object(tactical.time, "sleep")
        timer.start()
        self.addCleanup(timer.stop)

    def word(self, address):
        return self.words[address]

    def aim(self, x, y):
        self.at = x, y
        return self.at, self.ready

    def press(self, button, hold, wait):
        self.clicks.append(self.at)

    def raw(self, address, size):
        if address == self.board + 0x354 + 3 * 0x1F:
            x, y = self.landing
            return bytes((9, 0, 0, 0, x, 0, y, 0, 0, 100))
        return b"\xff" * size

    def test_both_widths_and_outer_cells(self):
        self.assertEqual(tactical.cell(self, 1, 3), (544, 540))
        self.assertEqual(tactical.cell(self, 13, 6), (1312, 732))
        self.words[self.board + 0x324] = 16
        self.assertEqual(tactical.cell(self, 1, 4), (480, 604))
        self.assertEqual(tactical.cell(self, 0, 0), (416, 348))
        self.assertEqual(tactical.cell(self, 15, 6), (1376, 732))

    def test_no_click_outside_live_field(self):
        for target in ((-1, 5), (14, 5), (1, -1), (1, 7)):
            with self.assertRaises(ValueError):
                tactical.move(self, self.unit, target)
        for word, invalid in ((0x51D4C0, 480 << 16 | 640), (0x5199D8, 0x40AD40), (tactical.BOARD, 0),
                              (self.board + 0x324, 21), (self.board + 0x320, 8)):
            with patch.dict(self.words, {word: invalid}), self.assertRaises(ValueError):
                tactical.move(self, self.unit, (3, 5))
        self.assertFalse(self.clicks)

    def test_turn_banner_follows_the_player_even_when_the_enemy_attacks(self):
        self.words.update({self.board + 0x344: 1, 0x5202EC: 0})
        self.assertFalse(tactical.turn_banner(self, 0))
        self.words[0x5199D8] = 0x4617A0
        self.assertTrue(tactical.turn_banner(self, 0))
        self.assertFalse(tactical.turn_banner(self, 1))
        self.words[tactical.BOARD] = 0
        self.assertFalse(tactical.turn_banner(self, 0))

    def test_first_and_returning_turns_need_no_click_with_one_human(self):
        from src.patcher import battle_hd_complete_solo as recipe

        site, _, target, _ = recipe.solo.emit(recipe.CODE)[1][1]
        self.assertEqual(site, 0x42E4B2)
        game = 0x100000
        self.words.update({site + 1: target - site - 5, 0x5202E4: game, 0x5202EC: 2, 0x532068: 0})
        for i in range(5):
            slot = game + 0x222F8 + i * 0x58F
            self.words.update({slot: int(i in (1, 2)), slot + 27: int(i != 1)})
        self.at = "banner"
        self.until = lambda check, timeout: check()
        for timeout in (60, 90):
            self.assertTrue(tactical.wait_for_turn(self, 2, timeout))
            for address, value in ((0x5199D8, 0x4617A0), (0x5202EC, 1),
                                   (tactical.BOARD, 0), (0x532068, 1)):
                with patch.dict(self.words, {address: value}):
                    self.assertFalse(tactical.wait_for_turn(self, 2, timeout))
        self.assertEqual(self.clicks, [])

        def acknowledge(*args):
            self.clicks.append(self.at)
            self.words[0x5199D8] = 0x42E8B0

        self.press = acknowledge
        for change in ({site + 1: (0x42D730 - site - 5) & 0xFFFFFFFF},
                       {game + 0x222F8: 1}, {game + 0x222F8: 2}, {0x5202E4: 0}):
            with patch.dict(self.words, {**change, 0x5199D8: 0x4617A0}):
                self.assertTrue(tactical.wait_for_turn(self, 2, 60))
        self.assertEqual(self.clicks, ["banner"] * 4)

    def test_move_hits_requested_cell(self):
        self.assertTrue(tactical.move(self, self.unit, (3, 5))[0])
        self.assertEqual(self.clicks, [(544, 668), (672, 668)])

    def test_wrong_row_is_not_success(self):
        self.landing = (1, 1)
        reached, after = tactical.move(self, self.unit, (3, 5))
        self.assertFalse(reached)
        self.assertEqual(after["at"], self.landing)

    def test_wrong_unit_and_stalled_mouse_stop_before_order(self):
        self.ready = False
        self.assertFalse(tactical.move(self, self.unit, (3, 5))[0])
        self.assertFalse(self.clicks)
        self.ready = True
        self.words[tactical.SELECTED] = 7
        self.assertFalse(tactical.move(self, self.unit, (3, 5))[0])
        self.assertEqual(self.clicks, [(544, 668)])


class Sources(unittest.TestCase):
    def test_the_library_reads_the_fields_in_the_same_order(self):
        text = (ROOT / "src/hand_input/hand_input.cpp").read_text("utf-8")
        body = re.search(r"struct Control \{(.*?)\n\};", text, re.S)[1]
        names = []
        for line in re.findall(r"volatile LONG ([^;]+);", body):
            for name in map(str.strip, line.split(",")):
                names += [f"{name[:-3]}_{k}" for k in ("mouse", "keyboard")] if name.endswith("[2]") else [name]
        self.assertEqual(names, FIELDS)

    def test_the_film_patch_fits_the_display_source(self):
        with tempfile.TemporaryDirectory() as folder:
            name = "ddraw_surfdump_proxy.cpp"
            source = (ROOT / "src/ddraw_surfdump_proxy" / name).read_bytes().replace(b"\r\n", b"\n")
            (Path(folder) / name).write_bytes(source)
            change = (ROOT / "src/hand_input/film_display.patch").read_bytes().replace(b"\r\n", b"\n")
            subprocess.run(["git", "apply", "--whitespace=nowarn", "-"], input=change, cwd=folder, check=True)
            changed = (Path(folder) / name).read_bytes()
            self.assertNotEqual(changed, source)
            self.assertIn(b"IID_IDirectDrawSurface2", changed)

    def test_the_tool_names_no_private_folder(self):
        for path in sorted(PLAY.glob("*.py")):
            with self.subTest(path.name):
                text = path.read_text("utf-8")
                ast.parse(text)
                self.assertNotRegex(text, r"(?i)c:\\users|input-recovery|seed-13-")


if __name__ == "__main__":
    unittest.main()
