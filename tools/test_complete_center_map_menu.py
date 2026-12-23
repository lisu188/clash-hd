"""Use the top menu and the build menu, open the small windows and play a short film.

The emitted code runs, and beside it the instructions that it replaces. The routines
they call are stubs: the map painter, the frame repair, the caption, the drawing.
"""

from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import test_complete_center_backdrop as fixtures
from src.patcher import battle_hd_complete_map_menu as recipe
from src.patcher import complete_center_ai_present as ai_present
from src.patcher import complete_center_map_menu as menu
from src.patcher import complete_center_mission as mission
from src.patcher import complete_center_window_places as places

keep, click, controls, bg = menu.keep, menu.keep.click, menu.controls, menu.bg
uc, x86, dword, branch = fixtures.uc, fixtures.x86, fixtures.dword, controls._branch
MENU_RENDERER = 0x4617A0  # active while a menu entry does its work
ORDINARY = 0x511D40       # the six everyday action buttons
DELTAS = (0, 0x600000)
REGISTERS = ("EAX", "EBX", "ECX", "EDX", "ESI", "EDI", "EBP")


def groups():
    return dict((*menu.menu_edits(), *places.place_edits()))


class Layout(unittest.TestCase):
    def test_stage_and_edits(self):
        self.assertTrue(recipe.STAGE.endswith("-haze-menu-validation"))
        self.assertLess(len(recipe.STAGE), 512)
        self.assertNotIn(recipe.STAGE, (recipe.parent.STAGE, recipe.parent.parent.STAGE))
        self.assertNotEqual(recipe.parent.CANDIDATE_SHA256, recipe.CANDIDATE_SHA256)
        self.assertEqual(list(groups()), ["map-menu", "menu-caption", "build-menu", "window-places", "film-window"])
        former = set()
        for _, rows in (*click.click_edits(), *keep.return_edits(), *controls.control_edits()):
            for va, old, _new, _ in rows:
                former |= set(range(va, va + len(old)))
        touched = set()
        for rows in groups().values():
            for va, old, new, purpose in rows:
                self.assertTrue(old and purpose)
                self.assertNotEqual(old, new)
                self.assertEqual(len(old), len(new))
                span = set(range(va, va + len(old)))
                self.assertFalse(touched & span)
                self.assertFalse(former & span)  # the way out of a Keep or a castle stays as it is
                touched |= span
                if menu.CODE <= va < menu.LIMIT:
                    self.assertEqual(old, bytes(len(old)))  # new code goes into free room only
                    self.assertLessEqual(va + len(new), menu.LIMIT)

    def test_all_four_choices_are_covered(self):
        rows = {va: (old, new) for va, old, new, _ in groups()["map-menu"]}
        self.assertEqual(set(menu.FILTERS), {"all", "buildings", "units", "none"})
        for site in menu.FILTERS.values():
            self.assertEqual(rows[site], (branch(site, controls.REPAINT), branch(site, menu.CODE)))

    def test_each_build_menu_covers_the_six_cells_of_the_action_bar(self):
        rows = {va: new for va, _old, new, _ in groups()["build-menu"]}
        cells = {(menu.BAR.left + 64 * x, menu.BAR.top + 32 * y) for x in range(3) for y in range(2)}
        self.assertEqual((menu.BAR.left, menu.BAR.top, menu.BAR.right, menu.BAR.bottom), (1696, 1000, 1887, 1063))
        for group in menu.GROUPS:
            with self.subTest(hex(group)):
                self.assertEqual({struct.unpack("<2i", rows[group + menu.RECORD * i]) for i in range(6)}, cells)

    def test_the_note_uses_its_own_word(self):
        word = set(range(menu.STATE, menu.STATE + 4))
        self.assertEqual(menu.STATE % 4, 0)
        self.assertTrue(word < set(range(0x596000, 0x597000)))  # .hdstate
        for start, size in ((ai_present.STATE, ai_present.STATE_SIZE), (mission.STATE, mission.SIZE)):
            self.assertFalse(word & set(range(start, start + size)))

    def test_unrecognized_inputs_rejected(self):
        with self.assertRaises(ValueError):
            recipe._install(b"unknown")
        for resolution in ("1920x1080", "1280x720"):
            with self.assertRaises(ValueError):
                recipe.build_candidate(b"unknown", resolution)


