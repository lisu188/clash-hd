"""Synthetic Standard + XL deployments. No retail files or game processes."""

from __future__ import annotations

from contextlib import ExitStack
from dataclasses import replace
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/launcher"))
import bootstrap

bootstrap.ensure_repo_paths()
import core
import large_world
import settings
import xl_game as game
import xl_runs
from src.launcher import xl_sessions as sessions
from src.world200 import publication
from tools.test_launcher_xl_sessions import Fixture, standard


class SharedParent(Fixture):
    def test_share_only_an_exact_parent_and_use_the_callers_recipe(self):
        root = self.session.run.parent
        image, probe = bytes(2_093_056), "test"
        expected = core.sha256_bytes(image)
        digest = core.sha256_bytes(probe.encode("ascii"))
        row = dict(candidate_sha256=expected, probe_sha256=digest)
        builder = SimpleNamespace(CANDIDATE_SHA256=expected, PROBE_SHA256=digest,
                                  build_candidate=Mock(return_value=(image, row, probe)))
        check = publication.checked_directory
        cache = root / "world200" / "parents" / expected / "completehd.bin"
        with patch.object(publication, "checked_directory", side_effect=lambda p: check(p, root=root)), \
                patch.object(large_world.candidate, "authenticate_original") as authenticate:
            for _ in range(2):
                result = large_world.parent_image(root, b"original", lambda _: None, builder=builder)
                self.assertEqual(result, image)
            self.assertEqual(cache.read_bytes(), image)
            cache.write_bytes(b"X" + image[1:])
            with self.assertRaisesRegex(ValueError, "verification"):
                large_world.parent_image(root, b"original", lambda _: None, builder=builder)
            self.assertEqual(cache.read_bytes(), b"X" + image[1:])
            self.assertEqual(authenticate.call_count, 3)
            builder.build_candidate.assert_called_once_with(b"original", game.RESOLUTION)


