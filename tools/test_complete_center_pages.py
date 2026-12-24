"""Show the 640x480 pages in the middle, also after a game, and finish the last map row.

Every emitted step runs on its own. The routines they call are stubs: clearing and fading
the screen, copying, writing, the pointer and the methods of a picture.
"""

from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import test_complete_center_map_menu as base
from src.patcher import battle_hd_complete_pages as recipe
from src.patcher import complete_center_backdrop as backdrop
from src.patcher import complete_center_lightning as lightning
from src.patcher import complete_center_map_views as views
from src.patcher import complete_center_pages as pages

places, dword, x86 = base.places, base.dword, base.x86
RET = b"\xc3"
DATA, BIG, LITTLE, METHODS, METHOD = 0x640000, 0x670000, 0x670100, 0x670200, 0x670300


def groups():
    return dict((*pages.page_edits(), *views.view_edits()))


def rows(*names):
    return {va: (old, new) for name in names or groups() for va, old, new, _purpose in groups()[name]}


class Layout(unittest.TestCase):
    def test_stage_and_edits(self):
        self.assertTrue(recipe.STAGE.endswith("-haze-page-validation"))
        self.assertLess(len(recipe.STAGE), 512)
        self.assertNotEqual(recipe.STAGE, recipe.parent.STAGE)
        self.assertNotEqual(recipe.parent.CANDIDATE_SHA256, recipe.CANDIDATE_SHA256)
        self.assertEqual(list(groups()), ["page-steps", "menu-after-game", "title-page", "players-page", "window-pointer",
                                          "team-picture", "last-row-water", "event-view"])
        taken = set()
        for edits in (*base.groups().values(), *dict(lightning.lightning_edits()).values()):
            for va, old, _new, _purpose in edits:
                taken |= set(range(va, va + len(old)))
        for va, (old, new) in rows().items():
            with self.subTest(hex(va)):
                self.assertNotEqual(old, new)
                self.assertEqual(len(old), len(new))
                span = set(range(va, va + len(old)))
                self.assertFalse(taken & span)  # neither a former repair nor another row
                taken |= span
                if va >= pages.CODE:
                    self.assertEqual(old, bytes(len(old)))  # new code goes into free room only
                    self.assertLessEqual(va + len(new), pages.LIMIT)

    def test_the_small_picture_has_its_own_word(self):
        word = set(range(pages.SMALL, pages.SMALL + 4))
        self.assertEqual(pages.SMALL % 4, 0)
        self.assertTrue(word < set(range(0x596000, 0x597000)))  # .hdstate
        for start, size in ((base.ai_present.STATE, base.ai_present.STATE_SIZE), (base.mission.STATE, base.mission.SIZE),
                            (places.menu.STATE, 4)):
            self.assertFalse(word & set(range(start, start + size)))

    def test_places_on_the_players_page_move_with_the_page(self):
        moved = {0x448DBB: pages.DY, 0x448DC1: pages.DX, 0x448DC6: pages.DX, 0x448019: pages.DX, 0x448226: pages.DX,
                 0x448239: pages.DY, 0x448043: pages.DX, 0x44804A: pages.DX, 0x448059: pages.DY, 0x4480CF: pages.DX,
                 0x4480D6: pages.DX, 0x4480E5: pages.DY}
        for va, distance in moved.items():
            with self.subTest(hex(va)):
                old, new = rows("players-page")[va]
                self.assertEqual(old[:-4], new[:-4])
                self.assertEqual(struct.unpack("<I", new[-4:])[0] - struct.unpack("<I", old[-4:])[0], distance)

    def test_a_target_goes_to_the_middle_of_the_view(self):
        self.assertEqual(views.CENTRE, ((places.W - 64) // 64 // 2, 16 // 2))
        self.assertEqual([new[-1] for _old, new in rows("event-view").values()], [14, 8, 14, 8])
        self.assertEqual({old[-1] for old, _new in rows("event-view").values()}, {3})

    def test_unrecognized_inputs_rejected(self):
        with self.assertRaises(ValueError):
            recipe._install(b"unknown")
        for resolution in ("1920x1080", "1280x720"):
            with self.assertRaises(ValueError):
                recipe.build_candidate(b"unknown", resolution)


@unittest.skipUnless(base.uc, "Unicorn is required for 32-bit instruction execution")
class Steps(base.Emulated):
    REGISTERS = dict(EAX=0x11, EBX=0x22, ECX=0x33, EDX=0x44, ESI=0x55, EDI=0x66, EBP=0x77)

    def machine(self, delta, *names):
        vm = self.memory(delta)
        for va, (_old, new) in rows("page-steps", "last-row-water", *names).items():
            vm.mem_write(va + delta, new)
        return vm

    def word(self, vm, va, value=None):
        if value is not None:
            vm.mem_write(va, dword(value))
        return struct.unpack("<I", vm.mem_read(va, 4))[0]

    def both(self):
        for delta in base.DELTAS:
            with self.subTest(hex(delta)):
                yield delta

    def test_the_picture_of_the_menus_is_remembered(self):
        store = pages.STORE
        for delta in self.both():
            for made in (0, 0x1234):
                vm = self.machine(delta, "menu-after-game")
                vm.mem_write(store + delta, b"\xa3" + dword(pages.PICTURE + delta))  # mov [PICTURE], eax, relocated
                self.word(vm, pages.PICTURE + delta, 0x5678)
                self.word(vm, self.STACK + 0x1000, 0xBEEF)
                self.run_to(vm, store - 5, store + 5, delta, {}, dict(self.REGISTERS, EAX=made), None)
                self.assertEqual(self.word(vm, pages.PICTURE + delta), made or 0x5678)
                self.assertEqual(self.word(vm, pages.SMALL + delta), 0x5678 if made else 0)
                state = self.registers(vm)
                self.assertEqual((state["EAX"], state["EBX"], state["ESP"]), (made, 0xBEEF, self.STACK + 0x1004))

    def leave(self, delta, *, small, width=1920, work=BIG):
        vm = self.machine(delta, "menu-after-game")
        for va, value in ((pages.SMALL, small and small + delta), (pages.PICTURE, BIG + delta), (pages.WORK, work + delta),
                          (BIG + 0xB8, METHODS + delta), (METHODS, METHOD + delta), (DATA + 0x222F1, 7)):
            self.word(vm, va + delta, value)
        vm.mem_write(BIG + delta, struct.pack("<2H", width, 1080))
        look = lambda vm, at: (at, vm.reg_read(x86.UC_X86_REG_EAX) - delta, vm.reg_read(x86.UC_X86_REG_EDX))
        seen = self.run_to(vm, 0x40BA83, 0x40BA89, delta, {METHOD: RET, pages.CLEAR: RET}, dict(self.REGISTERS, EAX=DATA + delta), look)
        self.assertEqual(self.registers(vm), dict(self.REGISTERS, EAX=DATA + delta, EBX=7, ESP=self.STACK + 0x1000))
        return seen, [self.word(vm, va + delta) - delta for va in (pages.PICTURE, pages.WORK)], self.word(vm, pages.SMALL + delta)

    def test_the_menus_get_their_picture_back(self):
        for delta in self.both():
            cleared = (pages.CLEAR, pages.SCREEN)
            seen, now, left = self.leave(delta, small=LITTLE)
            self.assertEqual([row[:2] for row in seen], [(METHOD, BIG), cleared])
            self.assertEqual(seen[0][2], 2)  # delete it, memory included
            self.assertEqual((now, left), ([LITTLE, LITTLE], 0))
            seen, now, left = self.leave(delta, small=LITTLE, work=pages.SCREEN)
            self.assertEqual((now, left), ([LITTLE, pages.SCREEN], 0))
            seen, now, left = self.leave(delta, small=LITTLE, width=640)
            self.assertEqual([row[:2] for row in seen], [cleared])  # not the picture of a map
            self.assertEqual((now, left), ([LITTLE, LITTLE], 0))

    def test_a_game_without_a_menu_before_it_changes_nothing(self):
        for delta in self.both():
            self.assertEqual(self.leave(delta, small=0), ([], [BIG, BIG], 0))

    def test_the_screen_is_cleared_after_it_faded(self):
        for delta in self.both():
            vm = self.machine(delta, "team-picture")
            look = lambda vm, at: (at, vm.reg_read(x86.UC_X86_REG_EAX))
            spoil = bytes.fromhex("31c0 31d2 c3")  # the fade keeps neither EAX nor EDX
            seen = self.run_to(vm, 0x451B12, 0x451B17, delta, {pages.FADE: spoil, pages.CLEAR: RET}, self.REGISTERS, look)
            self.assertEqual(seen, [(pages.FADE, 0x11), (pages.CLEAR, 0x11)])
            self.assertEqual(self.registers(vm)["ESP"], self.STACK + 0x1000)

    def test_a_head_is_drawn_on_the_page_or_on_the_screen(self):
        for delta in self.both():
            for width, dx, dy in ((640, 0, 0), (1920, pages.DX, pages.DY)):
                vm = self.machine(delta, "players-page")
                vm.mem_write(BIG + delta, struct.pack("<2H", width, 480))
                self.word(vm, METHODS + 0x34 + delta, METHOD + delta)
                values = dict(self.REGISTERS, EAX=BIG + delta, EBP=METHODS + delta)
                (state,) = self.run_to(vm, 0x448F19, 0x448F20, delta, {METHOD: RET}, values, lambda vm, at: self.registers(vm))
                self.assertEqual(state, dict(values, EBX=0x22 + dx, ECX=0x33 + dy, ESI=0x56, EDI=0x66 + 53,
                                             ESP=self.STACK + 0x0FFC))

    def test_a_maps_name_is_written_on_the_page(self):
        for delta in self.both():
            vm = self.machine(delta, "players-page")
            vm.mem_write(self.STACK + 0x1000, struct.pack("<4I", 360, 134, 9, 8))
            look = lambda vm, at: struct.unpack("<5I", vm.mem_read(vm.reg_read(x86.UC_X86_REG_ESP), 20))
            (stack,) = self.run_to(vm, 0x4493C3, 0x4493C8, delta, {pages.TEXT: RET}, self.REGISTERS, look)
            self.assertEqual(stack, (0x4493C8 + delta, 360 + pages.DX, 134 + pages.DY, 9, 8))
            self.assertEqual(self.registers(vm), dict(self.REGISTERS, ESP=self.STACK + 0x1000))

    def test_the_pointer_is_lifted_while_the_map_gets_darker(self):
        for delta in self.both():
            for visible in (0, 1):
                vm = self.machine(delta, "window-pointer")
                self.word(vm, pages.VISIBLE + delta, visible)
                values = dict(self.REGISTERS, EAX=BIG + delta, EBP=backdrop.BASE + delta)
                look = lambda vm, at: (at, vm.reg_read(x86.UC_X86_REG_EAX) - delta)
                stubs = {pages.HIDE: RET, backdrop.PUBLISH: RET, pages.SHOW: RET}
                seen = self.run_to(vm, pages.SHADED, pages.SHADED + 5, delta, stubs, values, look)
                wanted = [(pages.HIDE, pages.MOUSE), (backdrop.PUBLISH, BIG), (pages.SHOW, pages.MOUSE)]
                self.assertEqual(seen, wanted if visible else wanted[:2])
                state = self.registers(vm)
                self.assertEqual((state["ESP"], state["EBP"]), (self.STACK + 0x1000, backdrop.BASE + delta))

    def test_the_last_row_counts_up_to_the_end_of_the_map(self):
        for delta in self.both():
            for site in views.LOOPS:
                for scroll, count, wanted in ((0, 100, 17), (82, 100, 99), (83, 100, 100), (84, 100, 100), (0, 12, 12)):
                    vm = self.machine(delta)
                    self.word(vm, DATA + views.ROWS + delta, count)
                    self.word(vm, DATA + views.SCROLL + delta, scroll)
                    values = dict(self.REGISTERS, EAX=DATA + delta)
                    self.run_to(vm, site, site + 9, delta, {}, values, None)
                    self.assertEqual(self.registers(vm), dict(values, EAX=wanted, ESP=self.STACK + 0x1000))


if __name__ == "__main__":
    unittest.main()
