"""Source-only checks for the AI map copy boundary on a synthetic x86 stack."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import complete_center_ai_present as ai


TILES = ((160, 80, 223, 143), (32, 144, 95, 207), (1824, 16, 1887, 79),
         (224, 1040, 287, 1063), (160, 80, 223, 143))
UNION = (32, 16, 1887, 1063)


class EditTests(unittest.TestCase):
    def test_only_two_calls_and_checked_padding(self):
        first, second, padding = ai.coordinate_edits()
        self.assertEqual([(site, old.hex()) for site, old, _, _ in (first, second)],
                         [(0x40AEA6, "e845ffffff"), (0x563B83, "e848fdffff")])
        self.assertEqual(padding[0], 0x631400)
        self.assertEqual(padding[1], bytes(len(padding[2])))
        self.assertLessEqual(padding[0] + len(padding[2]), 0x631C00)
        for site, _, code, _ in (first, second):
            self.assertEqual(code[0], 0xE8)
            self.assertIn(site + 5 + struct.unpack("<i", code[1:])[0],
                          range(padding[0], padding[0] + len(padding[2])))
        self.assertEqual((ai.STATE, ai.STATE_SIZE), (0x596F00, 64))


@unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
class BatchTests(unittest.TestCase):
    def test_union_is_flushed_once_then_reset(self):
        for delta in (0, 0x12000000):
            self.assertEqual(self.exercise(delta=delta), [("present", UNION)])
            self.assertEqual(self.exercise(delta=delta, tiles=()), [])
            self.assertEqual(self.exercise(delta=delta, tiles=TILES[:1]), [("present", TILES[0])])

    def test_no_batch_outside_ordinary_ai_search(self):
        for mode in ("human", "render_hook", "suppressed", "army", "custom", "idle", "other_pc"):
            with self.subTest(mode=mode):
                self.assertEqual(self.exercise(mode), [("present", tile) for tile in TILES])

    def test_changed_scene_cannot_receive_old_tiles(self):
        for mode in ("change_player", "change_game", "change_surface", "change_pixels",
                     "change_x", "change_y", "change_guard"):
            with self.subTest(mode=mode):
                self.assertEqual(self.exercise(mode), [])

    def test_failed_flush_rechecks_scene_and_cursor(self):
        for shown in (0, 1):
            self.assertEqual(self.exercise("retry", shown=shown),
                             [("present", UNION), ("copy", UNION)] + ["show"] * shown)
        self.assertEqual(self.exercise("invalid_retry"), [("present", UNION)])

    def test_reentrant_and_malformed_copies_remain_immediate(self):
        self.assertEqual(self.exercise("nested"), [("present", TILES[0]), ("present", UNION)])
        for bad in ((31, 16, 95, 79), (32, 15, 95, 79), (32, 16, 1888, 79),
                    (32, 16, 95, 1064), (96, 16, 95, 79), (32, 80, 95, 79)):
            with self.subTest(rect=bad):
                self.assertEqual(self.exercise(tiles=(bad, *TILES)), [("present", bad), ("present", UNION)])

    def exercise(self, mode="normal", *, delta=0, shown=1, tiles=TILES, extra=(), player_loop=False,
                 player_site=0x40B0DB):
        import unicorn as uc
        from unicorn import x86_const as x

        cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(0x400000 + delta, 0x240000)
        cpu.mem_map(0x800000, 0x100000)
        stack, game, surface = 0x8FF000, 0x810000, 0x800000
        regs = (x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP)

        def put(address, value):
            cpu.mem_write(address, struct.pack("<I", value))

        def get(address):
            return int.from_bytes(cpu.mem_read(address, 4), "little")

        for site, _, code, _ in (*ai.coordinate_edits(), *extra):
            cpu.mem_write(site + delta, code)
        active = mode == "active" if player_loop else mode != "idle"
        for site, value in ((0x51A210, int(active)), (0x5202E0, surface),
                            (0x5202E4, game), (0x5202EC, 1), (0x520310, int(mode == "suppressed")),
                            (0x526994, int(mode == "army")), (0x52698C, int(mode == "custom")),
                            (ai.CURSOR + 0x38, shown), (ai.PRIMARY + 0xCC, 77)):
            put(site + delta, value)
        if player_loop:
            put(game + 0x23EC7, int(mode != "foreign_view"))
            put(game + 0x58F + 0x22313, int(mode != "computer"))
            put(game + 0x58F + 0x2230F, 1)
            put(0x514194 + delta, 7)
            if mode == "invalid_army":
                put(0x526994 + delta, 2)
        else:
            put(game + 0x58F + 0x22313, int(mode == "human"))
        put(surface + 4, 0x850000)
        put(game + 0x222E8, 61)
        put(game + 0x222EC, 28)
        put(ai.STATE + delta - 4, 0x12345678)
        put(ai.STATE + delta + ai.STATE_SIZE, 0x87654321)
        end = delta + (0x414B50 if mode == "other_pc" else 0x414B49)
        saved_edx = 4
        cpu.reg_write(x.UC_X86_REG_EDX, saved_edx)
        cpu.reg_write(x.UC_X86_REG_ESP, stack + 8)
        # Run the pathfinder's first poll and call. Both outer and nested
        # entries save EDX above the actual return PC before the patched call.
        pump, first_poll, second_poll, helper = 0x4605D0, 0x414B3F, 0x40ADF9, 0x40AE80

        def call(site, target):
            cpu.mem_write(site + delta, struct.pack("<Bi", 0xE8, target - site - 5))

        if player_loop:
            # Each site has its own preceding poll. Model the intervening
            # instructions as NOPs and execute the unmodified test call.
            first_poll = {0x40B0DB: 0x40B0CF, 0x410DF5: 0x410DAE, 0x410C96: 0x410C91}[player_site]
            end = player_site + 5 + delta + (16 if mode == "other_pc" else 0)
        call(first_poll, pump)
        caller = end - delta - 5
        if caller > first_poll + 5:
            cpu.mem_write(first_poll + 5 + delta, b"\x90" * (caller - first_poll - 5))
        if player_loop:
            self.assertEqual(extra[0][0], 0x40B0DB)
            self.assertIn(player_site, [edit[0] for edit in extra])
            if mode == "other_pc":
                call(caller, 0x631680)
        else:
            call(caller, helper)
        cpu.mem_write(helper + delta, b"\x52\xe9" + struct.pack("<i", ai.AI_CALL - helper - 6))
        cpu.mem_write(ai.AI_CALL + 5 + delta, b"\x5a\xc3")  # pop edx / ret
        cpu.mem_write(ai.ANIMATE + delta, b"\x90" * (second_poll - ai.ANIMATE))
        call(second_poll, pump)
        targets = [ai.TILE_CALL] * len(tiles)
        if mode == "nested":
            targets.insert(1, helper)
        finish = second_poll + 5
        for target in targets:
            call(finish, target)
            finish += 5
        for site in (finish, pump, ai.TILE_CALL + 5, ai.MAP_GUARD,
                     ai.PRESENT, ai.COPY_RECT, ai.SHOW, ai.SET_RESOURCE):
            cpu.mem_write(site + delta, b"\xc3")
        expected_regs = (1, 2, 3, saved_edx, 5, 6, 7)
        copies, polls, drawn = [], [], []
        guard = mode != "render_hook"
        changes = {"change_player": 0x5202EC + delta, "change_game": 0x5202E4 + delta,
                   "change_surface": 0x5202E0 + delta, "change_pixels": surface + 4,
                   "change_x": game + 0x222E8, "change_y": game + 0x222EC,
                   "change_controller": game + 0x58F + 0x22313, "change_owner": game + 0x23EC7,
                   "change_army": 0x526994 + delta, "change_selected": 0x514194 + delta,
                   "change_minimap": game + 0x58F + 0x2230F}

        def observe(cpu, address, size, context):
            nonlocal guard
            pc = address - delta
            if pc == ai.AI_CALL and not get(ai.STATE + delta):
                self.assertEqual(polls, [first_poll])
                self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), stack)
                self.assertEqual((get(stack), get(stack + 4)), (saved_edx, end))
            elif pc == ai.ANIMATE and get(ai.STATE + delta) == 2:
                cpu.reg_write(x.UC_X86_REG_EIP, ai.TILE_CALL + delta)
            elif pc == pump:
                polls.append(get(cpu.reg_read(x.UC_X86_REG_ESP)) - delta - 5)
            elif pc == ai.TILE_CALL:
                self.assertEqual(polls, [first_poll, second_poll])
                if get(ai.STATE + delta) == 2:
                    tile = TILES[0]
                else:
                    tile = tiles[len(drawn)]
                    drawn.append(tile)
                for reg, value in zip(regs, tile):
                    cpu.reg_write(reg, value)
            elif pc == ai.TILE_CALL + 5:
                self.assertEqual(cpu.reg_read(regs[0]), 1)
            elif pc == finish:
                if mode in changes:
                    put(changes[mode], get(changes[mode]) + 4)
                if mode == "change_guard":
                    guard = False
                for reg, value in zip(regs, expected_regs):
                    cpu.reg_write(reg, value)
                if not player_loop:
                    cpu.reg_write(x.UC_X86_REG_EDX, 0xDEADBEEF)  # AI helper must restore saved EDX
                cpu.reg_write(x.UC_X86_REG_EFLAGS, 0x203)
            elif pc == ai.MAP_GUARD:
                cpu.reg_write(regs[0], int(guard))
            elif pc == ai.SET_RESOURCE:
                self.assertEqual(cpu.reg_read(regs[0]), ai.PRIMARY + delta)
                slot = ai.PRIMARY + 0xCC + delta
                cpu.reg_write(regs[0], get(slot))
                put(slot, cpu.reg_read(regs[3]))
            elif pc in (ai.PRESENT, ai.COPY_RECT):
                rect = tuple(cpu.reg_read(reg) for reg in regs[:4])
                copies.append(("present" if pc == ai.PRESENT else "copy", rect))
                if rect == UNION:
                    self.assertEqual(get(ai.PRIMARY + 0xCC + delta), 0)
                    self.assertEqual(len(polls), 2)
                if pc == ai.COPY_RECT:
                    put(ai.CURSOR + 0x38 + delta, 0)
                if mode == "invalid_retry":
                    guard = False
                cpu.reg_write(regs[0], int(mode not in ("retry", "invalid_retry")))
            elif pc == ai.SHOW:
                self.assertEqual(cpu.reg_read(regs[0]), ai.CURSOR + delta)
                put(ai.CURSOR + 0x38 + delta, 1)
                copies.append("show")

        cpu.hook_add(uc.UC_HOOK_CODE, observe)
        cpu.emu_start(first_poll + delta, end, count=5000)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), end)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), stack + 8)
        self.assertEqual(tuple(cpu.reg_read(reg) for reg in regs), expected_regs)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EFLAGS), 0x203)
        self.assertEqual(cpu.mem_read(ai.STATE + delta, ai.STATE_SIZE), bytes(ai.STATE_SIZE))
        self.assertEqual(get(ai.STATE + delta - 4), 0x12345678)
        self.assertEqual(get(ai.STATE + delta + ai.STATE_SIZE), 0x87654321)
        self.assertEqual(get(ai.PRIMARY + 0xCC + delta), 77)
        self.assertEqual(get(ai.CURSOR + 0x38 + delta), shown)
        self.assertEqual(drawn, list(tiles))
        self.assertEqual(polls, [first_poll, second_poll])
        return copies


if __name__ == "__main__":
    unittest.main()