class Emulated(unittest.TestCase):
    STACK = 0x2000000

    def memory(self, delta):
        vm = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        vm.mem_map(bg.BASE + delta, 0x300000)
        vm.mem_map(self.STACK, 0x2000)
        return vm

    def install(self, vm, delta, names):
        for name in names:
            for va, old, new, _ in groups()[name]:
                self.assertEqual(bytes(vm.mem_read(va + delta, len(old))), old)
                vm.mem_write(va + delta, new)

    def registers(self, vm, values=None):
        for name, value in (values or {}).items():
            vm.reg_write(getattr(x86, "UC_X86_REG_" + name), value)
        return {name: vm.reg_read(getattr(x86, "UC_X86_REG_" + name)) for name in (*REGISTERS, "ESP")}

    def run_to(self, vm, start, end, delta, stubs, registers, look):
        """Run `start`..`end`; return what `look` sees at the entry of every stub."""
        self.registers(vm, dict(registers, ESP=self.STACK + 0x1000))
        seen = []
        for va, code in stubs.items():
            vm.mem_write(va + delta, code)
            vm.hook_add(uc.UC_HOOK_CODE, lambda vm, at, _size, _: seen.append(look(vm, at - delta)),
                        begin=va + delta, end=va + delta)
        vm.emu_start(start + delta, end + delta, timeout=5_000_000)
        self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), end + delta)
        return seen


@unittest.skipUnless(uc, "Unicorn is required for 32-bit instruction execution")
class TopMenu(Emulated):
    def machine(self, delta, repaired):
        vm = self.memory(delta)
        for va, _old, new, _ in (*dict(click.click_edits())["map-return-row"], *dict(keep.return_edits())["keep-return"]):
            vm.mem_write(va + delta, new)
        for site in menu.FILTERS.values():
            vm.mem_write(site + delta, branch(site, controls.REPAINT))
        vm.mem_write(bg.MENU_RETURN + delta, branch(bg.MENU_RETURN, menu.RETURN))
        if repaired:
            self.install(vm, delta, ("map-menu", "menu-caption"))
        return vm

    def run_call(self, vm, site, delta, stubs, registers):
        """Run the five-byte call at `site`; return every (stub, active renderer, EAX) on the way."""
        def look(vm, at):
            active, = struct.unpack("<I", vm.mem_read(bg.RENDERER + delta, 4))
            return at, active - delta, vm.reg_read(x86.UC_X86_REG_EAX)

        seen = self.run_to(vm, site, site + 5, delta, stubs, registers, look)
        self.assertEqual(vm.reg_read(x86.UC_X86_REG_ESP), self.STACK + 0x1000)
        return seen

    def choose(self, site, delta, *, repaired=True):
        vm = self.machine(delta, repaired)
        vm.mem_write(bg.RENDERER + delta, dword(MENU_RENDERER + delta))
        # What the menu entry and the menu around it still need. ECX is the previous renderer.
        kept = dict(EBX=1, ESI=2, EDI=3, EBP=4, EDX=5, ECX=bg.MAP_OWNER + delta)
        painter = b"\x31\xc0\xc3"  # XOR EAX, EAX; RET: the painter itself keeps the others
        seen = self.run_call(vm, site, delta, {controls.REPAINT: painter}, dict(kept, EAX=1))
        self.assertEqual({name: vm.reg_read(getattr(x86, "UC_X86_REG_" + name)) for name in kept}, kept)
        self.assertEqual(vm.mem_read(bg.RENDERER + delta, 4), dword(MENU_RENDERER + delta))
        return seen

    def test_the_former_entries_painted_the_map_as_the_menu(self):
        for name, site in menu.FILTERS.items():
            with self.subTest(name):
                self.assertEqual(self.choose(site, 0, repaired=False), [(controls.REPAINT, MENU_RENDERER, 1)])

    def test_every_entry_repaints_once_as_the_map_and_keeps_the_menu_state(self):
        for name, site in menu.FILTERS.items():
            for delta in DELTAS:
                with self.subTest(name, delta=hex(delta)):
                    self.assertEqual(self.choose(site, delta), [(controls.REPAINT, bg.MAP_OWNER, 1)])

    def close(self, delta, *, repair=1, caption=0x1234, repaired=True):
        """Return the routines called behind a window: the frame repair and the caption routine."""
        vm = self.machine(delta, repaired)
        vm.mem_write(bg.RENDERER + delta, dword(bg.MAP_OWNER + delta))
        vm.mem_write(menu.CAPTION + delta, dword(caption))
        spoil = b"".join(op + dword(9) for op in (b"\xb9", b"\xba", b"\xbb", b"\xbe", b"\xbf"))
        seen = self.run_call(vm, bg.MENU_RETURN, delta, {
            menu.RETURN: spoil + b"\xb8" + dword(repair) + b"\xc3",
            controls.CONTINUE: b"\xc3",
        }, dict(EAX=7, EBP=4))
        self.assertEqual(vm.reg_read(x86.UC_X86_REG_EBP), 4)
        self.assertEqual({active for _, active, _ in seen}, {bg.MAP_OWNER})
        return [address for address, _, _ in seen]

    def test_the_former_way_out_left_the_caption_box_alone(self):
        self.assertEqual(self.close(0, repaired=False), [menu.RETURN])

    def test_the_caption_box_is_written_once_after_the_frame_repair(self):
        for delta in DELTAS:
            with self.subTest(delta=hex(delta)):
                self.assertEqual(self.close(delta), [menu.RETURN, controls.CONTINUE])

    def test_no_caption_without_a_complete_map_or_without_a_box(self):
        for delta in DELTAS:
            for case in (dict(repair=0), dict(caption=0), dict(repair=0, caption=0)):
                with self.subTest(delta=hex(delta), **case):
                    self.assertEqual(self.close(delta, **case), [menu.RETURN])


