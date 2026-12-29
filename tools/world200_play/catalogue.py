"""Play the whole catalogue on one build and print the verdicts.

usage: catalogue.py [--exe EXE] [--session FOLDER] [--hd-exe EXE] [--groups 1,2,3,4,5,6,7,8] [--minutes 10] [--days 30]

Every group gets a fresh hidden game (one at a time; groups 6 and 8 use three, group 7 also the standard 1080p build in --hd-exe).
Nothing appears on the user's desktop. Pictures and logs: runs\\<label>-<id>; verdicts: catalogue.json.
play200.py lists the folders it needs. Install tools/requirements-framed-offline.txt. About 30 minutes without group 6.
"""
import argparse
import json
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import play200
import steps
from play200 import MAP, World

LOAD = [["wait", 8], ["key", 1], ["wait", 4], ["click"], ["wait", 4], ["key", 57], ["wait", 20], ["aim", 863, 450], ["click"], ["wait", 2],
        ["aim", 966, 664], ["click"], ["wait", 1], ["aim", 923, 711], ["click"], ["wait", 9]]


def group1(g):
    steps.far(g)
    who = steps.team(g)
    steps.split_join(g, who["some"])
    steps.crossing(g, who["scout"])


def group2(g):
    road(g)
    steps.builder(g)


def road(g):
    """Two cells of road, the mode left again with its own button."""
    i, (x, y) = steps.team(g)["pair"], steps.open_ground(g, steps.far_sites(g)[0])
    g.teleport(i, x, y)
    steps.pick(g, i)
    g.button(5)
    g.craft(1)
    for k in (1, 2):
        g.over(x - k, y)
        g.press(1, 0.1, 2.0)
    g.craft(1)
    fine, a = steps.frame_ok(g, "road")
    roads = [g.cell(x - k, y)["road"] != 0xFFFF for k in (0, 1)]
    steps.ok(g, "2 road", all(roads) and g.army(i)["at"] == (x - 2, y) and fine, f"road below {(x, y)} and {(x - 1, y)}: {roads}, army at {g.army(i)['at']}, stale {steps.stale(g)}")


def group3(g):
    steps.castle(g)
    steps.harbour(g)
    old = {b["id"] for b in g.buildings()}
    steps.construct(g, steps.team(g)["many"], 4, "Keep", steps.open_ground(g, steps.far_sites(g)[0]))
    fresh = [b for b in g.buildings() if b["id"] not in old]
    if fresh:
        steps.keep(g, fresh[0]["id"])


def group4(g):
    steps.menus(g)
    steps.save_load(g)
    t = steps.end_turn(g)
    steps.ok(g, "4 the loaded game goes on: next day", t["ok"], str(t["story"]))
    steps.leave(g)


def idle(g, seed, minutes):
    a = g.telemetry()
    g.wander(60 * minutes, seed)
    b = g.telemetry() if g.alive() else {}
    steps.ok(g, f"6 idle hand, {minutes} minutes, seed {seed}", g.alive() and not g.crashes(),
             f"private memory {(b.get('private_bytes', 0) - a['private_bytes']) // 1024:+} KB, handles {a['handles']} -> {b.get('handles')}, crashes {g.crashes()[:3]}")


def play(label, work, **more):
    g = None
    try:
        g = World(label, **more)
        if g.kind == "hd":
            g.run(LOAD)
        if not g.ready(90):
            steps.verdict(g, f"start {label}", "broken", f"no map after 90 s, alive {g.alive()}")
            return
        work(g)
        if not g.alive() and not (steps.LAST and "leaving" in steps.LAST[0]):
            steps.verdict(g, f"crash {label}", "broken", "\n".join(g.crashes()[:20]))
    except Exception:
        print(traceback.format_exc(), flush=True)
        if g:
            steps.verdict(g, f"tool stopped in {label}", "not tested", f"alive {g.alive()}, {traceback.format_exc().splitlines()[-1]}")
    finally:
        if g:
            g.close()


def places(g):
    n = g.read(g.data() + 0x222E0, "<i")[0]
    print("PLACES size", n, "team", steps.team(g), "foes", [(f["id"], f["at"], len(f["units"])) for f in steps.foes(g)], "castles", [(b["at"], b["owner"], b["kind"]) for b in g.buildings()])
    print("PLACES far", [steps.open_ground(g, near, easy=True) for near in ((3 * n // 4, 8 * n // 9), (16 * n // 25, n // 5), (n - 2, n - 2))], "sites", steps.far_sites(g)[:4])
    print("PLACES across", [steps.open_ground(g, (b, n // 3), column=b, easy=True) for b in (100, 128)], [steps.open_ground(g, (n // 3, b), row=b, easy=True) for b in (100, 128)], "harbour", g.read(g.data() + 0x8F286, "<2i"), flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--exe")
    p.add_argument("--session", default=str(play200.SESSION))
    p.add_argument("--hd-exe", help="the standard 1920x1080 build; without it group 7 plays only the 200x200 game")
    p.add_argument("--groups", default="1,2,3,4,5,6,7,8")
    p.add_argument("--minutes", type=int, default=10)
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--places", action="store_true", help="only start the game and print the places the steps would use")
    a = p.parse_args()
    same = dict(session=a.session, exe=a.exe)
    begin = time.monotonic()
    if a.places:
        play("places", lambda g: places(g), **same)
        return
    for n, work in (("1", group1), ("2", group2), ("3", group3), ("4", group4), ("5", steps.battles), ("slot", steps.save_load),
                    ("8", steps.taken), ("8", steps.training), ("8", steps.long_order)):
        if n in a.groups.split(","):
            play(f"g{n}", work, **same)
    if "6" in a.groups.split(","):
        for seed in (1, 2):
            play(f"idle{seed}", lambda g: idle(g, seed, a.minutes), **same)
    if {"6", "days"} & set(a.groups.split(",")):
        play("days", lambda g: steps.days(g, a.days), **same)
    if "7" in a.groups.split(","):
        out = {}
        play("speed200", lambda g: out.update(world200=steps.compare(g)), **same)
        if a.hd_exe:
            play("speedhd", lambda g: out.update(standard=steps.compare(g)), kind="hd", exe=a.hd_exe)
        print("\n".join(f"COMPARE {k} {name}: {v}" for k, d in out.items() for name, v in d.items()), flush=True)
    rows = [r for r in json.loads(steps.BOOK.read_text(encoding="utf-8"))]
    print(f"\n--- {round((time.monotonic() - begin) / 60, 1)} minutes; all verdicts in {steps.BOOK}")
    for r in rows:
        print(f"{r['build']}  {r['result']:10}  {r['step']}")


if __name__ == "__main__":
    main()