"""Synthetic tests of the route recorder. No game, no debugger, no desktop."""
from __future__ import annotations

import contextlib
import gzip
import io
import json
from pathlib import Path
import re
import struct
import tempfile
import unittest
from unittest import mock

import complete_hd_routes as routes
from test_cli_fixture import fixture_directory, run_script

MARKER = "HDMULTI_LOADED_BYTES_OK synthetic"


def pe(machine=0x14C, extra=b"") -> bytes:
    head = bytearray(b"MZ" + bytes(62))
    struct.pack_into("<I", head, 60, 64)
    return bytes(head) + b"PE\0\0" + struct.pack("<H", machine) + bytes(64) + extra


def cdb_image(name="CDB.Exe", machine=0x14C) -> bytes:
    return pe(machine, "OriginalFilename\0".encode("utf-16-le") + bytes(2) + name.encode("utf-16-le"))


class FakeJob:
    """Plays one scripted start: writes what debugger and proxy would write, then ends."""
    script: list = []
    log: list = []

    def open(self):
        self.log.append("open")

    def spawn(self, executable, arguments, cwd, environment):
        self.log.append(dict(arguments=arguments, environment=environment, cwd=cwd,
                             save=(cwd / "save/0.dat").read_bytes(), leftovers=list((cwd / "pictures").iterdir())))
        self.act = self.script.pop(0)
        if isinstance(self.act, Exception):
            raise self.act
        self.act(cwd)
        return 1, {}

    def alive(self, handle):
        return getattr(self.act, "hangs", False)

    def close(self):
        self.log.append("close")
        return {"cleanup_verified": True}


