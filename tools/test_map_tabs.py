"""Exercise corner tabs headlessly, with optional local 1080p candidate replay."""

import argparse
from pathlib import Path
import struct
import sys
import unittest

from test_complete_center_map_menu import DELTAS, Emulated, branch, dword, uc, x86
from src.patcher import map_tabs as tabs

CANDIDATE = None
CODE, STATE, CENTER = 0x5AC000, 0x64E000, 0x62F600
TICK, OPEN, HIT, RELEASE = 0x40E8D6, 0x40EA53, 0x40EA91, 0x40B095
GAME, PICTURE, VTABLE, FREE = 0x680000, 0x690000, 0x691000, 0x692000


class Layout(unittest.TestCase):
    def test_native_offsets_and_full_width_backing(self):
        for width in (800, 802, 1366, 1920, 3840):
            code, rows = tabs.emit(CODE, STATE, width, CENTER)
            self.assertLessEqual(len(code), 512)
            touched = set()
            for va, old, new, purpose in rows:
                self.assertTrue(purpose and old and old != new)
                self.assertEqual(len(old), len(new))
                span = set(range(va, va + len(old)))
                self.assertFalse(touched & span)
                touched.update(span)
            edits = {va: new for va, _, new, _ in rows}
            self.assertEqual(len(edits), 21)
            for va in (0x40E93B, 0x40EBCC):
                self.assertEqual(edits[va], b"\x68" + dword(width - 1))
            for va, x in ((0x512348, 30), (0x51234C, 121), (0x512354, 126), (0x512358, 218)):
                self.assertEqual(edits[va], struct.pack("<H", x))
            for va, x in ((0x40EB48, 470), (0x40ECD6, 430), (0x40EB72, 590)):
                self.assertEqual(edits[va][-4:], dword(width - 640 + x))
            self.assertEqual(edits[0x40E8DE], bytes.fromhex("83f819"))

    def test_unsupported_widths(self):
        for width in (798, 1365, 3842):
            with self.assertRaises(ValueError):
                tabs.emit(CODE, STATE, width, CENTER)


@unittest.skipUnless(uc, "Unicorn is required for 32-bit instruction execution")
class Menu(Emulated):
    def machine(self, width, delta):
        vm = self.memory(delta)
        code, rows = tabs.emit(CODE, STATE, width, CENTER)
        vm.mem_write(CODE + delta, code)
        for va, _, new, _ in rows:
            vm.mem_write(va + delta, new)
        return vm

    def test_top_strip_keeps_the_space_between_the_tabs_and_borders_free(self):
        for delta, width in zip(DELTAS, (802, 3840)):
            vm = self.machine(width, delta)
            for x in (-1, 0, 29, 30, 218, 219, width // 2, width - 211, width - 210, width - 50, width - 49, width):
                self.registers(vm, dict(EDX=x, ESP=self.STACK + 80))
                vm.emu_start(HIT + delta, HIT + delta + 5, count=32)
                self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), HIT + delta + 5)
                hit = bool(vm.reg_read(x86.UC_X86_REG_EFLAGS) & 0x41)
                self.assertEqual(hit, 30 <= x <= 218 or width - 210 <= x <= width - 50, x)

    def test_picture_lifetime_and_cursor(self):
        for delta in DELTAS:
            self.exercise(delta)

    def exercise(self, delta):
        vm = self.machine(1366, delta)
        fields = (tabs.WORK, tabs.MENU, tabs.FONT, tabs.INDEX, tabs.COLOR)
        for i, va in enumerate(fields):
            vm.mem_write(va + delta, dword(i + 1))
        vm.mem_write(tabs.GAME + delta, dword(GAME + delta))
        vm.mem_write(GAME + delta + 0x222F6, dword(1))
        vm.mem_write(PICTURE + delta + 0xB8, dword(VTABLE + delta))
        vm.mem_write(VTABLE + delta, dword(FREE + delta))

        # Change every shared field. Enter the actual call that ends the
        # cached draw early, then verify the interactive call still hides.
        compose = b"".join(b"\xc7\x05" + dword(va + delta) + dword(PICTURE + delta) for va in fields)
        compose += branch(tabs.COMPOSE + len(compose), 0x40EA38, 0xE9)
        calls = []

        def observe(vm, at, size, data):
            va = at - delta
            if va == tabs.SPRITE:
                r = self.registers(vm)
                args = struct.unpack("<4I", vm.mem_read(r["ESP"] + 4, 16))
                calls.append((r["EAX"] - delta, r["EBX"], r["ECX"], r["EDX"], *args))
            else:
                calls.append(va)

        for va, stub in {tabs.COMPOSE: compose, tabs.HIDE: b"\xc3", tabs.SHOW: b"\xc3",
                         FREE: b"\xc3", 0x40ED20: b"\xc3", tabs.SPRITE: b"\xc2\x10\x00"}.items():
            vm.mem_write(va + delta, stub)
            vm.hook_add(uc.UC_HOOK_CODE, observe, begin=va + delta, end=va + delta)

        def run(site):
            calls.clear()
            before = self.registers(vm, dict(EAX=PICTURE + delta, EDX=31, EBP=123, ESP=self.STACK + 512))
            vm.emu_start(site + delta, site + delta + 5, count=500)
            self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), site + delta + 5)
            if site == OPEN:
                before["ESP"] += 16
            self.assertEqual(self.registers(vm), before)
            return list(calls)

        blits = [(PICTURE, 0, 0, 0, 255, 35, 0, 0), (PICTURE, 400, 0, 0, 639, 35, 1126, 0)]
        self.assertEqual(run(TICK), [])  # no artwork yet
        vm.mem_write(tabs.ART + delta, dword(1))
        self.assertEqual(run(TICK), [tabs.COMPOSE, *blits])
        for i, va in enumerate(fields):
            self.assertEqual(vm.mem_read(va + delta, 4), dword(i + 1))
        self.assertEqual(run(TICK), blits)
        vm.mem_write(tabs.VISIBLE + delta, dword(1))
        self.assertEqual(run(TICK), [tabs.HIDE, *blits, tabs.SHOW])
        self.assertEqual(run(OPEN), blits)
        self.assertEqual(run(0x40EA38), [tabs.HIDE])
        vm.mem_write(GAME + delta + 0x222F6, dword(2))
        self.assertEqual(run(TICK), [FREE, tabs.COMPOSE, tabs.HIDE, *blits, tabs.SHOW])
        self.assertEqual(vm.mem_read(STATE + tabs.DAY + delta, 4), dword(2))
        self.assertEqual(run(RELEASE), [FREE, 0x40ED20])
        self.assertEqual(vm.mem_read(STATE + tabs.CACHE + delta, 4), dword(0))
        self.assertEqual(run(RELEASE), [0x40ED20])


