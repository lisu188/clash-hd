"""Play one 200x200 session like a hand, on a task-owned hidden desktop.

The movement and the buttons exist only inside the stand-in dinput.dll. Nothing appears on the
user's desktop, no Windows input is sent and no debugger is attached. Values are read from the
memory of this tool's own hidden game process; where a test needs a prepared situation the
process memory is written and the step says so ("poke").

The class works for three kinds of builds:
  world200  a prepared session folder (exe, data, world200\\ slots); starts on the map
  hd        the standard 1920x1080 build with the test assets; needs the menus first
  original  the unpatched game at 640x480 with the same assets
"""
import ctypes
import hashlib
import json
import mmap
import os
from pathlib import Path
import shutil
import struct
import sys
import time
import uuid

FAKE = Path(r"C:\ClashTests\input-recovery-20261215\tools\fake_input")
REPO = next(Path(p) for p in (os.environ.get("CLASH_PLAY_REPO"), *Path(__file__).resolve().parents, *sys.path) if p and (Path(p) / "src" / "patcher").is_dir())
sys.path[:0] = [str(FAKE), str(REPO / "tools"), str(REPO)]
import numpy as np
from PIL import Image

import run_game
from hd_multires_win32 import HiddenJob
from run_game import FIELDS, Game

HOME = Path(os.environ.get("CLASH_PLAY_HOME") or r"C:\ClashTests\world200-release-20261223\playtest")
RUNS = HOME / "runs"
STAND_IN = Path(r"C:\ClashTests\input-recovery-20261215\stand-in-build")
DISPLAYS = dict(plain=run_game.PROXY, film=STAND_IN / "film" / "ddraw.dll")
SESSION = Path(r"C:\ClashTests\launcher\world200\sessions\seed-13-j0rhkzjh\d728ff82391a")
HD_EXE = Path(r"C:\ClashTests\framed-1080-release-20261211\sweep\candidate-a694dd9b\clash95_hd_1920x1080.exe")
EXE200 = Path(r"C:\ClashTests\world200-20261220\308d33971852\clash95_world200.exe")
ORIGINAL = Path(r"C:\Clash\clash95.exe")
KERNEL = ctypes.WinDLL("kernel32", use_last_error=True)
KERNEL.WriteProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]

for name, args in (("Wow64SuspendThread", [ctypes.c_void_p]), ("ResumeThread", [ctypes.c_void_p]), ("Wow64GetThreadContext", [ctypes.c_void_p, ctypes.c_void_p])):
    getattr(KERNEL, name).argtypes = args

MAP, WINDOWS, KEEP = 0x40AD40, 0x4617A0, 0x440BB0
SCAN = dict(esc=1, enter=28, space=57, up=200, left=203, right=205, down=208, back=14, y=21, n=49, f1=59)


def small(path):
    """Files that the game may write, or that are small: a private copy. Everything else: a hard link."""
    return path.stat().st_size < 400_000


