"""Verify human-only adventure map shortcuts with simulated DirectInput reads."""

import argparse
import json
import struct
import sys
import unittest
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import map_shortcuts as keys
from tools import test_map_end_turn as end

uc, x86 = end.uc, end.x86
E, TAB, SPACE, N, B, F5, F9 = 0x12, 0x0F, 0x39, 0x31, 0x30, 0x3F, 0x43
COMMANDS = (E, TAB, SPACE, N, B, F5, F9)
WIDGETS = {TAB: (0x511D75, 0x409DF0), N: (0x511DAA, 0x409F00), B: (0x511E14, 0x40A0E0)}
DIALOGS = {F5: (0x51207A, 0x409CE0), F9: (0x5120A2, 0x409D00)}
DATA, SURFACE = 0x5E0000, 0x694000
UNIT = DATA + 0x23EE6 + 12 * 725
BUILDING = DATA + 0x7C6EA + 2 * 467
ORIGINAL = FRAMED = CANDIDATE = RETAIL_FIXES = WORLD200 = None
PILOT_SHA256 = "2f2847717a93106f28ec57091827351f0210fbadf20fa3fcacd457de58d9912c"
CODE, LIMIT = 0x5AD600, 0x5ADA00


class Layout(unittest.TestCase):
    def test_complete_revisions_use_the_corresponding_menu_and_reject_unknown_input(self):
        from src.patcher import battle_hd_complete_notices, battle_hd_complete_shortcuts
        from src.patcher import retail_main_menu, retail_shortcuts
        for recipe, parent in ((battle_hd_complete_shortcuts, battle_hd_complete_notices),
                               (retail_shortcuts, retail_main_menu)):
            self.assertIs(recipe.parent, parent)
            self.assertNotEqual(recipe.CANDIDATE_SHA256, parent.CANDIDATE_SHA256)
            self.assertNotEqual(recipe.PROBE_SHA256, parent.PROBE_SHA256)
            self.assertTrue(recipe.STAGE.endswith("-validation"))
            self.assertLessEqual(len(recipe.STAGE), 512)
            with self.assertRaises(ValueError):
                recipe._install(b"unknown")
            with self.assertRaises(ValueError):
                recipe.build_candidate(b"unknown", "1920x1080")

    def test_call_inventory_and_installation(self):
        self.assertEqual(keys.COMMANDS, COMMANDS)
        for complete in (False, True):
            code, calls = keys.emit(CODE, end.STATE, complete=complete)
            self.assertLessEqual(CODE + len(code), LIMIT)
            self.assertEqual([site for site, *_ in calls], [0x47BFFC, 0x40B0CF, 0x40B0E5])
            self.assertTrue(all(CODE <= dest < CODE + len(code) for _, _, dest, _ in calls))
        with self.assertRaises(ValueError):
            keys.install(b"unknown", end.recipe.CANDIDATE_SHA256, base=CODE, limit=LIMIT,
                         state=end.STATE, previous=end.CODE, complete=True)


