"""Exercise E via synthetic DirectInput samples or an authenticated local HD build."""
import argparse
import json
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_end_turn as recipe, map_end_turn as keys

try:
    import unicorn as uc
    from unicorn import x86_const as x86
except ImportError:
    uc = x86 = None


CODE, STATE = 0x5ADC00, 0x64EB1C
PUMP_CALL, PUMP = 0x40B0CF, 0x4605D0
DEVICE, KEYBOARD = 0x545198, 0x5451CC
E = 0x12
CANDIDATE = FRAMED = WORLD200 = RETAIL_FIXES = None


class Layout(unittest.TestCase):
    def test_isolated_validation_stage_and_authentication(self):
        self.assertTrue(recipe.STAGE.endswith("-endturn-validation"))
        self.assertLessEqual(len(recipe.STAGE), 512)
        self.assertNotEqual(recipe.parent.CANDIDATE_SHA256, recipe.CANDIDATE_SHA256)
        self.assertEqual((recipe.CODE, recipe.STATE), (CODE, STATE))
        self.assertGreaterEqual(CODE, recipe.choice.window.CODE + len(recipe.choice.window.emit()[0]))
        self.assertLessEqual(CODE + len(keys.emit(CODE, STATE, complete=True)[0]), recipe.choice.CODE)
        with self.assertRaises(ValueError):
            recipe._install(b"unknown")
        with self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown", recipe.RESOLUTION)

    def test_only_keyboard_result_and_two_human_loop_calls(self):
        for complete in (False, True):
            code, calls = keys.emit(CODE, STATE, complete=complete)
            self.assertLessEqual(len(code), 512)
            self.assertEqual(len(calls), 3)
            expected = {0x47BFFC: "e86f990f00" if complete else "3d1e000780",
                        PUMP_CALL: "e8fc540500", 0x40B0E5: "e8c6370000"}
            self.assertEqual({va: old.hex() for va, old, _, _ in calls}, expected)
            for _, _, target, purpose in calls:
                self.assertIn(target, range(CODE, CODE + len(code)))
                self.assertTrue(purpose)


