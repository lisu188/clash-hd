#!/usr/bin/env python3
"""Mocked collection and actual source-only registration; no aggregate, runtime or canonical outputs."""
from __future__ import annotations

import ast
from contextlib import ExitStack, contextmanager, redirect_stdout
import hashlib
import inspect
import importlib
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import current_evidence_refresh as refresh


def parsed_args(*options):
    with patch.object(sys, "argv", ["current_evidence_refresh.py", *options]):
        return refresh.parse_args()


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.args = parsed_args()
        self.builders = {
            name: value for name, value in vars(refresh).items()
            if name.startswith("build_") and name != "build_refresh" and inspect.isfunction(value)
        }
        self.records = {
            name: {"passed": True, "summary": {"fixture_builder": name}, "failures": []}
            for name in self.builders
        }
        self.calls = []
        self.snapshots = []

    @contextmanager
    def mocked_builders(self, overrides=None):
        overrides = overrides or {}
        with ExitStack() as stack:
            for name in self.builders:
                def builder(*args, name=name):
                    self.calls.append((name, args))
                    if len(args) == 2:
                        self.snapshots.append((name, args[1], dict(args[1])))
                    if name in overrides:
                        return overrides[name](*args)
                    return self.records[name]
                builder.__name__ = name
                stack.enter_context(patch.object(refresh, name, builder))
            yield

    def build(self, overrides=None):
        with self.mocked_builders(overrides):
            return refresh.build_refresh(self.args)

    def assert_diagnostic(self, report, key, kind, message, attempt=1):
        check = report["checks"][key]
        self.assertIs(check["passed"], False)
        error = check["collection_errors"][attempt - 1]
        self.assertEqual(error["check_key"], key)
        self.assertEqual(error["attempt"], attempt)
        self.assertEqual(error["exception_type"], kind)
        self.assertEqual(error["exception_message"], message)
        self.assertLessEqual(len(error["traceback"]), 16384)
        self.assertIn(kind, error["traceback"])
        self.assertTrue(any(kind in failure and message in failure for failure in check["failures"]))
        self.assertNotIn("json", check)
        self.assertNotIn("markdown", check)
        self.assertNotIn("skipped", check)
        self.assertNotIn("approved", check)
        self.assertNotIn("approval_record", check)
        return error

    def test_paired_outputs_keep_historical_names_and_accept_separate_overrides(self):
        for option, stem in (
            ("hd-layout-summary", "hd-layout-summary-current"),
            ("castle-matrix", "castle-overview-evidence-current"),
            ("patch-compare", "patch-manifest-compare-current-vs-partial12"),
        ):
            with self.subTest(option=option):
                field = option.replace("-", "_")
                base = Path("captures/current") / stem
                for ext in ("json", "md"):
                    self.assertEqual(getattr(self.args, f"{field}_{ext}"), base.with_suffix(f".{ext}"))
                args = parsed_args(f"--{option}-md", "notes chosen.md", f"--{option}-json", "own.json")
                self.assertEqual(getattr(args, field + "_md"), Path("notes chosen.md"))
                self.assertEqual(getattr(args, field + "_json"), Path("own.json"))

    def test_shared_fixture_writer_records_the_original_failure_in_both_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "reports" / "check.json"
            notes = Path(tmp) / "notes" / "check.md"
            args = parsed_args("--castle-gate-tests-json", str(report), "--castle-gate-tests-md", str(notes))
            with patch.object(refresh.test_castle_overview_gate, "run_tests", side_effect=ValueError("missing row")) as run:
                result = refresh.build_castle_gate_tests(args)
            run.assert_called_once_with()
            data = json.loads(report.read_bytes())
            text = notes.read_text(encoding="utf-8")
            self.assertFalse(result["passed"])
            self.assertFalse(data["passed"])
            self.assertEqual(result["failures"], ["ValueError: missing row"])
            self.assertEqual(data["failures"], result["failures"])
            self.assertEqual(result["summary"]["test_count"], len(data["tests"]))
            self.assertTrue(text.startswith("# Castle Overview Gate Tests\n"))
            self.assertIn("## Failures\n\n- ValueError: missing row", text)

    def test_all_original_dispatches_order_arguments_and_names_preserved(self):
        # Preserve the original 169-call/167-key oracle and admit only the
        # explicitly registered matrix-context, field-loss, Tile, content, Count
        # and hidden-soak suites.
        # It includes both repeated dependent calls and the zero-argument runner.
        tree = ast.parse(inspect.getsource(refresh.build_refresh))
        calls = sorted((n for n in ast.walk(tree) if isinstance(n, ast.Call)
                        and isinstance(n.func, ast.Name) and n.func.id == "collect"),
                       key=lambda n: (n.lineno, n.col_offset))
        rows = [(n.args[0].value, n.args[1].id, [a.id for a in n.args[2:]]) for n in calls]
        added = {"matrix_cell_release_tests", "battle_field_loss_tests", "battle_tile_replay_tests",
                 "battle_content_replay_tests", "battle_count_entry_tests", "battle_count_body_v2_tests",
                 "battle_native_count_authoring_tests",
                 "hidden_soak_integration_tests", "hidden_soak_harness_preflight_tests", "hidden_soak_cleanup_tests",
                 "hidden_soak_retained_files_tests", "hidden_soak_binary_artifacts_tests", "hidden_soak_log_observations_tests",
                 "hidden_soak_report_binding_tests", "hidden_soak_probe_composition_tests"}
        original_rows = [row for row in rows if row[0] not in added]
        digest = hashlib.sha256(json.dumps(original_rows, separators=(",", ":")).encode()).hexdigest()
        self.assertEqual(digest, "f17de72de1d1a03f102a095d454b1c71fd051ddffd60887e2aa0a0dba75dfc3e")
        self.assertEqual(len(original_rows), 169)
        self.assertEqual(len({row[0] for row in original_rows}), 167)
        self.assertEqual([row for row in rows if row[0] in added], [
            ("matrix_cell_release_tests", "build_matrix_cell_release_tests", ["args"]),
            ("battle_field_loss_tests", "build_battle_field_loss_tests", ["args"]),
            ("battle_tile_replay_tests", "build_battle_tile_replay_tests", ["args"]),
            ("battle_content_replay_tests", "build_battle_content_replay_tests", ["args"]),
            ("battle_count_entry_tests", "build_battle_count_entry_tests", ["args"]),
            ("battle_count_body_v2_tests", "build_battle_count_body_v2_tests", ["args"]),
            ("battle_native_count_authoring_tests", "build_battle_native_count_authoring_tests", ["args"]),
            ("hidden_soak_integration_tests", "build_hidden_soak_integration_tests", ["args"]),
            ("hidden_soak_harness_preflight_tests", "build_hidden_soak_harness_preflight_tests", ["args"]),
            ("hidden_soak_cleanup_tests", "build_hidden_soak_cleanup_tests", ["args"]),
            ("hidden_soak_retained_files_tests", "build_hidden_soak_retained_files_tests", ["args"]),
            ("hidden_soak_binary_artifacts_tests", "build_hidden_soak_binary_artifacts_tests", ["args"]),
            ("hidden_soak_log_observations_tests", "build_hidden_soak_log_observations_tests", ["args"]),
            ("hidden_soak_report_binding_tests", "build_hidden_soak_report_binding_tests", ["args"]),
            ("hidden_soak_probe_composition_tests", "build_hidden_soak_probe_composition_tests", ["args"]),
        ])
        self.assertEqual(len(rows), 184)
        self.assertFalse(any(isinstance(n.func, ast.Name) and n.func.id.startswith("build_")
                             for n in ast.walk(tree) if isinstance(n, ast.Call)))
        report = self.build()
        self.assertEqual([name for name, _ in self.calls], [row[1] for row in rows])
        self.assertEqual(self.calls[0], ("build_framed_offline_refresh", ()))
        for name, args in self.calls[1:]:
            self.assertIs(args[0], self.args, name)
        self.assertEqual(len(report["checks"]), 182)
        self.assertIs(report["passed"], True)

    def test_simple_test_policy_default_preserves_legacy_result(self):
        runner = SimpleNamespace(run_tests=lambda: None)
        with patch.object(refresh, "write_json") as writer, patch.object(refresh, "write_simple_tests_markdown"):
            result = refresh.simple_test_check(
                test_runner=runner, tests=["bounded helper fixture"], title="Legacy policy",
                json_path=Path("not-written.json"), md_path=Path("not-written.md"), guard_policy="unchanged guard",
            )
        payload = writer.call_args.args[1]
        self.assertIs(result["passed"], True)
        self.assertEqual(payload["runtime_policy"], (
            "repo-only fixture tests; launches only Python child processes for CLI coverage; "
            "does not launch Clash95, CDB, wrappers, PowerShell, or visible windows"
        ))
        self.assertEqual(payload["guard_policy"], "unchanged guard")
        self.assertEqual(result["summary"]["runtime_policy"], payload["runtime_policy"])

    def test_registered_matrix_cell_release_actual_entrypoint(self):
        import resolution_release_matrix as matrix
        import complete_hd_evidence as evidence
        slots = ((matrix, "ROOT"), (matrix, "CANDIDATE_ROOT"), (matrix, "_rebuild"),
                 (matrix, "MAX_JSON_BYTES"), (matrix, "MAX_ARTIFACT_BYTES"), (evidence, "BASE_SHA256"))
        originals = [getattr(module, name) for module, name in slots]
        # Run the registered suite itself. Only publication is mocked; no
        # runner, validator, source reader or authentication policy is replaced
        # by this registration test.
        with patch.object(refresh, "write_json") as write_json, patch.object(
            refresh, "write_simple_tests_markdown"
        ) as markdown:
            result = refresh.build_matrix_cell_release_tests(self.args)
        self.assertIs(result["passed"], True, result["failures"])
        write_json.assert_called_once()
        markdown.assert_called_once()
        payload = write_json.call_args.args[1]
        self.assertEqual(len(payload["tests"]), 2)
        self.assertIn("synthetic reconstruction and tiny private JSON files", payload["runtime_policy"])
        self.assertIn("no runtime or release acceptance", payload["guard_policy"])
        self.assertFalse(payload["failures"])
        for (module, name), original in zip(slots, originals):
            self.assertIs(getattr(module, name), original, f"leaked matrix fixture patch: {module.__name__}.{name}")

    def test_registered_battle_field_loss_actual_entrypoint(self):
        workflow = (TOOLS.parent / ".github/workflows/framed-offline.yml").read_text(encoding="utf-8")
        dependency = "python -m pip install --disable-pip-version-check --only-binary=:all: unicorn==2.1.4"
        self.assertIn(dependency, workflow)
        self.assertLess(workflow.index(dependency), workflow.index("python -B tools/test_current_evidence_refresh_collection.py"))
        self.assertIn("timeout-minutes: 45", workflow)
        # Invoke the actual suite; only report serializers are replaced.
        with patch.object(refresh, "write_json") as write_json, patch.object(refresh, "write_simple_tests_markdown") as markdown:
            result = refresh.build_battle_field_loss_tests(self.args)
        self.assertIs(result["passed"], True, result["failures"])
        write_json.assert_called_once()
        markdown.assert_called_once()
        payload = write_json.call_args.args[1]
        self.assertEqual(len(payload["tests"]), 2)
        self.assertIn("synthetic Unicorn CPU callbacks", payload["runtime_policy"])
        self.assertIn("no runtime or release acceptance", payload["guard_policy"])
        self.assertFalse(payload["failures"])

    def test_registered_battle_tile_replay_actual_entrypoint(self):
        workflow = (TOOLS.parent / ".github/workflows/battle-content-v2-contracts.yml").read_text(encoding="utf-8")
        dependency = "python -m pip install --disable-pip-version-check --only-binary=:all: unicorn==2.1.4"
        command = "python -B tools/test_battle_profile_tile_replay.py"
        self.assertLess(workflow.index(dependency), workflow.index(command))
        # Invoke the real no-skip suite. Only its report serializers are mocked.
        with patch.object(refresh, "write_json") as write_json, patch.object(refresh, "write_simple_tests_markdown") as markdown:
            result = refresh.build_battle_tile_replay_tests(self.args)
        self.assertIs(result["passed"], True, result["failures"])
        write_json.assert_called_once()
        markdown.assert_called_once()
        payload = write_json.call_args.args[1]
        self.assertEqual(len(payload["tests"]), 2)
        self.assertIn("scalar instruction oracles", payload["runtime_policy"])
        self.assertIn("no runtime or release acceptance", payload["guard_policy"])
        self.assertFalse(payload["failures"])

    def test_registered_battle_content_replay_actual_entrypoint(self):
        workflow = (TOOLS.parent / ".github/workflows/battle-content-v2-contracts.yml").read_text(encoding="utf-8")
        dependency = "python -m pip install --disable-pip-version-check --only-binary=:all: unicorn==2.1.4"
        command = "python -B tools/test_battle_profile_content_replay.py"
        self.assertLess(workflow.index(dependency), workflow.index(command))
        # Invoke the strict actual runner. Only output serializers are mocked.
        with patch.object(refresh, "write_json") as write_json, patch.object(refresh, "write_simple_tests_markdown") as markdown:
            result = refresh.build_battle_content_replay_tests(self.args)
        self.assertIs(result["passed"], True, result["failures"])
        write_json.assert_called_once()
        markdown.assert_called_once()
        payload = write_json.call_args.args[1]
        self.assertEqual(len(payload["tests"]), 2)
        self.assertIn("partial-register scalar instruction oracles", payload["runtime_policy"])
        self.assertIn("no runtime or release acceptance", payload["guard_policy"])
        self.assertFalse(payload["failures"])

    def test_registered_battle_count_entry_actual_entrypoint(self):
        workflow = (TOOLS.parent / ".github/workflows/battle-content-v2-contracts.yml").read_text(encoding="utf-8")
        dependency = "python -m pip install --disable-pip-version-check --only-binary=:all: unicorn==2.1.4"
        command = "python -B tools/test_battle_profile_count_entry.py"
        self.assertLess(workflow.index(dependency), workflow.index(command))
        self.assertEqual(self.args.battle_count_entry_tests_json,
                         Path("captures/current/battle-count-entry-tests-current.json"))
        self.assertEqual(self.args.battle_count_entry_tests_md,
                         Path("captures/current/battle-count-entry-tests-current.md"))
        options = parsed_args("--battle-count-entry-tests-json", "count-fixture.json",
                              "--battle-count-entry-tests-md", "count-fixture.md")
        self.assertEqual(options.battle_count_entry_tests_json, Path("count-fixture.json"))
        self.assertEqual(options.battle_count_entry_tests_md, Path("count-fixture.md"))
        # Run the strict real suite; replace only its two output serializers.
        with patch.object(refresh, "write_json") as write_json, patch.object(refresh, "write_simple_tests_markdown") as markdown:
            result = refresh.build_battle_count_entry_tests(self.args)
        self.assertIs(result["passed"], True, result["failures"])
        write_json.assert_called_once()
        markdown.assert_called_once()
        payload = write_json.call_args.args[1]
        self.assertEqual(len(payload["tests"]), 2)
        self.assertIn("authored Count stub; no original Count body", payload["runtime_policy"])
        self.assertIn("no runtime or release acceptance", payload["guard_policy"])
        self.assertFalse(payload["failures"])

    def test_registered_battle_count_body_v2_actual_entrypoint(self):
        workflow = (TOOLS.parent / ".github/workflows/battle-content-v2-contracts.yml").read_text(encoding="utf-8")
        dependency = "python -m pip install --disable-pip-version-check --only-binary=:all: unicorn==2.1.4"
        command = "python -B tools/test_battle_profile_count_body_v2.py"
        self.assertLess(workflow.index(dependency), workflow.index(command))
        self.assertEqual(self.args.battle_count_body_v2_tests_json,
                         Path("captures/current/battle-count-body-v2-tests-current.json"))
        self.assertEqual(self.args.battle_count_body_v2_tests_md,
                         Path("captures/current/battle-count-body-v2-tests-current.md"))
        options = parsed_args("--battle-count-body-v2-tests-json", "body-fixture.json",
                              "--battle-count-body-v2-tests-md", "body-fixture.md")
        self.assertEqual(options.battle_count_body_v2_tests_json, Path("body-fixture.json"))
        self.assertEqual(options.battle_count_body_v2_tests_md, Path("body-fixture.md"))
        # The actual strict fixture runs; only its serializers are replaced.
        with patch.object(refresh, "write_json") as write_json, patch.object(refresh, "write_simple_tests_markdown") as markdown:
            result = refresh.build_battle_count_body_v2_tests(self.args)
        self.assertIs(result["passed"], True, result["failures"])
        write_json.assert_called_once()
        markdown.assert_called_once()
        payload = write_json.call_args.args[1]
        self.assertEqual(len(payload["tests"]), 2)
        self.assertIn("authored Count scalar tails; no original Count body", payload["runtime_policy"])
        self.assertIn("no runtime or release acceptance", payload["guard_policy"])
        self.assertFalse(payload["failures"])

    def test_registered_battle_native_count_authoring_actual_entrypoint(self):
        fixture = refresh.test_battle_profile_native_count_original
        workflow = (TOOLS.parent / ".github/workflows/battle-content-v2-contracts.yml").read_text(encoding="utf-8")
        command = "python -B tools/test_battle_profile_native_count_original.py"
        self.assertIn("run: " + command + "\n", workflow)
        self.assertNotIn(command + " --original-backed", workflow)
        self.assertEqual(self.args.battle_native_count_authoring_tests_json,
                         Path("captures/current/battle-native-count-authoring-tests-current.json"))
        self.assertEqual(self.args.battle_native_count_authoring_tests_md,
                         Path("captures/current/battle-native-count-authoring-tests-current.md"))
        options = parsed_args("--battle-native-count-authoring-tests-json", "authoring-fixture.json",
                              "--battle-native-count-authoring-tests-md", "authoring-fixture.md")
        self.assertEqual(options.battle_native_count_authoring_tests_json, Path("authoring-fixture.json"))
        self.assertEqual(options.battle_native_count_authoring_tests_md, Path("authoring-fixture.md"))
        # Run all four real authoring checks. Only serializers are mocked;
        # an accidental opt-in runtime path is an error, not source proof.
        with patch.object(refresh, "write_json") as writer, patch.object(refresh, "write_simple_tests_markdown") as markdown, \
             patch.object(fixture, "load_runtime", side_effect=AssertionError("original-backed runtime is forbidden here")), \
             patch.object(fixture, "machine_class", side_effect=AssertionError("CPU machine is forbidden here")):
            result = refresh.build_battle_native_count_authoring_tests(self.args)
        self.assertIs(result["passed"], True, result["failures"])
        writer.assert_called_once()
        markdown.assert_called_once()
        payload = writer.call_args.args[1]
        self.assertEqual(len(payload["tests"]), 2)
        self.assertIn("no original file, CPU interpreter", payload["runtime_policy"])
        self.assertIn("original_opcode_cpu_verified remains false", payload["guard_policy"])
        self.assertIn("no runtime or release acceptance", payload["guard_policy"])
        self.assertFalse(payload["failures"])

    @unittest.skipUnless(
        sys.platform == "win32" and refresh.test_hidden_soak_harness_preflight.POWERSHELL.exists(),
        "real pure-PowerShell registration needs Windows",
    )
    def test_registered_hidden_preflight_entrypoint_and_runtime_policy(self):
        # Exercise the actual registered runner, not a mocked callable. Output
        # serializers alone are mocked so no canonical evidence is rewritten.
        with patch.object(refresh, "write_json") as write_json, patch.object(
            refresh, "write_simple_tests_markdown"
        ):
            result = refresh.build_hidden_soak_harness_preflight_tests(self.args)
        self.assertIs(result["passed"], True, result["failures"])
        payload = write_json.call_args.args[1]
        self.assertIn("isolated read-only PowerShell", payload["runtime_policy"])
        self.assertIn("never executes the runtime harness", payload["runtime_policy"])
        self.assertNotIn("does not launch Clash95, CDB, wrappers, PowerShell", payload["runtime_policy"])
        self.assertIn("tiny private files", payload["runtime_policy"])

    @unittest.skipUnless(
        sys.platform == "win32" and refresh.test_hidden_soak_cleanup.POWERSHELL.exists(),
        "real mocked-native orchestration registration needs Windows",
    )
    def test_registered_hidden_cleanup_entrypoint_and_runtime_policy(self):
        with patch.object(refresh, "write_json") as write_json, patch.object(
            refresh, "write_simple_tests_markdown"
        ):
            result = refresh.build_hidden_soak_cleanup_tests(self.args)
        self.assertIs(result["passed"], True, result["failures"])
        payload = write_json.call_args.args[1]
        self.assertIn("mocked native adapter", payload["runtime_policy"])
        self.assertIn("no native ownership proof", payload["guard_policy"])

    def test_registered_hidden_integration_entrypoint(self):
        with patch.object(refresh, "write_json") as write_json, patch.object(
            refresh, "write_simple_tests_markdown"
        ):
            result = refresh.build_hidden_soak_integration_tests(self.args)
        self.assertIs(result["passed"], True, result["failures"])
        payload = write_json.call_args.args[1]
        self.assertIn("synthetic source-only integration", payload["guard_policy"])
        self.assertEqual(len(payload["tests"]), 5)

    def assert_registered_retained_entrypoint(self, builder_name, runtime_fragment, guard_fragment):
        reader_slots = (("hidden_soak_retained_files", "_read_retained_file"),
                        ("hidden_soak_binary_artifacts", "_read_retained_file"),
                        ("hidden_soak_log_observations", "_reader"),
                        ("hidden_soak_report_binding", "_read_retained_file"))
        originals = [(importlib.import_module(module), name) for module, name in reader_slots]
        readers = [getattr(module, name) for module, name in originals]
        # These are the actual registered suite entrypoints. Only output
        # serializers are replaced; no runner, validator, hash or IO policy is
        # mocked by the registration test.
        with patch.object(refresh, "write_json") as write_json, patch.object(refresh, "write_simple_tests_markdown") as markdown:
            result = getattr(refresh, builder_name)(self.args)
        self.assertIs(result["passed"], True, result["failures"])
        write_json.assert_called_once()
        markdown.assert_called_once()
        payload = write_json.call_args.args[1]
        self.assertEqual(len(payload["tests"]), 2)
        self.assertIn(runtime_fragment, payload["runtime_policy"])
        self.assertIn(guard_fragment, payload["guard_policy"])
        self.assertFalse(payload["failures"])
        for (module, name), original in zip(originals, readers):
            self.assertIs(getattr(module, name), original, f"leaked fixture reader: {module.__name__}.{name}")

    def test_registered_retained_files_actual_entrypoint(self):
        self.assert_registered_retained_entrypoint(
            "build_hidden_soak_retained_files_tests", "tiny private files and RAM-only full frames", "no native producer",
        )

    def test_registered_binary_artifacts_actual_entrypoint(self):
        self.assert_registered_retained_entrypoint(
            "build_hidden_soak_binary_artifacts_tests", "fixed file-reader boundary", "no original, loaded-image",
        )

    @unittest.skipUnless(
        sys.platform == "win32" and refresh.test_hidden_soak_log_observations.POWERSHELL.exists(),
        "real PowerShell-parity registration needs Windows",
    )
    def test_registered_log_observations_actual_entrypoint(self):
        self.assert_registered_retained_entrypoint(
            "build_hidden_soak_log_observations_tests", "source-only synthetic log", "no native producer",
        )

    def test_registered_report_binding_actual_entrypoint(self):
        self.assert_registered_retained_entrypoint(
            "build_hidden_soak_report_binding_tests", "actual tiny private JSON files", "no native producer",
        )

    def test_registered_probe_composition_actual_entrypoint(self):
        self.assert_registered_retained_entrypoint(
            "build_hidden_soak_probe_composition_tests", "no PowerShell", "probe construction byte consistency",
        )

    def test_next_actual_production_builder_cannot_use_prior_fixture_readers(self):
        from test_hd_soak_report import passing_hidden_report
        from test_hidden_soak_artifact_fixtures import fixture_artifact_reads
        with tempfile.TemporaryDirectory(prefix="hidden-collection-tiny-") as directory:
            tmp = Path(directory)
            with fixture_artifact_reads():
                baseline = passing_hidden_report(tmp)
            source = tmp / "source.json"
            baseline["report_json"] = str(source)
            source.write_text(json.dumps(baseline), encoding="ascii")
            self.args.hd_soak_first_step_report = source
            self.args.hd_soak_report = tmp / "absent.json"
            # Execute the new registrations first, then the actual next
            # production collector in the declared aggregate order. Its only
            # mock is publication; default retained-file reads must fail.
            builders = ["build_hidden_soak_retained_files_tests", "build_hidden_soak_binary_artifacts_tests"]
            # The log-observation suite's strict runner counts its Windows-only
            # PowerShell parity skip as an incomplete pass elsewhere.
            if sys.platform == "win32" and refresh.test_hidden_soak_log_observations.POWERSHELL.exists():
                builders.append("build_hidden_soak_log_observations_tests")
            for builder in builders:
                with patch.object(refresh, "write_json"), patch.object(refresh, "write_simple_tests_markdown"):
                    result = getattr(refresh, builder)(self.args)
                self.assertIs(result["passed"], True, result["failures"])
            with patch.object(refresh.hd_soak_failure_triage, "write_outputs") as output:
                production = refresh.build_hd_soak_failure_triage(self.args)
            self.assertIs(production["passed"], False)
            self.assertEqual(production["summary"]["classification"], "guard_validation_failure")
            triage = output.call_args.args[0]
            self.assertTrue(any("retained" in failure.lower() for failure in triage["guard_validation"]["failures"]))

    def test_early_missing_input_keeps_completed_and_later_results(self):
        message = "captures/current/patch-stage-current-hd-map.json is missing"
        def missing(args):
            raise FileNotFoundError(message)
        report = self.build({"build_hd_map_smoke": missing})
        error = self.assert_diagnostic(report, "hd_map_smoke", "FileNotFoundError", message)
        self.assertEqual(error["builder"], "build_hd_map_smoke")
        self.assertIs(report["checks"]["framed_offline_fixtures"], self.records["build_framed_offline_refresh"])
        self.assertIs(report["checks"]["evidence_index_check"], self.records["build_evidence_index_check"])
        self.assertEqual(len(self.calls), 184)
        self.assertIs(report["passed"], False)

    def test_actual_hd_map_builder_exception_is_collected_before_writes(self):
        original = self.builders["build_hd_map_smoke"]
        missing = FileNotFoundError("original missing patch manifest")
        with self.mocked_builders(), patch.object(refresh, "build_hd_map_smoke", original), \
             patch.object(refresh.hd_map_smoke_matrix, "build_matrix", side_effect=missing) as matrix, \
             patch.object(refresh, "write_json") as writer:
            report = refresh.build_refresh(self.args)
        self.assert_diagnostic(report, "hd_map_smoke", "FileNotFoundError", str(missing))
        smoke_args = matrix.call_args.args[0]
        self.assertEqual(smoke_args.patch_report_json, self.args.hd_map_patch_report_json)
        self.assertEqual(smoke_args.normal_run, self.args.normal_run)
        writer.assert_not_called()

    def test_malformed_original_json_keeps_original_exception(self):
        with self.assertRaises(json.JSONDecodeError) as caught:
            json.loads("{malformed")
        original_error = caught.exception
        def malformed(args):
            raise original_error
        report = self.build({"build_hd_layout_summary": malformed})
        self.assert_diagnostic(report, "hd_layout_summary", "JSONDecodeError", str(original_error))
        self.assertIs(report["checks"]["hd_layout_summary_tests"], self.records["build_hd_layout_summary_tests"])

    def test_actual_downstream_guard_malformed_read_keeps_later_checks(self):
        original = self.builders["build_no_visible_runtime_guard"]
        with self.mocked_builders(), patch.object(refresh, "build_no_visible_runtime_guard", original), \
             patch.object(Path, "exists", return_value=True), \
             patch.object(Path, "read_text", return_value="{invalid"):
            report = refresh.build_refresh(self.args)
        check = report["checks"]["no_visible_runtime_guard"]
        self.assertEqual(check["collection_errors"][0]["exception_type"], "JSONDecodeError")
        self.assertIs(report["checks"]["process_hygiene_guard"], self.records["build_process_hygiene_guard"])
        self.assertIs(report["passed"], False)

    def test_missing_middle_and_final_inputs_do_not_abort_collection(self):
        for builder, key in (("build_first_mission_visual_audit", "first_mission_visual_audit"),
                             ("build_evidence_index_check", "evidence_index_check")):
            with self.subTest(key=key):
                self.calls.clear()
                def missing(*args):
                    raise FileNotFoundError("missing " + key)
                report = self.build({builder: missing})
                self.assert_diagnostic(report, key, "FileNotFoundError", "missing " + key)
                self.assertEqual(len(self.calls), 184)
                self.assertEqual(self.calls[-1][0], "build_current_completion_summary")

    def test_downstream_checks_receive_same_partial_dictionary_and_namespace(self):
        def missing(args):
            raise FileNotFoundError("missing raw input")
        report = self.build({"build_hd_map_smoke": missing})
        expected = {"build_right_bottom_compose_decision", "build_right_bottom_compose_matrix",
                    "build_no_visible_runtime_guard", "build_no_popup_boundary_guard",
                    "build_docs_consistency_guard", "build_current_completion_summary"}
        self.assertEqual({name for name, _, _ in self.snapshots}, expected)
        for name, checks, snapshot in self.snapshots:
            self.assertIs(checks, report["checks"], name)
            self.assertIs(snapshot["hd_map_smoke"]["passed"], False, name)
            self.assertEqual(snapshot["hd_map_smoke"]["collection_errors"][0]["exception_type"], "FileNotFoundError")

    def test_repeated_check_first_exception_stays_false_after_success(self):
        for builder, key in (("build_no_popup_boundary_guard", "no_popup_boundary_guard"),
                             ("build_current_completion_summary", "current_completion_summary")):
            with self.subTest(key=key):
                count = 0
                def retry(*args):
                    nonlocal count
                    count += 1
                    if count == 1:
                        raise ValueError("first attempt failed")
                    return self.records[builder]
                report = self.build({builder: retry})
                self.assertEqual(count, 2)
                self.assert_diagnostic(report, key, "ValueError", "first attempt failed")
                self.assertIs(report["passed"], False)
                self.assertIs(self.records[builder]["passed"], True)
                self.assertNotIn("collection_errors", self.records[builder])
                if key == "no_popup_boundary_guard":
                    final_summary = [snapshot for name, _, snapshot in self.snapshots
                                     if name == "build_current_completion_summary"][-1]
                    self.assertIs(final_summary[key]["passed"], False)

    def test_repeated_check_preserves_both_original_exceptions(self):
        count = 0
        def fail(*args):
            nonlocal count
            count += 1
            if count == 1:
                raise FileNotFoundError("first original")
            raise RuntimeError("second original")
        report = self.build({"build_no_popup_boundary_guard": fail})
        errors = report["checks"]["no_popup_boundary_guard"]["collection_errors"]
        self.assertEqual([(e["attempt"], e["exception_type"], e["exception_message"]) for e in errors],
                         [(1, "FileNotFoundError", "first original"), (2, "RuntimeError", "second original")])

    def test_normal_success_and_existing_evidence_failure_are_preserved(self):
        record = {"passed": False, "summary": {"stable_stage_should_change": False},
                  "failures": ["existing evidence rejection"], "json": "original-report.json"}
        self.records["build_stable_stage_guard"] = record
        report = self.build()
        self.assertIs(report["checks"]["stable_stage_guard"], record)
        self.assertIs(report["checks"]["hd_map_smoke"], self.records["build_hd_map_smoke"])
        self.assertEqual(report["failures"], ["stable_stage_guard: existing evidence rejection"])
        self.assertNotIn("collection_errors", record)

    def test_malformed_return_records_fail_before_summary_rendering(self):
        invalid = (None, [], {"passed": "true"}, {"passed": True, "summary": []},
                   {"passed": True, "failures": "wrong"}, {"passed": True, "failures": [1]},
                   {"passed": True, "summary": {"unwritable": object()}})
        for record in invalid:
            with self.subTest(record=record):
                report = self.build({"build_hd_map_smoke": lambda args: record})
                error = report["checks"]["hd_map_smoke"]["collection_errors"][0]
                self.assertEqual(error["exception_type"], "TypeError")
                self.assertIs(report["passed"], False)
                with redirect_stdout(StringIO()):
                    refresh.print_refresh(report)
                json.dumps(report)

    def test_traceback_is_bounded_while_original_message_is_preserved(self):
        message = "original failure " + "X" * 50000
        def fail(args):
            raise RuntimeError(message)
        report = self.build({"build_hd_map_smoke": fail})
        error = report["checks"]["hd_map_smoke"]["collection_errors"][0]
        self.assertEqual(error["exception_message"], message)
        self.assertEqual(len(error["traceback"]), 16384)
        self.assertIs(error["traceback_truncated"], True)

    def test_exception_cause_remains_in_traceback(self):
        def fail(args):
            try:
                json.loads("{original malformed JSON")
            except json.JSONDecodeError as cause:
                raise FileNotFoundError("original downstream failure") from cause
        report = self.build({"build_hd_map_smoke": fail})
        trace = report["checks"]["hd_map_smoke"]["collection_errors"][0]["traceback"]
        self.assertIn("JSONDecodeError", trace)
        self.assertIn("FileNotFoundError", trace)
        self.assertIn("original downstream failure", trace)

    def test_system_exit_and_keyboard_interrupt_are_not_swallowed(self):
        for kind in (SystemExit, KeyboardInterrupt):
            with self.subTest(kind=kind):
                def interrupted(args):
                    raise kind("stop requested")
                with self.mocked_builders({"build_hd_map_smoke": interrupted}):
                    with self.assertRaises(kind):
                        refresh.build_refresh(self.args)

    def test_cli_overrides_and_runtime_policy_are_forwarded_unchanged(self):
        self.args = parsed_args("--normal-run", "selected-normal", "--forced-run", "selected-forced",
                                "--hd-map-patch-report-json", "selected-patch.json",
                                "--manual-directinput-proof", "selected-proof.json",
                                "--promotion-override-manifest", "selected-override.json",
                                "--hd-soak-report", "selected-soak.json",
                                "--hd-soak-first-step-report", "selected-first-step.json",
                                "--write-json", "selected-refresh.json", "--write-markdown", "selected-refresh.md")
        report = self.build()
        for name, args in self.calls[1:]:
            self.assertIs(args[0], self.args, name)
        self.assertEqual(self.args.hd_map_patch_report_json, Path("selected-patch.json"))
        self.assertEqual(self.args.manual_directinput_proof, Path("selected-proof.json"))
        self.assertEqual(self.args.promotion_override_manifest, Path("selected-override.json"))
        self.assertFalse(self.args.allow_manual_directinput_cdb_only_promotion)
        self.assertFalse(self.args.allow_right_bottom_compose_cdb_only_promotion)
        self.assertEqual(report["runtime_policy"],
                         "repo/local metadata only; does not launch Clash95, CDB, wrappers, or visible windows")

    def test_main_preserves_exit_policy_and_writes_failed_summary(self):
        def missing(args):
            raise FileNotFoundError("missing source evidence")
        for required, expected in ((False, 0), (True, 2)):
            with self.subTest(required=required):
                self.args.require_pass = required
                events = []
                with self.mocked_builders({"build_hd_map_smoke": missing}), \
                     patch.object(refresh, "parse_args", return_value=self.args), \
                     patch.object(refresh, "print_refresh", side_effect=lambda r: events.append(("print", r))), \
                     patch.object(refresh, "write_json", side_effect=lambda p, r: events.append(("json", p, r))), \
                     patch.object(refresh, "write_markdown", side_effect=lambda p, r: events.append(("markdown", p, r))):
                    self.assertEqual(refresh.main(), expected)
                self.assertEqual([event[0] for event in events], ["print", "json", "markdown"])
                self.assertIs(events[0][1], events[1][2])
                self.assertIs(events[1][2], events[2][2])
                self.assertIs(events[0][1]["passed"], False)
                self.assertEqual(events[1][1], self.args.write_json)
                self.assertEqual(events[2][1], self.args.write_markdown)

    def test_real_serializers_and_print_render_diagnostics_without_files(self):
        def missing(args):
            raise FileNotFoundError("missing manifest retained")
        report = self.build({"build_hd_map_smoke": missing})
        with patch.object(Path, "mkdir"), patch.object(Path, "write_text") as write:
            refresh.write_json(Path("fixture-report.json"), report)
            json_record = json.loads(write.call_args.args[0])
            self.assertIs(json_record["checks"]["hd_map_smoke"]["passed"], False)
            refresh.write_markdown(Path("fixture-report.md"), report)
            self.assertIn("FileNotFoundError: missing manifest retained", write.call_args.args[0])
        output = StringIO()
        with redirect_stdout(output):
            refresh.print_refresh(report)
        self.assertIn("hd_map_smoke: FAIL", output.getvalue())
        self.assertIn("FileNotFoundError: missing manifest retained", output.getvalue())


    def test_parallel_collection_preserves_unittest_discovery(self):
        module = sys.modules[__name__]
        loader = unittest.TestLoader()
        original = loader.loadTestsFromModule(module)
        names = [name for group in registered_batches(original) for name in group]
        selected = loader.loadTestsFromNames(names, module=module)
        self.assertFalse(loader.errors)
        self.assertCountEqual(
            [case.id() for group in original for case in group],
            [case.id() for group in selected for case in group],
        )
        with self.assertRaises(ValueError):
            registered_batches(unittest.TestSuite([original, original]))
        with self.assertRaises(ValueError):
            registered_batches(unittest.TestSuite([self]))


