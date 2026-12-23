"""The play catalogue: every function plays one group with the hand-like mouse and writes its verdicts.

Verdicts: works, broken, native (the unpatched game does the same), not tested. "poke" in a note names what was
prepared in the memory of the tool's own hidden game before the hand did the rest.
"""
import json
import struct
import time

import play200
from play200 import HOME, KEEP, MAP, WINDOWS, audit, clean, np

BOOK = HOME / "catalogue.json"
ARMY = 0x511B58
NONE = 0xFFFFFFFF


def verdict(g, step, result, note="", shot=None):
    rows = json.loads(BOOK.read_text(encoding="utf-8")) if BOOK.is_file() else []
    if shot is None:
        shots = sorted(g.shots.glob("*.png"))
        shot = shots[-1].name if shots else ""
    row = dict(step=step, result=result, note=note, build=g.sha[:12], evidence=f"runs/{g.folder.name}/shots/{shot}")
    rows = [r for r in rows if (r["step"], r["build"]) != (step, row["build"])] + [row]
    BOOK.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
    print("VERDICT", step, "=", result.upper(), "|", note, flush=True)
    return result == "works"


def ok(g, step, passed, note="", shot=None):
    return verdict(g, step, "works" if passed else "broken", note, shot)


def frame_ok(g, name="audit"):
    """The audit of the map's frame, the six buttons and the caption box; the pointer parked where it hides nothing."""
    g.aim(900, 700)
    time.sleep(0.5)
    row = g.snap(name)
    a = row.get("audit")
    return bool(a) and clean(a), a


