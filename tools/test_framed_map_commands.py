"""Run the resolution-dependent map commands against synthetic 32-bit memory."""
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).parent)]
from src.patcher import framed_map_commands as commands
from src.patcher.framed_viewport import FramedViewport
import test_complete_center_map_menu as fixtures
import test_complete_center_group_preview as previews

menu = commands.menu
CODE, STATE, PAINTER = 0x66CC00, 0x66EB10, 0x563A61
SIZES = ((802, 602), (900, 1182), (1918, 1078), (1920, 1920), (3840, 600), (3840, 2160))


def layout(size):
    return commands.emit(CODE, FramedViewport(*size), STATE, PAINTER, 0x597BD9)


class Commands(unittest.TestCase):
    def test_sites_and_extents(self):
        for size in SIZES:
            w, h = size
            code, hooks, edits = layout(size)
            self.assertEqual((len(hooks), len(edits)), (22, 42))
            end = 0
            for site, old, target, reason in sorted(hooks + edits):
                self.assertGreaterEqual(site, end)
                end = site + len(old)
                self.assertTrue(reason)
                if isinstance(target, int):
                    self.assertGreaterEqual(len(old), 5)
                    self.assertTrue(CODE <= target < CODE + len(code))
                else:
                    self.assertEqual(len(old), len(target))
                    self.assertNotEqual(old, target)
            values = {site: new for site, _, new, _ in edits}
            for start in (0x511BC0, 0x51438C, 0x5146C0):
                cells = (0, 2, 3, 4, 5, 1) if start == 0x5146C0 else range(6)
                for i, index in enumerate(cells):
                    point = (w - 224 + (index % 3) * 64, h - 80 + (index // 3) * 32)
                    self.assertEqual(struct.unpack("<ii", values[start + i * 53]), point)
            for site, extent in ((0x420316, w), (0x42033D, h)):
                self.assertEqual(values[site], struct.pack("<BI", 0xB8, extent))

    def test_reject_unknown_painter(self):
        with patch.object(commands.maps.entry, "_read", return_value=bytes(15)):
            with self.assertRaisesRegex(ValueError, "action bar painter"):
                commands.painter_site(b"", PAINTER - 0x65)

    def test_bind_the_actual_emitters(self):
        sources = commands.sources()
        self.assertIn(commands.SOURCE, sources)
        self.assertEqual(len(sources), 7)
        with patch.object(commands, "PINS", ((menu, "0" * 64),)):
            with self.assertRaises(ValueError):
                commands.sources()


@unittest.skipUnless(fixtures.uc, "Unicorn is required for 32-bit instruction execution")
class Execution(fixtures.Emulated):
    SP = fixtures.Emulated.STACK + 0x1000

    def machine(self, size, delta):
        vm = self.memory(delta)
        code, hooks, edits = layout(size)
        vm.mem_write(CODE + delta, code)
        for site, old, target, _ in hooks:
            call = menu._branch(site, target, 0xE9 if site == 0x42355A else 0xE8)
            call += b"\x90" * (len(old) - 5)
            vm.mem_write(site + delta, call)
        for site, _, data, _ in edits:
            vm.mem_write(site + delta, data)
        return vm

    def run_site(self, vm, site, stop, delta, **values):
        flags = 0x646 if delta else 0x246
        regs = dict(EAX=7, EBX=8, ECX=9, EDX=10, ESI=11, EDI=12, EBP=13, ESP=self.SP)
        regs.update(values)
        vm.reg_write(fixtures.x86.UC_X86_REG_EFLAGS, flags)
        self.registers(vm, regs)
        vm.emu_start(site + delta, stop + delta, count=150)
        self.assertEqual(vm.reg_read(fixtures.x86.UC_X86_REG_EIP), stop + delta)
        self.assertEqual(vm.reg_read(fixtures.x86.UC_X86_REG_EFLAGS), flags)
        return regs, self.registers(vm)

    def test_variable_dialog_heights_keep_native_stack_layout(self):
        for size in SIZES:
            for delta in fixtures.DELTAS:
                vm = self.machine(size, delta)
                for site, offset in ((0x446A53, 0xA8), (0x447054, 0xB0), (0x44741F, None)):
                    for height in (73, 84, 341, 480):
                        desired = bytearray(range(256))
                        vm.mem_write(self.SP, bytes(desired))
                        before, after = self.run_site(vm, site, site + 5, delta, EAX=height)
                        top = (size[1] - height) // 2
                        if offset:
                            struct.pack_into("<I", desired, offset, top)
                        else:
                            before["EDI"] = top
                        self.assertEqual(vm.mem_read(self.SP, 256), desired)
                        self.assertEqual(after, dict(before, EAX=188))

    def pointer(self, vm, delta, x, y, shift):
        vm.mem_write(0x544CFC + delta, struct.pack("<ii", x << shift, y << shift))
        vm.mem_write(0x54512C + delta, bytes([shift]))

    @staticmethod
    def where(size, x, y, w, h):
        width, height = size
        if not (0 <= x < width and 0 <= y < height) or w > width - 64 or h > height - 96:
            return (width - w) // 2, (height - h) // 2

        def place(mouse, gap, last, extent):
            near = mouse + gap
            if near + extent > last:
                near = mouse - gap - extent
            return max(gap, min(near, last - extent))

        return place(x, 32, width - 32, w), place(y, 16, height - 80, h)

    def test_unit_and_wall_help_flip_each_axis_without_moving_the_caller(self):
        for size in SIZES:
            width, height = size
            for delta in fixtures.DELTAS:
                vm = self.machine(size, delta)
                for site in (0x408D40, 0x42391E, 0x441066, 0x44133E, 0x42CC12, 0x42CDBB, 0x42CD1F):
                    handler, w, h = (0x431940, 188, 75) if site == 0x42CD1F else (0x41A690, 201, 116)
                    for x, y, shift in ((0, 0, 1), (width//2, height//2, 0), (width-1, 0, 2),
                                        (0, height-1, 2), (width-1, height-1, 1), (-1, 47, 2),
                                        (width-64-w, height-96-h, 0), (width-63-w, height-95-h, 2)):
                        self.pointer(vm, delta, x, y, shift)
                        vm.mem_write(self.SP, b"argument")
                        before, after = self.run_site(vm, site, handler, delta)
                        left, top = self.where(size, x, y, w, h)
                        self.assertEqual(after, dict(before, EAX=left, EDX=top, ESP=self.SP - 4))
                        self.assertEqual(vm.mem_read(self.SP - 4, 12),
                                         fixtures.dword(site + delta + 5) + b"argument")

    def test_building_background_and_drawing_use_the_same_locals(self):
        table, sprite = self.SP + 128, self.SP + 160
        for size in SIZES:
            width, height = size
            for delta in fixtures.DELTAS:
                vm = self.machine(size, delta)
                for w, h in ((248, 135), (width, height), (width + 1, 10), (247, 0), (None, 42)):
                    for x, y in ((width//2, 40), (width - 1, height - 1), (1, height - 1)):
                        self.pointer(vm, delta, x, y, 2)
                        frame = bytearray(range(80))
                        struct.pack_into("<I", frame, 12, table)
                        vm.mem_write(self.SP, bytes(frame))
                        vm.mem_write(table, fixtures.dword(sprite if w else 0))
                        vm.mem_write(sprite, struct.pack("<HH", w or 0, h))
                        before, after = self.run_site(vm, 0x41FE39, 0x41FE41, delta, ECX=100)
                        self.assertEqual(before, after)
                        valid = w and h and w <= width and h <= height
                        left, top = self.where(size, x, y, w, h) if valid else (100, 100)
                        struct.pack_into("<I", frame, 16, left)
                        struct.pack_into("<I", frame, 32, top)
                        self.assertEqual(vm.mem_read(self.SP, 80), frame)

    def test_map_filters_keep_the_menu_owner_and_restore_ecx(self):
        for delta in fixtures.DELTAS:
            for site in menu.FILTERS.values():
                vm = self.machine(SIZES[1], delta)
                vm.mem_write(menu.bg.RENDERER + delta, fixtures.dword(fixtures.MENU_RENDERER + delta))
                previous = menu.bg.MAP_OWNER + delta
                seen = fixtures.TopMenu.run_call(self, vm, site, delta,
                                                 {menu.controls.REPAINT: b"\x31\xc0\xc3"},
                                                 dict(EAX=1, ECX=previous))
                self.assertEqual(seen, [(menu.controls.REPAINT, menu.bg.MAP_OWNER, 1)])
                self.assertEqual(self.registers(vm)["ECX"], previous)
                self.assertEqual(vm.mem_read(menu.bg.RENDERER + delta, 4),
                                 fixtures.dword(fixtures.MENU_RENDERER + delta))

    def test_map_entry_restores_only_the_matching_caption_before_the_panel(self):
        for size in ((802, 602), (2560, 1440), (3440, 1440), (3840, 2160)):
            w, h = size
            left = (w - 640) // 2 + 160
            box = (left, h - 14, left + 313, h - 1)
            for delta in fixtures.DELTAS:
                vm = self.machine(size, delta)
                buffer = 0x5D2000 + delta
                # The caption call may change registers and flags. The game
                # must still enter its original panel with the caller's state.
                vm.mem_write(0x422AC0 + delta, b"\x31\xc0\x31\xdb\x31\xff\xc3")
                vm.mem_write(0x40A400 + delta, b"\xc3")
                calls = []
                for address in (0x422AC0, 0x40A400):
                    vm.hook_add(fixtures.uc.UC_HOOK_CODE,
                                lambda _, pc, *args: calls.append(pc - delta),
                                begin=address + delta, end=address + delta)
                slots = {0x5202E4: 1, 0x51D4C0: w | h << 16, 0x51D578: 1,
                         0x526EF4: buffer, 0x5D2000: 314 | 14 << 16,
                         0x5D2004: 1, 0x5D20B8: 1}
                slots.update({0x526EF8 + 4*i: value for i, value in enumerate(box)})
                invalid = [(address, 0) for address in slots]
                invalid.extend([(0x51D4C0, w | (h - 2) << 16),
                                (0x5D2000, 313 | 14 << 16), (0x5D2000, 314 | 13 << 16)])
                for bad, value in [(None, None), *invalid]:
                    with self.subTest(size=size, delta=delta, bad=bad, value=value):
                        calls.clear()
                        for address, expected in slots.items():
                            vm.mem_write(address + delta, fixtures.dword(value if address == bad else expected))
                        vm.mem_write(self.SP, b"sentinel")
                        before, after = self.run_site(vm, 0x40B7AE, 0x40B7B3, delta)
                        self.assertEqual(before, after)
                        self.assertEqual(vm.mem_read(self.SP, 8), b"sentinel")
                        self.assertEqual(calls, [0x40A400] if bad else [0x422AC0, 0x40A400])

    def test_full_repaint_tracks_the_active_command_group(self):
        fixture = fixtures.BuildMenu()
        for delta in fixtures.DELTAS:
            vm = self.machine(SIZES[-1], delta)
            log = fixtures.dword(fixture.DRAWN)
            count = fixtures.dword(fixture.DRAWN + 4)
            vm.mem_write(menu.DRAW_GROUP + delta, b"\xa3" + log + b"\xff\x05" + count + b"\xc3")
            vm.mem_write(STATE + delta - 4, b"ABCD" + bytes(4) + b"EFGH")
            self.assertEqual(fixture.draw(vm, PAINTER, fixtures.ORDINARY, delta), fixtures.ORDINARY)
            self.assertEqual(fixture.draw(vm, menu.OPENED, menu.BUILD, delta), menu.BUILD)
            for overlay, expected in ((0, menu.BUILD), (0x425120, menu.ROAD), (0x429EC0, menu.TRAP)):
                vm.mem_write(menu.OVERLAY + delta, fixtures.dword(overlay and overlay + delta))
                self.assertEqual(fixture.draw(vm, PAINTER, fixtures.ORDINARY, delta), expected)
            self.assertEqual(fixture.draw(vm, menu.CLOSED, fixtures.ORDINARY, delta), fixtures.ORDINARY)
            self.assertEqual(fixture.draw(vm, PAINTER, fixtures.ORDINARY, delta), fixtures.ORDINARY)
            self.assertEqual(vm.mem_read(STATE + delta - 4, 12), b"ABCD" + bytes(4) + b"EFGH")


@unittest.skipUnless(fixtures.uc, "Unicorn is required for 32-bit instruction execution")
class GroupPreview(unittest.TestCase):
    def machine(self, size, delta, selected, count, mouse):
        cases = previews.PreviewCPU()
        cases.machine(delta, count=count, mouse=mouse, shift=2)
        vm = cases.cpu
        vm.mem_map(0x660000 + delta, 0x10000)
        code, hooks, edits = commands.emit(CODE, FramedViewport(*size), STATE, PAINTER, selected)
        vm.mem_write(CODE + delta, code)
        for site, old, target, _ in hooks:
            call = menu._branch(site, target, 0xE9 if site == 0x42355A else 0xE8)
            vm.mem_write(site + delta, call + b"\x90" * (len(old) - 5))
        for site, _, data, _ in edits:
            vm.mem_write(site + delta, data)
        cases.write(0x51D4C0, size[0] | size[1] << 16)
        vm.mem_write(cases.SURFACE, struct.pack("<HH", *size))
        return cases

    def test_only_inspection_borrows_the_legacy_portrait_strip(self):
        for delta, selected in ((0, 0x597BD9), (0x100000, 0x598BD9)):
            cases = self.machine((3840, 2160), delta, selected, 5, (1200, 834))
            for caller in (0x4237D2, 0x42382B, 0x4087CD, 0):
                cases.cpu.mem_write(cases.STACK + 0x4C, fixtures.dword(caller + delta))
                cases.run_to(0x42355A, selected + (24 if caller == 0x4237D2 else 0))
            cases.run_to(0x423847, 0x423851)
            self.assertEqual(cases.calls, [])

    def test_inspection_follows_mouse_in_both_image_layouts(self):
        for size in SIZES:
            w, h = size
            for delta, selected in ((0, 0x597BD9), (0x100000, 0x598BD9)):
                for count, mouse in ((2, (0, 0)), (5, (w // 2, h // 2)), (10, (w-1, h-1))):
                    cases = self.machine(size, delta, selected, count, mouse)
                    cases.run_to(0x4237D9, 0x4237DE)
                    body = count * 38 + 4
                    x, y = Execution.where(size, *mouse, body + 3, 66)
                    self.assertEqual(cases.moves, [(29, 400, 28 + body, 465, x, y),
                                                   (413, 400, 415, 465, x + body, y)])
                    self.assertEqual(cases.calls, [0x422B80, 0x460F90, 0x4024E0, 0x4024E0, 0x460EA0])
                    self.assertEqual(cases.cpu.mem_read(0x511B58 + delta, 4), fixtures.dword(23))

    def test_mismatched_map_or_display_never_copies(self):
        for surface in (False, True):
            cases = self.machine((1366, 768), 0, 0x597BD9, 5, (704, 366))
            cases.write(cases.SURFACE if surface else 0x51D4C0, 1920 | 1080 << 16)
            cases.run_to(0x4237D9, 0x4237DE)
            self.assertEqual(cases.calls, [])


if __name__ == "__main__":
    unittest.main()
