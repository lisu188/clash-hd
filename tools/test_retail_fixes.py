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
from src.patcher import retail_fixes as fixes, retail_main_menu as menu, retail_tabs as tabs
from src.patcher import retail_combat, retail_fixes_solo as current, retail_shortcuts as shortcuts

try:
    import unicorn as uc
    from unicorn import x86_const as x86
except ImportError:
    uc = None


class RetailFixes(unittest.TestCase):
    def test_explicit_and_automatic_selections(self):
        opt = run.parse_args(["--retail-fixes", "--prepare"])
        self.assertFalse(opt.automatic or opt.launch)
        self.assertEqual((opt.profile, opt.resolution, opt.stage),
                         ("completehd", "1920x1080", tabs.STAGE))
        selection = presets.resolve_plan(renderer=opt.profile, resolution=opt.resolution, stage=opt.stage,
                                         manifest=presets.load_manifest())
        self.assertEqual(selection.recipe_revision, tabs.REVISION)
        self.assertIs(tabs.parent, shortcuts)
        self.assertIs(shortcuts.parent, menu)
        self.assertIs(menu.parent, current)
        for version in (fixes, current, menu, shortcuts, tabs):
            with self.subTest(stage=version.STAGE):
                self.assertEqual(multires._builder(opt.profile, version.STAGE).build_candidate, version.build_candidate)
                directory, _, description = multires.profile_layout(opt.profile, version.STAGE)
                self.assertIn(version.REVISION, directory)
                self.assertEqual("turn prompts in single-player" in description, version is not fixes)
                self.assertEqual("directly at the main menu" in description, version in (menu, shortcuts, tabs))
                self.assertEqual("F5 opens Save" in description, version in (shortcuts, tabs))
                self.assertEqual("System and Map" in description, version is tabs)
                self.assertTrue(display_plan.is_retail_fixes_stage(version.STAGE))
                self.assertIn("WASD or the arrow keys", description)
                self.assertIn("Press E to end your turn", description)
                self.assertNotIn("Lead or Auto", description)
        normal = run.parse_args(["--resolution", opt.resolution])
        self.assertTrue(normal.automatic)
        self.assertEqual(normal.stage, display_plan.battle_stage("completehd", "1920x1080"))
        self.assertEqual(display_plan.battle_revision(normal.profile, normal.resolution, normal.stage),
                         display_plan.BATTLE_COMPLETE_TABS_REVISION)
        self.assertIn("Map notices", multires.profile_layout(normal.profile, normal.stage)[2])
        description = multires.profile_layout(opt.profile, opt.stage)[2]
        self.assertIn("gameplay and save fixes", description)
        self.assertNotIn("map dims", description)
        self.assertEqual(fixes.parent.STAGE, display_plan.previous_complete_battle_stage(
            display_plan.BATTLE_COMPLETE_WINDOW_REVISION))
        self.assertNotEqual(normal.stage, opt.stage)
        self.assertLess(len(opt.stage), 512)
        self.assertLess(len(normal.stage), 512)
        self.assertTrue(normal.stage.endswith("-haze-tabs-validation"))
        self.assertIn("System and Map", multires.profile_layout(normal.profile, normal.stage)[2])
        for revision in display_plan.PREVIOUS_COMPLETE_BATTLE_SUFFIXES:
            stage = display_plan.previous_complete_battle_stage(revision)
            self.assertNotIn(stage, (normal.stage, opt.stage))
            self.assertEqual(display_plan.battle_revision(normal.profile, normal.resolution, stage), revision)
        self.assertTrue(opt.stage.endswith("-haze-f5tabs-validation"))
        self.assertTrue(shortcuts.STAGE.endswith("-haze-fix5-kb-validation"))
        self.assertTrue(menu.STAGE.endswith("-haze-fix5-ui-validation"))
        self.assertTrue(current.STAGE.endswith("-box-fix5-validation"))
        self.assertTrue(fixes.STAGE.endswith("-box-fix4-validation"))
        self.assertEqual(fixes.parent.REVISION, display_plan.BATTLE_COMPLETE_WINDOW_REVISION)
        self.assertIsNone(display_plan.battle_revision("framed", opt.resolution, opt.stage))
        self.assertIsNone(display_plan.battle_revision("completehd", "1280x720", opt.stage))

    def test_previous_gameplay_fixes_are_still_selectable(self):
        profile = "completehd"
        self.assertTrue(fixes.STAGE.endswith("-box-fix4-validation"))
        plan = presets.resolve_plan(renderer=profile, resolution="1920x1080", stage=fixes.STAGE,
                                    manifest=presets.load_manifest())
        self.assertEqual(plan.recipe_revision, fixes.REVISION)
        self.assertIs(multires._builder(profile, fixes.STAGE).build_candidate, fixes.build_candidate)
        directory, _, description = multires.profile_layout(profile, fixes.STAGE)
        self.assertIn(fixes.REVISION, directory)
        self.assertIn("WASD or the arrow keys", description)
        self.assertIn("gameplay and save fixes", description)
        self.assertIn("Press E to end your turn", description)
        self.assertNotIn("turn prompts", description)
        self.assertNotEqual(directory, multires.profile_layout(profile, current.STAGE)[0])

    def test_unsupported_combinations(self):
        for other in (["--battle-hd"], ["--hd-repairs"], ["--stage", "another"],
                      ["--profile", "framed"], ["--resolution", "800x600"],
                      ["--world-mode", "large200"]):
            with self.subTest(other=other), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                run.parse_args(["--retail-fixes", *other])

    def test_source_registration(self):
        files = {f"src/patcher/{Path(m.__file__).name}"
                 for m in (fixes, fixes.wasd, fixes.end_turn, *fixes.MODULES)}
        self.assertTrue(files.issubset(package_resources.SOURCE_FILES))
        self.assertTrue(files.issubset(fixes.source_hashes()))
        status = multires.source_status("completehd", fixes.STAGE)
        self.assertTrue(status["passed"], status.get("error"))
        self.assertTrue(files.issubset(status["checks"]))
        self.assertFalse(status["runtime_executed"])
        self.assertIs(current.parent, fixes)
        files.update(("src/patcher/retail_fixes_solo.py", current.solo.SOURCE))
        self.assertTrue(files.issubset(package_resources.SOURCE_FILES))
        status = multires.source_status("completehd", current.STAGE)
        self.assertTrue(status["passed"], status.get("error"))
        self.assertTrue(files.issubset(status["checks"]))
        self.assertFalse(status["runtime_executed"])
        files.update(("src/patcher/complete_main_menu.py", "src/patcher/menu_start.py", "src/patcher/retail_main_menu.py"))
        self.assertTrue(files.issubset(package_resources.SOURCE_FILES))
        status = multires.source_status("completehd", menu.STAGE)
        self.assertTrue(status["passed"], status.get("error"))
        self.assertTrue(files.issubset(status["checks"]))
        self.assertFalse(status["runtime_executed"])
        files.update(("src/patcher/complete_map_shortcuts.py", "src/patcher/retail_shortcuts.py",
                      "src/patcher/map_shortcuts.py"))
        self.assertTrue(files.issubset(package_resources.SOURCE_FILES))
        status = multires.source_status("completehd", shortcuts.STAGE)
        self.assertTrue(status["passed"], status.get("error"))
        self.assertTrue(files.issubset(status["checks"]))
        self.assertFalse(status["runtime_executed"])
        files.update(("src/patcher/complete_map_tabs.py", "src/patcher/retail_tabs.py", "src/patcher/map_tabs.py"))
        self.assertTrue(files.issubset(package_resources.SOURCE_FILES))
        status = multires.source_status("completehd", tabs.STAGE)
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
        with patch.object(fixes, "build_candidate") as previous:
            with self.assertRaises(ValueError):
                current.build_candidate(b"other game version", current.RESOLUTION)
            previous.assert_not_called()
        with self.assertRaises(ValueError):
            current._install(b"other version")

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


