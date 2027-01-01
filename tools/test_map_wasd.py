"""Exercise the map's key queries. Optional local builds run in Unicorn only."""
import argparse
from importlib import import_module
import json
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.patcher import battle_hd_complete_wasd as recipe, map_wasd as wasd, pe_extension as pe

try:
    import unicorn as uc
    from unicorn import x86_const as x86
except ImportError:
    uc = x86 = None

# Scan codes and resulting camera deltas in the native poll order.
KEYS = ((0xCB, 0x1E, -1, 0), (0xCD, 0x20, 1, 0), (0xC8, 0x11, 0, -1), (0xD0, 0x1F, 0, 1))
CANDIDATE = FRAMED = WORLD200 = RETAIL_FIXES = None


class Layout(unittest.TestCase):
    def test_only_map_queries_are_redirected(self):
        code, calls = wasd.emit(recipe.CODE)
        self.assertLessEqual(recipe.parent.choice.CODE + len(recipe.parent.choice.emit()[0]), recipe.CODE)
        self.assertLessEqual(recipe.CODE + len(code), recipe.LIMIT)
        self.assertEqual(len(calls), 8)
        self.assertEqual({va for va, *_ in calls}, {
            0x407D74, 0x407DB9, 0x407E07, 0x407E4C, 0x40FEFB, 0x40FF3F, 0x40FF65, 0x40FF82,
        })
        for va, old, target, purpose in calls:
            self.assertEqual(old, struct.pack("<Bi", 0xE8, 0x461570 - va - 5))
            self.assertIn(target, range(recipe.CODE, recipe.CODE + len(code)))
            self.assertTrue(purpose)

    def test_authentication(self):
        self.assertTrue(recipe.STAGE.endswith("-wasd-validation"))
        self.assertLessEqual(len(recipe.STAGE), 512)
        self.assertNotEqual(recipe.parent.CANDIDATE_SHA256, recipe.CANDIDATE_SHA256)
        with self.assertRaises(ValueError):
            recipe._install(b"unknown")
        with self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown", recipe.RESOLUTION)

    @unittest.skipUnless(uc, "Unicorn is required for x86 execution")
    def test_queries_with_keyboard_stub(self):
        for delta in (0, 0x2100000):
            vm = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
            vm.mem_map(0x400000 + delta, 0x200000)
            code, calls = wasd.emit(recipe.CODE)
            vm.mem_write(recipe.CODE + delta, code)
            vm.mem_write(wasd.KEY_DOWN + delta, b"\xc3")
            reads = []

            def read(cpu, address, size, data):
                scan = cpu.reg_read(x86.UC_X86_REG_EAX)
                reads.append(scan)
                cpu.reg_write(x86.UC_X86_REG_EAX, int(scan in pressed))

            vm.hook_add(uc.UC_HOOK_CODE, read, begin=wasd.KEY_DOWN + delta, end=wasd.KEY_DOWN + delta)
            targets = {va: dest for va, _, dest, _ in calls}
            stack, stop = 0x5FF000 + delta, 0x5FF100 + delta
            for sites in ((0x407D74, 0x407DB9, 0x407E07, 0x407E4C), (0x40FEFB, 0x40FF3F, 0x40FF65, 0x40FF82)):
                for site, (arrow, letter, *_) in zip(sites, KEYS):
                    for pressed in ((), (arrow,), (letter,), (arrow, letter), (0x32, 0x3B, 0x3C)):
                        reads.clear()
                        vm.mem_write(stack, struct.pack("<I", stop))
                        vm.reg_write(x86.UC_X86_REG_ESP, stack)
                        vm.reg_write(x86.UC_X86_REG_EAX, arrow)
                        vm.emu_start(targets[site] + delta, stop, count=20)
                        self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), stop)
                        self.assertEqual(vm.reg_read(x86.UC_X86_REG_ESP), stack + 4)
                        self.assertEqual(vm.reg_read(x86.UC_X86_REG_EAX), int(arrow in pressed or letter in pressed))
                        self.assertEqual(reads, [arrow] if arrow in pressed else [arrow, letter])