class World(Game):
    def __init__(self, label, session=SESSION, exe=None, display="plain", kind="world200", env=(), slots=None):
        self.kind = kind
        self.size = (640, 480) if kind == "original" else (1920, 1080)
        self.folder = RUNS / f"{label}-{uuid.uuid4().hex[:6]}"
        self.shots = self.folder / "shots"
        self.shots.mkdir(parents=True)
        self.links, self.previous, self.x, self.y, self.count = [], None, 0, 0, 0
        if kind == "world200":
            session = Path(session)
            exe = Path(exe) if exe else EXE200
            for item in sorted(session.rglob("*")):
                target = self.folder / item.relative_to(session)
                if item.is_dir():
                    target.mkdir(exist_ok=True)
                elif item.suffix.lower() in (".exe", ".dll") or item.name == "world200.json":
                    continue
                elif small(item):
                    target.parent.mkdir(exist_ok=True)
                    shutil.copyfile(item, target)
                else:
                    target.parent.mkdir(exist_ok=True)
                    os.link(item, target)
            if slots:  # e.g. a world200 folder of an earlier run: continue its in-game saves
                for item in Path(slots).iterdir():
                    shutil.copyfile(item, self.folder / "world200" / item.name)
            self.assets = self.folder
        else:
            import _winapi
            exe = Path(exe) if exe else (HD_EXE if kind == "hd" else ORIGINAL)
            self.assets = self.folder / "game"
            self.assets.mkdir()
            for item in run_game.ASSETS.iterdir():
                target = self.assets / item.name
                if item.is_file():
                    shutil.copyfile(item, target)
                elif item.name.lower() == "save":
                    shutil.copytree(item, target)
                else:
                    _winapi.CreateJunction(str(item), str(target))
                    self.links.append(target)
            shutil.copyfile(SESSION / "options.cfg", self.assets / "options.cfg")  # the same scrolling and mouse speed everywhere
        self.source = str(exe)
        self.sha = hashlib.sha256(exe.read_bytes()).hexdigest()
        self.exe = self.folder / exe.name
        shutil.copyfile(exe, self.exe)
        if Path(str(exe) + ".manifest").is_file():
            shutil.copyfile(str(exe) + ".manifest", str(self.exe) + ".manifest")
        shutil.copyfile(STAND_IN / "dinput.dll", self.folder / "dinput.dll")
        shutil.copyfile(DISPLAYS[display], self.folder / "ddraw.dll")
        name = "ClashPlay200-" + uuid.uuid4().hex
        self.map = mmap.mmap(-1, 4 * len(FIELDS), tagname=name)
        self.job = HiddenJob()
        self.job.open()
        full = dict(os.environ, CLASH_PROXY_PRESENT="0", CLASH_TEST_INPUT_MAP=name, CLASH_TEST_INPUT_LOG=str(self.folder / "input.log"), **dict(env))
        self.handle, self.identity = self.job.spawn(self.exe, [], self.assets, full)
        self.begin = time.monotonic()
        self.log = (self.folder / "play.log").open("w", encoding="utf-8")
        self.say(run=str(self.folder), exe=self.source, sha256=self.sha[:16], kind=kind, display=display)

    # --- output
    def say(self, **row):
        line = json.dumps({"t": round(time.monotonic() - self.begin, 2), **row}, default=str)
        self.log.write(line + "\n")
        self.log.flush()
        print(line, flush=True)

    # --- memory
    def read(self, va, form):
        return struct.unpack(form, self.job.read(self.handle, va, struct.calcsize(form)))

    def raw(self, va, n):
        out, at = [], va
        while n:
            part = min(n, 2_000_000)
            out.append(self.job.read(self.handle, at, part))
            at, n = at + part, n - part
        return b"".join(out)

    def poke(self, va, data):
        done = ctypes.c_size_t()
        ok = KERNEL.WriteProcessMemory(self.handle, va, data, len(data), ctypes.byref(done))
        assert ok and done.value == len(data), ctypes.get_last_error()

    def data(self):
        return self.word(0x5202E4)

    def alive(self):
        return self.job.alive(self.handle)

    def scroll(self):
        return self.read(self.data() + 0x222E8, "<2i")

    def terrain_at(self, x, y):
        return self.data() + (0x90000 + 2800 * x + 14 * y if self.kind == "world200" else 1400 * x + 14 * y)

    def occupant_at(self, x, y):
        return self.data() + (0x120000 + 400 * x + 2 * y if self.kind == "world200" else 0x87D56 + 200 * x + 2 * y)

    def trap_at(self, x, y):
        return self.data() + (0x134000 + 200 * x + y if self.kind == "world200" else 0x8CB76 + 100 * x + y)

    def fog_at(self, player, x, y):
        big = self.kind == "world200"
        return self.data() + (0x13E000 + 5000 * player + 25 * x + y // 8 if big else 0x22331 + player * 0x58F + 13 * x + y // 8), y % 8

    def cell(self, x, y):
        t = self.read(self.terrain_at(x, y), "<3H2i")
        va, bit = self.fog_at(self.word(0x5202EC), x, y)
        return dict(cell=(x, y), tile=t[0], over=t[1], road=t[2], unit=hex(self.read(self.occupant_at(x, y), "<H")[0]),
                    trap=self.read(self.trap_at(x, y), "<B")[0], seen=self.read(va, "<B")[0] >> bit & 1)

    def army(self, i):
        va = self.data() + 0x23EE6 + i * 0x2D5
        x, y, owner, _ = self.read(va, "<2h2B")
        units = [self.read(va + 6 + 0x1F * k, "<h")[0] for k in range(10)]
        points = [self.read(va + 0xE + 0x1F * k, "<B")[0] for k, u in enumerate(units) if u != -1]  # the slowest unit decides
        return dict(id=i, at=(x, y), owner=owner, units=[u for u in units if u != -1], ap=min(points or [0]), queue=self.word(va + 0x13C), va=va)

    def queue(self, i):
        """The planned way of an army, next step first: (x, y, cost so far)."""
        va = self.army(i)["va"]
        n = self.word(va + 0x13C)
        return [self.read(va + 0x140 + 4 * k, "<2BH") for k in range(min(n, 100))][::-1]

    def teleport(self, i, x, y, clear=True):
        """poke: put an army on another cell: record, both occupancy cells, no order, fog lifted around it."""
        a = self.army(i)
        assert self.read(self.occupant_at(x, y), "<H")[0] == 0xFFFF, ("occupied", self.cell(x, y))
        if self.read(self.occupant_at(*a["at"]), "<H")[0] == i:
            self.poke(self.occupant_at(*a["at"]), b"\xff\xff")
        self.poke(a["va"], struct.pack("<2h", x, y))
        self.poke(self.occupant_at(x, y), struct.pack("<H", i))
        if clear:
            self.poke(a["va"] + 0x13C, bytes(4))
        self.reveal(a["owner"], x - 9, y - 9, x + 9, y + 9)

    def rest(self, i):
        """poke: a rested army: every unit gets its own kind's movement points back, no ambush. Never more than the maximum
        (the meter in the caption box writes past its surface if an army has more)."""
        a = self.army(i)
        for k, kind in enumerate(a["units"]):
            self.poke(a["va"] + 0xE + 0x1F * k, self.job.read(self.handle, 0x512580 + 0x58 * kind, 1))
        self.poke(a["va"] + 0x2D0, b"\0")

    def reveal(self, player, x0=0, y0=0, x1=199, y1=199):
        """poke: lift the fog for one player in a rectangle."""
        n = self.read(self.data() + 0x222E0, "<i")[0]
        for x in range(max(0, x0), min(n - 1, x1) + 1):
            first, _ = self.fog_at(player, x, 0)
            count = n // 8 + (n % 8 > 0)
            row = int.from_bytes(self.raw(first, count), "little")
            for y in range(max(0, y0), min(n - 1, y1) + 1):
                row |= 1 << y
            self.poke(first, row.to_bytes(count, "little"))

    def armies(self, owner=None):
        rows = [self.army(i) for i in range(60)]
        return [a for a in rows if a["units"] and a["at"][0] >= 0 and (owner is None or a["owner"] == owner)]

    def building(self, i):
        va = self.data() + 0x7C6EA + i * 0x1D3
        x, y, owner, _, kind = self.read(va, "<5B")
        return dict(id=i, at=(x, y), owner=owner, kind=kind, left=self.read(va + 0x10, "<h")[0], va=va)

    def buildings(self, owner=None):
        rows = [self.building(i) for i in range(100)]
        return [b for b in rows if b["kind"] != 0xFF and (owner is None or b["owner"] == owner)]

    def st(self):
        d = self.data()
        out = dict(owner=hex(self.word(0x5199D8)), cursor=self.cursor(), army=struct.unpack("<i", struct.pack("<I", self.word(0x511B58)))[0],
                   shape=self.word(0x544D14), shown=self.word(0x544D10), player=self.word(0x5202EC), end=self.word(0x5202FC))
        if d:
            out.update(day=self.read(d + 0x222F6, "<H")[0], scroll=self.scroll(), size=self.read(d + 0x222E0, "<2i"))
        return out

    def where(self, depth=0x900):
        """Which code is running: the instruction pointer and the return addresses on the main thread's stack."""
        thread, context = self.job.threads[0], (ctypes.c_ubyte * 716)()
        struct.pack_into("<I", context, 0, 0x10007)
        if KERNEL.Wow64SuspendThread(thread) == 0xFFFFFFFF:
            return 0, []
        try:
            ok = KERNEL.Wow64GetThreadContext(thread, context)
            eip, esp = struct.unpack_from("<I", context, 0xB8)[0], struct.unpack_from("<I", context, 0xC4)[0]
            stack, n = b"", depth
            while ok and n >= 4:
                try:
                    stack = self.job.read(self.handle, esp, n)
                    break
                except (OSError, ValueError):
                    n //= 2
        finally:
            KERNEL.ResumeThread(thread)
        out = []
        for i in range(0, len(stack) - 3, 4):
            v = struct.unpack_from("<I", stack, i)[0]
            if 0x401000 <= v < 0x4EA000 or 0x550000 <= v < 0x680000:
                try:
                    b = self.job.read(self.handle, v - 7, 7)
                except (OSError, ValueError):
                    continue
                if b[2] == 0xE8 or 0xFF in (b[0], b[1], b[3], b[4], b[5]):
                    out.append(v)
        return eip, out

    # --- pictures
    def pixels(self):
        w, h = self.size
        surface = self.word(0x51D57C)
        if not surface or self.word(surface + 0x48) != w:
            return None
        return self.job.read(self.handle, self.word(surface + 0x5C), w * h)

    def look(self):
        """The screen as palette numbers, without a picture."""
        return np.frombuffer(self.pixels(), np.uint8).reshape(self.size[1], self.size[0])

    def opened(self, before, block=16):
        """The window that appeared since an earlier look(): (left, top, right, bottom) of the largest changed patch, or None."""
        diff = self.look() != before
        h, w = diff.shape[0] // block, diff.shape[1] // block
        busy = diff[:h * block, :w * block].reshape(h, block, w, block).mean((1, 3)) > 0.3
        best = []
        while busy.any():
            todo, found = [tuple(np.argwhere(busy)[0])], []
            busy[todo[0]] = False
            while todo:
                r, c = todo.pop()
                found.append((r, c))
                for a, b in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
                    if 0 <= a < h and 0 <= b < w and busy[a, b]:
                        busy[a, b] = False
                        todo.append((a, b))
            best = max(best, found, key=len)
        if len(best) < 8:
            return None
        rows, columns = [r for r, _ in best], [c for _, c in best]
        top, left = max(0, min(rows) - 1) * block, max(0, min(columns) - 1) * block
        part = diff[top:(max(rows) + 2) * block, left:(max(columns) + 2) * block]
        ys, xs = np.where(part.mean(1) > 0.1)[0], np.where(part.mean(0) > 0.1)[0]
        return int(left + xs[0]), int(top + ys[0]), int(left + xs[-1] + 1), int(top + ys[-1] + 1)

    def palette(self):
        path = self.folder / "ddraw_surfdump_palette.bin"
        raw = path.read_bytes() if path.is_file() else bytes(1024)
        return b"".join(raw[i:i + 3] for i in range(0, 1024, 4))

    def frame(self, name):
        pixels = self.pixels()
        if pixels is None:
            return None
        self.count += 1
        path = self.shots / f"{self.count:03d}-{name}.png"
        image = Image.frombytes("P", self.size, pixels)
        image.putpalette(self.palette())
        image.save(path)
        self.last = np.frombuffer(pixels, np.uint8).reshape(self.size[1], self.size[0])
        return dict(png=str(path))

    def snap(self, name, **more):
        """A picture, the state, and on the map the audit of frame, buttons and caption box."""
        made = self.frame(name)
        row = dict(snap=name, png=Path(made["png"]).name if made else None, **self.st(), **more)
        if made and self.kind != "original" and self.word(0x5199D8) == MAP:
            row["audit"] = audit(self.last, self.cursor())
        self.say(**row)
        return row

    # --- the hand
    def exact(self, x, y, patience=4.0):
        """Steer until the pointer is exactly there (minimap pixels are one tile wide)."""
        self.aim(x, y, patience)
        end = time.monotonic() + patience
        while self.cursor() != (x, y) and time.monotonic() < end:
            at = self.cursor()
            self.move(*[(e > 0) - (e < 0) for e in (x - at[0], y - at[1])])
            time.sleep(0.08)
        return self.cursor()

    def press(self, button=1, hold=0.12, wait=0.6):
        self.put("buttons", button)
        time.sleep(hold)
        self.put("buttons", 0)
        time.sleep(wait)

    def key(self, name, hold=0.12, wait=0.4):
        self.put("key", SCAN.get(name, name) if isinstance(name, str) else name)
        time.sleep(hold)
        self.put("key", 0)
        time.sleep(wait)

    def pixel_of(self, x, y):
        sx, sy = self.scroll()
        return 32 + 64 * (x - sx) + 32, 16 + 64 * (y - sy) + 32

    def on_screen(self, x, y):
        px, py = self.pixel_of(x, y)
        w, h = self.size
        inside = 32 <= px < w - 32 and 16 <= py < h - 16
        if self.kind == "original":
            return inside and not (px >= 380 and py < 240) and not (px >= 416 and py >= 400)
        return inside and not (px >= 1674 and py < 230) and not (px >= 1696 and py >= 1000)

    def over(self, x, y, wait=0.4):
        """Move the pointer to the centre of a map cell that is on the screen."""
        assert self.on_screen(x, y), (x, y, self.scroll())
        at, ok = self.aim(*self.pixel_of(x, y))
        time.sleep(wait)
        return ok

    def on(self, x, y, button=1, hold=0.12, wait=0.8):
        self.over(x, y)
        self.press(button, hold, wait)

    def minimap(self, x, y, wait=0.8):
        """A click on the tile's own minimap pixel."""
        k = 200 // max(self.read(self.data() + 0x222E0, "<i")[0], 1)  # a 100x100 map has two pixels per tile
        self.exact(1681 + k * x, 23 + k * y)
        at = self.cursor()
        self.press(1, 0.12, wait)
        return at

    def look_at(self, x, y):
        """Bring a cell to the middle with the minimap, as a player would."""
        self.minimap(x, y)
        return self.scroll()

    def button(self, n, wait=1.0, click=True):
        """Action bar cell 1..6."""
        left, top = (416, 400) if self.kind == "original" else (1696, 1000)
        self.aim(left + 64 * ((n - 1) % 3) + 32, top + 32 * ((n - 1) // 3) + 16)
        time.sleep(0.3)
        if click:
            self.press(1, 0.15, wait)

    def widgets(self, table=0x511BC0, count=6):
        """Where the game itself keeps the buttons of a widget table: 0x511D40 the action bar, 0x511BC0 the "Building" ones."""
        return [self.read(table + 0x35 * i, "<2i") for i in range(count)]

    def craft(self, n, wait=1.0, click=True):
        """"Building" button 1..6 (road, trap, treasure, Keep, fortress, castle), wherever this build has put it."""
        x, y = self.widgets()[n - 1]
        self.aim(x + 32, y + 16)
        time.sleep(0.3)
        if click:
            self.press(1, 0.15, wait)

    def until(self, test, seconds, step=0.1):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if not self.alive():
                return False
            if test():
                return True
            time.sleep(step)
        return False

    def ready(self, seconds=60):
        """Wait for the map with a player in charge."""
        return self.until(lambda: self.data() and self.word(0x5199D8) == MAP and self.read(self.data() + 0x222E0, "<i")[0] > 0, seconds)

    def telemetry(self):
        return self.job.telemetry(self.handle)

    def crashes(self):
        log = self.folder / "input.log"
        if not log.is_file():
            return []
        lines = log.read_text(errors="replace").splitlines()
        return [line for i, line in enumerate(lines) if "EXCEPTION" in line or "    esp+" in line or "address " in line]

    def close(self):
        result = self.job.close()
        for link in self.links:
            os.rmdir(link)
        self.say(closed=result["cleanup_verified"], crashes=self.crashes()[:12])
        self.log.close()


# --- the map frame, the six buttons and the caption box, from the game's own artwork
_REFERENCE = {}


def reference():
    if _REFERENCE:
        return _REFERENCE
    cache = HOME / "tools" / "reference-1920x1080.npz"
    cache.parent.mkdir(parents=True, exist_ok=True)
    if not cache.is_file():
        import action_bar_surface_audit as buttons
        import frame_surface_audit as frame
        from src.patcher.framed_viewport import FramedViewport
        layout = FramedViewport(1920, 1080)
        native = frame.load_native_frame((SESSION / "DATA" / "GFX3.RES").read_bytes())
        expected = frame.expected_frame_pixels(native, layout, footer_xy=(798, 1065))
        picture, mask = np.zeros((1080, 1920), np.uint8), np.zeros((1080, 1920), bool)
        for (x, y), v in expected.items():
            picture[y, x], mask[y, x] = v, True
        sprites, _ = buttons.load_sprites((SESSION / "DATA" / "minimum.res").read_bytes())
        cells = np.array([[p if p is not None else 0 for p in sprites[i].pixels] for i in range(15)], np.uint8).reshape(15, 32, 64)
        glow = np.array([p is not None for p in sprites[14].pixels]).reshape(32, 64)
        np.savez_compressed(cache, picture=picture, mask=mask, cells=cells, glow=glow)
    _REFERENCE.update(np.load(cache))
    return _REFERENCE


BANDS = dict(top=(0, 0, 1920, 16), left=(0, 16, 32, 1064), right=(1888, 16, 1920, 1064), bottom=(0, 1064, 1920, 1080))
CAPTION = (798, 1065, 1122, 1080)


def audit(pixels, cursor=(-99, -99)):
    """Wrong pixels per frame band (without the caption box), per button, and written pixels in the caption box.

    The pointer hides what is under it; pixels in its 48x48 neighbourhood are counted apart."""
    r = reference()
    bad = (pixels != r["picture"]) & r["mask"]
    l, t, rr, b = CAPTION
    caption = int(bad[t:b, l:rr].sum())
    bad[t:b, l:rr] = False
    out = {}
    hidden = np.zeros_like(bad)
    x, y = cursor
    hidden[max(0, y - 8):max(0, y + 56), max(0, x - 8):max(0, x + 56)] = True
    for name, (l, t, rr, b) in BANDS.items():
        part = bad[t:b, l:rr] & ~hidden[t:b, l:rr]
        if part.any():
            ys, xs = np.nonzero(part)
            out[name] = [int(part.sum()), [int(xs.min()) + l, int(ys.min()) + t, int(xs.max()) + l, int(ys.max()) + t]]
    cells = []
    for i in range(6):
        x0, y0 = 1696 + 64 * (i % 3), 1000 + 32 * (i // 3)
        seen, cover = pixels[y0:y0 + 32, x0:x0 + 64], hidden[y0:y0 + 32, x0:x0 + 64]
        best = None
        for index in (2 * i, 2 * i + 1):
            for hover in (0, 1):
                want = np.where(r["glow"], r["cells"][14], r["cells"][index]) if hover else r["cells"][index]
                n = int(((seen != want) & ~cover).sum())
                if best is None or n < best[0]:
                    best = (n, index, hover)
        cells.append(best)
    out["buttons"] = "".join(("ok" if n == 0 else f"{n}!") + ("p" if index % 2 else "") + ("h" if hover else "") + " " for n, index, hover in cells).strip()
    out["caption_pixels"] = caption
    return out


def clean(a):
    """True if the frame and all six buttons are exactly the game's artwork."""
    return not any(k in a for k in BANDS) and "!" not in a["buttons"]
