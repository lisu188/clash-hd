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
sys.path.insert(0, str(PLAY))

import hidden_game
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
