#!/usr/bin/env python3
"""Source-only checks for pinned, non-presenting, muted 1080p diagnostics."""
from __future__ import annotations

import contextlib
import io
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import completehd_muted as mute
import completehd_muted_session as run

PROBE = b"synthetic probe\r\n"
TARGET = "HDSESSION_TARGET pid=123 base=00400000"
MENU = "HDSESSION_MENU_READY pid=123 surface=01230000 width=1920 height=1080 pixels=01240000"
START = "SOAK_ROUTE_START route_ticks=7680"
END = "SOAK_ROUTE_END route_ticks=7680"
GUARDS = list(mute.GUARDS + mute.EVENTS)
BASE = PROBE + ("\r\n".join([".printf \"HDSESSION_TARGET pid=%x base=%p\"", "bp 00400120 \"gc\"",
    *(f'bp {address} ".echo SURFDUMP_SKIP_AVI_SLEEP; gc"' for address in ("0046e4d0", "0046e6df", "0046fd01")),
    "g", ""])).encode("ascii")


class MuteTests(unittest.TestCase):
    def test_only_the_framed_castle_candidate_is_admitted(self):
        from src.patcher import battle_hd_complete_entry_footer as earlier

        def identity(recipe):
            return dict(cell_id="completehd/1920x1080", resolution="1920x1080", profile="completehd",
                        recipe_revision=recipe.REVISION, stage=recipe.STAGE, base_sha256=recipe.BASE_SHA256,
                        candidate_sha256=recipe.CANDIDATE_SHA256, probe_sha256=recipe.PROBE_SHA256)

        current = identity(mute.recipe)
        self.assertEqual(current["recipe_revision"], "complete_hd_tactical_trim_1080_v1")
        self.assertEqual(current["candidate_sha256"], "730d9ebccecc7ef629301011ae20697ed0f67dac19ee988e8de5b338870fa81a")
        self.assertEqual(current["probe_sha256"], "ecc60d305b2391da0ad3c8ff72ce738eeda81696fc7d47e39fda7d37670e1806")
        mute.check_identity(current)
        for previous in (earlier, mute.recipe.parent.parent, mute.recipe.parent):
            old = identity(previous)
            with self.assertRaises(ValueError):
                mute.check_identity(old)
            for key in ("stage", "recipe_revision", "candidate_sha256", "probe_sha256"):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    mute.check_identity({**current, key: old[key]})

    def test_schedule(self):
        plan = run.routes()
        self.assertEqual(len(plan), 12)
        self.assertEqual(set(plan), set(mute.COMMANDS))
        self.assertEqual(len(set(mute.COMMANDS.values())), len(plan))
        for step, (route, seconds, request) in plan.items():
            self.assertRegex(mute.COMMANDS[step], r"^[0-9a-f]{64}$")
            self.assertIn(seconds, mute.v1.ROUTES[route])
            if request:
                extra = mute.v1.route_extras.prepare(request, route=route, duration=seconds)
                self.assertEqual(bool(extra["post_files"]), route != "map-pan")
                if route == "map-pan":
                    self.assertTrue(extra["neutral_mouse"])
                    self.assertEqual(extra["name"], "pan-steady")

    def test_one_resume(self):
        result = mute.compose(PROBE, BASE)
        self.assertTrue(result.startswith(PROBE))
        self.assertTrue(result.endswith(b"\r\n.echo MUTED_RESUME\r\ng\r\n"))
        self.assertEqual(result.count(b"\r\ng\r\n"), 1)
        self.assertIn(b"bp 00400120 ", result)
        self.assertNotIn(b"SURFDUMP_SKIP_AVI_SLEEP", result)
        for site in mute.SITES:
            self.assertEqual(result.count(f" {site:08x} ".encode()), 1)
        for stop in (b"WAVE_OPEN", b"WAVE_WRITE", b"BASE", b"SETTING", b"RECHECK", b"VIDEO"):
            self.assertIn(b"MUTED_STOP_" + stop + b"; q", result)
        self.assertIn(b"r eax=88780078", result)
        self.assertIn(b"r eax=0; r eip=004701e7", result)
        self.assertIn(b".sleep 0n12000\r\n", result)

    def test_command_drift(self):
        for bad in (BASE[1:], BASE + b"g\r\n", BASE[:-2], BASE.replace(b"TARGET", b"UNKNOWN"),
                    BASE.replace(b"\r\ng\r\n", b"\r\n  G \r\ng\r\n"),
                    BASE.replace(b"0046fd01", b"0046fd00"), BASE.replace(b"00400120", b"004701e0"),
                    BASE.replace(b"00400120", b"00400120 SURFDUMP_SKIP_AVI_SLEEP")):
            with self.assertRaises(ValueError):
                mute.compose(PROBE, bad)

    def test_unrelated_or_mutated_image(self):
        with self.assertRaises(ValueError):
            mute.check_identity(dict(cell_id="completehd/1920x1080"))
        with self.assertRaises(ValueError):
            mute.check_image(b"wrong", PROBE)
        # Match both synthetic hashes but change each expected instruction individually.
        addresses = {va: index * 16 for index, va in enumerate(mute.SITES)}
        pe = SimpleNamespace(image_base=0x400000, file_offset=lambda rva, size: addresses[rva + 0x400000])
        raw = bytearray(16 * len(addresses))
        for va, value in mute.SITES.items():
            start = addresses[va]
            raw[start:start + len(value) // 2] = bytes.fromhex(value)
        with patch.object(mute.recipe.pe, "inspect_pe", return_value=pe), \
             patch.object(mute.recipe, "PROBE_SHA256", mute.v1._sha(PROBE)), \
             patch.object(mute.recipe, "CANDIDATE_SHA256", mute.v1._sha(raw)):
            mute.check_image(bytes(raw), PROBE)
            for start in addresses.values():
                changed = raw.copy()
                changed[start] ^= 1
                with patch.object(mute.recipe, "CANDIDATE_SHA256", mute.v1._sha(changed)), \
                     self.assertRaisesRegex(ValueError, "audio instruction"):
                    mute.check_image(bytes(changed), PROBE)

    def test_events(self):
        for route, suffix in (("menu-idle", [MENU]), ("map-pan", [START, END]), ("map-idle", [START, END])):
            text = "\r\n".join([TARGET] + GUARDS + suffix)
            self.assertEqual(mute.observations(text, finished=True, route=route), GUARDS)
            for marker in GUARDS:
                for replacement in ("", marker + "\n" + marker, "MUTED_STOP_WAVE_OPEN"):
                    with self.assertRaises(ValueError):
                        mute.observations(text.replace(marker, replacement), finished=True, route=route)
            for addition in ("MUTED_STOP_WAVE_WRITE", "Syntax error", "Unable to insert breakpoint", suffix[0]):
                with self.assertRaises(ValueError):
                    mute.observations(text + "\n" + addition, finished=True, route=route)
        for lines in (GUARDS[::-1] + [START], [START] + GUARDS, GUARDS + [MENU], GUARDS + [START, END]):
            with self.assertRaises(ValueError):
                mute.observations("\n".join(lines), finished=False, route="map-idle")

    def test_process_flags(self):
        process = Mock()
        process.read.return_value = bytes(8)
        self.assertEqual(mute.audio_flags(process, 123), [0] * 4)
        for data in ([bytes(8), bytes(7) + b"x"], [bytes(6)], [b"x" + bytes(7)]):
            process.read.side_effect = data
            with self.assertRaises(ValueError):
                mute.audio_flags(process, 123)

    def test_options_are_read_only(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "options.cfg"
            p.write_bytes(bytes(27))
            mute.check_options(p)
            for i in range(16, 24):
                raw = bytes(i) + b"x" + bytes(26 - i)
                p.write_bytes(raw)
                with self.assertRaises(ValueError):
                    mute.check_options(p)
                self.assertEqual(p.read_bytes(), raw)
            p.write_bytes(bytes(24))
            with self.assertRaises(ValueError):
                mute.check_options(p)

    def test_guard_during_silent_log(self):
        usage = SimpleNamespace(total=100 * 2**30, free=13 * 2**30 + 1)
        with patch.object(mute.shutil, "disk_usage", return_value=usage), \
             patch.object(mute.v1._LogTail, "lines", return_value=[]) as read:
            stream = run.GuardedTail(Path("missing"), 0)
            self.assertEqual(stream.lines(), [])
            usage.free -= 1
            with self.assertRaises(ValueError):
                stream.lines()
            read.assert_called_once()

    def test_prestart_requires_initial_hold_and_exact_target(self):
        native = Mock()
        native.adopt.return_value = (234, dict(pid=0x123))
        meta = dict(probe_contract=dict(acceptance_marker="OK"))
        lines = ["OK", TARGET, "MUTED_ARMED", "MUTED_HOLD"]
        with tempfile.TemporaryDirectory() as d, patch.object(mute, "reserve"), patch.object(run.time, "sleep"):
            path = Path(d)
            def attempt(rows):
                (path / "cdb.log").write_bytes(("\r\n".join(rows) + "\r\n").encode())
                report = dict(native_processes=[])
                result = run.prestart(native, 1, dict(creation_filetime=4), path, dict(identity={}),
                                      report, meta, time.monotonic() + 1)
                self.assertTrue(report["image_bound_before_game"])
                self.assertEqual(result[0], 234)
            attempt(lines)
            native.adopt.assert_called_once_with(0x123, path / "clash95_hd_session.exe", 4)
            for bad in (lines[1:], ["OK"] + lines, lines + ["MUTED_RESUME"],
                        [line.replace("00400000", "10000000") for line in lines]):
                with self.assertRaises(ValueError):
                    attempt(bad)

    def test_smoke_is_pinned_to_the_paths_and_original_producers(self):
        folder = Path("smoke")
        pre = dict(bundle="bundle", bundle_sha256="hash", identity=dict(candidate_sha256="exe", probe_sha256="probe"),
                   cdb=dict(path="cdb", sha256="debugger"), asset_root="private",
                   producer_source_hashes={k: "sha" for k in mute.SOURCES})
        report = pre | dict(schema=mute.v2.SCHEMA, diagnostic_scope="initial_image_only", smoke_only=True,
            executed=True, diagnostic_passed=True, failures=[], input_injected=False, initial_image_bytes_verified=True,
            live_saves_unchanged=True, launch_artifacts_unchanged=True, cleanup=dict(cleanup_verified=True),
            proxy_build_cleanup=dict(cleanup_verified=True), run_directory=str(folder), proxy_sha256="proxy",
            producer_source_hashes={k: "sha" for k in mute.v2.PRODUCER_SOURCES},
            launch_artifacts=dict(debugger=pre["cdb"], candidate=run.artifact(folder / "clash95_hd_session.exe", "exe"),
                canonical_probe=run.artifact(folder / "candidate.cdb", "probe"),
                session_commands=run.artifact(folder / "session.cdb", mute.v1._sha(PROBE)),
                memory_proxy=run.artifact(folder / "ddraw.dll", "proxy")))
        self.assertEqual(run.check_smoke(report, folder, pre, PROBE, "proxy"), report["launch_artifacts"])
        for drift in (dict(smoke_only=False), dict(input_injected=True), dict(cleanup={}), dict(bundle="other"),
                      dict(producer_source_hashes={}), dict(proxy_sha256="no"),
                      dict(launch_artifacts=report["launch_artifacts"] | dict(memory_proxy=run.artifact("other", "proxy")))):
            with self.assertRaises(ValueError):
                run.check_smoke(report | drift, folder, pre, PROBE, "proxy")
        with self.assertRaises(ValueError):
            run.check_smoke(report, folder, pre, PROBE + b"g\r\n", "proxy")

    def test_only_the_designated_private_slot_may_change(self):
        spec = mute.v1.route_extras.prepare(run.routes()["save"][2], route="map-idle", duration=120)
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            (base / "save").mkdir()
            (base / "save/0.dat").write_bytes(b"input")
            (base / "save/7.dat").write_bytes(b"before")
            (base / "save/7.fac").write_bytes(b"pair")
            before = run.snapshots(base)
            run.preserve_saves(base, base, before, spec)
            self.assertEqual((base / "prior-saves/7.dat").read_bytes(), b"before")
            self.assertEqual((base / "prior-saves/7.fac").read_bytes(), b"pair")
            (base / "save/7.dat").write_bytes(b"new")
            after = run.snapshots(base)
            self.assertEqual(run.verify_saves(before, after, spec), ["save/7.dat"])
            with self.assertRaises(ValueError):
                run.verify_saves(before, after, None)
            for name in ("save/0.dat", "save/7.fac"):
                with self.assertRaises(ValueError):
                    run.verify_saves(before, {k: v for k, v in after.items() if k != name}, spec)

    def test_dry_run_never_executes(self):
        pre = dict(identity={}, route_extra=None, command_sha256="digest")
        argv = ["--step", "menu-idle-120", "--bundle", "bundle", "--asset-root", "assets", "--output-root", "output",
                "--smoke-report", "smoke", "--smoke-sha256", "report", "--proxy-sha256", "proxy"]
        with patch.object(run, "plan", return_value=(pre,)), patch.object(run, "execute") as execute, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run.main(argv), 0)
            execute.assert_not_called()

    def test_other_session_preflights_are_rejected(self):
        for schema in (mute.v1.SCHEMA, mute.v2.SCHEMA):
            pre = dict(schema=schema, step="menu-idle-120", asset_root="assets",
                       route="menu-idle", duration_sec=120, route_extra=None)
            with patch.object(mute.v1, "_external", side_effect=lambda p: p), \
                 self.assertRaisesRegex(ValueError, "authenticated muted preflight"):
                run.execute(pre, {}, {}, {}, b"", b"", output_root=Path("output"))

    def test_save_step_cannot_hide_its_destination(self):
        spec = mute.v1.route_extras.prepare(run.routes()["save"][2], route="map-idle", duration=120)
        pre = dict(route="map-idle", duration_sec=120, route_extra=spec, load_slot=0)
        self.assertEqual(run.step_spec("save", pre)[2]["post_files"], ["save/7.dat"])
        for drift in (dict(load_slot=7), dict(route_extra=None), dict(route_extra=spec | dict(post_files=[]))):
            with self.assertRaises(ValueError):
                run.step_spec("save", pre | drift)

    def test_save_requires_explicit_opt_in_before_writing(self):
        extra = mute.v1.route_extras.prepare(run.routes()["turn"][2], route="map-idle", duration=120)
        pre = dict(step="turn", asset_root="assets", route_extra=extra, route="map-idle", duration_sec=120, load_slot=0)
        with patch.object(mute.v1, "_external", side_effect=lambda p: p), patch.object(mute.v1, "_new") as write, \
             self.assertRaisesRegex(ValueError, "allow-isolated-save-writes"):
            run.execute(pre, {}, {}, {}, b"", b"", output_root=Path("output"))
        write.assert_not_called()

    def test_replay_checks_files_and_rejects_spliced_audio_markers(self):
        from copy import deepcopy
        root = Path(__file__).resolve().parents[1]
        folder = root.parent / "synthetic-run"
        sha = mute.v1._sha
        files = {root / name: name.encode() for name in mute.SOURCES}
        names = {"candidate": "clash95_hd_session.exe", "canonical_probe": "candidate.cdb",
                 "session_commands": "session.cdb", "memory_proxy": "ddraw.dll"}
        for name in names.values():
            files[folder / name] = name.encode()
        proxy_log = folder / "ddraw_surfdump_proxy.log"
        files[proxy_log] = b"loaded present_enabled=0\n"
        step = "menu-idle-120"
        pins = {name: sha(files[root / name]) for name in mute.SOURCES}
        launch = {key: run.artifact(folder / name, sha(files[folder / name])) for key, name in names.items()}
        image, probe = launch["candidate"]["sha256"], launch["canonical_probe"]["sha256"]
        command = launch["session_commands"]["sha256"]
        identity = dict(cell_id="completehd/1920x1080", resolution="1920x1080", profile="completehd",
                        recipe_revision=mute.recipe.REVISION, stage=mute.recipe.STAGE, base_sha256=mute.recipe.BASE_SHA256,
                        candidate_sha256=image, probe_sha256=probe)
        base = dict(identity=identity, schema=mute.SCHEMA, step=step, route="menu-idle", duration_sec=120,
                    command_sha256=command, producer_source_hashes=pins, telemetry_sampler=mute.v2.SAMPLER,
                    image_bound_before_game=True, nonpresenting_proxy=True, source_authentication_passed=True,
                    input_injected=False, manual_input_proof=False, promotion_ready=False, stable_stage_should_change=False,
                    quiet_policy=mute.POLICY, route_extra=None, flags_at_entry=[0]*4, flags_at_exit=[0]*4,
                    changed_private_saves=[], private_before={}, private_after={}, mute_entry=GUARDS, mute_exit=GUARDS,
                    native_processes=[dict(role="debugger", pid=34, task_job_member=True),
                        dict(role="candidate", pid=0x123, task_job_member=True, image_path=launch["candidate"]["path"])],
                    proxy_sha256=launch["memory_proxy"]["sha256"], proxy_log=run.artifact(proxy_log, sha(files[proxy_log])),
                    launch_artifacts=launch)
        log = "\r\n".join(["OK", TARGET] + GUARDS + [MENU]).encode()

        def read(ref, parent, label, maximum):
            path = parent / ref["path"]
            data = files[path]
            self.assertLessEqual(len(data), maximum)
            return path, data

        def verify(record, payload=log, name=step):
            return run.soak.producer_bound(record, mute.PRODUCER, pins[mute.PRODUCER], root,
                                           step=name, log=payload, read=read, run=folder, marker="OK")

        with patch.object(mute.recipe, "CANDIDATE_SHA256", image), patch.object(mute.recipe, "PROBE_SHA256", probe), \
             patch.dict(mute.COMMANDS, {step: command}):
            self.assertTrue(verify(base))
            self.assertFalse(verify(base, name="map-idle-120"))
            for k, value in (("schema", mute.v2.SCHEMA), ("stable_stage_should_change", True),
                             ("image_bound_before_game", False), ("nonpresenting_proxy", False),
                             ("telemetry_sampler", "inline"), ("flags_at_exit", [0, 0, 0, 1]),
                             ("quiet_policy", mute.POLICY | dict(music=True)), ("mute_entry", GUARDS[1:]),
                             ("private_after", {"save/0.dat": "changed"})):
                with self.subTest(field=k):
                    self.assertFalse(verify(base | {k: value}))
            drift = deepcopy(base)
            drift["native_processes"][1]["pid"] += 1
            self.assertFalse(verify(drift))
            for path in files:
                with self.subTest(path=path), patch.dict(files, {path: files[path] + b"!"}):
                    self.assertFalse(verify(base))
            for payload in (log.replace(b"MUTED_HOLD", b"MUTED_STOP_SETTING"), log + b"\r\nMUTED_STOP_WAVE_OPEN",
                            log.replace(b"music=0", b"music=1"), log.replace(b"OK\r\n", b"") + b"\r\nOK"):
                self.assertFalse(verify(base, payload))


if __name__ == "__main__":
    unittest.main()
