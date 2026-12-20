"""Asset-free checks for opt-in retail repairs, source provenance and checked edits."""
from contextlib import redirect_stderr
import io
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/launcher"))
import bootstrap
bootstrap.ensure_repo_paths()
import multires
import package_resources
import presets
import run
from src import display_plan
from src.patcher import retail_fixes as fixes


class RetailFixes(unittest.TestCase):
    def test_explicit_and_automatic_selections(self):
        opt = run.parse_args(["--retail-fixes", "--prepare"])
        self.assertFalse(opt.automatic or opt.launch)
        self.assertEqual((opt.profile, opt.resolution, opt.stage),
                         ("completehd", "1920x1080", fixes.STAGE))
        selection = presets.resolve_plan(renderer=opt.profile, resolution=opt.resolution, stage=opt.stage,
                                         manifest=presets.load_manifest())
        self.assertEqual(selection.recipe_revision, fixes.REVISION)
        self.assertEqual(multires._builder(opt.profile, opt.stage).build_candidate, fixes.build_candidate)
        self.assertIn(fixes.REVISION, multires.profile_layout(opt.profile, opt.stage)[0])
        normal = run.parse_args(["--resolution", opt.resolution])
        self.assertTrue(normal.automatic)
        self.assertEqual(normal.stage, fixes.parent.STAGE)
        self.assertNotEqual(normal.stage, opt.stage)
        self.assertIsNone(display_plan.battle_revision("framed", opt.resolution, opt.stage))
        self.assertIsNone(display_plan.battle_revision("completehd", "1280x720", opt.stage))

    def test_unsupported_combinations(self):
        for other in (["--battle-hd"], ["--hd-repairs"], ["--stage", "another"],
                      ["--profile", "framed"], ["--resolution", "800x600"],
                      ["--world-mode", "large200"]):
            with self.subTest(other=other), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                run.parse_args(["--retail-fixes", *other])

    def test_source_registration(self):
        files = {f"src/patcher/{Path(m.__file__).name}" for m in (fixes, *fixes.MODULES)}
        self.assertTrue(files.issubset(package_resources.SOURCE_FILES))
        status = multires.source_status("completehd", fixes.STAGE)
        self.assertTrue(status["passed"], status.get("error"))
        self.assertTrue(files.issubset(status["checks"]))
        self.assertFalse(status["runtime_executed"])

    def test_unrecognized_images_never_build(self):
        with patch.object(fixes.parent, "build_candidate") as parent:
            with self.assertRaises(ValueError):
                fixes.build_candidate(b"other game version", fixes.RESOLUTION)
            parent.assert_not_called()
        with self.assertRaises(ValueError):
            fixes._install(b"other version")

    def test_checked_edits(self):
        # Use invented bytes. Exercise the same writer as the authenticated PE.
        plan = object.__new__(fixes.Plan)
        section = SimpleNamespace(characteristics=0x60000020, rva=0, raw_size=16)
        plan.view = SimpleNamespace(image_base=0x400000, sections=[section],
                                    file_offset=lambda rva, size: rva)
        plan.image = bytes(range(16))
        plan.edits = []
        plan.original = frozenset({0x400008})
        plan.fields = set(plan.original)
        plan.start, plan.code, plan.hooks = 0x401000, bytearray(), []
        plan.replace(0x400001, "0102", b"xx", "test")
        for rva, old, new in ((1, "0102", b"xx"), (3, "ff", b"x"), (4, "04", b"ab"),
                              (7, "0708", b"xx"), (8, "08090a0b", b"xxxx")):
            with self.subTest(rva=rva), self.assertRaises(ValueError):
                plan.replace(0x400000+rva, old, new, "test")
        plan.hook(0x400008, "08090a0b0c", lambda va: b"\xc3", "test")
        self.assertEqual(plan.fields, set())
        self.assertEqual(plan.edits[-1].new[0], 0xe9)
        self.assertEqual(plan.hooks[0]["target"], plan.start)

    def test_template_integrity_without_game(self):
        recorder = Mock()
        sites = {}
        for module in fixes.MODULES:
            module.build(recorder)
        target = 0x600000
        for method, (va, old, change, reason), _ in list(recorder.mock_calls):
            length = len(bytes.fromhex(old))
            self.assertTrue(reason.strip())
            self.assertFalse(set(range(va, va+length)).intersection(sites))
            sites.update(dict.fromkeys(range(va, va+length)))
            if method == "hook":
                body = change(target)
                self.assertGreaterEqual(length, 5)
                self.assertTrue(body)
                target += len(body)
            else:
                self.assertEqual(method, "replace")
                self.assertEqual(len(change), length)
                self.assertNotEqual(change, bytes.fromhex(old))
        self.assertGreater(len(recorder.relocate.call_args_list), 0)


if __name__ == "__main__":
    unittest.main()