@unittest.skipUnless(uc, "Unicorn is required for x86 execution")
class MapCamera(unittest.TestCase):
    """Run both installed scroll loops with the actual key reader and a fixed clock."""

    world_size = 100
    max_scroll = (71, 84)

    @classmethod
    def setUpClass(cls):
        if WORLD200:
            from src.world200 import candidate
            image = (WORLD200 / candidate.FILENAME).read_bytes()
            receipt = json.loads((WORLD200 / candidate.MANIFEST).read_bytes())
            candidate._identity(image, receipt)
            if receipt["recipe_revision"] != candidate.REVISION:
                raise ValueError("expected the current World200 revision")
            cls.world_size, cls.max_scroll = 200, (171, 184)
            cls.load_image(image)
            return
        if FRAMED:
            from src.patcher import framed_shortcuts
            from src.patcher.framed_viewport import FramedViewport
            path, size = FRAMED
            build = framed_shortcuts.build_preset if size in framed_shortcuts.PRESETS else framed_shortcuts.build_candidate
            image, meta, _ = build(Path(path).read_bytes(), size)
            records = meta["patch_records" if size in framed_shortcuts.PRESETS else "edits"]
            if sum(r.get("group") == wasd.GROUP for r in records) != 8:
                raise ValueError("expected eight WASD map calls")
            layout = FramedViewport(*map(int, size.split("x")))
            cls.max_scroll = layout.world_view(100, 100).max_scroll
            cls.load_image(image)
            return
        if RETAIL_FIXES:
            from src.patcher import retail_fixes, retail_fixes_solo, retail_main_menu, retail_shortcuts
            image = RETAIL_FIXES.read_bytes()
            previous = (retail_fixes, retail_fixes_solo, retail_main_menu)
            if pe._sha(image) not in {m.CANDIDATE_SHA256 for m in previous}:
                pe._identity(image, retail_shortcuts.CANDIDATE_SHA256, "retail fixes candidate")
            cls.load_image(image)
            return
        if not CANDIDATE:
            raise unittest.SkipTest("supply --candidate EXE, --retail-fixes EXE, --world200 FOLDER or --framed ORIGINAL WxH")
        from src.display_plan import battle_stage
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/launcher"))
        import multires
        revision = multires._builder("completehd", battle_stage("completehd", "1920x1080")).REVISION
        selected = import_module("src.patcher." + multires.REPLAY_1080_MODULES[revision])
        image = CANDIDATE.read_bytes()
        pe._identity(image, selected.CANDIDATE_SHA256, "active 1080p candidate")
        cls.load_image(image)

    @classmethod
    def load_image(cls, image):
        view = pe.inspect_pe(image)
        cls.vm = vm = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        vm.mem_map(view.image_base, view.image_size)
        for section in view.sections:
            if section.raw_offset and section.raw_size:
                vm.mem_write(view.image_base + section.rva,
                             image[section.raw_offset:section.raw_offset + section.raw_size])
        # A UHD build reserves more than 16 MiB for its map surfaces.
        vm.mem_map(0x10000000, 0x100000)
        vm.mem_write(0x5202E4, struct.pack("<I", 0x10000000))
        vm.mem_write(0x4207B0, b"\xb8" + struct.pack("<I", 100) + b"\xc3")
        vm.mem_write(0x418700, b"\xc3")
        cls.draws = []
        vm.hook_add(uc.UC_HOOK_CODE, lambda *args: cls.draws.append(True), begin=0x418700, end=0x418700)

    def poll(self, held, start=(33, 40), *, moving=False, last=0, blocked=False):
        vm = self.vm
        keys = bytes(0x80 if i in held else 0 for i in range(256))
        vm.mem_write(0x5451CC, keys)
        vm.mem_write(0x545140, struct.pack("<I", blocked))
        vm.mem_write(0x5202A0, struct.pack("<I", last))
        vm.mem_write(0x100222E0, struct.pack("<4i", self.world_size, self.world_size, *start))
        vm.mem_write(0x100FFF00, struct.pack("<I", 0x100FFF80))
        vm.reg_write(x86.UC_X86_REG_ESP, 0x100FFF00)
        self.draws.clear()
        # Stop just before M/F1/F2 or, when the keyboard gate skips those too,
        # at the mouse continuation. The movement loop returns directly.
        exit_pc = 0x407F3C if last or blocked or 0x38 in held else 0x407E95
        entry = 0x407D20
        if moving:
            entry, exit_pc = 0x40FEF0, 0x100FFF80
        vm.emu_start(entry, exit_pc, count=500)
        self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), exit_pc)
        self.assertEqual(vm.mem_read(0x5451CC, 256), keys)
        return struct.unpack("<2i", vm.mem_read(0x100222E8, 8)), len(self.draws)

    def test_arrow_equivalence(self):
        for moving in (False, True):
            for arrow, letter, dx, dy in KEYS:
                with self.subTest(moving=moving, key=letter):
                    expected = ((33 + dx, 40 + dy), 1)
                    self.assertEqual(self.poll([arrow], moving=moving), expected)
                    self.assertEqual(self.poll([letter], moving=moving), expected)
                    self.assertEqual(self.poll([arrow, letter], moving=moving), expected)
                    self.assertEqual(self.poll([], expected[0], moving=moving), (expected[0], 0))

    def test_native_limits_and_chords(self):
        for moving in (False, True):
            for corner, keys in (((0, 0), [0x1E, 0x11]), (self.max_scroll, [0x20, 0x1F])):
                self.assertEqual(self.poll(keys, corner, moving=moving)[0], corner)
            for x, y in ((0, 0), self.max_scroll, (33, 40)):
                for mask in range(16):
                    keys = [pair for i, pair in enumerate(KEYS) if mask & (1 << i)]
                    arrows, letters = [pair[0] for pair in keys], [pair[1] for pair in keys]
                    with self.subTest(moving=moving, start=(x, y), held=letters):
                        self.assertEqual(self.poll(letters, (x, y), moving=moving),
                                         self.poll(arrows, (x, y), moving=moving))

    def test_native_gates(self):
        for _, key, *_ in KEYS:
            self.assertEqual(self.poll([0x38, key]), ((33, 40), 0))  # Alt
            self.assertEqual(self.poll([key], last=99), ((33, 40), 0))
            self.assertEqual(self.poll([key], blocked=True), ((33, 40), 0))


if __name__ == "__main__":
    options = argparse.ArgumentParser(add_help=False)
    local = options.add_mutually_exclusive_group()
    local.add_argument("--candidate", type=Path)
    local.add_argument("--framed", nargs=2, metavar=("ORIGINAL", "WxH"))
    local.add_argument("--world200", type=Path)
    local.add_argument("--retail-fixes", type=Path)
    args, rest = options.parse_known_args()
    CANDIDATE, FRAMED, WORLD200, RETAIL_FIXES = args.candidate, args.framed, args.world200, args.retail_fixes
    unittest.main(argv=[sys.argv[0], *rest])