@unittest.skipUnless(uc, "install Unicorn for offline x86 checks")
class UnitInstructions(unittest.TestCase):
    """Run just the checked instruction spans. No game installation required."""

    def setUp(self):
        recorder = Mock()
        retail_combat.build(recorder)
        self.edits = {va: (bytes.fromhex(old), new) for va, old, new, _ in
                      (call.args for call in recorder.replace.call_args_list)}
        self.cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        self.cpu.mem_map(0x400000, 0x30000)
        self.cpu.mem_map(0x500000, 0x3000)

    def test_wall_overkill_is_clamped_before_the_byte_store(self):
        site, end = 0x429A5C, 0x429A80
        stack, cell = 0x500100, 0x501000
        self.cpu.reg_write(x86.UC_X86_REG_ESP, stack)
        self.cpu.mem_write(stack, cell.to_bytes(4, "little"))
        self.cpu.reg_write(x86.UC_X86_REG_ECX, 120)
        for fixed, code in enumerate(self.edits[site]):
            self.assertEqual(len(code), end - site)
            self.cpu.mem_write(site, code)
            self.cpu.ctl_flush_tb()
            for start, product in ((5, 82*427), (7, 82*427), (8, 82*427), (100, 82*256),
                                   (82, 82*256), (1, 0), (100, 1*341), (100, 85*427)):
                self.cpu.reg_write(x86.UC_X86_REG_EAX, product)
                self.cpu.mem_write(cell + 0xC3D, bytes([0xA5, start, 0x5A]))
                self.cpu.emu_start(site, end, count=32)
                result = start - product // 256
                stored = max(0, result) if fixed else result & 255
                self.assertEqual(self.cpu.reg_read(x86.UC_X86_REG_EIP), end)
                self.assertEqual(self.cpu.mem_read(cell + 0xC3D, 3), bytes([0xA5, stored, 0x5A]))
                self.assertEqual(self.cpu.reg_read(x86.UC_X86_REG_ECX), 120)
                self.assertEqual(self.cpu.reg_read(x86.UC_X86_REG_ESP), stack)

    def test_both_scan_bounds_include_the_radius_and_stop_after_it(self):
        for site, reg, inside, outside in ((0x40F974, x86.UC_X86_REG_ESI, 0x40F978, 0x40F9CA),
                                           (0x40F985, x86.UC_X86_REG_ECX, 0x40F98C, 0x40F989)):
            for fixed, code in enumerate(self.edits[site]):
                self.cpu.mem_write(site, code)
                self.cpu.ctl_flush_tb()
                for edge in (3, 5, 104):
                    self.cpu.reg_write(x86.UC_X86_REG_EAX, edge)
                    for pos in (-5, edge-1, edge, edge+1):
                        self.cpu.reg_write(reg, pos & 0xFFFFFFFF)
                        self.cpu.emu_start(site, site + 0x80, count=2)
                        expected = inside if pos < edge + fixed else outside
                        self.assertEqual(self.cpu.reg_read(x86.UC_X86_REG_EIP), expected)


if __name__ == "__main__":
    unittest.main()