@unittest.skipUnless(uc, "Unicorn is required to exercise the x86 adapters")
class Keyboard(unittest.TestCase):
    adapter = keys
    address = CODE
    dispatch_limit = 200

    def setup_map(self, complete, delta=0):
        self.delta, self.complete = delta, complete
        self.stack = 0x6FFF00 + delta
        self.vm = vm = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        vm.mem_map(0x400000 + delta, 0x300000)
        vm.mem_write(0x5199D8 + delta, struct.pack("<I", 0x40AD40 + delta))
        vm.mem_write(PUMP_CALL + delta, bytes.fromhex("e8fc540500"))
        vm.mem_write(PUMP + delta, b"\xc3")
        code, calls = self.adapter.emit(self.address, STATE, complete=complete)
        vm.mem_write(self.address + delta, code)
        for site, _, target, _ in calls:
            vm.mem_write(site + delta, struct.pack("<Bi", 0xE8, target - site - 5))
        vm.mem_write(0x575970 + delta, keys.controls.keyboard_adapter())
        self.menu = 1
        self.visits = 0

        def menu(cpu, *_):
            self.visits += 1
            cpu.reg_write(x86.UC_X86_REG_EAX, self.menu)

        vm.mem_write(0x40E8B0 + delta, b"\xc3")
        vm.hook_add(uc.UC_HOOK_CODE, menu, begin=0x40E8B0 + delta, end=0x40E8B0 + delta)

    def run_site(self, site, eax):
        vm = self.vm
        registers = {x86.UC_X86_REG_EBX: DEVICE + self.delta, x86.UC_X86_REG_ECX: 0xC1001234,
                     x86.UC_X86_REG_EDX: 0xDAAB2345, x86.UC_X86_REG_ESI: 0x11335577,
                     x86.UC_X86_REG_EDI: 0x44221133, x86.UC_X86_REG_EBP: 0,
                     x86.UC_X86_REG_ESP: self.stack}
        for reg, value in registers.items():
            vm.reg_write(reg, value)
        vm.reg_write(x86.UC_X86_REG_EAX, eax)
        site += self.delta
        vm.emu_start(site, site + 5, count=self.dispatch_limit if site == 0x40B0E5 + self.delta else 200)
        self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), site + 5)
        for reg, value in registers.items():
            self.assertEqual(vm.reg_read(reg), value)
        return vm.reg_read(x86.UC_X86_REG_EAX)

    def sample(self, *down, result=0):
        before = bytes(0x80 if i in down else 0 for i in range(256))
        self.vm.mem_write(KEYBOARD + self.delta, before)
        self.assertEqual(self.run_site(0x47BFFC, result), result)
        flags = self.vm.reg_read(x86.UC_X86_REG_EFLAGS)
        if self.complete:
            self.assertEqual(bool(flags & 0x80), bool(result >> 31))
        else:
            self.assertEqual(bool(flags & 0x40), result == 0x8007001E)
        expected = bytes(256) if self.complete and result >> 31 else before
        self.assertEqual(self.vm.mem_read(KEYBOARD + self.delta, 256), expected)

    def poll(self, *down, disabled=False, owner=0x40AD40, result=0):
        self.vm.mem_write(0x545140 + self.delta, struct.pack("<I", disabled))
        self.vm.mem_write(0x5199D8 + self.delta, struct.pack("<I", owner + self.delta))
        self.begin_frame()
        self.sample(*down, result=result)
        return self.run_site(0x40B0E5, 0x1234)

    def begin_frame(self):
        self.assertEqual(self.run_site(PUMP_CALL, 0x544CD8 + self.delta), 0x544CD8 + self.delta)

    def test_one_turn_per_press_and_normal_mouse_exit(self):
        for complete in (False, True):
            for delta in (0, 0x2100000):
                self.setup_map(complete, delta)
                self.assertEqual(self.poll(E), 1)  # held at startup
                self.assertEqual(self.poll(), 1)
                self.assertEqual(self.poll(E), 0)
                self.assertEqual(self.visits, 2)
                for _ in range(3):
                    self.sample(E)                # other players and turn picture
                self.assertEqual(self.poll(E), 1)
                self.assertEqual(self.poll(), 1)
                self.assertEqual(self.poll(E), 0)
                self.assertEqual(self.visits, 4)
                self.menu = 0                     # click End Turn
                self.assertEqual(self.poll(), 0)
                self.assertEqual(self.visits, 5)

    def test_modifiers_and_disabled_input_consume_the_press(self):
        for complete in (False, True):
            self.setup_map(complete)
            for modifier in (0x1D, 0x9D, 0x2A, 0x36, 0x38, 0xB8, 0xDB, 0xDC):
                self.assertEqual(self.poll(), 1)
                self.assertEqual(self.poll(E, modifier), 1)
                self.assertEqual(self.poll(E), 1)
            for context in (dict(disabled=True), dict(owner=0x4617A0), dict(owner=0x440BB0)):
                self.assertEqual(self.poll(), 1)
                self.assertEqual(self.poll(E, **context), 1)
                self.assertEqual(self.poll(E), 1)
            for other in (0x32, 0x22, 0x11, 0x1E, 0x1F, 0x20, 0xCB, 0xCD, 0xC8, 0xD0, 1):
                self.assertEqual(self.poll(other), 1)

    def test_save_name_and_read_errors_do_not_end_turn(self):
        for complete in (False, True):
            self.setup_map(complete)
            self.assertEqual(self.poll(), 1)
            self.vm.mem_write(0x5199D8, struct.pack("<I", 0x4617A0))
            self.sample(E)                        # save dialog, no map calls
            self.sample()
            self.sample(E)
            self.assertEqual(self.poll(E), 1)
            for error in (0x8007001E, 0x80004005):
                self.assertEqual(self.poll(), 1)
                self.assertEqual(self.poll(E, result=error), 1)
                self.assertEqual(self.poll(E), 1)
                self.assertEqual(self.poll(), 1)
                self.assertEqual(self.poll(E), 0)
                self.assertEqual(self.poll(result=error), 1)
                self.assertEqual(self.poll(E), 1)

    def test_multiple_reads_before_the_same_human_menu_call(self):
        for complete in (False, True):
            for samples in (((E,), (E,)), ((E,), ()), ((E,), (), ()), ((), (E,))):
                with self.subTest(complete=complete, samples=samples):
                    self.setup_map(complete)
                    self.assertEqual(self.poll(), 1)
                    self.begin_frame()
                    for down in samples:
                        self.sample(*down)
                    self.assertEqual(self.run_site(0x40B0E5, 0), 0)
                    self.assertEqual(self.run_site(0x40B0E5, 0), 1)
                    self.assertEqual(self.poll(E), 1)
                    self.assertEqual(self.poll(), 1)
                    self.begin_frame()
                    self.sample(E)
                    self.sample(E, result=0x8007001E)
                    self.assertEqual(self.run_site(0x40B0E5, 0), 1)
                    self.assertEqual(self.poll(E), 1)

    def test_input_outside_human_pump_does_not_queue_an_end_turn(self):
        for complete in (False, True):
            self.setup_map(complete)
            self.assertEqual(self.poll(), 1)
            self.sample(E)  # top menu still using the map renderer
            self.begin_frame()
            self.assertEqual(self.run_site(0x40B0E5, 0), 1)
            self.assertEqual(self.poll(E), 1)
            self.assertEqual(self.poll(), 1)
            self.begin_frame()  # a frame with no new keyboard sample
            self.assertEqual(self.run_site(0x40B0E5, 0), 1)
            self.assertEqual(self.poll(E), 0)

    def test_dialog_press_cannot_escape_on_a_tick_without_a_new_read(self):
        for complete in (False, True):
            self.setup_map(complete)
            self.assertEqual(self.poll(), 1)
            self.begin_frame()
            self.vm.mem_write(0x5199D8, struct.pack("<I", 0x4617A0))
            self.sample(E)
            self.vm.mem_write(0x5199D8, struct.pack("<I", 0x40AD40))
            self.assertEqual(self.run_site(0x40B0E5, 0), 1)
            self.assertEqual(self.poll(E), 1)
            self.assertEqual(self.poll(), 1)
            self.assertEqual(self.poll(E), 0)

    def test_check_owner_and_input_again_before_dispatch(self):
        for complete in (False, True):
            for address, blocked in ((0x545140, 1), (0x5199D8, 0x4617A0)):
                self.setup_map(complete)
                self.assertEqual(self.poll(), 1)
                self.begin_frame()
                self.sample(E)
                self.vm.mem_write(address, struct.pack("<I", blocked))
                self.assertEqual(self.run_site(0x40B0E5, 0), 1)
                self.assertEqual(self.poll(E), 1)
                self.assertEqual(self.poll(), 1)
                self.assertEqual(self.poll(E), 0)

    def test_installed_keyboard_and_human_loop(self):
        if FRAMED:
            from src.patcher import framed_shortcuts
            path, size = FRAMED
            preset = size in framed_shortcuts.PRESETS
            build = framed_shortcuts.build_preset if preset else framed_shortcuts.build_candidate
            image, meta, _ = build(Path(path).read_bytes(), size)
            records = meta["patch_records" if preset else "edits"]
            self.assertEqual({e["va"] for e in records if e.get("group") == keys.GROUP},
                             {PUMP_CALL, keys.MENU_CALL, keys.controls.KEY_RESULT})
            state = meta["backdrop"]["end_turn_state_va"]
        elif WORLD200:
            from src.world200 import candidate
            image = (WORLD200 / candidate.FILENAME).read_bytes()
            receipt = json.loads((WORLD200 / candidate.MANIFEST).read_bytes())
            candidate._identity(image, receipt)
            self.assertEqual(receipt["recipe_revision"], candidate.REVISION)
            self.assertEqual(receipt["parent_sha256"], recipe.CANDIDATE_SHA256)
            state = STATE
        elif RETAIL_FIXES:
            from src.patcher import retail_fixes, retail_fixes_solo, retail_main_menu, retail_shortcuts
            image = RETAIL_FIXES.read_bytes()
            previous = (retail_fixes, retail_fixes_solo, retail_main_menu)
            if recipe.pe._sha(image) not in {m.CANDIDATE_SHA256 for m in previous}:
                recipe.pe._identity(image, retail_shortcuts.CANDIDATE_SHA256, "retail fixes candidate")
            state = STATE
        elif CANDIDATE:
            from src.patcher import battle_hd_complete_shortcuts
            image = CANDIDATE.read_bytes()
            if recipe.pe._sha(image) != recipe.CANDIDATE_SHA256:
                recipe.pe._identity(image, battle_hd_complete_shortcuts.CANDIDATE_SHA256, "End Turn candidate")
            state = STATE
        else:
            self.skipTest("supply --candidate EXE, --retail-fixes EXE, --world200 FOLDER or --framed ORIGINAL WxH")
        self.check_installed_branches(image, state, complete=not FRAMED)

    def check_installed_branches(self, image, state, *, complete):
        view = recipe.pe.inspect_pe(image)
        self.complete, self.delta, self.stack = complete, 0, 0x10000F00
        self.vm = vm = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        vm.mem_map(view.image_base, view.image_size)
        for section in view.sections:
            if section.raw_offset and section.raw_size:
                vm.mem_write(view.image_base + section.rva,
                             image[section.raw_offset:section.raw_offset + section.raw_size])
        vm.mem_map(0x10000000, 0x1000)
        vm.mem_write(0x544CFC, struct.pack("<II", 300, 210))  # mouse away from the top menu
        vm.mem_write(0x54512C, b"\0")
        vm.mem_write(0x5199D8, struct.pack("<I", 0x40AD40))
        vm.mem_write(0x545140, bytes(4))
        self.assertEqual(vm.mem_read(state, 1), b"\0")
        # Stop at the native pump, then provide its keyboard read directly.
        vm.hook_add(uc.UC_HOOK_CODE, lambda cpu, *_: cpu.emu_stop(), begin=PUMP, end=PUMP)
        for pc in (0x40B10C, 0x40B0EE):  # continue and return branches after the menu
            vm.hook_add(uc.UC_HOOK_CODE, lambda cpu, *_: cpu.emu_stop(), begin=pc, end=pc)
        up, press, shifted = (), (E,), (E, 0x2A)
        frames = [
            ([press], 1), ([up], 1), ([shifted], 1), ([press], 1), ([up], 1),
            ([press, up], 0), ([press], 1), ([up], 1), ([up, press], 0),
        ]
        for samples, keep_playing in frames:
            vm.reg_write(x86.UC_X86_REG_ESP, self.stack)
            vm.emu_start(PUMP_CALL, 0, count=100)
            self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), PUMP)
            self.assertEqual(vm.reg_read(x86.UC_X86_REG_ESP), self.stack - 4)
            self.assertEqual(vm.mem_read(self.stack - 4, 4), struct.pack("<I", PUMP_CALL + 5))
            for down in samples:
                self.sample(*down)
            vm.emu_start(0x40B0E5, 0, count=200)
            self.assertEqual(vm.reg_read(x86.UC_X86_REG_EAX), keep_playing)
            self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), 0x40B10C if keep_playing else 0x40B0EE)
            self.assertEqual(vm.reg_read(x86.UC_X86_REG_ESP), self.stack)


if __name__ == "__main__":
    options = argparse.ArgumentParser(add_help=False)
    local = options.add_mutually_exclusive_group()
    local.add_argument("--candidate", type=Path)
    local.add_argument("--framed", nargs=2, metavar=("ORIGINAL", "WxH"))
    local.add_argument("--world200", type=Path)
    local.add_argument("--retail-fixes", type=Path)
    args, sys.argv[1:] = options.parse_known_args()
    CANDIDATE, FRAMED, WORLD200, RETAIL_FIXES = args.candidate, args.framed, args.world200, args.retail_fixes
    unittest.main()