@unittest.skipUnless(uc, "Unicorn is required to exercise the x86 adapters")
class Commands(end.Keyboard):
    """Run the original E regressions against the new handler as well."""

    adapter = keys
    address = CODE
    dispatch_limit = 1500  # N can scan all 100 buildings before returning.

    def put(self, va, fmt, *values):
        self.vm.mem_write(va + self.delta, struct.pack("<" + fmt, *values))

    def word(self, va):
        return struct.unpack("<I", self.vm.mem_read(va + self.delta, 4))[0]

    def setup_map(self, complete, delta=0):
        super().setup_map(complete, delta)
        self.actions = []
        self.builder = True
        self.put(0x5202E0, "II", SURFACE + delta, DATA + delta)
        self.put(0x5202EC, "I", 3)
        self.put(DATA + 0x222E0, "II", 100, 100)
        self.put(0x511B58, "i", 12)
        self.put(UNIT, "hhBBh", 96, 17, 3, 0, 17)
        self.put(BUILDING, "5B", 66, 30, 3, 0, 2)
        for widget, target in WIDGETS.values():
            self.put(widget + 32, "I", target + delta)
        for slot, target in DIALOGS.values():
            self.put(slot, "I", target + delta)

        def observe(vm, pc, *_):
            self.assertEqual(vm.reg_read(x86.UC_X86_REG_EBP), 0)
            self.assertEqual(vm.mem_read(end.STATE + delta, 1), b"\0")
            eax = vm.reg_read(x86.UC_X86_REG_EAX)
            if pc == 0x40EBF4 + delta:
                # The menu saves six registers and allocates four locals.
                stack = vm.reg_read(x86.UC_X86_REG_ESP)
                self.assertEqual(stack, self.stack - 44)
                self.assertEqual(self.word(stack + 4 - delta), 0)
                self.assertEqual(self.word(stack + 40 - delta), 0x40B0EA + delta)
                target = self.word(stack + 8 - delta)
                self.actions.append(next(k for k, (_, dest) in DIALOGS.items() if dest + delta == target))
            elif pc == 0x411AB0 + delta:
                self.assertEqual(eax, 12)
                vm.reg_write(x86.UC_X86_REG_EAX, int(self.builder))
            elif pc == 0x40FAD0 + delta:
                self.assertEqual(eax, 12)
                self.actions.append(SPACE)
            else:
                key = next(k for k, (_, target) in WIDGETS.items() if target + delta == pc)
                self.assertEqual(eax, WIDGETS[key][0] + delta)
                self.assertEqual(self.word(0x511230), SURFACE + delta)
                self.actions.append(key)

        for addr in [0x40EBF4, 0x411AB0, 0x40FAD0, *(target for _, target in WIDGETS.values())]:
            self.vm.mem_write(addr + delta, b"\xc3")
            self.vm.hook_add(uc.UC_HOOK_CODE, observe, begin=addr + delta, end=addr + delta)
        self.vm.mem_write(0x40EBF4 + delta, bytes.fromhex("b801000000 83c410 5d5f5e5a595b c3"))

    def test_native_callbacks_once_per_fresh_press(self):
        for complete in (False, True):
            for delta in (0, 0x2100000):
                self.setup_map(complete, delta)
                expected = []
                for key in COMMANDS[1:]:
                    with self.subTest(key=key, complete=complete, delta=delta):
                        self.assertEqual(self.poll(), 1)
                        self.assertEqual(self.poll(key), 1)
                        expected.append(key)
                        self.assertEqual(self.actions, expected)
                        for _ in range(3):
                            self.assertEqual(self.poll(key), 1)
                        self.assertEqual(self.actions, expected)
                        self.poll()
                        self.begin_frame()
                        self.sample(key)
                        self.sample()
                        self.assertEqual(self.run_site(0x40B0E5, 0), 1)
                        expected.append(key)
                        self.assertEqual(self.actions, expected)

    def test_shift_control_alt_windows_and_mixed_actions_never_repeat(self):
        self.setup_map(True)
        for key in COMMANDS:
            for mod in (0x1D, 0x9D, 0x2A, 0x36, 0x38, 0xB8, 0xDB, 0xDC):
                self.poll()
                self.assertEqual(self.poll(key, mod), 1)
                self.assertEqual(self.poll(key), 1)
        for k, other in combinations(COMMANDS, 2):
            self.poll()
            self.assertEqual(self.poll(k, other), 1)
            self.assertEqual(self.poll(k), 1)
            self.poll()
            self.begin_frame()
            self.sample(k)
            self.sample(other)
            self.assertEqual(self.run_site(0x40B0E5, 0), 1)
            self.assertEqual(self.poll(other), 1)
        self.assertFalse(self.actions)

    def test_clicks_and_foreign_input_take_priority(self):
        self.setup_map(False)
        for key in COMMANDS:
            for addr, value, restored in ((0x544D04, 1, 0), (0x544D04, 2, 0),
                                         (0x545140, 1, 0), (0x5199D8, 0x4617A0, 0x40AD40)):
                self.poll()
                self.begin_frame()
                self.sample(key)
                self.put(addr, "I", value)
                self.assertEqual(self.run_site(0x40B0E5, 0), 1)
                self.put(addr, "I", restored)
                self.assertEqual(self.poll(key), 1)
                self.poll()
                self.begin_frame()
                self.put(addr, "I", value)
                self.sample(key)
                self.put(addr, "I", restored)
                self.assertEqual(self.run_site(0x40B0E5, 0), 1)
                self.assertEqual(self.poll(key), 1)
            self.poll()
            self.sample(key)  # nested menu or button animation without a human pump
            self.assertEqual(self.poll(key), 1)
            self.poll()
            self.assertEqual(self.poll(key, result=0x8007001E), 1)
            self.assertEqual(self.poll(key), 1)
        self.assertFalse(self.actions)
        self.menu = 0
        self.put(0x544D04, "I", 1)
        self.assertEqual(self.poll(TAB), 0)

    def test_invalid_selection_and_nonbuilder(self):
        self.setup_map(True)
        for addr, fmt, bad, valid in ((0x511B58, "i", -1, 12), (0x511B58, "i", 500, 12),
                                      (UNIT, "h", -1, 96), (UNIT + 2, "h", 100, 17),
                                      (UNIT + 4, "B", 2, 3), (UNIT + 6, "h", -1, 17),
                                      (0x5202E4, "I", 0, DATA), (0x5202E0, "I", 0, SURFACE)):
            self.put(addr, fmt, bad)
            for key in (SPACE, B):
                self.poll()
                self.assertEqual(self.poll(key), 1)
            self.put(addr, fmt, valid)
        self.builder = False
        self.poll()
        self.assertEqual(self.poll(B), 1)
        self.assertFalse(self.actions)
        self.poll()
        self.assertEqual(self.poll(SPACE), 1)
        self.assertEqual(self.actions, [SPACE])

    def test_no_matching_building_and_stale_handlers(self):
        self.setup_map(True)
        for addr, fmt, bad, valid in ((BUILDING + 4, "B", 4, 2), (BUILDING + 4, "B", 255, 2),
                                      (BUILDING + 2, "B", 2, 3), (BUILDING + 16, "h", -1, 0)):
            self.put(addr, fmt, bad)
            self.poll()
            self.assertEqual(self.poll(N), 1)
            self.put(addr, fmt, valid)
        for k, (slot, target) in {**WIDGETS, **DIALOGS}.items():
            ptr = slot + 32 if k in WIDGETS else slot
            self.put(ptr, "I", target + 1)
            self.poll()
            self.assertEqual(self.poll(k), 1)
            self.put(ptr, "I", target)
        self.assertFalse(self.actions)

    def test_installed_keyboard_and_human_loop(self):
        if WORLD200:
            from src.world200 import candidate
            image = (WORLD200 / candidate.FILENAME).read_bytes()
            receipt = json.loads((WORLD200 / candidate.MANIFEST).read_bytes())
            candidate._identity(image, receipt)
            self.assertEqual(receipt["recipe_revision"], candidate.REVISION)
            self.assertEqual(receipt["parent_sha256"], candidate.PARENT_SHA256)
            self.check_installed_commands(image, CODE, end.STATE, complete=True, size=200)
            return
        if CANDIDATE or RETAIL_FIXES:
            from src.patcher import battle_hd_complete_shortcuts, retail_shortcuts
            recipe = retail_shortcuts if RETAIL_FIXES else battle_hd_complete_shortcuts
            image = (CANDIDATE or RETAIL_FIXES).read_bytes()
            keys.pe._identity(image, recipe.CANDIDATE_SHA256, "map shortcuts candidate")
            self.check_installed_commands(image, CODE, end.STATE, complete=True)
            return
        if FRAMED:
            from src.patcher import framed_notices, framed_shortcuts as framed, framed_tabs
            path, size = FRAMED
            original = Path(path).read_bytes()
            preset = size in framed.PRESETS
            build = framed.build_preset if preset else framed.build_candidate
            image, meta, _ = build(original, size)
            records = meta["patch_records" if preset else "edits"]
            edits = [r for r in records if r["group"] == keys.GROUP]
            self.assertEqual(len(edits), 4)
            self.assertEqual([r["va"] for r in edits[1:]], [0x47BFFC, 0x40B0CF, 0x40B0E5])
            self.assertTrue(all(r["stage"] == meta["stage"] for r in edits))
            restored = bytearray(image)
            for r in reversed(edits):
                offset, old, new = r["offset"], bytes.fromhex(r["old_hex"]), bytes.fromhex(r["new_hex"])
                self.assertEqual(restored[offset:offset + len(new)], new)
                self.assertEqual(len(old), len(new))
                restored[offset:offset + len(new)] = old
            self.assertEqual(keys.pe._sha(restored), meta["predecessor_candidate_sha256"])
            state = meta["backdrop"]["end_turn_state_va"]
            self.check_installed_commands(image, edits[0]["va"], state, complete=False)

            # Keep the four-edit rollback tied to its own parent and exercise
            # the installed keys after both subsequent interface changes.
            for recipe in (framed_tabs, framed_notices):
                build = recipe.build_preset if preset else recipe.build_candidate
                current, receipt, _ = build(original, size)
                self.assertEqual(receipt["predecessor_candidate_sha256"], keys.pe._sha(image))
                self.assertEqual(receipt["predecessor_probe_sha256"], meta["probe_sha256"])
                self.assertEqual(receipt["backdrop"]["end_turn_state_va"], state)
                records = receipt["patch_records" if preset else "edits"]
                self.assertEqual([r for r in records if r["group"] == keys.GROUP], edits)
                self.check_installed_commands(current, edits[0]["va"], state, complete=False)
                image, meta = current, receipt
            return
        if not ORIGINAL:
            self.skipTest("supply --candidate EXE, --retail-fixes EXE, --framed ORIGINAL WxH, "
                          "--world200 FOLDER or --original EXE")
        # Keep a reproducible reference on the same E-only build used by the mouse comparison.
        original = ORIGINAL.read_bytes()
        parent, _, _ = end.recipe.build_candidate(original, end.recipe.RESOLUTION)
        install = dict(base=CODE, limit=LIMIT, state=end.STATE, previous=end.CODE, complete=True)
        image, edits = keys.install(parent, end.recipe.CANDIDATE_SHA256, **install)
        keys.pe._identity(image, PILOT_SHA256, "map shortcut pilot")
        self.assertEqual(len(edits), 4)
        restored = bytearray(image)
        for edit in edits:
            restored[edit.offset:edit.offset + len(edit.old)] = edit.old
            altered = bytearray(parent)
            altered[edit.offset] ^= 1
            with self.assertRaises(ValueError):
                keys.install(bytes(altered), keys.pe._sha(altered), **install)
        self.assertEqual(restored, parent)
        self.check_installed_commands(image, CODE, end.STATE, complete=True)

    def check_installed_commands(self, image, base, state, *, complete, size=100):
        # Replay E through the game's branch, then follow each other key
        # to its native widget, center routine or menu dispatch.
        self.check_installed_branches(image, state, complete=complete)
        vm = self.vm
        code, sites = keys.emit(base, state, complete=complete)
        self.assertEqual(vm.mem_read(base, len(code)), code)
        for site, _, target, _ in sites:
            self.assertEqual(vm.mem_read(site, 5), struct.pack("<Bi", 0xE8, target - site - 5))
        data = 0x12000000
        vm.mem_map(data, 0x200000)
        self.put(0x5202E0, "II", data + 0x100000, data)
        self.put(0x5202EC, "I", 3)
        self.put(data + 0x222E0, "II", size, size)
        self.put(0x511B58, "i", 12)
        self.put(data + UNIT - DATA, "hhBBh", size - 1, size - 1, 3, 0, 17)
        self.put(data + BUILDING - DATA, "5B", size - 2, size - 3, 3, 0, 2)
        targets = {TAB: 0x409DF0, SPACE: 0x40FAD0, N: 0x409F00, B: 0x40A0E0, F5: 0x40EBF4, F9: 0x40EBF4}
        stops = {target: vm.hook_add(uc.UC_HOOK_CODE, lambda cpu, *_: cpu.emu_stop(),
                                    begin=target, end=target) for target in set(targets.values())}
        for key, target in targets.items():
            for sample, stop in (((), 0x40B10C), ((key,), target), ((key,), 0x40B10C)):
                vm.reg_write(x86.UC_X86_REG_ESP, self.stack)
                vm.emu_start(end.PUMP_CALL, 0, count=100)
                self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), end.PUMP)
                self.sample(*sample)
                vm.emu_start(0x40B0E5, 0, count=self.dispatch_limit)
                self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), stop, hex(key))
                if stop == target:
                    self.assertEqual(vm.mem_read(state, 1), b"\0")
                    if key in DIALOGS:
                        self.assertEqual(self.word(vm.reg_read(x86.UC_X86_REG_ESP) + 8), DIALOGS[key][1])
                    else:
                        expected = 12 if key == SPACE else WIDGETS[key][0]
                        self.assertEqual(vm.reg_read(x86.UC_X86_REG_EAX), expected)
        if size == 200:
            for key in (SPACE, N):
                vm.hook_del(stops[targets[key]])
            self.check_world_camera(data)

    def check_world_camera(self, data):
        # Execute both native center routines up to the request to redraw.
        # Skip only the Next Building button animation and its timer loop.
        vm = self.vm

        def finish_animation(cpu, *_):
            sp = cpu.reg_read(x86.UC_X86_REG_ESP)
            self.assertEqual(self.word(sp), 0x409F0A)
            cpu.reg_write(x86.UC_X86_REG_ESP, sp + 4)
            cpu.reg_write(x86.UC_X86_REG_EIP, 0x409F0A)

        vm.hook_add(uc.UC_HOOK_CODE, finish_animation, begin=0x419E60, end=0x419E60)
        vm.hook_add(uc.UC_HOOK_CODE, lambda cpu, *_: cpu.emu_stop(), begin=0x418700, end=0x418700)
        for key in (SPACE, N):
            for x, y, expected in ((0, 0, (0, 0)), (141, 147, (127, 139)), (199, 199, (171, 184))):
                with self.subTest(key=key, tile=(x, y)):
                    self.put(0x511B54, "ii", -1, 12)
                    self.put(data + UNIT - DATA, "hh", x, y)
                    self.put(data + BUILDING - DATA, "BB", x, y)
                    self.put(data + 0x222E8, "II", 20, 42)
                    for sample, stop in (((), 0x40B10C), ((key,), 0x418700)):
                        vm.reg_write(x86.UC_X86_REG_ESP, self.stack)
                        vm.emu_start(end.PUMP_CALL, 0, count=100)
                        self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), end.PUMP)
                        self.sample(*sample)
                        vm.emu_start(0x40B0E5, 0, count=self.dispatch_limit)
                        self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), stop)
                    self.assertEqual(tuple(self.word(data + off) for off in (0x222E8, 0x222EC)), expected)
                    if key == N:
                        self.assertEqual(self.word(0x511B54), 2)


if __name__ == "__main__":
    options = argparse.ArgumentParser(add_help=False)
    local = options.add_mutually_exclusive_group()
    local.add_argument("--original", type=Path)
    local.add_argument("--candidate", type=Path)
    local.add_argument("--retail-fixes", type=Path)
    local.add_argument("--world200", type=Path)
    local.add_argument("--framed", nargs=2, metavar=("ORIGINAL", "WxH"))
    args, sys.argv[1:] = options.parse_known_args()
    ORIGINAL, FRAMED = args.original, args.framed
    CANDIDATE, RETAIL_FIXES = args.candidate, args.retail_fixes
    WORLD200 = args.world200
    if any((ORIGINAL, FRAMED, CANDIDATE, RETAIL_FIXES, WORLD200)) and not uc:
        options.error("Unicorn is required for installed tests")
    unittest.main()