class Deployment(Fixture):
    def setUp(self):
        super().setUp()
        self.root = self.session.run.parent
        self.output = self.root / "output"
        self.install = self.session.clash_dir
        self.original = self.install / core.BASE_EXE_NAME
        self.original.write_bytes(b"fixture original")
        self.wrapper = self.install / core.WRAPPER_DLL_NAME
        self.wrapper.write_bytes(b"fixture wrapper")
        self.request = game.request(clash_dir=self.install, candidates_root=self.output, scaling_mode="integer")
        parent, image = b"parent", b"parent+xl"
        self.record = dict(stage=game.STAGE, group="test", reason="append", va=0x400006,
                           rva=6, file_offset=6, old_hex="", new_hex=image[6:].hex())
        self.plan = SimpleNamespace(symbols={"fixture": 0x400006}, records=Mock(return_value=[self.record]))
        self.source = {"src/world200/xl_layout.py": "a" * 64}
        self.recipe = SimpleNamespace(
            STAGE=game.STAGE, REVISION=game.REVISION, ORIGINAL_SHA256=core.sha256_bytes(self.original.read_bytes()),
            PARENT_SHA256=core.sha256_bytes(parent), CANDIDATE_SHA256=core.sha256_bytes(image),
            source_hashes=Mock(return_value=self.source),
            build_candidate=Mock(return_value=SimpleNamespace(image=image, plan=self.plan)))
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        check = publication.checked_directory
        self.stack.enter_context(patch.object(publication, "checked_directory", side_effect=lambda p: check(p, root=self.root)))
        self.stack.enter_context(patch.object(settings, "settings_dir", return_value=self.root / "profile"))
        self.stack.enter_context(patch.object(game, "_recipe", return_value=self.recipe))
        self.stack.enter_context(patch.object(game.parent, "CANDIDATE_SHA256", self.recipe.PARENT_SHA256))
        self.stack.enter_context(patch.object(core.gog, "check_data"))
        self.stack.enter_context(patch.object(core, "find_running_clash", return_value=[]))
        self.build = self.stack.enter_context(patch.object(large_world, "parent_image", return_value=parent))
        self.launch = self.stack.enter_context(patch.object(core, "launch_game", side_effect=AssertionError("game")))

    def test_description_and_inspection_are_read_only(self):
        info = self.request.describe()
        self.assertEqual((info["world_mode"], info["stage"], info["resolution"]), ("xl", game.STAGE, "1920x1080"))
        self.assertTrue(info["validation_stage_only"])
        report = game.inspect(self.request)
        self.assertTrue(report["source_preflight"]["passed"])
        self.assertEqual(report["environment"]["base_exe"]["sha256"], self.recipe.ORIGINAL_SHA256)
        self.assertFalse(self.output.exists())
        self.build.assert_not_called()
        self.launch.assert_not_called()

    def test_prepare_builds_fresh_executable_and_both_private_views(self):
        self.put_standard(2, standard(3))
        copy = self.root / "new.dat"
        for path, part in zip((copy, copy.with_suffix(".fac")), standard(8)):
            path.write_bytes(part)
        imported = sessions.SaveCopy.choose(copy, 2)
        session = game.prepare(replace(self.request, imported=imported))
        plan = session.plan
        self.assertEqual(plan.working_directory, self.install)
        self.assertEqual(plan.candidate_dir.parent, self.output / xl_runs.ROOT)
        self.assertTrue(plan.candidate_dir.name.startswith("prepare-"))
        self.assertEqual(plan.candidate_exe.read_bytes(), b"parent+xl")
        self.assertEqual(plan.wrapper_target.read_bytes(), self.wrapper.read_bytes())
        self.assertIn(b"scaling=integer\r\n", plan.dxcfg_target.read_bytes())
        self.assertFalse((plan.candidate_dir / "DATA").exists())
        self.assertEqual(session.staging.staged, ((0, 2),))
        self.assertEqual(sessions.read_slot(session.slots.directory, 0, 2).current.binary, standard(8)[0])
        self.assertEqual(sessions._standard(session.slots.standard, 2), standard(3))
        self.assertEqual(self.original.read_bytes(), b"fixture original")
        self.assertEqual(plan.to_dict()["stage"], game.STAGE)
        data = json.loads(plan.manifest_path.read_bytes())
        self.assertEqual(data["stage_edits"], [self.record])
        self.assertEqual(data["symbols"], self.plan.symbols)
        self.assertEqual(data["source_hashes"], self.source)
        self.assertEqual(data["candidate_sha256"], self.recipe.CANDIDATE_SHA256)
        self.assertNotEqual(game.prepare(self.request).plan.candidate_dir, plan.candidate_dir)
        session.verify()
        with self.assertRaises(ValueError):
            session.finish()
        self.launch.assert_not_called()

    def test_initially_bad_rows_are_reported_and_left_alone(self):
        self.put_standard(5, (standard(1)[0], standard(0)[1]))
        messages = []
        session = game.prepare(self.request, play=True, progress=messages.append)
        self.assertEqual(session.staging.skipped[0][:2], (0, 5))
        self.assertIn("Standard slot 5", "\n".join(messages))
        self.assertFalse(session.finish().written)
        self.assertFalse(session.slots.run.exists())
        self.assertEqual((self.session.standard / "5.dat").read_bytes(), standard(1)[0])

    def test_tampering_aborts_verification_before_play(self):
        self.put_standard(4, standard(7))
        session = game.prepare(self.request, play=True)
        for file in (self.original, session.plan.candidate_exe, session.plan.manifest_path,
                     session.plan.wrapper_target, session.plan.dxcfg_target,
                     session.slots.directory / "s40.dat", session.slots.run / xl_runs.RECORD):
            with self.subTest(file=file):
                before = file.read_bytes()
                file.write_bytes(b"different")
                with self.assertRaises((ValueError, core.LauncherError)):
                    session.verify()
                file.write_bytes(before)
        extra = session.slots.directory / "s91.tmp"
        extra.write_bytes(b"pending")
        with self.assertRaises(ValueError):
            session.verify()
        self.launch.assert_not_called()

    def test_game_exits_before_collection_and_next_run_uses_the_new_turn(self):
        session = game.prepare(self.request, play=True)
        self.assertTrue(xl_runs.read(session.slots)["pending"])
        session.verify(release=True)
        self.assertFalse(xl_runs.read(session.slots)["pending"])
        self.folder = session.slots.directory
        self.put_bank(0, 2, 1, standard(4))
        with patch.object(core, "in_use", return_value=True), self.assertRaisesRegex(ValueError, "wait"):
            session.finish()
        self.assertFalse((self.session.standard / "2.dat").exists())
        result = session.finish()
        self.assertEqual(result.written, (self.session.standard / "2.dat",))
        self.assertFalse(session.slots.run.exists())
        other = game.prepare(self.request, play=True)
        self.assertEqual(sessions.read_slot(other.slots.directory, 0, 2).current.binary, standard(4)[0])
        self.assertFalse(other.finish().written)

    def test_prelaunch_change_is_not_a_game_save_even_after_cancel_or_restart(self):
        self.put_standard(2, standard(1))
        session = game.prepare(self.request, play=True)
        self.folder = session.slots.directory
        self.put_bank(0, 2, 1, standard(2))
        with self.assertRaises(ValueError):
            session.verify()
        with self.assertRaises(ValueError):
            xl_runs.attach(session.slots, 12345)
        with self.assertRaises(ValueError):
            xl_runs.collect(self.output, self.install, self.session.saves, finished=session.slots)
        with self.assertRaises(ValueError):
            session.finish()
        with patch.object(core, "same_process", return_value=False):
            later = large_world.collect_earlier(self.output, clash_dir=self.install)
        self.assertFalse(later.written or later.recovered)
        self.assertTrue(session.slots.run.is_dir())
        self.assertEqual(sessions._standard(session.slots.standard, 2), standard(1))
        self.assertEqual(sessions.read_slot(self.folder, 0, 2).current.binary, standard(2)[0])

    def test_executable_changed_during_registration_never_reaches_play(self):
        register = xl_runs.register

        def intervene(slots):
            (slots.run / xl_runs.EXE).write_bytes(b"other")
            register(slots)

        with patch.object(xl_runs, "register", side_effect=intervene), self.assertRaisesRegex(ValueError, "staging"):
            game.prepare(self.request, play=True)
        self.launch.assert_not_called()

    def test_attachment_error_still_allows_collection_after_the_game_exits(self):
        messages = []
        session = game.prepare(self.request, play=True)
        session.verify(release=True)
        self.folder = session.slots.directory
        with patch.object(xl_runs, "attach", side_effect=OSError("disk")):
            session.attach(12345, messages.append)
        self.put_bank(0, 3, 1, standard(6))
        self.assertIn("disk", messages[-1])
        self.assertEqual(session.finish().written, (self.session.standard / "3.dat",))

    def test_inactive_session_collected_before_build_and_skirmish_can_collect_too(self):
        previous = game.prepare(self.request, play=True)
        previous.verify(release=True)
        self.folder = previous.slots.directory
        self.put_bank(0, 6, 1, standard(3))
        with patch.object(core, "same_process", return_value=False):
            current = game.prepare(self.request, play=True)
        self.assertFalse(previous.slots.run.exists())
        self.assertEqual(sessions.read_slot(current.slots.directory, 0, 6).current.binary, standard(3)[0])
        current.verify(release=True)
        self.folder = current.slots.directory
        self.put_bank(0, 6, 1, standard(7))
        with patch.object(core, "same_process", return_value=False):
            report = large_world.collect_earlier(self.output, clash_dir=self.install)
        self.assertEqual(report.removed, 1)
        self.assertEqual(sessions._standard(current.slots.standard, 6), standard(7))

    def test_unknown_sources_wrong_stage_and_changed_image_or_edits_fail_closed(self):
        for target, name, value in ((self.recipe, "PARENT_SHA256", "9" * 64),
                                    (self.recipe, "CANDIDATE_SHA256", "9" * 64),
                                    (self.recipe, "CANDIDATE_SHA256", "unverified"),
                                    (self.recipe, "STAGE", "different"),
                                    (self.recipe, "source_hashes", lambda: {"unlisted": "b" * 64}),
                                    (self.plan, "records", lambda _: [self.record | {"stage": "wrong"}]),
                                    (self.plan, "records", lambda _: [self.record | {"old_hex": "00"}]),
                                    (self.plan, "records", lambda _: [self.record | {"file_offset": 1}]),
                                    (self.plan, "records", lambda _: [self.record | {"new_hex": "01"}])):
            with self.subTest(name=name, value=value), patch.object(target, name, value):
                with self.assertRaises((ValueError, core.LauncherError)):
                    game.prepare(self.request)
        self.assertFalse((self.output / xl_runs.ROOT).exists())
        self.launch.assert_not_called()

    def test_missing_wrapper_changed_installation_or_unsafe_paths_block_build(self):
        with self.assertRaises(ValueError):
            game.request(clash_dir=self.install, candidates_root=self.output, scaling_mode="stretch")
        for path in (self.install / "output", self.session.saves.parent / "output", self.output / ("a" * 205)):
            with self.assertRaises(ValueError):
                game.prepare(replace(self.request, candidates_root=path))
        self.wrapper.unlink()
        with self.assertRaises(core.LauncherError):
            game.prepare(self.request)
        self.wrapper.write_bytes(b"wrapper")
        self.original.write_bytes(b"changed")
        with self.assertRaises(core.LauncherError):
            game.prepare(self.request)
        self.assertFalse(self.output.exists())
        self.build.assert_not_called()


if __name__ == "__main__":
    unittest.main()