@unittest.skipUnless(uc, "Unicorn is required for 32-bit instruction execution")
class BuildMenu(Emulated):
    KEPT = dict(EBX=1, ESI=2, EDI=3, EBP=4)
    DRAWN = Emulated.STACK + 0x1800         # The stub leaves the group and the number of calls here.

    def machine(self, delta, repaired=True):
        vm = self.memory(delta)
        for va, old, _new, _ in groups()["build-menu"]:
            vm.mem_write(va + delta, old)
        vm.mem_write(menu.DRAW_GROUP + delta, b"\xa3" + dword(self.DRAWN) + b"\xff\x05" + dword(self.DRAWN + 4) + b"\xc3")
        if repaired:
            self.install(vm, delta, ("build-menu",))
        return vm

    def draw(self, vm, site, group, delta):
        """Run the call at `site` with `group` in EAX; return the one group that is drawn."""
        vm.mem_write(self.DRAWN, bytes(8))
        self.run_to(vm, site, site + 5, delta, {}, dict(self.KEPT, EAX=group + delta), None)
        state = self.registers(vm)
        self.assertEqual({name: state[name] for name in self.KEPT}, self.KEPT)
        self.assertEqual(state["ESP"], self.STACK + 0x1000)
        drawn, calls = struct.unpack("<2I", vm.mem_read(self.DRAWN, 8))
        self.assertEqual(calls, 1)
        return drawn - delta

    def repaint(self, vm, delta, overlay=0):
        vm.mem_write(menu.OVERLAY + delta, dword(overlay and overlay + delta))
        return self.draw(vm, menu.PAINTER, ORDINARY, delta)

    def test_a_repaint_keeps_the_open_menu(self):
        for delta in DELTAS:
            with self.subTest(delta=hex(delta)):
                vm = self.machine(delta)
                self.assertEqual(self.repaint(vm, delta), ORDINARY)
                self.assertEqual(self.draw(vm, menu.OPENED, menu.BUILD, delta), menu.BUILD)
                self.assertEqual(self.repaint(vm, delta), menu.BUILD)
                for group, overlay in menu.MODES.items():
                    self.assertEqual(self.repaint(vm, delta, overlay), group)
                self.assertEqual(self.repaint(vm, delta, 0x418700), menu.BUILD)  # an overlay of another kind
                self.assertEqual(self.draw(vm, menu.CLOSED, ORDINARY, delta), ORDINARY)
                self.assertEqual(self.repaint(vm, delta), ORDINARY)

    def test_an_overlay_alone_does_not_open_the_menu(self):
        vm = self.machine(0)
        for overlay in menu.MODES.values():
            self.assertEqual(self.repaint(vm, 0, overlay), ORDINARY)

    def test_the_former_painter_covered_the_menu(self):
        vm = self.machine(0, repaired=False)
        self.assertEqual(self.draw(vm, menu.OPENED, menu.BUILD, 0), menu.BUILD)
        self.assertEqual(self.repaint(vm, 0), ORDINARY)