class CompleteHD(unittest.TestCase):
    def test_only_authenticated_shortcut_builds_are_accepted(self):
        from src.patcher import battle_hd_complete_tabs, retail_tabs
        for recipe in (battle_hd_complete_tabs, retail_tabs):
            with self.subTest(stage=recipe.STAGE):
                self.assertLess(len(recipe.STAGE), 512)
                self.assertNotEqual(recipe.parent.CANDIDATE_SHA256, recipe.CANDIDATE_SHA256)
                self.assertLess(recipe.parent.source_hashes().items(), recipe.source_hashes().items())
                with self.assertRaises(ValueError):
                    recipe._install(b"unknown predecessor")
                with self.assertRaises(ValueError):
                    recipe.build_candidate(b"unknown game", recipe.RESOLUTION)

    @unittest.skipUnless(uc, "Unicorn is required for 32-bit instruction execution")
    def test_installed_tabs_and_keyboard(self):
        if not CANDIDATE:
            self.skipTest("supply --candidate with either prepared 1080p tab build")
        from src.patcher import battle_hd_complete_tabs, retail_tabs, complete_map_shortcuts as keys
        from test_map_shortcuts import Commands
        image = CANDIDATE.read_bytes()
        recipes = {m.CANDIDATE_SHA256: m for m in (battle_hd_complete_tabs, retail_tabs)}
        digest = tabs.pe._sha(image)
        self.assertIn(digest, recipes)
        recipe = recipes[digest]
        view = tabs.pe.inspect_pe(image)
        code, rows = tabs.emit(CODE, STATE, 1920, CENTER)
        restored = bytearray(image)
        for va, old, new, purpose in [*rows, (CODE, bytes(len(code)), code, "helpers")]:
            at = view.file_offset(va - view.image_base, len(new))
            self.assertEqual(restored[at:at + len(new)], new, purpose)
            restored[at:at + len(old)] = old
        self.assertEqual(tabs.pe._sha(restored), recipe.parent.CANDIDATE_SHA256)
        built, edits = recipe._install(bytes(restored))
        self.assertEqual(built, image)
        self.assertEqual(len(edits), 22)
        Commands("test_installed_keyboard_and_human_loop").check_installed_commands(
            image, keys.CODE, keys.STATE, complete=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--candidate", type=Path)
    args, sys.argv[1:] = parser.parse_known_args()
    CANDIDATE = args.candidate
    unittest.main()