def stale(g):
    """Map pixels that a scroll right and left repaints differently: what the last action left behind.

    Things that move by themselves (armies, buildings, what changes within a second) and the pointer are left out."""
    a = g.look()
    time.sleep(0.7)
    b = g.look()
    before = g.scroll()
    keep = g.cursor()
    n = g.read(g.data() + 0x222E0, "<i")[0]
    g.minimap(5 if before[0] > n // 2 else n - 6, 5 if before[1] > n // 2 else n - 6, 0.5)
    g.minimap(before[0] + 14, before[1] + 8, 0.5)
    g.aim(*keep)
    time.sleep(0.4)
    c = g.look()
    if g.scroll() != before:
        return dict(moved=(before, g.scroll()))
    bad = (b != c) & (a == b)
    bad[:16], bad[1064:], bad[:, :32], bad[:, 1888:] = False, False, False, False
    bad[1000:, 1696:] = False
    x, y = g.cursor()
    bad[max(0, y - 8):y + 56, max(0, x - 8):x + 56] = False
    for thing, r in [(t["at"], 1) for t in g.armies()] + [(t["at"], 3) for t in g.buildings()]:
        px, py = g.pixel_of(*thing)
        if -200 < px < 2100 and -200 < py < 1300:
            bad[max(0, py - 32 - 64 * r):max(0, py + 32 + 64 * r), max(0, px - 32 - 64 * r):max(0, px + 32 + 64 * r)] = False
    n = int(bad.sum())
    if not n:
        return 0
    ys, xs = np.nonzero(bad)
    return [n, [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]]


def day(g):
    return g.read(g.data() + 0x222F6, "<H")[0]


def top_bar(g, x):
    """Bring the bar at the top down and stand on one of its words: 719 system, 818 map, 1168 end of the turn."""
    for y, pause in ((60, 0.3), (6, 0.3), (1, 1.0), (12, 0.4)):
        g.aim(x, y)
        time.sleep(pause)


def end_turn(g, limit=240, windows=None, press=0.4):
    """A real click on "end of the turn"; follows the other sides until the human has the next day. Returns the story."""
    start, begin, story, last, since = day(g), time.monotonic(), [], None, time.monotonic()
    human = g.word(0x5202EC)
    top_bar(g, 1168)
    g.press(1, press, 0.1)
    answered = 0
    while time.monotonic() - begin < limit and g.alive():
        now = (g.word(0x5202EC), g.word(0x5199D8), day(g))
        t = round(time.monotonic() - begin, 1)
        if now != last:
            story.append((t, now[0], hex(now[1]), now[2]))
            last, since = now, time.monotonic()
        if now[2] > start and now[0] == human and now[1] == MAP and time.monotonic() - since > 1.2:
            return dict(ok=True, seconds=t, day=now[2], story=story)
        if now[1] == WINDOWS and time.monotonic() - since > 1.5:
            answered += 1
            if answered > 12:
                break
            story.append((t, (windows or answer)(g, answered)))
            since = time.monotonic()
        time.sleep(0.03)
    return dict(ok=False, alive=g.alive(), story=story)


BATTLE = dict(mode="auto")


KINDS = (("banner", 0x40A954), ("battle", 0x41CE70), ("waits for a click", 0x419DD9), ("offer", 0x447248), ("film", 0x4622DB))


def kind_of(g):
    """Which window is open, from the return addresses on the stack of the game's main thread."""
    stack = g.where()[1]
    for name, va in (KINDS[0], KINDS[1], KINDS[3], KINDS[4], KINDS[2]):
        if va in stack:
            return name
    return "unknown"


def answer(g, n):
    """A window during the turn: "your turn" and films get a click, the battle question an answer, a princess a no.
    Unknown ones: a photograph, Enter, then a click on the usual places of an answer."""
    kind = kind_of(g)
    if kind in ("banner", "film"):
        g.press(1, 0.15, 1.2)
    elif kind == "battle":
        g.frame(f"battle-question-{n}")
        g.aim(*{"auto": (996, 461), "led": (916, 461)}[BATTLE["mode"]])
        time.sleep(0.5)
        g.press(1, 0.3, 1.5)
    elif kind == "offer":
        g.frame(f"offer-{n}")
        g.aim(1167, 619)
        time.sleep(0.4)
        g.press(1, 0.2, 2.0)
    else:
        g.snap(f"window-{n}", stack=[hex(v) for v in g.where()[1]][:12])
        if n % 3 == 1:
            g.key("enter", wait=1.0)
        else:
            g.aim(*((960, 540), (1005, 559))[n % 2])
            g.press(1, 0.15, 1.0)
    return kind

def deselect(g):
    if g.word(ARMY) != NONE:
        g.button(1)
        g.aim(900, 700)


def pick(g, i):
    """Select an army with a click on it; brings it onto the screen first."""
    deselect(g)
    a = g.army(i)
    if not g.on_screen(*a["at"]) or not all(200 < v < 900 for v in g.pixel_of(*a["at"])[1:]):
        g.look_at(*a["at"])
    g.on(*a["at"])
    return g.word(ARMY) == i


def order(g, i, x, y, limit=25):
    """Plan with one click, go with the second; watches the way: every cell, every occupancy word."""
    a0 = g.army(i)
    g.on(x, y)
    plan = g.queue(i)
    out = dict(start=a0["at"], ap=a0["ap"], plan=len(plan), cost=plan[-1][2] if plan else None, end=plan[-1][:2] if plan else None)
    g.frame(f"plan-{i}")
    g.on(x, y, wait=0.05)
    seen, wrong, begin, quiet = [a0["at"]], 0, time.monotonic(), time.monotonic()
    while time.monotonic() - begin < limit and time.monotonic() - quiet < 2.0:
        at = g.army(i)["at"]
        if at != seen[-1]:
            seen.append(at)
            quiet = time.monotonic()
        time.sleep(0.015)
    a1 = g.army(i)
    left = [c for c in seen[:-1] if g.read(g.occupant_at(*c), "<H")[0] == i]
    steps = [max(abs(p[0] - q[0]), abs(p[1] - q[1])) for p, q in zip(seen, seen[1:])]
    out.update(at=a1["at"], ap_left=a1["ap"], cells=len(seen) - 1, longest_step=max(steps or [0]), ghosts=left,
               here=hex(g.read(g.occupant_at(*a1["at"]), "<H")[0]), queue_left=len(g.queue(i)))
    paid = [q[:2] for q in plan if q[2] <= a0["ap"]]
    out["paid"] = len(paid)
    out["ok"] = bool(paid) and a1["at"] == paid[-1] and seen[1:] == paid and not left and out["here"] == hex(i) and max(steps) == 1
    return out


FAR = {3: ((150, 178), (5, 3)), 2: ((128, 40), (4, 4)), 1: ((198, 198), (-4, -3))}


def far(g):
    """Group 1: orders, two days in a row, split and join at three far places."""
    first = {}
    for i, (place, step) in FAR.items():
        g.teleport(i, *place)
        view = g.look_at(*place)
        fine, a = frame_ok(g, f"far-{place[0]}-{place[1]}")
        chosen = pick(g, i)
        goal = place[0] + step[0], place[1] + step[1]
        r = first[i] = order(g, i, *goal)
        fine2, a2 = frame_ok(g, f"walked-{i}")
        print(place, "view", view, "chosen", chosen, r, "stale", stale(g), a if not fine else "", a2 if not fine2 else "", flush=True)
        ok(g, f"1 order at {place}", chosen and r["ok"] and fine and fine2, f"poke: placed there; plan {r['plan']} cells, walked {r['cells']}, AP {r['ap']}->{r['ap_left']}")
    deselect(g)
    t = end_turn(g)
    print("turn", t, flush=True)
    for i, (place, step) in FAR.items():
        chosen = pick(g, i)
        r = order(g, i, *place)
        fine, a = frame_ok(g, f"second-day-{i}")
        print("day", day(g), place, "chosen", chosen, r, a if not fine else "", flush=True)
        ok(g, f"1 second day at {place}", bool(t["ok"]) and chosen and r["ok"] and fine, f"way back, plan {r['plan']}, walked {r['cells']}, AP {r['ap']}->{r['ap_left']}")
    deselect(g)


def seen_cells(g, player=0):
    """How many cells this player has seen."""
    first, _ = g.fog_at(player, 0, 0)
    return int(np.unpackbits(np.frombuffer(g.raw(first, 5000 if g.kind == "world200" else 1300), np.uint8)).sum())


def crossing(g, i=0):
    """Group 1: ways across column and row 100 and 128, where the game's old tables ended."""
    for (x, y), (gx, gy) in (((97, 97), (102, 102)), ((125, 60), (131, 60)), ((60, 125), (60, 131)), ((130, 130), (125, 125))):
        g.rest(i)
        g.teleport(i, x, y)
        chosen, before = pick(g, i), seen_cells(g)
        r = order(g, i, gx, gy)
        fine, a = frame_ok(g, f"cross-{gx}-{gy}")
        new = seen_cells(g) - before
        print((x, y), "chosen", chosen, r, "new cells seen", new, "stale", stale(g), a if not fine else "", flush=True)
        ok(g, f"1 way ({x},{y}) to ({gx},{gy})", chosen and r["ok"] and fine, f"poke: placed there, rested; plan {r['plan']}, walked {r['cells']}, {new} new cells seen")
    deselect(g)


def slot(i):
    return 54 + int(38.4 * i), 1035


def split_join(g, i, dx=-1, dy=0, take=(0,)):
    """Group 1: take units out of an army and put them back, wherever it stands."""
    chosen = pick(g, i)
    a0, x, y = g.army(i), *g.army(i)["at"]
    for k in take:
        g.aim(*slot(k))
        time.sleep(0.3)
        g.press(1, 0.12, 0.6)
    g.frame("units-chosen")
    ids = {a["id"] for a in g.armies()}
    g.on(x + dx, y + dy, wait=1.5)
    g.frame("split")
    fresh = [a for a in g.armies() if a["id"] not in ids]
    a1 = g.army(i)
    cell = g.read(g.occupant_at(x + dx, y + dy), "<H")[0]
    good = chosen and len(fresh) == 1 and sorted(fresh[0]["units"] + a1["units"]) == sorted(a0["units"]) and cell == fresh[0]["id"] and fresh[0]["at"] == (x + dx, y + dy)
    ok(g, f"1 split at {a0['at']}", good, f"{a0['units']} -> {a1['units']} + {[(f['id'], f['at'], f['units']) for f in fresh]}, occupancy {cell:#x}")
    if not fresh:
        return
    pick(g, i)
    g.button(4)
    g.on(x + dx, y + dy, wait=1.5)
    g.frame("joined")
    a2, other = g.army(i), g.army(fresh[0]["id"])
    cells = [hex(g.read(g.occupant_at(*c), "<H")[0]) for c in ((x, y), (x + dx, y + dy))]
    whole = sorted(a2["units"]) == sorted(a0["units"]) or sorted(other["units"]) == sorted(a0["units"])
    fine, a = frame_ok(g, "after-join")
    ok(g, f"1 join at {a0['at']}", whole and fine and "0xffff" in cells, f"{a2['units']} | {other['units']}, occupancy {cells}" + ("" if fine else f" {a}"))
    deselect(g)

# --- group 2: the "Building" buttons
def sites(g):
    """Places for a fortress or a castle: the cell of the army (right top cell) of every foundation of the generated map."""
    raw = np.frombuffer(g.raw(g.terrain_at(0, 0), 2800 * 200), np.uint8).reshape(200, 200, 14)
    tile = raw[:, :, 0].astype(int) | raw[:, :, 1].astype(int) << 8
    return [(int(x), int(y)) for x, y in np.argwhere((tile == 708) | (tile == 712))]


def windows_away(g, name, first="click", limit=6):
    """Photograph and close what is open until the map is back; returns the pictures' names."""
    out = []
    for n in range(limit):
        if g.word(0x5199D8) == MAP and not film(g):
            break
        shot = g.frame(f"{name}-{n}")
        out.append((shot and shot["png"].split("\\")[-1], hex(g.word(0x5199D8)), kind_of(g)))
        g.press(1, 0.15, 1.2) if (n % 2 == 0) == (first == "click") else g.key("enter", wait=1.2)
    return out


def film(g):
    """True while the film player (4620F0..462300, 464640..4646A0) is on the stack."""
    return any(0x4620F0 <= v < 0x462320 or 0x464500 <= v < 0x464800 for v in g.where()[1])


def build(g, i, n, name, at=None, wait=1.0, watch=4):
    """Press "Building" button n for the selected army; optionally choose a cell; photograph films and messages on the way."""
    if g.word(0x511B58) != i:
        pick(g, i)
    before = g.army(i), {b["id"] for b in g.buildings()}, g.look().copy()
    if g.widgets(0x511D40)[4][0] < 0 or not building_menu(g):
        g.button(5)
    g.craft(n, wait=wait)
    if at:
        g.over(*at)
        g.frame(f"{name}-choose")
        g.press(1, 0.1, 0.3)
    shots, begin = [], time.monotonic()
    while time.monotonic() - begin < watch:
        shots.append((round(time.monotonic() - begin, 1), hex(g.word(0x5199D8)), film(g), g.st()["shown"]))
        time.sleep(0.5)
    g.frame(f"{name}-shown")
    seen = windows_away(g, name)
    after = g.army(i)
    fresh = [b for b in g.buildings() if b["id"] not in before[1]]
    return dict(ap=(before[0]["ap"], after["ap"]), at=(before[0]["at"], after["at"]), windows=seen, watched=sorted(set(s[1:] for s in shots), key=str), new=fresh)


def building_menu(g):
    """True while the six "Building" buttons are shown instead of the action bar (compared with the action bar's own artwork)."""
    a = audit(g.look(), g.cursor())
    return "!" in a["buttons"]

# --- group 4: the two menus of the top bar
TABS = dict(system=719, map=818)
ROWS = dict(system=("mission", "surrender", "save", "load", "options", "quit"), map=("all", "buildings", "units", "none"))
CLOSE = dict(surrender=(1005, 559), quit=(1005, 559), save=(884, 677), load=(884, 677), options=(1071, 567))


def choose(g, tab, row, name=None):
    """Pull a menu down with the held button and let go over one of its lines."""
    x, y = TABS[tab], 61 + 22 * ROWS[tab].index(row)
    top_bar(g, x)
    g.put("buttons", 1)
    time.sleep(0.5)
    g.aim(x, y)
    g.aim(x - 14, y)
    time.sleep(0.4)
    g.frame(name or f"menu-{row}-line")
    g.put("buttons", 0)
    time.sleep(1.5)


def filter_of(g):
    d, p = g.data(), g.word(0x5202EC)
    return g.word(0x511FF0), g.word(d + p * 0x58F + 0x2230F)


def menus(g):
    """Every line of both menus except saving, loading and leaving, which have their own steps."""
    for row in ("none", "units", "buildings", "all"):
        choose(g, "map", row)
        fine, a = frame_ok(g, f"filter-{row}")
        now = filter_of(g)
        want = dict(none=(None, 0), units=(2, 1), buildings=(4, 1), all=(7, 1))[row]
        good = now[1] == want[1] and (want[0] is None or now[0] == want[0])
        ok(g, f"4 map menu: {row}", good and fine, f"filter {now}" + ("" if fine else f" {a}"))
    for row in ("mission", "surrender", "save", "load", "options", "quit"):
        choose(g, "system", row)
        opened = g.word(0x5199D8), kind_of(g)
        g.frame(f"window-{row}")
        stack = [hex(v) for v in g.where()[1]][:7]
        if row in CLOSE:
            g.aim(*CLOSE[row])
            time.sleep(0.4)
            g.press(1, 0.2, 1.5)
        else:
            windows_away(g, row)
        back = g.word(0x5199D8) == MAP
        fine, a = frame_ok(g, f"after-{row}")
        left = stale(g) if back else "window open"
        ok(g, f"4 system menu: {row} opens and closes", opened[0] == WINDOWS and back and fine, f"stale {left}, stack {stack}" + ("" if fine else f" {a}"))

LETTERS = dict(a=30, b=48, c=46, d=32, e=18, t=20, w=17, o=24, n=49, s=31)


def slot_files(g):
    return {str(f.relative_to(g.folder)): (f.stat().st_size, f.stat().st_mtime_ns) for d in ("world200", "save") for f in (g.folder / d).glob("*") if f.is_file()}


def state_key(g):
    """What a save must bring back: day, armies with units and movement points, buildings, both players' seen cells, all map planes."""
    import hashlib
    ground = np.frombuffer(g.raw(g.data() + 0x90000, 560000), np.uint8).reshape(-1, 14)[:, :6].tobytes()  # without the two running timers of a cell
    planes = {name: hashlib.sha256(ground if name == "terrain" else g.raw(g.data() + at, n)).hexdigest()[:12] for name, at, n in (("terrain", 0, 0), ("occupancy", 0x120000, 80000), ("traps", 0x134000, 40000), ("fog", 0x13E000, 25000))}
    return dict(day=day(g), armies=[(a["id"], a["at"], a["owner"], a["units"], a["ap"]) for a in g.armies()],
                buildings=[(b["id"], b["at"], b["owner"], b["kind"], b["left"]) for b in g.buildings()], seen=[seen_cells(g, p) for p in (0, 1)], **planes)


def ground(g):
    """Tile, overlay and road word of every cell, indexed [x, y]."""
    return np.frombuffer(g.raw(g.terrain_at(0, 0), 560000), np.uint8).reshape(200, 200, 14)[:, :, :6].copy().view("<u2")


def save_load(g, row=2, name="twotwo"):
    """Group 4: save by hand, change the game, load by hand: the saved game is back and goes on."""
    files = slot_files(g)
    for a in g.armies(0):
        g.rest(a["id"])  # poke
    kept, map0 = state_key(g), ground(g)
    choose(g, "system", "save")
    g.aim(968, 448 + 22 * row)
    time.sleep(0.3)
    g.press(1, 0.15, 0.8)
    for _ in range(12):
        g.key("back", hold=0.12, wait=0.12)
    for letter in name:
        g.key(LETTERS[letter], hold=0.08, wait=0.15)
    g.frame("save-named")
    g.aim(968, 676)
    time.sleep(0.3)
    g.press(1, 0.2, 2.5)
    fresh = {k: v[0] for k, v in slot_files(g).items() if files.get(k) != v}
    extra = windows_away(g, "after-save") if g.word(0x5199D8) != MAP else []
    fine, a = frame_ok(g, "saved")
    ok(g, "4 save by hand", bool(fresh) and fine and not extra, f"slot {row}, files {fresh} {extra}" + ("" if fine else f" {a}"))
    i = g.armies(0)[0]["id"]
    g.rest(i)  # poke
    x, y = g.army(i)["at"]
    pick(g, i)
    r = order(g, i, x - 2, y - 2)
    deselect(g)
    changed, map1 = state_key(g) != kept, ground(g)
    choose(g, "system", "load")
    g.aim(968, 448 + 22 * row)
    time.sleep(0.3)
    g.press(1, 0.15, 0.8)
    g.frame("load-chosen")
    g.aim(968, 676)
    time.sleep(0.3)
    g.press(1, 0.2, 3.0)
    g.frame("load-pressed")
    seen = [(hex(g.word(0x5199D8)), kind_of(g))]
    if g.word(0x5199D8) != MAP:
        seen += windows_away(g, "after-load")
    now = state_key(g)
    wrong = {k: (str(kept[k])[:90], str(now[k])[:90]) for k in kept if kept[k] != now[k]}
    map2 = ground(g)
    if "terrain" in wrong:  # which cells: before the save, before the load, after the load
        cells = np.argwhere((map0 != map2).any(2))
        wrong["terrain"] = len(cells), [((int(x), int(y)), map0[x, y].tolist(), map1[x, y].tolist(), map2[x, y].tolist()) for x, y in cells[:8]]
    fine, a = frame_ok(g, "loaded")
    ok(g, "4 load by hand", changed and not wrong and fine, f"order before {r['ok']}; differences {wrong}; windows {seen}" + ("" if fine else f" {a}"))
    pick(g, i)
    r = order(g, i, x + 2, y + 2)
    deselect(g)
    ok(g, "4 the loaded game goes on: order", r["ok"], f"{r}")
    return i


def builders(g, i, n=8):
    """poke: the first units of an army become builders (kind 17); every trap and every building uses one up."""
    a = g.army(i)
    for k in range(min(n, len(a["units"]))):
        g.poke(a["va"] + 6 + 0x1F * k, struct.pack("<h", 17))
    g.rest(i)


def builder(g, i=3, place=(126, 43), site=(123, 43), second=(137, 72)):
    """Group 2: trap, its question, treasure, Keep, fortress and castle far from the start."""
    x, y = place
    deselect(g)
    if g.army(i)["at"] != place:
        g.teleport(i, *place)
    builders(g, i)
    pick(g, i)
    r = build(g, i, 2, "trap", at=(x - 1, y))
    fine, a = frame_ok(g, "trap-set")
    ok(g, "2 trap", g.cell(x - 1, y)["trap"] == 1 and fine and len(r["windows"]) >= 1, f"film seen {any(w[1] for w in r['watched'])}, AP {r['ap']}, builders left {g.army(i)['units'].count(17)}")
    for name, at, want in (("arrow leaves it", (889, 579), 1), ("STOP covers it", (1012, 584), 0)):
        g.on(x - 1, y, wait=1.5)
        g.aim(*at)
        time.sleep(0.4)
        g.frame("question-" + name.split()[0])
        g.press(1, 0.2, 2.0)
        extra = windows_away(g, "question-" + name.split()[0])
        fine, a = frame_ok(g, "answered-" + name.split()[0])
        there = place if want else (x - 1, y)  # the army walks onto the pit to cover it
        ok(g, f"2 own trap: {name}", g.cell(x - 1, y)["trap"] == want and fine and g.army(i)["at"] == there, f"trap byte {g.cell(x - 1, y)['trap']}, army at {g.army(i)['at']}, stale {stale(g)} {extra}")
    dig(g, i)
    for n, name, who, where in ((4, "Keep", i, place), (5, "fortress", 1, site), (6, "castle", 2, second)):
        construct(g, who, n, name, where)


def dig(g, i):
    """Group 2: dig where nothing is, then where the ground says so (poke: tile 752 below the army)."""
    x, y = g.army(i)["at"]
    for name, tile in (("nothing there", None), ("a place to dig (poke: tile 752)", 752)):
        if tile:
            g.poke(g.terrain_at(x, y), struct.pack("<H", tile))
        builders(g, i, 1)
        r = build(g, i, 3, "dig" if tile is None else "find", watch=5)
        fine, a = frame_ok(g, "dug")
        ok(g, f"2 treasure: {name}", fine and g.alive() and (tile is None or bool(r["windows"])), f"{r['watched']} windows {r['windows']}, AP {r['ap']}, tile now {g.cell(x, y)['tile']}, units {g.army(i)['units']}")


def construct(g, i, n, name, where):
    """Group 2: one building; the whole army moves in."""
    deselect(g)
    if g.army(i)["at"] != where:
        g.teleport(i, *where)
    builders(g, i)
    n0 = len(g.army(i)["units"])
    pick(g, i)
    r = build(g, i, n, name, watch=3)
    fine, a = frame_ok(g, f"{name}-built")
    spots = [(bx, by, hex(g.read(g.occupant_at(bx, by), "<H")[0])) for b in r["new"] for bx in range(b["at"][0] - 1, b["at"][0] + 3) for by in range(b["at"][1] - 1, b["at"][1] + 3) if g.read(g.occupant_at(bx, by), "<H")[0] != 0xFFFF]
    inside = sum(g.read(r["new"][0]["va"] + 0x12 + 0x1F * k, "<h")[0] != -1 for k in range(10)) if r["new"] else 0
    ok(g, f"2 build a {name} at {where}", len(r["new"]) == 1 and fine and inside == n0,
       f"{[{k: v for k, v in b.items() if k != 'va'} for b in r['new']]}, {n0} units before, {inside} inside, army record {g.army(i)['units']}, occupancy {spots}, windows {r['windows']}, stale {stale(g)}" + ("" if fine else f" {a}"))
    deselect(g)

# --- group 5: battles
def attack(g, i, goal, mode="auto", name="attack"):
    """Order an army onto an enemy beside it; answer the question; report who is left and how the map looks afterwards."""
    foes = [(a["id"], a["at"], len(a["units"])) for a in g.armies(1)]
    pick(g, i)
    mine = g.army(i)
    g.on(*goal, wait=1.5)
    if g.word(0x5199D8) == MAP and kind_of(g) != "battle":
        g.on(*goal, wait=2.0)
    for _ in range(40):
        if g.word(0x5199D8) == WINDOWS:
            break
        time.sleep(0.2)
    g.frame(f"{name}-question")
    kind = kind_of(g)
    out = dict(kind=kind, owner=hex(g.word(0x5199D8)), stack=[hex(v) for v in g.where()[1]][:8])
    if kind == "battle":
        g.aim(*{"auto": (996, 461), "led": (916, 461)}[mode])
        time.sleep(0.4)
        g.press(1, 0.3, 2.0 if mode == "auto" else 8.0)
        g.frame(f"{name}-{mode}")
        if mode == "led":
            out["led"] = hex(g.word(0x5199D8)), kind_of(g), [hex(v) for v in g.where()[1]][:8]
            return out
        out["windows"] = windows_away(g, name)
    out.update(mine=(len(mine["units"]), len(g.army(i)["units"]), g.army(i)["at"]), foes=(foes, [(a["id"], a["at"], len(a["units"])) for a in g.armies(1)]))
    return out

# --- group 3: castle, Keep, harbour. Places inside a 640x480 window are given in its own pixels.
CASTLE = 0x422020


def inside(g, x, y, wait=1.0, press=True):
    g.aim(640 + x, 300 + y)
    time.sleep(0.4)
    if press:
        g.press(1, 0.15, wait)


def castle_line(g, x, y, sub=None):
    """The castle's own menu, pulled down with the held button; sub is a line of "build"."""
    g.aim(1210, 345)
    time.sleep(0.4)
    g.put("buttons", 1)
    time.sleep(0.6)
    g.aim(640 + x, 300 + y)
    time.sleep(0.5)
    if sub:
        g.aim(640 + sub[0], 300 + y)
        g.aim(640 + sub[0], 300 + sub[1])
        time.sleep(0.4)
    g.frame("castle-menu")
    g.put("buttons", 0)
    time.sleep(2.0)
    g.frame("castle-menu-chosen")


def castle(g, i=0):
    """Group 3: the own castle by a real click, its rooms, its menu, troops out of the barracks, the way out."""
    b = g.building(i)
    x, y = b["at"]
    deselect(g)
    g.look_at(x, y)
    g.on(x, y, wait=3.0)
    ok(g, "3 castle opens by a click", g.word(0x5199D8) == CASTLE, f"castle {i} at {b['at']}")
    for name, door, out in (("barracks", (189, 400), (88, 450)), ("court", (318, 140), (41, 78)), ("peasants", (555, 438), (88, 450))):
        inside(g, *door, wait=2.5)
        opened = g.word(0x5199D8)
        g.frame("room-" + name)
        inside(g, *out, wait=2.0)
        ok(g, f"3 room {name}", opened == WINDOWS and g.word(0x5199D8) == CASTLE, f"opened {opened:#x}, back in the castle {g.word(0x5199D8) == CASTLE}")
    held = [g.read(b["va"] + 0x12 + 0x1F * k, "<h")[0] for k in range(10)]
    ids = {a["id"] for a in g.armies()}
    if any(u != -1 for u in held):
        inside(g, 189, 400, wait=2.5)
        for k in range(sum(u != -1 for u in held)):
            inside(g, 142 + 71 * k, 107, 0.6)
        g.frame("chosen")
        inside(g, 553, 450, 1.5)
        g.frame("sent-out")
        inside(g, 88, 450, 2.0)
    fresh = [a for a in g.armies() if a["id"] not in ids]
    now = [g.read(b["va"] + 0x12 + 0x1F * k, "<h")[0] for k in range(10)]
    if any(u != -1 for u in held):
        good = len(fresh) == 1 and sorted(fresh[0]["units"]) == sorted(u for u in held if u != -1) and g.read(g.occupant_at(*fresh[0]["at"]), "<H")[0] == fresh[0]["id"]
        ok(g, "3 troops leave the castle", good, f"garrison {held} -> {now}, new army {[(a['id'], a['at'], a['units']) for a in fresh]}")
    inside(g, 69, 455, 3.0)
    fine, a = frame_ok(g, "castle-left")
    left = stale(g) if g.word(0x5199D8) == MAP else "no map"
    ok(g, "3 way out of the castle", g.word(0x5199D8) == MAP and fine, f"stale {left}" + ("" if fine else f" {a}"))


def keep(g, i):
    """Group 3: a click on a Keep while it is being built, then the finished one (poke: no turns left) and two units sent out."""
    b = g.building(i)
    deselect(g)
    g.look_at(*b["at"])
    if b["left"]:
        g.on(*b["at"], wait=2.0)
        g.frame("keep-unfinished")
        g.aim(889, 579)  # the arrow: go on building
        time.sleep(0.3)
        g.press(1, 0.15, 1.5)
        fine, a = frame_ok(g, "keep-asked")
        ok(g, "3 Keep while it is built: message", fine and g.building(i)["left"] == b["left"], f"{b['left']} left")
        g.poke(b["va"] + 0x10, struct.pack("<h", 0))
    units = lambda: [g.read(b["va"] + 0x12 + 0x1F * k, "<h")[0] for k in range(10)]
    held, ids = units(), {a["id"] for a in g.armies()}
    g.aim(900, 760)
    g.on(*b["at"], wait=2.5)
    opened = g.word(0x5199D8)
    inside(g, 270, 168, 0.8)
    inside(g, 356, 168, 0.8)
    g.frame("keep-chosen")
    inside(g, 392, 338, 1.5)  # the arrows: send them out
    if g.word(0x5199D8) != MAP:
        inside(g, 225, 338, 1.5)
    fresh = [a for a in g.armies() if a["id"] not in ids]
    fine, a = frame_ok(g, "keep-left")
    good = opened == KEEP and len(fresh) == 1 and len(fresh[0]["units"]) == 2 and g.read(g.occupant_at(*fresh[0]["at"]), "<H")[0] == fresh[0]["id"]
    ok(g, "3 Keep opens, two units leave, map afterwards", good and fine, f"{held} -> {units()}, new army {[(q['id'], q['at'], q['units']) for q in fresh]}, stale {stale(g)}" + ("" if fine else f" {a}"))

def harbour(g, x, y):
    """Group 3: a harbour beyond column 100 (poke: the generated map has none); its panel stays while the right button is held."""
    before = g.read(g.data() + 0x8F286, "<2i")
    g.poke(g.data() + 0x8F286, struct.pack("<2i", x, y))
    g.reveal(g.word(0x5202EC), x - 9, y - 9, x + 9, y + 9)
    g.look_at(x, y)
    g.over(x, y)
    a = g.look().copy()
    g.put("buttons", 2)
    time.sleep(1.5)
    g.frame("harbour-open")
    box = g.opened(a)
    g.put("buttons", 0)
    time.sleep(1.2)
    fine, au = frame_ok(g, "harbour-closed")
    ok(g, f"3 harbour panel at ({x},{y})", box is not None and fine, f"the map's own harbour {before}; window {box}, stale {stale(g)}")
    g.poke(g.data() + 0x8F286, struct.pack("<2i", *before))

# --- group 5 again: a battle led by hand. The battle record hangs at [0x532048]: 22 units of 0x1F bytes from +0x354.
def fighters(g):
    b = g.word(0x532048)
    rows = [g.read(b + 0x354 + 0x1F * k, "<h6Bxx") for k in range(22)]
    raw = [g.raw(b + 0x354 + 0x1F * k, 10) for k in range(22)]
    return [dict(k=k, kind=r[0], side=w[2], at=(w[4], w[6]), ap=w[8], left=w[9]) for k, (r, w) in enumerate(zip(rows, raw)) if r[0] != -1]


def led(g, i, goal):
    """Lead a battle: a unit moves, the turn goes to the computer and comes back, then retreat."""
    r = attack(g, i, goal, "led", "led")
    print("led", r, flush=True)
    g.press(1, 0.2, 1.5)
    buttons = g.widgets(0x514B78, 6)
    spot = lambda c, w: (416 + 64 * c, 153 + 64 * w)
    side = g.word(0x5202EC)
    first = fighters(g)
    mine = [f for f in first if f["side"] == side]
    foes = [f for f in first if f["side"] != side]
    for f in sorted(mine, key=lambda q: q["kind"] != 1)[:4]:  # some kinds stand still on their first turn
        step = 2 if foes and foes[0]["at"][0] > f["at"][0] else -2
        g.aim(*spot(*f["at"]))
        g.press(1, 0.15, 0.8)
        g.aim(*spot(f["at"][0] + step, f["at"][1]))
        time.sleep(0.4)
        g.press(1, 0.15, 3.0)
        second = fighters(g)
        moved = next((q for q in second if q["k"] == f["k"]), None)
        if moved and moved["at"] != f["at"]:
            break
    g.frame("led-moved")
    x, y = buttons[5]
    g.aim(x + 20, max(3, y + 6))
    time.sleep(0.6)
    g.frame("led-end-turn")
    g.press(1, 0.2, 1.0)
    begin = time.monotonic()
    while time.monotonic() - begin < 40 and g.word(0x5199D8) != MAP:
        now = fighters(g)
        if [(q["k"], q["at"]) for q in now if q["side"] != side] != [(q["k"], q["at"]) for q in second if q["side"] != side]:
            break
        time.sleep(0.3)
    back = lambda: g.word(0x5199D8) == MAP or g.word(g.word(0x532048) + 0x344) == side and any(0x42E3C0 <= v <= 0x42E57D for v in g.where(0x1800)[1])
    g.until(back, 60, 0.3)
    time.sleep(1.5)
    g.frame("led-computer")
    third = fighters(g) if g.word(0x5199D8) != MAP else []
    came = [(q["k"], q["at"]) for q in third if q["side"] != side] != [(q["k"], q["at"]) for q in second if q["side"] != side]
    ok(g, "5 led battle: a unit moves", bool(moved) and moved["at"] != f["at"], f"{f} -> {moved}, buttons {buttons}")
    ok(g, "5 led battle: the computer's turn", came, f"foes {[(q['k'], q['at']) for q in foes]} -> {[(q['k'], q['at'], q['left']) for q in third if q['side'] != side]}")
    if g.word(0x5199D8) != MAP:
        g.press(1, 0.15, 1.5)
        x, y = g.widgets(0x514B78, 6)[4]
        g.aim(x + 20, y + 20)
        time.sleep(0.5)
        g.press(1, 0.3, 1.5)
        g.frame("led-retreat")
        g.aim(858, 555)
        time.sleep(0.5)
        g.press(1, 0.3, 4.0)
    seen = windows_away(g, "led-result")
    fine, a = frame_ok(g, "led-map")
    ok(g, "5 led battle: retreat, map afterwards", g.word(0x5199D8) == MAP and fine and g.alive(), f"windows {seen}, stale {stale(g)}" + ("" if fine else f" {a}"))


def beside(g, x, y):
    for dx, dy in ((1, 1), (-1, 1), (1, 0), (0, 1), (-1, 0), (0, -1), (1, -1), (-1, -1)):
        if g.cell(x + dx, y + dy)["unit"] == "0xffff":
            return x + dx, y + dy


def battles(g):
    """Group 5 on a fresh game: automatic attack, led battle, a turn with the computer's attack, the computer's castle."""
    foe = next(a for a in g.armies(1) if len(a["units"]) == 2)
    g.teleport(3, *beside(g, *foe["at"]))
    r = attack(g, 3, foe["at"], "auto", "small")
    fine, a = frame_ok(g, "after-small")
    won = not any(q["id"] == foe["id"] and q["units"] for q in g.armies(1))
    ok(g, "5 automatic attack on an army", r["kind"] == "battle" and won and fine, f"{r['mine']}, foes {r['foes'][1]}, stale {stale(g)}" + ("" if fine else f" {a}"))
    foe = next(a for a in g.armies(1) if len(a["units"]) == 4)
    g.teleport(1, *beside(g, *foe["at"]))
    led(g, 1, foe["at"])
    deselect(g)
    t = end_turn(g, 150)
    fine, a = frame_ok(g, "after-turn")
    ok(g, "5 the computer's turn beside its castle", t["ok"] and fine, f"{t['story']}, stale {stale(g)}" + ("" if fine else f" {a}"))
    x, y = g.building(1)["at"]
    i = max(g.armies(0), key=lambda q: len(q["units"]))["id"]
    unit = bytearray(g.raw(g.army(i)["va"] + 6, 0x1F))
    struct.pack_into("<h", unit, 0, 16)
    for k in range(10):
        g.poke(g.army(i)["va"] + 6 + 0x1F * k, bytes(unit))
    g.rest(i)
    g.teleport(i, *beside(g, x, y + 1))
    g.look_at(x, y)
    before = g.building(1)["owner"]
    r = attack(g, i, (x, y + 1), "auto", "siege")
    seen = windows_away(g, "siege")
    fine, a = frame_ok(g, "after-siege")
    ok(g, "5 attack on the computer's castle", r["kind"] == "battle" and fine, f"poke: ten strong units; owner {before} -> {g.building(1)['owner']}, {r['mine']}, windows {seen}, stale {stale(g)}" + ("" if fine else f" {a}"))


def leave(g):
    """Group 4: leaving the game through the system menu ends the program without a crash."""
    choose(g, "system", "quit")
    g.aim(912, 556)
    time.sleep(0.4)
    g.frame("quit-yes")
    g.press(1, 0.2, 1.0)
    gone = not g.until(lambda: False, 6)
    ok(g, "4 leaving the game", not g.alive() and not g.crashes(), f"process ended {not g.alive()}, crashes {g.crashes()[:3]}")


# --- group 6: many days
def days(g, n=30, seed=7):
    """End the turn n times with a real click, with a short order before it; memory, handles and the length of the computer's turns."""
    import random
    rng, rows, begin, broken = random.Random(seed), [], g.telemetry(), 0
    for _ in range(n):
        who = [a for a in g.armies(0) if a["ap"] >= 8]
        note = None
        if who:
            a = rng.choice(who)
            x, y = a["at"]
            goal = next(((gx, gy) for gx, gy in ((x + rng.randint(-4, 4), y + rng.randint(-3, 3)) for _ in range(20))
                         if 1 <= gx < 199 and 1 <= gy < 199 and (gx, gy) != (x, y) and g.cell(gx, gy)["unit"] == "0xffff"), None)
            if goal and pick(g, a["id"]) and g.on_screen(*goal):
                r = order(g, a["id"], *goal, limit=12)
                note = r["ok"]
                broken += not r["ok"]
            deselect(g)
        t = end_turn(g, 200)
        fine, au = frame_ok(g, f"day-{day(g)}")
        m = g.telemetry() if g.alive() else {}
        rows.append((day(g), t["ok"], t.get("seconds"), note, fine, m.get("private_bytes", 0) // 1024, m.get("handles")))
        if not t["ok"] or not g.alive():
            print("stopped", t, g.crashes()[:10], flush=True)
            break
    end = g.telemetry() if g.alive() else {}
    seconds = [r[2] for r in rows if r[2]]
    print(rows, flush=True)
    grow = (end.get("private_bytes", 0) - begin["private_bytes"]) // 1024
    ok(g, f"6 {n} days in a row", len(rows) == n and all(r[1] and r[4] for r in rows),
       f"day {day(g)}, turn {min(seconds)}..{max(seconds)} s, private memory {grow:+} KB, handles {begin['handles']} -> {end.get('handles')}, orders not as planned {broken}")


# --- group 7: speed
def cpu(g):
    import ctypes
    t = [ctypes.c_ulonglong() for _ in range(4)]
    play200.KERNEL.GetProcessTimes(ctypes.c_void_p(g.handle), *(ctypes.byref(v) for v in t))
    return (t[2].value + t[3].value) / 1e4  # milliseconds


def speed(g, rounds=4):
    """Processor time of one scroll step on seen ground and steps per second while the arrow key is held."""
    g.reveal(g.word(0x5202EC))
    n = g.read(g.data() + 0x222E0, "<i")[0]
    g.aim(900, 700)
    g.minimap(n // 2, n // 2)
    g.aim(900, 700)
    time.sleep(1)
    c, t = cpu(g), time.perf_counter()
    time.sleep(4)
    idle = (cpu(g) - c) / ((time.perf_counter() - t) * 1000)
    out = {}
    for pair in (("right", "left"), ("down", "up")):
        steps = used = lasted = 0
        for k in range(rounds * 2):
            a, c, t = g.scroll(), cpu(g), time.perf_counter()
            g.put("key", play200.SCAN[pair[k % 2]])
            time.sleep(0.6)
            g.put("key", 0)
            time.sleep(0.15)
            b, c2, t2 = g.scroll(), cpu(g), time.perf_counter()
            moved = abs(a[0] - b[0]) + abs(a[1] - b[1])
            steps, used, lasted = steps + moved, used + c2 - c - idle * (t2 - t) * 1000, lasted + 0.6
        out[pair[0]] = dict(steps=steps, per_second=round(steps / lasted, 1), cpu_ms_per_step=round(used / max(1, steps), 2))
    return dict(idle_cpu=round(idle, 3), **out)

# --- comparisons with the standard build
def south(g):
    """The 24-pixel strip below the last row of the map with the view at the south edge: columns that stay black over seen ground."""
    n, p = g.read(g.data() + 0x222E0, "<i")[0], g.word(0x5202EC)
    g.reveal(p, n // 2 - 9, n - 12, n // 2 + 5, n - 1)
    g.minimap(n // 2, n - 3)
    g.aim(900, 500)
    time.sleep(0.8)
    g.frame("south-edge")
    (sx, sy), a = g.scroll(), g.look()
    rows = []
    for k in range(26):
        c = g.cell(sx + k, n - 1)
        black = float((a[1040:1064, 32 + 64 * k:96 + 64 * k] == 0).mean())
        above = float((a[1016:1040, 32 + 64 * k:96 + 64 * k] == 0).mean())
        rows.append((sx + k, c["tile"], c["seen"], round(above, 2), round(black, 2)))
    return dict(view=(sx, sy), size=n, black_below_seen=[r for r in rows if r[2] and r[4] > 0.5], drawn=sum(r[4] < 0.1 for r in rows), seen=sum(r[2] for r in rows))


def mission(g):
    """The first line of the system menu: does anything open?"""
    before = g.look().copy()
    choose(g, "system", "mission")
    g.frame("mission-line")
    out = dict(renderer=hex(g.word(0x5199D8)), window=g.opened(before), stack=[hex(v) for v in g.where()[1]][:6])
    out["closed"] = windows_away(g, "mission")
    return out


def compare(g):
    return dict(speed=speed(g), south=south(g), mission=mission(g))