# Give the three longest CPU suites their own process. Discover the rest so a
# new test always runs, without maintaining a second list of test methods.
HEAVY_REGISTRATIONS = (
    "CollectionTests.test_registered_battle_content_replay_actual_entrypoint",
    "CollectionTests.test_registered_battle_field_loss_actual_entrypoint",
    "CollectionTests.test_registered_battle_count_body_v2_actual_entrypoint",
)


def registered_batches(suite):
    def names(group):
        for test in group:
            if isinstance(test, unittest.TestSuite):
                yield from names(test)
            else:
                yield test.id().removeprefix(__name__ + ".")

    cases = list(names(suite))
    if not cases or len(cases) != len(set(cases)):
        raise ValueError("Empty suite or duplicate test IDs")
    remaining = list(cases)
    batches = []
    for name in HEAVY_REGISTRATIONS:
        remaining.remove(name)  # A renamed or missing registration fails the build.
        batches.append([name])
    if remaining:
        batches.append(remaining)
    return batches


def run_parallel():
    from concurrent.futures import ThreadPoolExecutor
    import subprocess

    def worker(names):
        return subprocess.run(
            [sys.executable, "-B", str(Path(__file__).resolve()), *names],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
        )

    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    batches = registered_batches(suite)
    print(f"Running {suite.countTestCases()} collection tests in {len(batches)} groups", flush=True)
    failed = False
    with ThreadPoolExecutor(max_workers=4) as pool:
        for result in pool.map(worker, batches):
            sys.stdout.buffer.write(result.stdout)
            sys.stdout.buffer.flush()
            if result.returncode:
                failed = True
    return int(failed)


if __name__ == "__main__":
    if sys.argv[1:] == ["--parallel"]:
        sys.exit(run_parallel())
    unittest.main(verbosity=2)