@unittest.skipUnless(uc, "Unicorn is required for 32-bit instruction execution")
class SmallWindows(Emulated):
    SPRITE = 0x4E0000                       # A stub that the drawing calls reach through a table.
    TABLE = 0x510000
    VALUES = dict(EAX=0x11, EBX=0x22, ECX=80, EDX=0x44, ESI=0x55, EDI=0x66, EBP=0x77)

    def reach(self, va, old, new, delta, repaired):
        """Run one replaced call; return the registers and the stack that its routine receives."""
        vm = self.memory(delta)
        for name in ("window-places",):
            for at, before, after, _ in groups()[name]:
                if at >= places.CODE and at < places.LIMIT:
                    vm.mem_write(at + delta, after)
        vm.mem_write(va + delta, new if repaired else old)
        vm.mem_write(self.STACK + 0x1000, b"".join(dword(1000 + i) for i in range(20)))
        values = dict(self.VALUES)
        targets = {places.COPY, places.KEEP_COPY, places.TEXT, places.ALLOCATE, places.PLAY, places.NEW}
        for register, opcode in (("EBP", b"\xff\x55\x34"), ("ESI", b"\xff\x56\x34")):
            if old.endswith(opcode):
                values[register] = self.TABLE + delta
                vm.mem_write(self.TABLE + 0x34 + delta, dword(self.SPRITE + delta))
                targets = {self.SPRITE}

        def look(vm, at):
            esp = vm.reg_read(x86.UC_X86_REG_ESP)
            return at, self.registers(vm), struct.unpack("<20I", vm.mem_read(esp, 80))

        seen = self.run_to(vm, va, va + len(old), delta, dict.fromkeys(targets, b"\xc3"), values, look)
        self.assertEqual(vm.reg_read(x86.UC_X86_REG_ESP), self.STACK + 0x1000)
        self.assertEqual(len(seen), 1)
        target, state, stack = seen[0]
        self.assertLess(stack[0] - delta - va, len(old) + 1)      # Its return address lies in the window.
        return target, state, stack[1:]

    def calls(self):
        steps = {code: name for name, code in places.STEP.items()}
        for name in ("window-places", "film-window"):
            for va, old, new, _ in groups()[name]:
                target = va + 5 + struct.unpack_from("<i", new, 1)[0] if new[:1] == b"\xe8" else None
                if target in steps:
                    yield steps[target], va, old, new

    def test_every_step_changes_its_argument_and_nothing_else(self):
        x, y = places.DX, places.DY
        # Step: changed registers, changed words above the return address.
        expected = {
            "save": (dict(EBX=x), {}),
            "restore": ({}, {2: x}),
            "text": ({}, {0: 1000 + x}),
            "harbour": ({}, {9: 100 + y}),
            "keep": ({}, {2: 200 + x, 3: 100 + y}),
            "film": (dict(EBX=100 + x), {}),
            "film-restore": ({}, {2: 80 + x, 3: 80 + y}),
            "film-header": (dict(EAX=0x11 + 1024), {}),
            "left-ebp": (dict(EBX=x), {}), "left-esi": (dict(EBX=x), {}),
        }
        seen = set()
        for step, va, old, new in self.calls():
            for delta in DELTAS:
                with self.subTest(step, site=hex(va), delta=hex(delta)):
                    before = self.reach(va, old, new, delta, False)
                    after = self.reach(va, old, new, delta, True)
                    self.assertEqual(before[0], after[0])         # The same routine in the end.
                    if step in expected:
                        registers, words = expected[step]
                        self.assertEqual(after[1], dict(before[1], **registers))
                        self.assertEqual(after[2], tuple(words.get(i, v) for i, v in enumerate(before[2])))
                    elif step.startswith("right-"):               # The right half follows the left one.
                        self.assertEqual(after[1], dict(before[1], EBX=before[1]["EBX"] + x))
                        self.assertEqual(after[2], before[2])
                    else:                                         # The height is set before this call.
                        self.assertEqual(step, "film-frame")
                        self.assertEqual((before[1]["EBX"], after[1]["EBX"]), (80, 80 + x))
                        self.assertEqual(after[1], dict(before[1], EBX=80 + x))
                    seen.add(step)
        self.assertEqual(seen, set(places.STEP))

    def test_the_film_saves_the_screen_below_its_frame(self):
        """The block pushes the lower right corner, then sets the upper left one."""
        va, old, new, _ = next(row for row in groups()["film-window"] if row[0] == 0x462260)
        width, height, result = 296, 168, {}
        for repaired in (False, True):
            vm = self.memory(0)
            vm.mem_write(va, new if repaired else old)
            vm.mem_write(self.STACK + 0x1000 - 4 + 0x94, dword(width))
            self.registers(vm, dict(EAX=0x1234, EDX=height, ESP=self.STACK + 0x1000))
            vm.emu_start(va, va + len(old), timeout=5_000_000)
            state = self.registers(vm)
            self.assertEqual((state["EAX"], state["EDX"], state["ESP"]), (0, 0x1234, self.STACK + 0x1000 - 8))
            right, bottom = struct.unpack("<2I", vm.mem_read(state["ESP"], 8))
            result[repaired] = state["EBX"], state["ECX"], right, bottom
        self.assertEqual(result[False], (80, 80, 80 + width - 1, 80 + height - 1))
        left, top, right, bottom = result[False]
        self.assertEqual(result[True], (left + places.DX, top + places.DY, right + places.DX, bottom + places.DY))

    def test_numbers_move_by_the_same_distance(self):
        x, y = places.DX, places.DY
        self.assertEqual((x, y), (640, 300))
        allowed = {x, -x, y, places.W - 640, places.H - 480, places.W * places.H - 640 * 480}
        for name in ("window-places", "film-window"):
            for va, old, new, _ in groups()[name]:
                if len(old) in (5, 6) and old[:-4] == new[:-4] and old[0] != 0xE8:
                    with self.subTest(hex(va)):
                        a, b = (struct.unpack("<i", part[-4:])[0] for part in (old, new))
                        self.assertIn(b - a, allowed)

    def test_the_windows_lie_in_the_middle_picture(self):
        middle = places.DX, places.DY, places.DX + 640, places.DY + 480
        sizes = ((places.KEEP, (260, 252)), (places.HARBOUR, (247, 134)), (places.FILM_FRAME, (296, 168)), (places.FILM, (256, 128)))
        for (left, top), (width, height) in sizes:
            self.assertTrue(middle[0] <= left and middle[1] <= top)
            self.assertTrue(left + width <= middle[2] and top + height <= middle[3])
        for x, y in places.KEEP_BUTTONS.values():
            self.assertTrue(200 <= x < 460 and 100 <= y < 352)


if __name__ == "__main__":
    unittest.main()
