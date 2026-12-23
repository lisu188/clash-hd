"""Source-only launcher status, UI decisions and Classic output checks."""
from __future__ import annotations

import copy
from dataclasses import replace
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src/launcher")]

import core
import presets


def _bytes(data):
    file = Mock()
    file.open.side_effect = lambda *a, **k: io.BytesIO(data)
    return file


class ResolutionEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.manifest = presets.load_manifest()
        self.certificate = presets.EVIDENCE_PATH.read_bytes()

    def classic(self):
        return presets.resolution_info("800x600", manifest=self.manifest)

    def classic_plan(self):
        # The default folders are Windows paths. Elsewhere they resolve inside
        # this checkout, where the launcher refuses to build.
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        return core.plan_candidate(clash_dir=root / "game", candidates_root=root / "candidates")

    def rejected(self):
        info = self.classic()
        self.assertEqual(info["status"], "experimental")
        self.assertIn("checks", info["status_reason"])
        for key in ("evidence_references", "evidence_record_sha256", "reviewed_candidate_sha256", "evidence_scope"):
            self.assertIsNone(info[key])
        row, = [r for r in presets.hd_options(self.manifest) if r.key == "800x600"]
        self.assertTrue(row.is_experimental)
        self.assertIsNone(row.evidence)

    def test_only_frozen_800_has_a_record(self):
        stable = self.classic()
        self.assertEqual(stable["status"], "stable")
        self.assertEqual(stable["evidence_scope"], "frozen_map")
        self.assertEqual(stable["evidence_record_sha256"], presets.EVIDENCE_SHA256)
        self.assertEqual(stable["reviewed_candidate_sha256"], presets.CLASSIC_CANDIDATE)
        self.assertFalse(stable["runtime_evidence_verified"])
        self.assertFalse(stable["display_plan"]["promotion_ready"])
        for option in presets.hd_options(self.manifest):
            renderer, stage = presets.hd_recipe(option.key)
            info = presets.resolution_info(option.key, renderer=renderer, stage=stage, manifest=self.manifest)
            self.assertEqual(info["status"], option.status)
            self.assertEqual(option.is_experimental, option.key != "800x600")
            if option.is_experimental:
                self.assertIsNone(info["evidence_references"])
                self.assertTrue(info["status_reason"])
                self.assertNotIn("validation", info["status_reason"])
        info = presets.resolution_info("1234x702", renderer="framed")
        self.assertTrue(info["recipe_eligible"])
        self.assertEqual(info["status"], "experimental")
        self.assertIn("custom", info["status_reason"])
        self.assertIn("Physical input", presets.resolution_info("1920x1080", renderer="completehd",
            stage=presets.hd_recipe("1920x1080")[1])["status_reason"])

    def test_missing_oversize_malformed_or_ambiguous_evidence_is_inactive(self):
        absent = Mock()
        absent.open.side_effect = FileNotFoundError
        with patch.object(presets, "EVIDENCE_PATH", absent):
            self.rejected()
        duplicate = self.certificate.replace(b'"schema": 1', b'"schema": 1, "schema": 1', 1)
        self.assertNotEqual(duplicate, self.certificate)
        for data in (b"", b"not-json", b"\xff", b"true", b"NaN", b" " * 16385 + self.certificate, duplicate):
            with self.subTest(length=len(data)), patch.object(presets, "EVIDENCE_PATH", _bytes(data)):
                self.rejected()

    def test_record_and_patch_source_are_bound(self):
        for key, value in (("stage", "any"), ("recipe_revision", "future"), ("renderer", "framed"),
                           ("features", {"minimap_viewport": True}), ("candidate_sha256", "0" * 64),
                           ("base_sha256", "f" * 64), ("scope", "all"), ("tiles", [13, 9]),
                           ("checks", {}), ("sha256", {}), ("scalar_patch_count", 119)):
            stamp = json.loads(self.certificate)
            stamp["records"][0][key] = value
            with self.subTest(key=key), patch.object(presets, "EVIDENCE_PATH", _bytes(json.dumps(stamp).encode())):
                self.rejected()
        raw = presets.CLASSIC_SOURCE.read_bytes().replace(b"\r\n", b"\n")
        with patch.object(presets, "CLASSIC_SOURCE", _bytes(raw.replace(b"\n", b"\r\n"))):
            self.assertEqual(self.classic()["status"], "stable")
        with patch.object(presets, "CLASSIC_SOURCE", _bytes(raw + b"# changed\n")):
            self.rejected()

    def test_plan_and_manifest_must_match_the_reviewed_evidence(self):
        plan = presets.resolve_plan()
        for change in ({"scalar_patch_count": 0}, {"scalar_patch_sha256": "0"*64},
                       {"recipe_revision": "new"}, {"stage": plan.stage + "-validation"},
                       {"minimap_viewport": True}):
            with self.subTest(change=change), patch.object(presets, "resolve_plan", return_value=replace(plan, **change)):
                self.rejected()
        for key, value in (("status", "validated"), ("tiles", [11, 9]), ("evidence", {"normal_run": "other"})):
            with self.subTest(key=key):
                self.manifest = presets.load_manifest()
                for config in (self.manifest, self.manifest["profiles"]["classic"]):
                    config["resolutions"]["800x600"][key] = copy.deepcopy(value)
                self.rejected()

    def test_classic_output_is_checked_before_writing_and_before_start(self):
        plan = self.classic_plan()
        core._check_classic_candidate(plan, presets.CLASSIC_CANDIDATE)
        with self.assertRaisesRegex(core.LauncherError, "checked build"):
            core._check_classic_candidate(plan, "0" * 64)
        with (patch.object(core, "assert_plan_paths"), patch.object(Path, "is_file", return_value=True),
              patch.object(Path, "read_bytes", return_value=b"synthetic"),
              patch.object(core, "sha256_bytes", side_effect=[presets.CLASSIC_INPUT, "0"*64]),
              patch.object(core.patch_clash95_hd, "validate_input"),
              patch.object(core.patch_clash95_hd, "apply_patches", return_value=b"changed"),
              patch.object(Path, "write_bytes") as save):
            with self.assertRaisesRegex(core.LauncherError, "checked build"):
                core.ensure_candidate(plan)
            save.assert_not_called()
        starter = Mock()
        with (patch.object(core, "assert_plan_paths"), patch.object(core, "require_installation"),
              patch.object(Path, "is_file", return_value=True), patch.object(Path, "read_bytes", return_value=b"changed")):
            with self.assertRaisesRegex(core.LauncherError, "checked build"):
                core.launch_game(plan, confirmed=True, popen=starter)
        starter.assert_not_called()

    def test_cached_choice_cannot_bypass_a_late_evidence_failure(self):
        import gui
        app = object.__new__(gui.LauncherApp)
        app.manifest = self.manifest
        app.automatic = True
        app.profile_var = SimpleNamespace(get=lambda: "classic")
        app.experimental_warned = False
        app.environment = SimpleNamespace(base_exe=SimpleNamespace(passed=True),
                                         running_processes=SimpleNamespace(passed=True), ready_to_patch=True)
        app.refresh_environment = app._set_action_state = app._finish_action = app.log = Mock()
        app._selected_option = Mock(return_value=SimpleNamespace(is_experimental=False))
        app._selected_plan = Mock(return_value=self.classic_plan())
        app._prepare_deployment = Mock()
        with (patch.object(presets, "EVIDENCE_PATH", _bytes(b"{}")),
              patch.object(gui.messagebox, "askokcancel", return_value=False) as confirm,
              patch.object(core, "launch_game") as launch):
            app._play_sequence()
            app.on_prepare()
            self.assertEqual([x.args[0] for x in confirm.call_args_list],
                             ["Experimental build", "Experimental candidate"])
            app._prepare_deployment.assert_not_called()
            launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
