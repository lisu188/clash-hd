"""The play catalogue: every function plays one group with the hand-like mouse and writes its verdicts.

Verdicts: works, broken, native (the unpatched game does the same), not tested. "poke" in a note names what was
prepared in the memory of the tool's own hidden game before the hand did the rest.
"""
import json
import struct
import time

import play200
from tactical import fighters, move as move_fighter, turn_banner
from play200 import HOME, KEEP, MAP, WINDOWS, audit, clean, np

BOOK = HOME / "catalogue.json"
LAST = []
ARMY = 0x511B58
NONE = 0xFFFFFFFF


def verdict(g, step, result, note="", shot=None):
    if shot is None:
        shots = sorted(g.shots.glob("*.png"))
        shot = shots[-1].name if shots else ""
    row = dict(step=step, result=result, note=note, build=g.sha[:12], evidence=f"runs/{g.folder.name}/shots/{shot}")
    lock, end = BOOK.with_suffix(".lock"), time.monotonic() + 10
    while time.monotonic() < end:  # two runs may write at the same time
        try:
            lock.mkdir()
            break
        except FileExistsError:
            time.sleep(0.05)
    rows = json.loads(BOOK.read_text(encoding="utf-8")) if BOOK.is_file() else []
    rows = [r for r in rows if (r["step"], r["build"]) != (step, row["build"])] + [row]
    BOOK.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
    LAST[:] = [step]
    try:
        lock.rmdir()
    except OSError:
        pass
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


PLAIN = (0, 4)  # level grass and level sand; every generated map has them
try:
    from src.world200.landscape import LAND, WOODS
    EASY = tuple(sorted(set(LAND) - set(WOODS)))  # also shores, single trees, puddles: good enough to walk on
except ImportError:
    EASY = PLAIN


def ground(g):
    """Tile, overlay and road word of every cell, indexed [x, y]."""
    return np.frombuffer(g.raw(g.terrain_at(0, 0), 560000), np.uint8).reshape(200, 200, 14)[:, :, :6].copy().view("<u2")


def me(g):
    return g.word(0x5202EC)


def foes(g):
    return [a for a in g.armies() if a["owner"] != me(g)]


def their_castles(g):
    return [b for b in g.buildings() if b["owner"] != me(g)]


def team(g):
    """Own armies by size: scout (smallest), pair, some, many (largest)."""
    rows = sorted(g.armies(me(g)), key=lambda a: len(a["units"]))
    if len(rows) < 4:
        raise ValueError(f"needs a new game with four own armies, found {len(rows)}")
    return dict(scout=rows[0]["id"], pair=rows[1]["id"], some=rows[-2]["id"], many=rows[-1]["id"])


def plain(g, words_ok=PLAIN):
    """[x, y] is true where the ground is level, without road, and nobody stands."""
    n = g.read(g.data() + 0x222E0, "<i")[0]
    words = ground(g)[:n, :n]
    taken = np.frombuffer(g.raw(g.occupant_at(0, 0), 80000), "<u2").reshape(200, 200)[:n, :n]
    return np.isin(words[:, :, 0], words_ok) & (words[:, :, 1] == 0xFFFF) & (words[:, :, 2] == 0xFFFF) & (taken == 0xFFFF)


def open_ground(g, near, radius=3, column=None, row=None, away=14, easy=False):
    """The level place nearest to `near`: a square of free plain cells, `away` cells from every foreign army and building."""
    free = plain(g, EASY if easy else PLAIN)
    n, k = len(free), 2 * radius + 1
    total = np.zeros((n + 1, n + 1), int)
    total[1:, 1:] = free.cumsum(0).cumsum(1)
    whole = np.zeros((n, n), bool)
    whole[radius:n - radius, radius:n - radius] = total[k:, k:] - total[:-k, k:] - total[k:, :-k] + total[:-k, :-k] == k * k
    bad = [t["at"] for t in foes(g) + their_castles(g)]
    spots = [(x, y) for x, y in np.argwhere(whole).tolist() if (column is None or x == column) and (row is None or y == row)
             and all(max(abs(x - a), abs(y - b)) >= away for a, b in bad)]
    return min(spots, key=lambda s: max(abs(s[0] - near[0]), abs(s[1] - near[1])), default=None)


