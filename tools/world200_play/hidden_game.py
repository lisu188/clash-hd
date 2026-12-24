"""The hand of the hidden game: relative mouse steps, buttons and one key, handed to the test dinput.dll.

The library in src/hand_input reads these values from shared memory. No Windows input is sent. The
results show how the game's own code reacts and never prove a physical mouse.
"""
import random
import struct
import time

PAIRS = ("acquire_ok", "acquire_refused", "read_ok", "read_failed", "acquired", "lost", "last_read")
# The order of struct Control in hand_input.cpp.
FIELDS = ["move_x", "move_y", "buttons", "key", "refuse", "away"] + [f"{n}_{k}" for n in PAIRS for k in ("mouse", "keyboard")]


class Game:
    """Needs self.map (shared memory), self.job and self.handle (the process), self.say and self.frame."""
    x = y = 0

    def put(self, name, value):
        struct.pack_into("<i", self.map, 4 * FIELDS.index(name), value)

    def get(self, name):
        return struct.unpack_from("<i", self.map, 4 * FIELDS.index(name))[0]

    def word(self, va):
        return struct.unpack("<I", self.job.read(self.handle, va, 4))[0]

    def cursor(self):
        return tuple(struct.unpack("<i", self.job.read(self.handle, va, 4))[0] >> 6 for va in (0x544CFC, 0x544D00))

    def move(self, dx, dy):
        self.x += dx
        self.y += dy
        self.put("move_x", self.x)
        self.put("move_y", self.y)

    def aim(self, x, y, patience=3.0, limit=40.0):
        """Steer the game's own pointer with relative movement only; returns the final position."""
        gain, pause, former = [1.0, 1.0], 0.12, (0, 0)
        begin = stuck = time.monotonic()
        while time.monotonic() - stuck < patience and time.monotonic() - begin < limit:
            at = self.cursor()
            error = (x - at[0], y - at[1])
            if max(map(abs, error)) <= 2:
                return at, True
            if any(a * b < 0 for a, b in zip(error, former)):
                pause = min(1.0, 1.5 * pause)  # It went too far: a busy game answers a step late.
            former = error
            # Leave a direction alone that is close enough. Else two coarse ones can miss in turns for ever.
            step = [0 if abs(e) <= 2 else int(max(-60, min(60, e / g))) or (1 if e > 0 else -1)
                    for e, g in zip(error, gain)]
            self.move(*step)
            time.sleep(pause)
            now = self.cursor()
            for i in (0, 1):
                if step[i] and now[i] != at[i]:
                    gain[i] = min(8.0, max(0.25, abs((now[i] - at[i]) / step[i])))
            if now != at:
                stuck = time.monotonic()
        return self.cursor(), False

    def wander(self, seconds, seed, left=0.25, right=0.08, frames=20):
        """An idle hand: curved sweeps, flicks, pauses, short clicks, right clicks and drags at random places."""
        rng = random.Random(seed)
        begin, clicks, owners, seen, n = time.monotonic(), 0, {}, set(), 0
        next_frame = begin
        while time.monotonic() - begin < seconds and self.job.alive(self.handle):
            speed = rng.choice((3, 8, 20, 45, 120))
            dx, dy = rng.uniform(-speed, speed), rng.uniform(-speed, speed)
            for _ in range(rng.randint(5, 40)):
                self.move(round(dx + rng.uniform(-2, 2)), round(dy + rng.uniform(-2, 2)))
                time.sleep(0.008)
            owner, at = hex(self.word(0x5199D8)), self.cursor()
            owners[owner] = owners.get(owner, 0) + 1
            menu = owner == "0x40ad40" and at[1] < 190 and at[0] < 870  # the drop-down with Surrender and Quit
            choice = rng.random()
            if choice < left and not menu:
                self.put("buttons", 1)
                if rng.random() < 0.2:
                    for _ in range(20):
                        self.move(rng.randint(-25, 25), rng.randint(-25, 25))
                        time.sleep(0.01)
                time.sleep(rng.uniform(0.06, 0.3))
                self.put("buttons", 0)
                clicks += 1
            elif choice < left + right:
                self.put("buttons", 2)
                time.sleep(rng.uniform(0.1, 0.8))
                self.put("buttons", 0)
            time.sleep(rng.uniform(0.0, 0.25))
            if owner not in seen or time.monotonic() > next_frame:
                seen.add(owner)
                next_frame = time.monotonic() + frames
                try:
                    if self.frame(f"wander-{seed}-{n:02d}"):
                        self.say(frame_name=f"wander-{seed}-{n:02d}", owner=owner, cursor=at)
                        n += 1
                except OSError:
                    break
        self.say(wander=seconds, seed=seed, clicks=clicks, owners=owners, alive=self.job.alive(self.handle))

    def run(self, steps):
        """Simple steps for the menus in front of the map: wait, aim, click, key."""
        for kind, *args in steps:
            if not self.job.alive(self.handle):
                self.say(event="the game ended", exit_code=self.job.exit_code(self.handle))
                return
            if kind == "wait":
                time.sleep(args[0])
            elif kind == "aim":
                at, reached = self.aim(*args)
                self.say(aim=args, cursor=at, reached=reached)
            elif kind == "click":
                self.put("buttons", 1)
                time.sleep(0.25)
                seen = self.word(0x544D04)
                self.put("buttons", 0)
                self.say(click=self.cursor(), button_seen_by_game=seen)
                time.sleep(0.4)
            elif kind == "key":
                self.put("key", args[0])
                time.sleep(0.25)
                self.put("key", 0)
                self.say(key=args[0])
            else:
                raise ValueError(kind)
