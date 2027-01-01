"""Replay both turn calls without a desktop, input injection or game assets."""

import argparse
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.patcher import battle_hd_complete_solo as recipe, solo_turns

try:
    import unicorn as uc
    from unicorn import x86_const as x86
except ImportError:
    uc = x86 = None

MAP, BATTLE = 0x40AC1A, 0x42E4B2
PROMPTS = {MAP: 0x40A820, BATTLE: 0x42D730}
RANDOM, RELEASE = 0x415DF0, 0x4609D0
SPRITE, HIDE, CENTER, SHOW = 0x460D80, 0x460F90, 0x460AF0, 0x460EA0
MOUSE, POLL = 0x544CD8, 0x4605D0
SOLO = ((1, 1), (1, 0), (1, 0), (1, 0), (1, 0))


def word(value):
    return struct.pack("<I", value)


class TurnPatch(unittest.TestCase):
    def test_only_the_two_announcement_calls_and_reserved_space(self):
        code, calls = solo_turns.emit(recipe.CODE)
        self.assertLessEqual(recipe.choice.window.CODE + len(recipe.choice.window.emit()[0]), recipe.CODE)
        self.assertLessEqual(recipe.CODE + len(code), recipe.LIMIT)
        self.assertLessEqual(recipe.LIMIT, recipe.choice.CODE)
        self.assertEqual(len(calls), 2)
        self.assertEqual({va for va, *_ in calls}, set(PROMPTS))
        for va, old, target, purpose in calls:
            self.assertEqual(old, struct.pack("<Bi", 0xE8, PROMPTS[va] - va - 5))
            self.assertIn(target, range(recipe.CODE, recipe.CODE + len(code)))
            self.assertTrue(purpose)

    def test_framed_padding_and_preimages(self):
        from unittest.mock import patch
        from src.patcher import framed_solo

        pe = framed_solo.pe
        base, start, end = 0x400000, 0x31E00, 0x32000
        # A file-backed code section ends with 512 zero bytes before the
        # page-aligned backdrop. RVA equals file offset in this fixture.
        image = bytearray(end + 512)
        image[end:] = b"\x90" * 512
        for site, target in PROMPTS.items():
            struct.pack_into("<Bi", image, site - base, 0xE8, target - site - 5)
        struct.pack_into("<BIBI", image, 0x2DA32, 0xBB, 384, 0xBA, 683)
        struct.pack_into("<IIHH", image, 0x1000, 0x31000, 12, 0, 0)
        sections = (pe.Section(b".text", 0, 0, 0x1000, 0x30000, 0x1000, pe.RX_CODE),
                    pe.Section(b".hdwgt", 0, 0, 0x31000, 0x1200, 0x31000, pe.RX_CODE),
                    pe.Section(b".hdshade", 0, 0x1000, 0x33000, 0, 0, 0xC0000080))
        view = pe.PEImage(0, 0, base, 4096, 512, 0x34000, 512, 0x31200, sections, 0x1000, 12)

        def install(data, offset=start):
            record = dict(va=base + offset, offset=offset, group="framed-castle-backdrop",
                          old_hex="", new_hex=data[offset:].hex())
            with patch.object(pe, "inspect_pe", return_value=view):
                return framed_solo._install(bytes(data), [record], dict(code_va=base + end))

        output, edits = install(image)
        self.assertEqual([e.va for e in edits], [base + start, MAP, BATTLE])
        self.assertEqual(output[end:], image[end:])
        self.assertEqual(len(output), len(image))
        for offset in (MAP - base, BATTLE - base, 0x2DA32, 0x2DA37, start, end - 1):
            with self.subTest(offset=hex(offset)), self.assertRaises(ValueError):
                corrupt = bytearray(image)
                corrupt[offset] ^= 1
                install(corrupt)
        with self.assertRaises(ValueError):
            install(image, end - 16)
        with self.assertRaises(ValueError):
            overlap = bytearray(image)
            struct.pack_into("<H", overlap, 0x1008, 0x3E00)
            install(overlap)

    def test_unknown_executables_fail_closed(self):
        self.assertTrue(recipe.STAGE.endswith("-solo-validation"))
        self.assertLessEqual(len(recipe.STAGE), 512)
        self.assertNotEqual(recipe.parent.CANDIDATE_SHA256, recipe.CANDIDATE_SHA256)
        with self.assertRaises(ValueError):
            recipe._install(b"unknown")
        with self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown", recipe.RESOLUTION)


