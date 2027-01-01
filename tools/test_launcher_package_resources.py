"""Portable standalone source-integrity checks; no compiler or game starts."""
from __future__ import annotations

import importlib
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import subprocess
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/launcher"))
import package_resources as resources
import bootstrap


class WindowsResourceTests(unittest.TestCase):
    def test_icon_contains_the_six_complete_windows_sizes(self):
        import struct
        from prepare_launcher_bundle import launcher_icon

        raw = launcher_icon()
        self.assertEqual(struct.unpack_from("<HHH", raw), (0, 1, 6))
        offset = 6 + 16 * 6
        for i, size in enumerate((16, 32, 48, 64, 128, 256)):
            w, h, _, _, planes, bits, length, start = struct.unpack_from("<BBBBHHII", raw, 6 + i * 16)
            self.assertEqual((w or 256, h or 256, planes, bits, start), (size, size, 1, 32, offset))
            self.assertEqual(struct.unpack_from("<IiiHH", raw, start), (40, size, 2*size, 1, 32))
            self.assertEqual(length, 40 + size * (size * 4 + ((size + 31) // 32) * 4))
            # Windows can use either alpha or the legacy AND mask.
            pixels = start + 40
            mask = pixels + size * size * 4
            stride = (size + 31) // 32 * 4
            alpha = raw[pixels + 3:mask:4]
            self.assertEqual(set(alpha), {0, 255})
            for index, value in enumerate(alpha):
                y, x = divmod(index, size)
                hidden = raw[mask + y * stride + x // 8] & (128 >> (x % 8))
                self.assertEqual(bool(hidden), value == 0)
            offset += length
        self.assertEqual(offset, len(raw))

    def test_windows_version_and_prerelease_flag(self):
        from prepare_launcher_bundle import windows_version

        for n in (1, 2):
            rc = windows_version(f"1.0.0-rc.{n}")
            self.assertIn(f"ProductVersion', '1.0.0-rc.{n}'", rc)
            self.assertIn(f"filevers=(1, 0, 0, {n})", rc)
            self.assertIn("flags=2", rc)
        self.assertIn("flags=0", windows_version("1.0.0"))
        for bad in ("1.0.0-rc", "1.2.3-rc.77777", "1.0.0'"):
            with self.assertRaises(ValueError):
                windows_version(bad)


class CheckoutBytesTests(unittest.TestCase):
    @unittest.skipUnless((ROOT / ".git").exists(), "Git checkout required to inspect checkout rules")
    def test_git_pins_every_launcher_resource_and_the_battle_adapter(self):
        # The launcher hashes the raw resource bytes. The local qualification
        # tool also records its own battle adapter alongside those sources.
        paths = (*resources.RESOURCE_FILES, "tools/hd_multires_battle_recipe.py")
        result = subprocess.run(
            ["git", "check-attr", "-z", "--stdin", "text", "eol"], cwd=ROOT, check=True,
            input=b"".join(name.encode("utf-8") + b"\0" for name in paths), stdout=subprocess.PIPE,
        )
        fields = result.stdout.decode("utf-8").split("\0")
        self.assertEqual(len(fields), 6 * len(paths) + 1)
        for i, name in enumerate(paths):
            with self.subTest(path=name):
                a, text, treatment, b, eol, ending = fields[6 * i:6 * i + 6]
                self.assertEqual((a, text, b, eol), (name, "text", name, "eol"))
                self.assertIn((treatment, ending), {("unset", "unspecified"), ("set", "lf"), ("set", "crlf")})


class BundleResourcesTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="clash-hd-package-fixture-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        for name in resources.RESOURCE_FILES:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"VALUE = 123\n" if name.endswith(".py") else b"{}\n")
        self.raw = resources.inventory_bytes(self.root)
        self.digest = resources.sha256(self.raw)
        (self.root / resources.INVENTORY_NAME).write_bytes(self.raw)

    def test_complete_raw_resources_keep_exact_paths_bytes_and_source_identity(self):
        verified = resources.verify_resources(self.root, self.digest)
        self.assertEqual(set(verified), set(resources.RESOURCE_FILES))
        self.assertEqual((self.root / "src/patcher/framed_minimap.py").read_bytes(), b"VALUE = 123\n")
        with patch.object(sys, "meta_path", list(sys.meta_path)), patch.dict(sys.modules):
            for name in ("src", "src.patcher", "src.patcher.framed_minimap"):
                sys.modules.pop(name, None)
            resources.install_source_importer(self.root, verified)
            module = importlib.import_module("src.patcher.framed_minimap")
            self.assertEqual(module.VALUE, 123)
            self.assertEqual(Path(module.__file__), self.root / "src/patcher/framed_minimap.py")
            self.assertFalse((self.root / "src/patcher/__pycache__").exists())

    def test_mutated_missing_and_rehashed_inventory_resources_fail(self):
        target = self.root / "src/patcher/framed_minimap.py"
        target.write_bytes(b"VALUE = 999\n")
        with self.assertRaisesRegex(ValueError, "preflight failed"):
            resources.verify_resources(self.root, self.digest)
        # Updating both source and the external inventory cannot replace the
        # inventory identity embedded in the compiled launcher.
        (self.root / resources.INVENTORY_NAME).write_bytes(resources.inventory_bytes(self.root))
        with self.assertRaisesRegex(ValueError, "inventory differs"):
            resources.verify_resources(self.root, self.digest)
        (self.root / resources.INVENTORY_NAME).write_bytes(self.raw)
        target.unlink()
        with self.assertRaises(OSError):
            resources.verify_resources(self.root, self.digest)

    def test_inventory_cannot_expand_shrink_or_duplicate_the_fixed_allowlist(self):
        for operation in ("add", "remove", "duplicate"):
            modified = json.loads(self.raw)
            if operation == "add":
                modified["files"]["clash95.exe"] = "0" * 64
            elif operation == "remove":
                modified["files"].pop("src/display_plan.py")
            if operation == "duplicate":
                raw = b'{"schema":"a","schema":"b","files":{}}'
            else:
                raw = json.dumps(modified).encode()
            (self.root / resources.INVENTORY_NAME).write_bytes(raw)
            with self.subTest(operation=operation), self.assertRaises(ValueError):
                resources.verify_resources(self.root, resources.sha256(raw))

    def test_unlisted_project_source_and_source_changed_after_preflight_cannot_import(self):
        verified = resources.verify_resources(self.root, self.digest)
        extra = self.root / "src/patcher/unlisted.py"
        extra.write_bytes(b"raise AssertionError('must not execute')\n")
        (self.root / "src/patcher/framed_minimap.py").write_bytes(b"VALUE = 999\n")
        with patch.object(sys, "meta_path", list(sys.meta_path)), patch.dict(sys.modules):
            for name in ("src", "src.patcher", "src.patcher.framed_minimap"):
                sys.modules.pop(name, None)
            resources.install_source_importer(self.root, verified)
            with self.assertRaisesRegex(ModuleNotFoundError, "outside.*allowlist"):
                importlib.import_module("src.patcher.unlisted")
            with self.assertRaisesRegex(ImportError, "changed before import"):
                importlib.import_module("src.patcher.framed_minimap")

    def test_frozen_preflight_requires_compiled_inventory_identity(self):
        with patch.object(sys, "frozen", True, create=True), patch.object(sys, "_MEIPASS", str(self.root), create=True):
            with patch.dict(sys.modules, {"launcher_bundle_identity": None}):
                self.assertFalse(bootstrap.bundled_sources_verified())
                with self.assertRaises(ImportError):
                    bootstrap.ensure_repo_paths()

    def test_packaging_inventory_contains_only_public_source_and_two_data_files(self):
        self.assertEqual(len(resources.RESOURCE_FILES), len(set(resources.RESOURCE_FILES)))
        self.assertTrue(all(name.endswith(".py") for name in resources.SOURCE_FILES))
        self.assertEqual(resources.DATA_FILES, ("src/launcher/resolutions.json", "src/launcher/resolution_evidence.json", "dxcfg_windowed.ini"))
        self.assertTrue(all(not name.startswith(("captures/", "reports/", "tests/", ".git/"))
                            for name in resources.RESOURCE_FILES))
        for unsafe in ("../source.py", "/source.py", "src//source.py", "src/./source.py"):
            with self.subTest(path=unsafe), self.assertRaises(ValueError):
                resources._plain_file(self.root, unsafe)


class Bundled1080Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="clash-hd-inventory-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.path = "src/patcher/framed_minimap.py"
        self.file = self.root / self.path
        self.file.parent.mkdir(parents=True)
        self.file.write_bytes(b"VALUE = 123\n")
        self.declared = {self.path: resources.sha256(self.file.read_bytes())}

    def reader(self, provider):
        return resources._checked_source_list(self.root, self.declared, provider)

    def test_bundled_loader_checks_files_on_every_request_and_reconstructs_at_exit(self):
        path = self.root / resources._ROWS
        path.write_text("calls = 0\ndef source_hashes():\n    global calls\n    calls += 1\n"
                        f"    return {self.declared!r}\n", encoding="utf-8")
        files = {**self.declared, resources._ROWS: resources.sha256(path.read_bytes())}
        loader = resources._RawSourceLoader(self.root, resources._ROWS, files)
        spec = importlib.util.spec_from_file_location("test_ancestor", path, loader=loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        for before in (0, 3):
            with patch.object(resources, "_read", wraps=resources._read) as read:
                with resources.checking_1080_sources():
                    module.source_hashes().clear()
                    self.assertEqual(module.source_hashes(), self.declared)
                    self.assertEqual(module.calls, before + 1)
                    self.assertEqual(read.call_count, 2)
                self.assertEqual(module.calls, before + 2)
            self.assertEqual(module.source_hashes(), self.declared)
            self.assertEqual(module.calls, before + 3)

    def test_reject_same_length_change_even_when_time_is_restored(self):
        import os
        reader = self.reader(self.declared.copy)
        old = self.file.stat()
        with self.assertRaisesRegex(ValueError, "source changed"):
            with resources.checking_1080_sources():
                reader()
                self.file.write_bytes(b"VALUE = 124\n")
                os.utime(self.file, ns=(old.st_atime_ns, old.st_mtime_ns))
                reader()
        self.assertIsNone(resources._source_lists.get())

    def test_reject_missing_unlisted_or_rehashed_input(self):
        for changed in ({}, {"unlisted.py": "0"*64}, {self.path: "1"*64}):
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, "inventory"):
                with resources.checking_1080_sources():
                    self.reader(changed.copy)()
        with self.assertRaises((ValueError, FileNotFoundError)):
            with resources.checking_1080_sources():
                reader = self.reader(self.declared.copy)
                reader()
                self.file.unlink()
                reader()

    def test_provider_change_after_last_use_aborts_and_nested_scope_is_separate(self):
        answers = iter([self.declared, self.declared, self.declared, {}])
        reader = self.reader(answers.__next__)
        with self.assertRaisesRegex(ValueError, "list changed"):
            with resources.checking_1080_sources():
                reader()
                with resources.checking_1080_sources():
                    reader()
                self.assertEqual(reader(), self.declared)
        self.assertIsNone(resources._source_lists.get())


class SharedCheckoutListTests(unittest.TestCase):
    """A checkout shares the same two source lists as the packaged launcher."""

    def setUp(self):
        bootstrap.ensure_repo_paths()
        self.modules = [importlib.import_module(path.removesuffix(".py").replace("/", ".")) for path in resources._SHARED]
        self.path = "src/patcher/framed_minimap.py"
        self.declared = {self.path: resources.sha256((ROOT / self.path).read_bytes())}
        self.providers = [Mock(side_effect=self.declared.copy) for _ in self.modules]
        for module, provider in zip(self.modules, self.providers):
            changed = patch.object(module, "source_hashes", provider)
            changed.start()
            self.addCleanup(changed.stop)

    def test_lists_are_found_once_checked_on_every_request_and_found_again_at_the_end(self):
        with patch.object(resources, "_read", wraps=resources._read) as read:
            with resources.checking_1080_sources():
                for module in self.modules:
                    self.assertEqual([module.source_hashes() for _ in range(4)], [self.declared] * 4)
                for provider in self.providers:
                    provider.assert_called_once_with()
                # One comparison with the current file and one read for each request.
                self.assertEqual(read.call_count, 2 * (1 + 4))
        for module, provider in zip(self.modules, self.providers):
            self.assertEqual(provider.call_count, 2)
            self.assertIs(module.source_hashes, provider)

    def test_changed_source_or_wrong_list_stops_the_build(self):
        module, original = self.modules[0], resources._read
        for later in (lambda root, name: b"changed", lambda root, name: original(root, "src/patcher/framed_camera.py")):
            with self.assertRaisesRegex(ValueError, "source changed"), resources.checking_1080_sources():
                module.source_hashes()
                with patch.object(resources, "_read", side_effect=later):
                    module.source_hashes()
        self.providers[0].side_effect = [{self.path: "1" * 64}]
        with self.assertRaisesRegex(ValueError, "inventory"), resources.checking_1080_sources():
            module.source_hashes()
        self.assertIs(module.source_hashes, self.providers[0])

    def test_nested_scopes_wrap_once(self):
        with resources.checking_1080_sources():
            outer = self.modules[0].source_hashes
            with resources.checking_1080_sources():
                self.assertIs(self.modules[0].source_hashes, outer)
            self.assertIs(self.modules[0].source_hashes, outer)


class QuickCheckTextTests(unittest.TestCase):
    def setUp(self):
        bootstrap.ensure_repo_paths()
        import probe_text
        from src.patcher import hd_multires_candidate as reviewed
        from test_pe_extension import synthetic_pe
        self.quick, self.reviewed, self.image = probe_text, reviewed, synthetic_pe()
        self.metadata = dict(profile="completehd", resolution="1920x1080", stage="synthetic")
        base = reviewed.pe.inspect_pe(self.image).image_base
        # Reads inside the headers, inside code and across a relocated operand.
        self.inherited = " ".join(f"{reader}({base + rva:08x})" for reader, rva in
                                  (("by", 3), ("wo", 0x1001), ("dwo", 0x1003), ("dwo", 0x1003), ("by", 0x1009)))

    def test_text_and_record_equal_the_reviewed_function(self):
        import random
        chance = random.Random(200)
        for n in range(12):
            image = bytearray(self.image)
            for at in range(0x400, len(image)):
                if n and chance.random() < 0.02:
                    image[at] ^= chance.randrange(256)
            for inherited in ("", self.inherited):
                try:
                    expected = self.reviewed.render_probe(bytes(image), self.metadata, inherited)
                except ValueError:
                    with self.assertRaises(ValueError):
                        self.quick.render(self.reviewed, bytes(image), self.metadata, inherited)
                    continue
                self.assertEqual(self.quick.render(self.reviewed, bytes(image), self.metadata, inherited), expected)

    def test_only_known_results_replace_the_reviewed_function(self):
        original = self.reviewed.render_probe
        expected = original(self.image, self.metadata, self.inherited)
        known = self.quick.digest(expected)
        other = (expected[0], {**expected[1], "checked_bytes": 1})
        self.assertNotEqual(self.quick.digest(other), known)
        for digests, calls in ((frozenset(), 1), (frozenset({known}), 0)):
            with patch.object(self.reviewed, "render_probe", wraps=original) as slow, \
                    patch.object(self.quick.probe_digests, "KNOWN", digests), self.quick.quick():
                self.assertEqual(self.reviewed.render_probe(self.image, self.metadata, self.inherited), expected)
                self.assertEqual(slow.call_count, calls)
        self.assertTrue(self.quick.probe_digests.KNOWN)
        self.assertTrue(all(len(row) == 64 and int(row, 16) >= 0 for row in self.quick.probe_digests.KNOWN))
        # A broken fast version is never used.
        with patch.object(self.quick, "render", return_value=other), \
                patch.object(self.quick.probe_digests, "KNOWN", frozenset({known})), self.quick.quick():
            self.assertEqual(self.reviewed.render_probe(self.image, self.metadata, self.inherited), expected)
        self.assertIs(self.reviewed.render_probe, original)

    def test_tool_lists_only_reviewed_texts_that_the_fast_version_reproduces(self):
        import list_probe_digests as tool
        original = self.reviewed.render_probe
        expected = original(self.image, self.metadata, "")

        def build(data, size):
            for _ in range(2):
                self.assertEqual(self.reviewed.render_probe(self.image, self.metadata, ""), expected)

        with patch.object(tool.candidate.parent, "build_candidate", side_effect=build):
            self.assertEqual(tool.render_digests(b""), [self.quick.digest(expected)])
            with patch.object(self.quick, "render", return_value=None), self.assertRaisesRegex(ValueError, "differs"):
                tool.render_digests(b"")
        self.assertIs(self.reviewed.render_probe, original)


class ActualSourceClosureTests(unittest.TestCase):
    def test_all_four_constructor_source_closures_fit_the_fixed_package_allowlist(self):
        sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
        from src.patcher import hd_multires_candidate
        for profile in hd_multires_candidate.PROFILES:
            with self.subTest(profile=profile):
                hashes = hd_multires_candidate.source_hashes(profile)
                self.assertTrue(hashes)
                self.assertLessEqual(set(hashes), set(resources.SOURCE_FILES))
                for path, digest in hashes.items():
                    self.assertEqual(resources.sha256((ROOT / path).read_bytes()), digest)


class PackageSelftestTests(unittest.TestCase):
    def test_version_exits_before_settings_gui_preparation_or_launch(self):
        import run
        import core
        self.assertRegex(core.LAUNCHER_VERSION, r"^\d+\.\d+\.\d+(?:-rc\.\d+)?$")
        with patch.object(run, "_main", side_effect=AssertionError("launcher invoked")), \
                patch.object(run.settings_mod, "load_settings", side_effect=AssertionError("settings read")):
            for args in (["--version"], ["--launch", "--yes-launch", "--version"]):
                with self.subTest(args=args), contextlib.redirect_stdout(io.StringIO()) as out:
                    with self.assertRaises(SystemExit) as stopped:
                        run.main(args)
                    self.assertEqual(stopped.exception.code, 0)
                    self.assertEqual(out.getvalue().strip(), f"Clash95 HD {core.LAUNCHER_VERSION}")

    def test_actual_successor_plans_need_no_game_wrapper_gui_or_child_process(self):
        import run
        import core
        with tempfile.TemporaryDirectory(prefix="clash-hd-selftest-") as directory:
            report = Path(directory) / "selftest.json"
            with patch.object(core, "launch_game", side_effect=AssertionError("game launch forbidden")), \
                    patch.object(subprocess, "Popen", side_effect=AssertionError("child process forbidden")):
                self.assertEqual(run.main(["--package-selftest", str(report)]), 0)
            recorded = json.loads(report.read_text())
            self.assertTrue(recorded["passed"])
            self.assertEqual(recorded["launcher_version"], core.LAUNCHER_VERSION)
            self.assertEqual(recorded["default_profile"], "completehd")
            self.assertEqual(recorded["default_resolution"], "1920x1080")
            self.assertTrue(recorded["experimental_retail_fixes"]["passed"])
            self.assertEqual(recorded["experimental_retail_fixes"]["stage"], run.retail_fixes_stage())
            from src.world200 import xl_candidate
            self.assertTrue(recorded["experimental_xl"]["passed"])
            self.assertEqual(recorded["experimental_xl"]["stage"], xl_candidate.STAGE)
            self.assertEqual(recorded["experimental_xl"]["candidate_sha256"], xl_candidate.CANDIDATE_SHA256)
            self.assertEqual(recorded["default_stage"], run.battle_stage("completehd", "1920x1080"))
            self.assertEqual(recorded["classic_default_resolution"], "800x600")
            automatic = {row["resolution"]: row for row in recorded["automatic_recipes"]}
            self.assertEqual(set(automatic), {"800x600", "802x602", *run.HD_MULTIRES_RESOLUTIONS})
            self.assertEqual(automatic["800x600"]["status"], "stable")
            self.assertEqual(automatic["1920x1080"]["stage"], recorded["default_stage"])
            self.assertTrue(all(automatic[key]["status"] == "experimental" for key in run.HD_MULTIRES_RESOLUTIONS))
            self.assertEqual({row["profile"] for row in recorded["native_800x600"]},
                             {"classic", "framed", "completehd", "modalwidgets"})
            self.assertTrue(all(row["passed"] and row["resolution"] == "800x600"
                                for row in recorded["native_800x600"]))
            for selection in ("experimental_battle", "experimental_framed_battle", "experimental_framed_battle_1080",
                              "experimental_completehd_battle_1080", "previous_completehd_battle_1080",
                              "previous_completehd_facilities_battle_1080", "previous_completehd_mouse_battle_1080",
                              "previous_completehd_castle_panel_battle_1080", "previous_completehd_load_rows_battle_1080"):
                self.assertTrue(recorded[selection]["passed"], selection)
            self.assertEqual(len({recorded[key]["stage"] for key in ("experimental_completehd_battle_1080",
                "previous_completehd_battle_1080", "previous_completehd_facilities_battle_1080",
                "previous_completehd_mouse_battle_1080", "previous_completehd_castle_panel_battle_1080",
                "previous_completehd_load_rows_battle_1080")}), 6)
            self.assertEqual(len(recorded["cells"]), 32)
            self.assertEqual(len({row["cell_id"] for row in recorded["cells"]}), 32)
            self.assertEqual(len(recorded["settings_roundtrips"]), 32)
            self.assertEqual(len(recorded["experimental_repair_cells"]), 32)
            self.assertTrue(all(c["passed"] and c["revision"] == "hd_multires_repairs_v1"
                                for c in recorded["experimental_repair_cells"]))
            self.assertEqual(len(recorded["latest_repair_cells"]), 32)
            for row in recorded["latest_repair_cells"]:
                profile, resolution = row["cell_id"].split("/")
                parsed = run.parse_args(["--hd-repairs", "--profile", profile, "--resolution", resolution])
                self.assertEqual(parsed.stage, row["stage"])
                self.assertTrue(row["passed"])
                expected = "hd_multires_modal_widgets_repairs_v2" if profile == "modalwidgets" else "hd_multires_minimap_bounds_v1"
                self.assertEqual(row["revision"], expected)
            self.assertTrue(all(row["passed"] for row in recorded["settings_roundtrips"]))
            self.assertEqual(recorded["settings_scope"], "temporary_files_only")
            self.assertFalse(recorded["standalone_executable"])
            self.assertFalse(recorded["game_runtime_executed"])
            self.assertFalse(recorded["input_executed"])
            self.assertFalse(recorded["runtime_acceptance"])
            self.assertEqual(list(Path(directory).iterdir()), [report])

    def test_selftest_cannot_be_combined_with_runtime_modes(self):
        import run
        for args in (("--launch", "--yes-launch"), ("--prepare",), ("--gui-selftest",), ("--dry-run",)):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                run.parse_args(["--package-selftest", "unused.json", *args])
            self.assertEqual(error.exception.code, 2)

    def test_selftest_preserves_existing_reports(self):
        import run
        with tempfile.TemporaryDirectory(prefix="clash-hd-selftest-") as directory:
            report = Path(directory) / "selftest.json"
            report.write_bytes(b"preserved previous result\n")
            with contextlib.redirect_stderr(io.StringIO()) as errors, patch.object(
                    run.multires, "source_status", side_effect=AssertionError("unnecessary source scan")):
                self.assertEqual(run.main(["--package-selftest", str(report)]), 1)
            self.assertIn("already exists", errors.getvalue())
            self.assertEqual(report.read_bytes(), b"preserved previous result\n")


if __name__ == "__main__":
    unittest.main()