def play(route="map-upper", side="hd", done=True, lines=(), skip=(), short=False, present=0, hangs=False, last=bytes(1024)):
    def act(game):
        width, height = routes.SIZES[side]
        tail = "" if side == "hd" else "640"
        for name in routes.PICTURES[route]:
            for kind in ("primary", "backing"):
                file = f"{name}-{kind}{tail}.indexed8"
                if file not in skip:
                    (game / "pictures" / file).write_bytes(b"\1\2" * (width * height // 2 - short))
            if f"{name}-palette.bin" not in skip:
                (game / "pictures" / f"{name}-palette.bin").write_bytes(bytes(1024))
        said = ["", "HDSESSION_PLAYGAME pid=1", MARKER, "SWEEP_CAMERA scroll=(0,9)", *lines, *(["SWEEP_DONE"] if done else [])]
        (game / "cdb.log").write_text("\n".join(said))
        (game / "ddraw_surfdump_proxy.log").write_text(f"loaded present_enabled={present}\n")
        (game / "ddraw_surfdump_palette.bin").write_bytes(last)
        (game / "save/0.dat").write_bytes(b"changed by the game")
    act.hangs = hangs
    return act


class CommandTests(unittest.TestCase):
    def test_every_route_ends_and_takes_its_pictures(self):
        for side in routes.SIZES:
            for route in routes.ROUTES:
                with self.subTest(side=side, route=route):
                    text = "\n".join(routes.route_lines(route, side))
                    self.assertEqual(text.count("SWEEP_DONE"), 1)
                    self.assertEqual(set(re.findall(r"BACKING name=(\S+)", text)), set(routes.PICTURES[route]))
                    self.assertTrue(all(name.startswith("pictures/") for name in re.findall(r"\.writemem (\S+)", text)))
                    self.assertEqual(set(re.findall(r"\.writemem pictures/(\S+)-palette\.bin ddraw\+21af0 L\?400;", text)),
                                     set(routes.PICTURES[route]))
                    self.assertEqual(text.count("{"), text.count("}"))
                    self.assertNotRegex(text, r"[A-Za-z]:[/\\]")
                    found = re.findall(r"(?m)^bp (?:/1 )?([0-9a-f]{8}) ", text.lower())
                    self.assertEqual(len(found), len(set(found)))

    def test_only_the_original_needs_neutral_mouse_reads(self):
        self.assertNotIn("0047C02C", "\n".join(routes.route_lines("army", "hd")))
        self.assertIn("0047C02C", "\n".join(routes.route_lines("army", "original")))

    def test_upper_map_moves_the_camera_once_before_its_picture(self):
        line = routes.route_lines("map-upper", "hd")[2]
        self.assertIn("ed (poi(005202e4)+222ec) 0n9", line)
        self.assertLess(line.index("ed 0040006c 1"), line.index(".writemem"))
        with self.assertRaisesRegex(ValueError, "trigger"):
            routes.move_camera("bp 0040b0c8 other", (0, 9))

    def test_counts_left_by_the_menu_are_no_state_of_a_route(self):
        # $t0 can be anything up to 16 when the map opens. A state must also name the thread that the route stored.
        for route in routes.ROUTES:
            for side in routes.SIZES:
                for line in routes.route_lines(route, side):
                    for state in re.findall(r"\.(?:els)?if (\(.*?\)) \{", line):
                        if "@$t0 ==" in state:
                            with self.subTest(route=route, state=state):
                                self.assertRegex(state, r"@\$tid == @\$t(16|2)\b|@\$t(16|2) == @\$tid")

    def test_click_stays_inside_the_map_of_its_side(self):
        self.assertIn(">=0n1674", "\n".join(routes.click_lines("hd", False)))
        self.assertIn(">=0n608", "\n".join(routes.click_lines("original", False)))

    def test_keep_puts_the_real_kind_back(self):
        text = "\n".join(routes.route_lines("keep-click", "hd"))
        self.assertLess(text.index("eb @$t1+4 0"), text.index("eb @$t1+4 @$t6"))
        self.assertNotIn("eb @$t1+4", "\n".join(routes.route_lines("castle-click", "hd")))

    def test_commands_keep_the_start_and_refuse_a_second_breakpoint(self):
        joined = routes.join_commands(b"bp 00400001 \"gc\"\r\ng\r\n", ['bp 00400002 "gc"'])
        self.assertEqual(joined, b'bp 00400001 "gc"\r\nbp 00400002 "gc"\r\ng\r\n')
        with self.assertRaisesRegex(ValueError, "occupied"):
            routes.join_commands(joined, ['bp /1 00400002 "gc"'])
        with self.assertRaisesRegex(ValueError, "boundary"):
            routes.join_commands(b"g", [])

    def test_load_click_follows_the_centered_list(self):
        text = routes.NATIVE_LOAD * 2
        self.assertEqual(routes.shift_load_point(text, (640, 480), None), text)
        self.assertEqual(routes.shift_load_point(text, (1920, 1080), [640, 300]).count(b"0000f000"), 2)
        for origin, body in (([0, 0], text), ([640, 300], routes.NATIVE_LOAD)):
            with self.assertRaises(ValueError):
                routes.shift_load_point(body, (1920, 1080), origin)


class SiteTests(unittest.TestCase):
    def image(self, route, changes=()):
        data = bytearray(0x600000)
        for va, old in {**routes.sites(route), **dict(changes)}.items():
            data[va:va + len(old) // 2] = bytes.fromhex(old)
        return bytes(data)

    def check(self, route, side, image):
        view = mock.Mock(image_base=0, file_offset=lambda rva, size: rva)
        with mock.patch.object(routes.pe_extension, "inspect_pe", return_value=view):
            return routes.check_sites(route, side, image)

    def test_every_route_checks_its_own_breakpoints(self):
        for route in routes.ROUTES:
            with self.subTest(route=route):
                self.assertEqual(self.check(route, "original", self.image(route)), len(routes.sites(route)))
                with self.assertRaisesRegex(ValueError, "unknown bytes"):
                    self.check(route, "hd", bytes(0x600000))

    def test_changed_entry_is_known_only_in_the_build(self):
        image = self.image("keep-click", [(0x4411F4, routes.HD_BYTES[0x4411F4])])
        self.check("keep-click", "hd", image)
        with self.assertRaises(ValueError):
            self.check("keep-click", "original", image)


class RefusalTests(unittest.TestCase):
    def test_digest(self):
        self.assertEqual(routes.check_digest(b"game", routes.sha(b"game")), routes.sha(b"game"))
        for wrong in ("de31739e", "0" * 64):
            with self.assertRaises(ValueError):
                routes.check_digest(b"game", wrong)

    def test_output_folder(self):
        with fixture_directory() as root:
            self.assertEqual(routes.check_output(root / "new", "hd"), root / "new")
            (root / "runs/hd").mkdir(parents=True)
            with self.assertRaisesRegex(ValueError, "exists"):
                routes.check_output(root / "runs", "hd")
            routes.check_output(root / "runs", "original")
            (root / "repo").mkdir()
            (root / "repo/.git").write_text("gitdir: elsewhere")  # A worktree has a file here.
            with self.assertRaisesRegex(ValueError, "repository"):
                routes.check_output(root / "repo/new/deep", "hd")

    def test_proxy(self):
        with fixture_directory() as root:
            path = root / "ddraw.dll"
            path.write_bytes(pe(extra=b"CLASH_PROXY_PRESENT"))
            with self.assertRaisesRegex(ValueError, "reviewed"):
                routes.check_proxy(path)
            with mock.patch.object(routes, "PROXIES", (routes.sha(path.read_bytes()),)):
                self.assertEqual(routes.check_proxy(path), path.read_bytes())

    def test_debugger(self):
        with fixture_directory() as root:
            for name, data, good in (("cdb.exe", cdb_image(), True), ("cdb.exe", cdb_image(machine=0x8664), False),
                                     ("cdb.exe", cdb_image("windbg.exe"), False), ("other.exe", cdb_image(), False)):
                path = root / name
                path.write_bytes(data)
                if good:
                    self.assertEqual(routes.check_debugger(path), routes.sha(data))
                else:
                    with self.assertRaises(ValueError):
                        routes.check_debugger(path)

    def test_build_record(self):
        with fixture_directory() as root:
            exe, digest = root / "game.exe", "1" * 64
            record = dict(candidate_sha256=digest, original_sha256=routes.candidate.ORIGINAL_SHA256, resolution="1920x1080",
                          profile="completehd", stage="s", recipe_revision="r",
                          startup_slot_list=dict(native_row_top=155, row_pitch=22, rows=10, origin=[640, 300]))
            for change in ({}, {"candidate_sha256": "2" * 64}, {"original_sha256": "2" * 64}, {"resolution": "1280x720"}):
                exe.with_suffix(".candidate.json").write_text(json.dumps(record | change))
                if change:
                    with self.assertRaises(ValueError):
                        routes.identify(exe, "hd", digest)
                else:
                    self.assertEqual(routes.identify(exe, "hd", digest)["stage"], "s")
            with self.assertRaisesRegex(ValueError, "another executable"):
                routes.identify(exe, "original", digest)

    def test_command_line_refuses_before_anything_is_written(self):
        with fixture_directory() as root:
            exe = root / "game.exe"
            exe.write_bytes(b"game")
            args = [f"--{name}={root / name}" for name in ("game", "save", "proxy", "out")]
            script = Path(routes.__file__).resolve()
            result = run_script(script, "--side=hd", f"--exe={exe}", "--sha256=" + "0" * 64, "--execute", *args)
            self.assertEqual((result.returncode, result.stdout), (2, ""))
            self.assertIn("not the requested build", result.stderr)
            self.assertEqual(list(root.iterdir()), [exe])
            result = run_script(script, "--side=hd", f"--exe={exe}", "--sha256=0", "--routes=army,army", *args)
            self.assertEqual(result.returncode, 2)
            self.assertIn("--routes", result.stderr)


class RecordTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="hd-")))
        game = self.root / "game"
        for name, data in {"DATA/a.res": b"archive", "options.cfg": b"options", "save/0.dat": b"old", "save/0.fac": b"fog"}.items():
            (game / name).parent.mkdir(parents=True, exist_ok=True)
            (game / name).write_bytes(data)
        (self.root / "chosen.dat").write_bytes(b"chosen save")
        self.rows = [dict(path=p.relative_to(game).as_posix(), bytes=p.stat().st_size) for p in sorted(game.rglob("*.*"))]
        self.work = self.root / "work"
        self.work.mkdir()
        self.enterContext(mock.patch.object(routes.tempfile, "mkdtemp", side_effect=self.private))
        self.enterContext(mock.patch.object(routes.time, "sleep"))
        self.enterContext(mock.patch.object(routes.files, "_reserve"))
        FakeJob.log, FakeJob.script = [], []

    def private(self, prefix):
        folder = self.work / prefix
        folder.mkdir()
        return str(folder)

    def run_plan(self, *script, route="map-upper", side="hd", timeout=5):
        FakeJob.script = list(script)
        plan = routes.Plan(side, b"exe", dict(stage="s", recipe_revision="r"), MARKER, {route: b"commands"}, {route: 2},
                           b"dll", self.root / "cdb.exe", "d" * 64, self.root / "game", self.rows,
                           self.root / "chosen.dat", b"chosen save", self.root / "out")
        with contextlib.redirect_stdout(io.StringIO()):
            report = routes.record(plan, timeout, FakeJob)[0]
        folder = self.root / "out" / side / route
        self.assertEqual(json.loads((folder / "report.json").read_text()), report)
        self.assertEqual(list(self.work.iterdir()), [])
        self.assertEqual(FakeJob.log.count("open"), FakeJob.log.count("close"))
        return report, folder

    def test_good_route_writes_the_agreed_report(self):
        for side in routes.SIZES:
            for route in routes.ROUTES:
                with self.subTest(side=side, route=route):
                    report, folder = self.run_plan(play(route, side), route=route, side=side)
                    self.assertEqual(report["failures"], [])
                    for key, value in dict(schema="complete_hd_route_v2", route=route, side=side, stage="s",
                                           recipe_revision="r", camera=[0, 9], candidate_sha256=routes.sha(b"exe"),
                                           save_sha256=routes.sha(b"chosen save"), proxy_sha256=routes.sha(b"dll"),
                                           command_sha256=routes.sha(b"commands"), promotion_ready=False,
                                           visible_runtime=False, physical_input=False).items():
                        self.assertEqual(report[key], value)
                    source = Path(routes.__file__).read_bytes().replace(b"\r\n", b"\n")
                    self.assertEqual(report["producer_sha256"], routes.sha(source))
                    self.assertEqual(len(report["pictures"]), 2 * len(routes.PICTURES[route]))
                    self.assertEqual(report["palettes"], {name: routes.sha((folder / f"{name}-palette.bin").read_bytes())
                                                          for name in routes.PICTURES[route]})
                    for name, row in report["pictures"].items():
                        self.assertEqual((row["width"], row["height"]), routes.SIZES[side])
                        self.assertEqual(routes.sha((folder / name).read_bytes()), row["sha256"])
                    routes.shutil.rmtree(self.root / "out")

    def test_start_is_silent_and_uses_a_private_copy(self):
        self.run_plan(play())
        start = FakeJob.log[1]
        self.assertEqual(start["environment"]["CLASH_PROXY_PRESENT"], "0")
        self.assertEqual(start["save"], b"chosen save")
        self.assertTrue(start["cwd"].is_relative_to(self.work))
        self.assertEqual((self.root / "game/save/0.dat").read_bytes(), b"old")

    def test_lost_breakpoint_repeats_from_a_clean_start(self):
        report, folder = self.run_plan(play(done=False), play(hangs=True, done=False), play(), timeout=-1)
        self.assertEqual(report["failures"], [])
        self.assertEqual([row["failures"][-1] for row in report["lost_attempts"]], ["the route did not reach its end"] * 2)
        starts = [row for row in FakeJob.log if isinstance(row, dict)]
        self.assertEqual([row["save"] for row in starts], [b"chosen save"] * 3)
        self.assertEqual([row["leftovers"] for row in starts], [[]] * 3)
        self.assertIn(b"SWEEP_CAMERA", gzip.decompress((folder / "cdb-lost-1.log.gz").read_bytes()))

    def test_a_start_that_never_opens_the_map_ends_at_its_own_limit(self):
        def act(game):
            (game / "cdb.log").write_text('0:000> bp 0040B660 ".printf HDSESSION_PLAYGAME pid=%x"')
        act.hangs = True
        with mock.patch.object(routes, "LOAD_LIMIT", -1):
            report, _ = self.run_plan(*[act] * 3, timeout=10 ** 6)
        self.assertIn("timeout", report["failures"])

    def test_third_loss_stays_a_failure(self):
        report, _ = self.run_plan(*[play(done=False)] * 3)
        self.assertIn("the route did not reach its end", report["failures"])
        self.assertEqual(len(report["lost_attempts"]), 2)

    def test_failed_start_is_closed_reported_and_not_repeated(self):
        report, _ = self.run_plan(OSError("no debugger"))
        self.assertIn("start failed, OSError", report["failures"])
        self.assertEqual(report["pictures"], {})
        self.assertEqual(FakeJob.log[-1], "close")

    def test_real_faults_are_reported_and_not_repeated(self):
        for script, expected in (
                (play(done=False, lines=["HDSESSION_AV"]), "HDSESSION_AV"),
                (play(done=False, lines=["SWEEP_REJECT_MAP"]), "SWEEP_REJECT_MAP"),
                (play(present=1), "the proxy did not confirm that it stays off the screen"),
                (play(short=True), "map-upper-primary.indexed8 is incomplete"),
                (play(skip=["map-upper-primary.indexed8"]), "no screen picture map-upper"),
                (play(skip=["map-upper-backing.indexed8"]), "no backing picture map-upper"),
                (play(skip=["map-upper-palette.bin"]), "no colors of map-upper"),
                (play(last=b"\1" * 1024), "the colors of the last picture are not those of the proxy")):
            with self.subTest(expected=expected):
                report, _ = self.run_plan(script)
                self.assertIn(expected, report["failures"])
                self.assertEqual(report["lost_attempts"], [])
                routes.shutil.rmtree(self.root / "out")

    def test_changed_game_folder_is_an_error_and_the_copy_is_removed(self):
        def act(game):
            play()(game)
            (self.root / "game/options.cfg").write_bytes(b"written by somebody")
        with self.assertRaisesRegex(ValueError, "changed during"):
            self.run_plan(act)
        self.assertEqual(list(self.work.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