@unittest.skipUnless(uc, "Unicorn is required to exercise the x86 calls")
class TurnCalls(unittest.TestCase):
    """The original dialogs stop at entry. All other calls return without a click."""

    image = None
    center = (683, 384)

    def install(self, vm, delta):
        if self.image is not None:
            view = recipe.pe.inspect_pe(self.image)
            for section in view.sections:
                if section.raw_offset and section.raw_size:
                    start = section.raw_offset
                    vm.mem_write(view.image_base + delta + section.rva, self.image[start:start + section.raw_size])
            return
        code, calls = solo_turns.emit(recipe.CODE)
        vm.mem_write(recipe.CODE + delta, code)
        for va, _, target, _ in calls:
            vm.mem_write(va + delta, struct.pack("<Bi", 0xE8, target - va - 5))
        # Use the 1366x768 Framed center to catch fixed 1080p coordinates.
        vm.mem_write(0x42DA32 + delta, b"\xbb" + word(384) + b"\xba" + word(683))

    def replay(self, site, players, current, *, skip, delta=0, null=False, held=0):
        vm = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        # The skirmish and optional fixes extend the image beyond the battle sections.
        size = recipe.pe.inspect_pe(self.image).image_size if self.image is not None else 0x300000
        vm.mem_map(0x400000 + delta, size)
        game = 0x10000000
        vm.mem_map(game, 0x40000)
        self.install(vm, delta)
        vm.mem_write(0x5202E4 + delta, word(0 if null else game))
        vm.mem_write(0x5202EC + delta, word(current))
        vm.mem_write(0x545150 + delta, word(0x5196A0 + delta))
        for index, (active, human) in enumerate(players):
            address = game + 0x222F8 + index * 0x58F
            vm.mem_write(address, word(active))
            vm.mem_write(address + 23, word(0))   # A separate setting in native saves.
            vm.mem_write(address + 27, word(human))
        registers = [getattr(x86, "UC_X86_REG_E" + r) for r in
                     ("AX", "BX", "CX", "DX", "SI", "DI", "BP", "SP", "FLAGS")]
        initial = [0x514E2C + delta, 1, 3, current, 0x124, 0 if site == BATTLE else 0xFFFFFFFF,
                   0xFEED, game + 0x3FF00, 0x246]
        for reg, value in zip(registers, initial):
            vm.reg_write(reg, value)
        calls = []
        polls = []
        if held:
            # Exercise the installed release loop and its left/right button tests.
            # Only the device poll is simulated. The second sample releases the button.
            self.assertIsNotNone(self.image)
            vm.mem_write(MOUSE + delta + 0x2C, bytes([held]))

            def sample(cpu, address, size, data):
                self.assertEqual(cpu.reg_read(registers[0]), MOUSE + delta)
                polls.append(cpu.mem_read(MOUSE + delta + 0x2C, 1)[0])
                if len(polls) == 2:
                    cpu.mem_write(MOUSE + delta + 0x2C, b"\x00")

            vm.mem_write(POLL + delta, b"\xc3")
            vm.hook_add(uc.UC_HOOK_CODE, sample, begin=POLL + delta, end=POLL + delta)

        def observe(cpu, address, size, data):
            va = address - delta
            calls.append(va)
            if va in PROMPTS.values():
                cpu.emu_stop()
                return
            eax, ebx, _, edx = [cpu.reg_read(reg) for reg in registers[:4]]
            if va == RANDOM:
                self.assertEqual((eax, edx), (1, 7))
            else:
                self.assertEqual(eax, MOUSE + delta)
            if va == SPRITE:
                self.assertEqual(edx, 0x5196A0 + delta)
            if va == RELEASE:
                self.assertEqual(edx, 0)
                if held:
                    return
            if va == CENTER:
                self.assertEqual((edx, ebx), self.center)
            cpu.reg_write(x86.UC_X86_REG_EAX, 0xCAFEBABE)

        for va in (*PROMPTS.values(), RANDOM, RELEASE, SPRITE, HIDE, CENTER, SHOW):
            if va != RELEASE or not held:
                vm.mem_write(va + delta, b"\xc3")
            vm.hook_add(uc.UC_HOOK_CODE, observe, begin=va + delta, end=va + delta)
        vm.emu_start(site + delta, site + delta + 5, count=256)
        if held:
            self.assertEqual(polls, [held, held])
        if skip:
            expected = [RANDOM, RELEASE] if site == MAP else [SPRITE, RELEASE, HIDE, CENTER, SHOW]
            self.assertEqual(calls, expected)
            self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), site + delta + 5)
        else:
            self.assertEqual(calls, [PROMPTS[site]])
            initial[7] -= 4
            self.assertEqual(vm.mem_read(initial[7], 4), word(site + delta + 5))
        self.assertEqual([vm.reg_read(reg) for reg in registers], initial)

    def test_one_human_no_acknowledgement(self):
        for site in PROMPTS:
            for delta in (0, 0x2100000):
                for player in range(5):
                    with self.subTest(site=hex(site), player=player, delta=delta):
                        records = list(SOLO)
                        records[0], records[player] = records[player], records[0]
                        self.replay(site, records, player, skip=True, delta=delta)

        if self.image is not None:
            for site in PROMPTS:
                for held in (1, 2, 3):
                    with self.subTest(site=hex(site), held=held):
                        self.replay(site, SOLO, 0, skip=True, held=held)

    def test_unused_or_eliminated_human_after_reload(self):
        for site in PROMPTS:
            self.replay(site, SOLO[:4] + ((0, 1),), 0, skip=True)

    def test_shared_computer_including_ai_between_humans(self):
        for site in PROMPTS:
            for player in (0, 4):
                self.replay(site, SOLO[:4] + ((1, 1),), player, skip=False, delta=0x2100000)

    def test_unknown_or_inconsistent_player_state_preserves_prompt(self):
        for site in PROMPTS:
            for records, player in ((SOLO, 1), (SOLO, 5), (SOLO, 0xFFFFFFFF), (((1, 0),) * 5, 0),
                                    (SOLO[:4] + ((2, 0),), 0), (SOLO[:4] + ((1, 2),), 0)):
                self.replay(site, records, player, skip=False)
            self.replay(site, SOLO, 0, skip=False, null=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    local = parser.add_mutually_exclusive_group()
    local.add_argument("--candidate", type=Path)
    local.add_argument("--framed", nargs=2, metavar=("ORIGINAL", "WxH"))
    local.add_argument("--world200", type=Path)
    local.add_argument("--retail-fixes", type=Path)
    args, rest = parser.parse_known_args()
    if (args.candidate or args.framed or args.world200 or args.retail_fixes) and not uc:
        parser.error("Unicorn is required for installed tests")
    if args.retail_fixes:
        from src.patcher import retail_fixes_solo, retail_main_menu, retail_shortcuts

        TurnCalls.image = args.retail_fixes.read_bytes()
        previous = (retail_fixes_solo.CANDIDATE_SHA256, retail_main_menu.CANDIDATE_SHA256)
        if recipe.pe._sha(TurnCalls.image) not in previous:
            recipe.pe._identity(TurnCalls.image, retail_shortcuts.CANDIDATE_SHA256, "retail fixes with solo turns")
        TurnCalls.center = (896, 540)
    if args.world200:
        import json
        from src.world200 import candidate

        TurnCalls.image = (args.world200 / candidate.FILENAME).read_bytes()
        receipt = json.loads((args.world200 / candidate.MANIFEST).read_bytes())
        candidate._identity(TurnCalls.image, receipt)
        if receipt["recipe_revision"] != candidate.REVISION:
            parser.error("expected the current World200 revision")
        TurnCalls.center = (896, 540)
    if args.framed:
        from src.patcher import framed_shortcuts

        path, size = args.framed
        preset = size in framed_shortcuts.PRESETS
        build = framed_shortcuts.build_preset if preset else framed_shortcuts.build_candidate
        TurnCalls.image, meta, _ = build(Path(path).read_bytes(), size)
        records = meta["patch_records" if preset else "edits"]
        if sum(r.get("group") == solo_turns.GROUP for r in records) != 3:
            parser.error("expected a code block and two turn calls")
        width, height = map(int, size.split("x"))
        TurnCalls.center = (width // 2, height // 2)
    if args.candidate:
        TurnCalls.center = (896, 540)  # Complete HD centers on the field, excluding the sidebar.
        TurnCalls.image = args.candidate.read_bytes()
        if recipe.pe._sha(TurnCalls.image) != recipe.CANDIDATE_SHA256:
            # The automatic 1080p recipe can inherit this earlier, still selectable build.
            from importlib import import_module
            from src.display_plan import battle_stage

            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/launcher"))
            import multires

            stage = battle_stage("completehd", "1920x1080")
            revision = multires._builder("completehd", stage).REVISION
            active = import_module("src.patcher." + multires.REPLAY_1080_MODULES[revision])
            recipe.pe._identity(TurnCalls.image, active.CANDIDATE_SHA256, "active 1080p candidate")
    unittest.main(argv=[sys.argv[0], *rest])