def far(g):
    """Group 1: orders, two days in a row, at three far places; the last one is the south-east corner."""
    n, who = g.read(g.data() + 0x222E0, "<i")[0], team(g)
    first = {}
    for role, near in (("many", (3 * n // 4, 8 * n // 9)), ("pair", (16 * n // 25, n // 5)), ("some", (n - 2, n - 2))):
        i, place = who[role], open_ground(g, near, easy=True)
        goal = place[0] + 3, place[1] + 2
        first[i] = place, goal
        g.teleport(i, *place)
        view = g.look_at(*place)
        fine, a = frame_ok(g, f"far-{place[0]}-{place[1]}")
        chosen = pick(g, i)
        r = order(g, i, *goal)
        fine2, a2 = frame_ok(g, f"walked-{i}")
        print(place, "view", view, "chosen", chosen, r, a if not fine else "", a2 if not fine2 else "", flush=True)
        ok(g, f"1 order at {place}", chosen and r["ok"] and fine and fine2, f"poke: placed there; plan {r['plan']} cells, walked {r['cells']}, AP {r['ap']}->{r['ap_left']}, stale {stale(g)}")
    deselect(g)
    t = end_turn(g)
    for i, (place, goal) in first.items():
        g.look_at(*place)  # the army may stand at the edge of the former view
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


def crossing(g, i):
    """Group 1: straight ways across column and row 100 and 128, where the game's old tables ended, and one across both."""
    n = g.read(g.data() + 0x222E0, "<i")[0]
    ways = []
    for b in [b for b in (100, 128) if b + 4 < n]:
        for spot, dx, dy in ((open_ground(g, (b, n // 3), column=b, easy=True), 3, 0), (open_ground(g, (n // 3, b), row=b, easy=True), 0, 3)):
            if spot:
                ways.append(((spot[0] - dx, spot[1] - dy), (spot[0] + dx, spot[1] + dy)))
    spot = open_ground(g, (100, 100), easy=True)
    if spot and max(abs(spot[0] - 100), abs(spot[1] - 100)) <= 2:
        ways.append(((spot[0] - 3, spot[1] - 3), (spot[0] + 2, spot[1] + 2)))
    for (x, y), goal in ways:
        g.rest(i)
        if g.army(i)["at"] != (x, y):
            g.teleport(i, x, y)
        chosen = pick(g, i)
        r = order(g, i, *goal)
        fine, a = frame_ok(g, f"cross-{goal[0]}-{goal[1]}")
        ok(g, f"1 way {(x, y)} to {goal}", chosen and r["ok"] and fine, f"poke: placed there, rested; plan {r['plan']}, walked {r['cells']}, AP {r['ap']}->{r['ap_left']}, stale {stale(g)}" + ("" if fine else f" {a}"))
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
        if g.word(0x5199D8) == CASTLE:  # a conquered castle may open by itself
            inside(g, 69, 455, 2.0)
            continue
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
        if row == "mission":  # shows nothing in a skirmish; group 7 looks at the standard build too
            ok(g, "4 system menu: mission leaves the map alone", back and fine, f"renderer {opened[0]:#x}, stale {left}")
            continue
        ok(g, f"4 system menu: {row} opens and closes", opened[0] == WINDOWS and back and fine, f"stale {left}, stack {stack}" + ("" if fine else f" {a}"))

LETTERS = dict(a=30, b=48, c=46, d=32, e=18, t=20, w=17, o=24, n=49, s=31)


def slot_files(g):
    return {str(f.relative_to(g.folder)): (f.stat().st_size, f.stat().st_mtime_ns) for d in ("world200", "save") for f in (g.folder / d).glob("*") if f.is_file()}


def state_key(g):
    """What a save must bring back: day, armies with units and movement points, buildings, both players' seen cells, all map planes."""
    import hashlib
    planes = {name: hashlib.sha256(g.raw(g.data() + at, n)).hexdigest()[:12] for name, at, n in (("occupancy", 0x120000, 80000), ("traps", 0x134000, 40000), ("fog", 0x13E000, 25000))}
    return dict(day=day(g), armies=[(a["id"], a["at"], a["owner"], a["units"], a["ap"]) for a in g.armies()],
                buildings=[(b["id"], b["at"], b["owner"], b["kind"], b["left"]) for b in g.buildings()], seen=[seen_cells(g, p) for p in (0, 1)], **planes)


def still(words):
    """The map's words with every water cell at the first picture of its cycle: the game steps through eight pictures each, from word 595 on."""
    words = words.copy()
    water = (words[:, :, 0] >= 595) & (words[:, :, 0] < 675)
    words[water, 0] -= (words[water, 0] - 595) % 8
    return words


def rest_ground(g, seconds=8):
    """The map's words while nobody plays. The game itself starts and ends small animations in the woods (overlay word 65535 -> about 99..131 -> 65535
    within two seconds); such a cell counts with its resting word, and water counts as standing still. Returns the words and the number of such cells."""
    rest = still(ground(g))
    busy = np.zeros(rest.shape[:2], bool)
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        time.sleep(0.4)
        now = still(ground(g))
        change = (now != rest).any(2)
        busy |= change
        quiet = change & (now[:, :, 1] == 0xFFFF)
        rest[quiet] = now[quiet]
    return rest, int(busy.sum())


def save_load(g, row=2, name="twotwo"):
    """Group 4: save by hand, change the game, load by hand: the saved game is back and goes on."""
    files = slot_files(g)
    for a in g.armies(0):
        g.rest(a["id"])  # poke
    kept, (map0, alive) = state_key(g), rest_ground(g)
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
    changed = state_key(g) != kept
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
    map2, _ = rest_ground(g)
    cells = np.argwhere((map0 != map2).any(2))
    if len(cells):
        wrong["terrain"] = len(cells), [((int(x), int(y)), map0[x, y].tolist(), map2[x, y].tolist()) for x, y in cells[:8]]
    fine, a = frame_ok(g, "loaded")
    ok(g, "4 load by hand", changed and not wrong and fine, f"order before {r['ok']}; {alive} woodland cells with the game's own animations; differences {wrong}; windows {seen}" + ("" if fine else f" {a}"))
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


def far_sites(g):
    """Foundations of the map, the farthest from the own castle first, not beside a foreign army or building."""
    home = next(b["at"] for b in g.buildings(me(g)))
    bad = [t["at"] for t in foes(g) + their_castles(g)]
    free = [c for c in sites(g) if all(max(abs(c[0] - a), abs(c[1] - b)) >= 14 for a, b in bad) and g.cell(*c)["unit"] == "0xffff"]
    return sorted(free, key=lambda c: -max(abs(c[0] - home[0]), abs(c[1] - home[1])))


def builder(g):
    """Group 2: trap, its question, treasure, Keep, fortress and castle far from the start."""
    who, (site, second) = team(g), far_sites(g)[:2]
    i, place = who["many"], open_ground(g, site)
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
    left = i if g.army(i)["units"] else who["scout"]  # the curse of an old king's grave kills the diggers
    for n, name, army, where in ((4, "Keep", left, open_ground(g, place)), (5, "fortress", who["some"], site), (6, "castle", who["pair"], second)):
        construct(g, army, n, name, where)


def dig(g, i):
    """Group 2: dig where nothing is, then where the ground says so (poke: tile 752 below the army)."""
    x, y = g.army(i)["at"]
    for name, tile in (("nothing there", None), ("a place to dig (poke: tile 752)", 752)):
        if tile:
            g.poke(g.terrain_at(x, y), struct.pack("<H", tile))
        builders(g, i, 1)
        r = build(g, i, 3, "dig" if tile is None else "find", watch=5)
        fine, a = frame_ok(g, "dug")
        if tile and not fine:  # the message about the find lies over the map until a click
            print("message", [hex(v) for v in g.where()[1]][:8], flush=True)
            r["windows"].append("message")
            g.press(1, 0.15, 1.5)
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
    before = [(a["id"], a["at"], len(a["units"])) for a in foes(g)]
    pick(g, i)
    mine = g.army(i)
    g.on(*goal, wait=1.5)
    if g.word(0x5199D8) == MAP and kind_of(g) != "battle":
        g.on(*goal, wait=2.0)
    kind = None
    for _ in range(50):  # one look at the stack can miss the window while it is being drawn
        kind = kind_of(g) if g.word(0x5199D8) == WINDOWS else None
        if kind == "battle":
            break
        time.sleep(0.2)
    g.frame(f"{name}-question")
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
    out.update(mine=(len(mine["units"]), len(g.army(i)["units"]), g.army(i)["at"]), foes=(before, [(a["id"], a["at"], len(a["units"])) for a in foes(g)]))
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


def castle(g):
    """Group 3: the own castle by a real click, its rooms, its menu, troops out of the barracks, the way out."""
    b = next(q for q in g.buildings(me(g)) if q["kind"] == 2)
    x, y = b["at"]
    deselect(g)
    g.look_at(x, y)
    g.on(x, y, wait=3.0)
    ok(g, "3 castle opens by a click", g.word(0x5199D8) == CASTLE, f"castle {b['id']} at {b['at']}")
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

def harbour(g):
    """Group 3: the map's harbour, or one set beyond column 100 (poke) if it has none; the panel stays while the right button is held."""
    before = g.read(g.data() + 0x8F286, "<2i")
    n = g.read(g.data() + 0x222E0, "<i")[0]
    x, y = before if 0 <= before[0] < n else open_ground(g, (16 * n // 25, n // 4))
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

# --- group 5 again: a battle led by hand
def led(g, i, goal):
    """Lead a battle: a unit moves, the turn goes to the computer and comes back, then retreat."""
    side = g.word(0x5202EC)
    r = attack(g, i, goal, "led", "led")
    if r.get("kind") != "battle" or "led" not in r:
        return ok(g, "5 led battle: a unit moves", False, f"no battle prompt: {r}")
    if not lead_field(g, side):
        return False
    seen = windows_away(g, "led-result")
    fine, a = frame_ok(g, "led-map")
    released = not g.word(0x532048) and g.word(0x5199D8) == MAP
    return ok(g, "5 led battle: retreat, map afterwards", released and fine and g.alive(), f"windows {seen}, stale {stale(g)}" + ("" if fine else f" {a}"))


def lead_field(g, side):
    """Wait for control, move one unit, play through the next AI turn and confirm retreat."""
    if not g.until(lambda: turn_banner(g, side), 60):
        return ok(g, "5 led battle: a unit moves", False, "no player turn")
    g.press(1, 0.2, 1.5)
    if not g.until(lambda: g.word(0x5199D8) == 0x42E8B0 and g.word(0x5202EC) == side, 6):
        return ok(g, "5 led battle: a unit moves", False, "battle controls unavailable")
    buttons = g.widgets(0x514B78, 6)
    first = fighters(g)
    mine = [f for f in first if f["side"] == side]
    others = [f for f in first if f["side"] != side]
    reached, attempts = False, []
    for f in sorted(mine, key=lambda q: q["kind"] != 1)[:4]:  # some kinds stand still on their first turn
        step = 2 if others and others[0]["at"][0] > f["at"][0] else -2
        target = f["at"][0] + step, f["at"][1]
        reached, after = move_fighter(g, f, target)
        attempts.append((f, target, after))
        if reached or (after and after["at"] != f["at"]):
            break
    second = fighters(g)
    g.frame("led-moved")
    ok(g, "5 led battle: a unit moves", reached, f"unit, target, result {attempts}, buttons {buttons}")
    x, y = buttons[5]
    if not g.aim(x + 20, max(3, y + 6))[1]:
        return ok(g, "5 led battle: the computer's turn", False, "missed end turn")
    time.sleep(0.6)
    g.frame("led-end-turn")
    g.press(1, 0.2, 0.1)
    started = g.until(lambda: g.word(0x5202EC) != side, 8)
    back = started and g.until(lambda: turn_banner(g, side), 90, 0.2)
    time.sleep(1.5)
    g.frame("led-computer")
    third = fighters(g) if back else []
    before = [(q["k"], q["at"]) for q in second if q["side"] != side]
    after = [(q["k"], q["at"]) for q in third if q["side"] != side]
    ok(g, "5 led battle: the computer's turn", back and before != after, f"foes {before} -> {after}")
    if not back:
        return ok(g, "5 led battle: retreat, map afterwards", False, "no return to player's turn")
    g.press(1, 0.15, 1.5)
    x, y = g.widgets(0x514B78, 6)[4]
    if not g.aim(x + 20, y + 20)[1]:
        return ok(g, "5 led battle: retreat, map afterwards", False, "missed retreat")
    time.sleep(0.5)
    field = g.look().copy()
    g.press(1, 0.3, 1.5)
    g.frame("led-retreat")
    # The confirmation stays inside the battle handler. Require the central
    # dialog to cover both answers before aiming at the checkmark.
    box = g.opened(field)
    if not box or not (box[0] <= 858 and box[2] > 1064 and box[1] <= 580 < box[3]) or not g.aim(858, 580)[1]:
        return ok(g, "5 led battle: retreat, map afterwards", False, f"missing confirmation {box}")
    time.sleep(0.5)
    g.press(1, 0.3, 4.0)
    if not g.until(lambda: not g.word(0x532048) or g.word(0x5199D8) == WINDOWS, 6):
        return ok(g, "5 led battle: retreat, map afterwards", False, "confirmation did not end battle")
    return True


def beside(g, x, y):
    """A free cell next to (x, y), level ground first."""
    free, n = plain(g), g.read(g.data() + 0x222E0, "<i")[0]
    around = [(x + dx, y + dy) for dx, dy in ((1, 1), (-1, 1), (1, 0), (0, 1), (-1, 0), (0, -1), (1, -1), (-1, -1)) if 0 <= x + dx < n and 0 <= y + dy < n]
    return next((c for c in around if free[c]), None) or next(c for c in around if g.cell(*c)["unit"] == "0xffff")


def strong(g, i):
    """poke: ten rested highlanders."""
    unit = bytearray(g.raw(g.army(i)["va"] + 6, 0x1F))
    struct.pack_into("<h", unit, 0, 16)
    for k in range(10):
        g.poke(g.army(i)["va"] + 6 + 0x1F * k, bytes(unit))
    g.rest(i)


def battles(g):
    """Group 5 on a fresh game: automatic attack, led battle, a turn with the computer's attack, the computer's castle."""
    who = team(g)
    foe = sorted(foes(g), key=lambda a: len(a["units"]))[1]
    g.teleport(who["many"], *beside(g, *foe["at"]))
    r = attack(g, who["many"], foe["at"], "auto", "small")
    fine, a = frame_ok(g, "after-small")
    won = not any(q["id"] == foe["id"] and q["units"] for q in foes(g))
    ok(g, "5 automatic attack on an army", r["kind"] == "battle" and won and fine, f"{r['mine']}, foes {r['foes'][1]}, stale {stale(g)}" + ("" if fine else f" {a}"))
    foe = sorted(foes(g), key=lambda a: len(a["units"]))[1]
    g.teleport(who["some"], *beside(g, *foe["at"]))
    if not led(g, who["some"], foe["at"]):
        return
    deselect(g)
    t = end_turn(g, 150)
    fine, a = frame_ok(g, "after-turn")
    ok(g, "5 the computer's turn beside its castle", t["ok"] and fine, f"{t['story']}, stale {stale(g)}" + ("" if fine else f" {a}"))
    target = next(q for q in their_castles(g) if q["kind"] == 2)["id"]
    x, y = g.building(target)["at"]
    i = max(g.armies(me(g)), key=lambda q: len(q["units"]))["id"]
    strong(g, i)
    g.teleport(i, *beside(g, x, y + 1))
    g.look_at(x, y)
    before = g.building(target)["owner"]
    r = attack(g, i, (x, y + 1), "auto", "siege")
    seen = windows_away(g, "siege")
    fine, a = frame_ok(g, "after-siege")
    ok(g, "5 attack on the computer's castle", r["kind"] == "battle" and fine, f"poke: ten strong units; owner {before} -> {g.building(1)['owner']}, {r['mine']}, windows {seen}, stale {stale(g)}" + ("" if fine else f" {a}"))


def garrison(g, b):
    return [u for u in (g.read(g.building(b)["va"] + 0x12 + 0x1F * k, "<h")[0] for k in range(12)) if u != -1]


def low_on_screen(g, x, y):
    """Move the view so that a castle lies outside the window it opens in. Its click also reaches what is then under the pointer."""
    g.look_at(x, y - 6 if y > 20 else y + 6)


def enter(g, b):
    """Open a castle by a click."""
    x, y = g.building(b)["at"]
    deselect(g)
    low_on_screen(g, x, y)
    g.on(x, y, wait=3.0)
    return g.word(0x5199D8) == CASTLE


def send_out(g, places):
    """Open the garrison's room from the castle, choose the units at these places and send them out. Returns the new armies, seen from the map."""
    ids = {a["id"] for a in g.armies()}
    inside(g, 189, 400, wait=2.5)
    for k in places:
        inside(g, 142 + 71 * k, 107, 0.6)
    g.frame("units-chosen")
    inside(g, 553, 450, 1.5)
    inside(g, 88, 450, 2.0)
    inside(g, 69, 455, 3.0)
    return [a for a in g.armies() if a["id"] not in ids]


def taken(g):
    """Group 8: take the computer's castle, use it like an own one, and find it again on the next day and in a loaded game."""
    b = next(q for q in their_castles(g) if q["kind"] == 2)["id"]
    x, y = g.building(b)["at"]
    i = team(g)["many"]
    strong(g, i)
    g.teleport(i, *beside(g, x, y + 1))
    g.look_at(x, y)
    r = attack(g, i, (x, y + 1), "auto", "siege")
    fine, a = frame_ok(g, "taken")
    held = garrison(g, b)
    ok(g, "8 the computer's castle is taken", r["kind"] == "battle" and g.building(b)["owner"] == me(g) and bool(held) and fine,
       f"poke: ten strong units; castle at {(x, y)}, garrison {held}" + ("" if fine else f" {a}"))
    opened = enter(g, b)
    rooms = []
    for door, out in (((189, 400), (88, 450)), ((318, 140), (41, 78)), ((555, 438), (88, 450))):
        inside(g, *door, wait=2.5)
        rooms.append(g.word(0x5199D8) == WINDOWS)
        inside(g, *out, wait=2.0)
        rooms.append(g.word(0x5199D8) == CASTLE)
    ok(g, "8 the taken castle and three rooms open", opened and all(rooms), f"castle {opened}, rooms in and out {rooms}")
    fresh = send_out(g, range(3))
    fine, a = frame_ok(g, "units-out")
    left = garrison(g, b)
    out = len(fresh) == 1 and len(fresh[0]["units"]) == 3 and len(left) == len(held) - 3
    ok(g, "8 three units leave the taken castle", out and fine, f"garrison {held} -> {left}, new army {[(q['id'], q['at'], q['units']) for q in fresh]}" + ("" if fine else f" {a}"))
    if out:
        i = fresh[0]["id"]
        g.rest(i)
        pick(g, i)
        low_on_screen(g, x, y)
        for _ in range(3):
            g.on(x, y, wait=2.5)
            if g.word(0x5199D8) != MAP:
                break
        opened = g.word(0x5199D8) == CASTLE
        if opened:
            inside(g, 69, 455, 3.0)
        fine, a = frame_ok(g, "units-back")
        ok(g, "8 they walk back into it", opened and sorted(garrison(g, b)) == sorted(held) and not g.army(i)["units"] and fine, f"garrison {garrison(g, b)}" + ("" if fine else f" {a}"))
    deselect(g)
    t = end_turn(g, 400)
    fine, a = frame_ok(g, "taken-next-day")
    ok(g, "8 the next day with the taken castle", t["ok"] and g.building(b)["owner"] == me(g) and fine, f"{t['story'][-3:]}" + ("" if fine else f" {a}"))
    save_load(g, row=3)
    ok(g, "8 the taken castle in the loaded game", g.building(b)["owner"] == me(g) and garrison(g, b) == held, f"garrison {garrison(g, b)}")


def training(g):
    """Group 8: buy licences in the barracks, order a soldier, wait until he is ready and send him out."""
    b = next(q for q in g.buildings(me(g)) if q["kind"] == 2)["id"]
    va, had = g.building(b)["va"], garrison(g, b)
    for offset, data in ((0x1A0, b"\x1f"), (0x1B6, struct.pack("<i", 1400)), (0x1AE, struct.pack("<H", 600)), (0x192, b"\xff" * 12)):
        g.poke(va + offset, data)  # poke: all five buildings, gold, people, no licence
    licences = lambda: [k for k in g.read(va + 0x192, "<12b") if k != -1]
    enter(g, b)
    inside(g, 154, 312, 2.0)
    inside(g, 222, 450, 1.8)
    for _ in range(2):  # one licence, and one line down
        inside(g, 188, 441, 2.2)
        inside(g, 327, 92, 0.8)
    g.frame("licences")
    inside(g, 482, 52)
    inside(g, 422, 441, 1.4)
    g.frame("ordered")
    order_ = g.read(va + 0x19E, "<2b")
    ok(g, "8 a soldier is ordered in the barracks", len(licences()) == 2 and order_[0] == licences()[1] != 31, f"poke: gold, people and buildings; licences {licences()}, order (kind, days) {order_}")
    inside(g, 72, 452, 1.8)
    inside(g, 72, 452, 1.8)
    inside(g, 69, 455, 3.0)
    waited, t = 0, dict(ok=True)
    while t["ok"] and garrison(g, b) == had and waited < 8:
        t, waited = end_turn(g, 400), waited + 1
    fine, a = frame_ok(g, "trained")
    ok(g, "8 he is ready", garrison(g, b) == had + [order_[0]] and waited == order_[1] and fine, f"after {waited} days, garrison {had} -> {garrison(g, b)}" + ("" if fine else f" {a}"))
    enter(g, b)
    fresh = send_out(g, [len(had)])
    fine, a = frame_ok(g, "soldier-out")
    ok(g, "8 he leaves the castle", [q["units"] for q in fresh] == [[order_[0]]] and garrison(g, b) == had and fine, f"new army {[(q['id'], q['at'], q['units']) for q in fresh]}" + ("" if fine else f" {a}"))


def long_order(g):
    """Group 8: an order over more than 100 cells to its goal. The way is planned in segments of 48 steps, and a click on the goal goes on."""
    n, i = g.read(g.data() + 0x222E0, "<i")[0], team(g)["scout"]
    start = g.army(i)["at"]
    goal = open_ground(g, (n - 25, n - 25) if start[0] < n // 2 else (25, 25), easy=True)
    g.reveal(me(g))
    pick(g, i)
    g.look_at(*goal)
    g.on(*goal, wait=1.5)
    plan = [c[:2] for c in g.queue(i)]
    walked, clicks, exact = [start], 0, True
    while g.army(i)["at"] != goal and clicks < 40:
        g.rest(i)  # poke
        g.look_at(*goal)
        g.on(*goal, wait=0.05)
        clicks, begin, quiet = clicks + 1, time.monotonic(), time.monotonic()
        while time.monotonic() - quiet < 2.5 and time.monotonic() - begin < 60:
            at = g.army(i)["at"]
            if at != walked[-1]:
                walked.append(at)
                quiet = time.monotonic()
            time.sleep(0.015)
        exact &= frame_ok(g, f"way-{clicks}")[0]
    step = max((max(abs(p[0] - q[0]), abs(p[1] - q[1])) for p, q in zip(walked, walked[1:])), default=0)
    ghosts = [c for c in walked[:-1] if g.read(g.occupant_at(*c), "<H")[0] == i]
    ok(g, "8 an order over more than 100 cells", len(walked) > 101 and walked[-1] == goal and walked[1:len(plan) + 1] == plan and step == 1 and not ghosts and exact,
       f"poke: fog lifted, army rested before every click; {start} -> {walked[-1]}, goal {goal}, {len(walked) - 1} cells with {clicks} clicks, first segment {len(plan)} cells, ghosts {ghosts}, frame exact {exact}")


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
                         if 1 <= gx < 100 * 2 - 1 and 1 <= gy < 100 * 2 - 1 and (gx, gy) != (x, y) and g.cell(gx, gy)["unit"] == "0xffff"), None)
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
def polls(g, seconds):
    """Rounds of the map loop per second (the 1080p parents count them at 0x400048); the loop never rests, so this is the drawing speed."""
    a, t = g.word(0x400048), time.perf_counter()
    time.sleep(seconds)
    return (g.word(0x400048) - a) / (time.perf_counter() - t)


def speed(g, rounds=3):
    """Rounds per second at rest and while an arrow key scrolls over ground that is all seen; scroll steps per second."""
    g.reveal(g.word(0x5202EC))
    n = g.read(g.data() + 0x222E0, "<i")[0]
    for name in ("left", "up"):  # away from the edges
        g.put("key", play200.SCAN[name])
        time.sleep(1.2)
        g.put("key", 0)
        time.sleep(0.2)
    g.aim(900, 700)
    time.sleep(1)
    out = dict(rest=round(polls(g, 4), 1))
    for pair in (("right", "left"), ("down", "up")):
        steps, rate, lasted = 0, [], 0
        for k in range(rounds * 2):
            a, t = g.scroll(), time.perf_counter()
            g.put("key", play200.SCAN[pair[k % 2]])
            rate.append(polls(g, 0.6))
            g.put("key", 0)
            lasted += time.perf_counter() - t
            time.sleep(0.15)
            steps += abs(a[0] - g.scroll()[0]) + abs(a[1] - g.scroll()[1])
        out[pair[0]] = dict(rounds_per_second=round(sum(rate) / len(rate), 1), steps_per_second=round(steps / lasted, 1))
    return out


# --- comparisons with the standard build
def hold(g, name):
    """Hold an arrow key until the view stops."""
    g.put("key", play200.SCAN[name])
    last, since, end = g.scroll(), time.monotonic(), time.monotonic() + 40
    while time.monotonic() - since < 1.0 and time.monotonic() < end:
        if g.scroll() != last:
            last, since = g.scroll(), time.monotonic()
        time.sleep(0.05)
    g.put("key", 0)
    time.sleep(0.4)


def south(g):
    """The 24-pixel strip below the last row, view at the south edge, fog on both sides: columns black over ground that was seen."""
    n, p, out = g.read(g.data() + 0x222E0, "<i")[0], g.word(0x5202EC), []
    g.aim(900, 500)
    hold(g, "down")
    for side in ("here", "right"):
        if side == "right":
            hold(g, side)
        sx, sy = g.scroll()
        g.reveal(p, sx + 5, n - 12, sx + 19, n - 1)
        g.key("up", 0.05, 0.4)
        hold(g, "down")
        a = g.look()
        g.frame(f"south-edge-{side}")
        rows = [(sx + k, g.cell(sx + k, n - 1)["tile"], g.cell(sx + k, n - 1)["seen"], round(float((a[1040:1064, 32 + 64 * k:96 + 64 * k] == 0).mean()), 2)) for k in range(26) if sx + k < n]
        out.append(dict(view=(sx, sy), seen=sum(r[2] for r in rows), black_below_seen=[r[:2] for r in rows if r[2] and r[3] > 0.9], drawn=sum(r[3] < 0.1 for r in rows)))
    return out


def mission(g):
    """The first line of the system menu: does anything open?"""
    before = g.look().copy()
    choose(g, "system", "mission")
    g.frame("mission-line")
    out = dict(renderer=hex(g.word(0x5199D8)), window=g.opened(before), stack=[hex(v) for v in g.where()[1]][:6])
    out["closed"] = windows_away(g, "mission")
    return out


def compare(g):
    return dict(south=south(g), mission=mission(g), speed=speed(g))