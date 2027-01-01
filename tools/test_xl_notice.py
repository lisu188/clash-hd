"""Menu notice CPU checks; optional original code uses modeled render calls."""
from __future__ import annotations

import argparse
from importlib.util import find_spec
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.world200 import xl_notice as ui
from src.world200.patch_plan import PatchPlan
from tools.test_world200_native_start import RecordingPlan, word, GAME, LABEL
from tools.test_xl_files import Cpu, DELTAS

PARENT = None
BACKING, VTABLE, FREE = 0x31000000, 0x31010000, 0x31011000


class NoticePlan(RecordingPlan):
    def __init__(self):
        super().__init__(None)
        self.preimage = {va: bytes.fromhex(value) for va, value in ui.SITES.items()}

    def read(self, va, count):
        return self.preimage[va][:count]


class Source(unittest.TestCase):
    def test_authenticates_all_hooks_before_registering_anything(self):
        for site in ui.SITES:
            p = NoticePlan()
            p.preimage[site] = b"\xcc" + p.preimage[site][1:]
            with self.assertRaisesRegex(ValueError, "notice old bytes"):
                ui.install(p)
            self.assertFalse(p.symbols)
        self.assertTrue(640 <= ui.LEFT < ui.LEFT + ui.WIDTH <= 1280)
        self.assertTrue(300 <= ui.TOP < ui.TOP + ui.HEIGHT <= 780)


@unittest.skipUnless(find_spec("unicorn"), "requires unicorn")
class Palette(unittest.TestCase):
    def test_nearest_color_uses_all_three_channels_and_lowest_tie(self):
        p = NoticePlan()
        ui.install(p)
        for delta in DELTAS:
            m = Cpu(p, delta)
            palette = bytes(c for i in range(256) for c in ((i * 43) % 256, (i * 17) % 256, i))
            m.write(ui.PALETTE + delta, palette)
            for gray in (0, 32, 127, 205, 240, 255):
                expected = min(range(256), key=lambda i: sum((v - gray) ** 2 for v in palette[i * 3:i * 3 + 3]))
                self.assertEqual(m.call("notice_gray", gray), expected)
            m.write(ui.PALETTE + delta, bytes(768))
            self.assertEqual(m.call("notice_gray", 205), 0)

    def test_wrong_primary_geometry_never_enters_a_notice(self):
        p = NoticePlan()
        ui.install(p)
        for delta in DELTAS:
            m = Cpu(p, delta)
            for dimensions, depth in ((640 | 480 << 16, 8), (1920 | 1080 << 16, 16)):
                m.write(ui.PRIMARY + delta, word(dimensions) + word(0))
                m.write(ui.PRIMARY + 0xD4 + delta, word(depth))
                m.write(ui.ACTIVE_FONT + delta, word(21))
                self.assertEqual(m.call("menu_message", LABEL), LABEL)
                self.assertEqual(m.dword(ui.ACTIVE_FONT + delta), 21)
                self.assertEqual(m.dword(m.sym["xl_notice_active"]), 0)


class NoticeCpu(Cpu):
    def __init__(self, plan, delta, image):
        import unicorn
        super().__init__(plan, delta, image)
        self.cpu.mem_map(BACKING, 0x20000)
        self.write(BACKING + 0xB8, word(VTABLE))
        self.write(VTABLE, word(FREE))
        # A DirectDraw primary has no linear pixel pointer at +4.
        self.write(ui.PRIMARY + delta, word(1920 | 1080 << 16) + word(0))
        self.write(ui.PRIMARY + 0xD4 + delta, word(8))
        self.write(ui.PALETTE + delta, bytes(c for i in range(256) for c in (i, i, i)))
        self.write(ui.ACTIVE_FONT + delta, word(21))
        self.write(ui.TEXT_CURSOR + delta, word(7))
        self.write(ui.DEVICE + delta, word(0x1234))
        self.original = bytes(range(256)) * (1920 * 1080 // 256)
        self.write(GAME, self.original)
        self.write(LABEL, b"Cannot load this game.\nChoose another save.\0")
        self.copies, self.drawn, self.events = [], [], []
        self.remaps = []
        self.frame = None
        self.parchment = False
        for address in (ui.ALLOCATE, ui.SURFACE, ui.FONT, ui.REMAP, ui.TEXT,
                        0x419120, 0x404A40, 0x460D80, 0x405920, 0x4024E0,
                        0x460EA0, 0x460F90, 0x4609D0, 0x4608F0, 0x460900,
                        0x5ACC00, 0x5ACC7A, 0x405A90):
            self.cpu.hook_add(unicorn.UC_HOOK_CODE, self.callback, begin=address + delta,
                              end=address + delta)
        self.cpu.hook_add(unicorn.UC_HOOK_CODE, self.callback, begin=FREE, end=FREE)

    def callback(self, cpu, ip, length, user):
        va, ax = ip - self.delta, self.reg("ax")
        def arg(n):
            return self.dword(self.reg("sp") + 4 * (n + 1))

        result, pop = 0, 0
        if va == ui.ALLOCATE:
            assert ax == 188
            result = BACKING
            self.events.append("allocate")
        elif va == ui.SURFACE:
            assert ax == BACKING
            assert (self.reg("dx"), self.reg("bx")) == (ui.WIDTH, ui.HEIGHT)
            result = BACKING
        elif va == ui.REMAP:
            self.remaps.append((ax, self.reg("dx")))
        elif va == ui.FONT:
            self.write(ui.ACTIVE_FONT + self.delta, word(ax))
        elif va == ui.TEXT:
            assert self.dword(ui.ACTIVE_FONT + self.delta) == 18
            assert self.dword(ui.DEVICE + self.delta) == ui.PRIMARY + self.delta
            assert self.dword(ui.TEXT_CURSOR + self.delta) == 0xFFFFFFFF
            self.drawn.append((self.reg("ax"), self.reg("dx"), self.reg("bx"),
                               self.reg("cx"), self.string(arg(0))))
            # Model a glyph pixel; the following restore must remove it too.
            self.write(GAME + self.reg("bx") * 1920 + self.reg("ax"), b"\x00")
            pop = 4
        elif va == 0x4024E0:
            x, y = self.reg("bx"), self.reg("cx")
            right, bottom, dest_x, dest_y = (arg(i) for i in range(4))
            w, h = right - x + 1, bottom - y + 1
            self.copies.append((ax, self.reg("dx"), x, y, right, bottom, dest_x, dest_y))
            if ax == 0:
                assert self.reg("dx") == BACKING and (dest_x, dest_y) == (0, 0)
                for row in range(h):
                    self.write(BACKING + 0x1000 + row * w, self.read(GAME + (y + row) * 1920 + x, w))
                self.events.append("save")
            elif ax == self.sym["xl_notice_surface"]:
                assert self.reg("dx") == 0
                assert self.dword(ax) == ui.WIDTH | ui.HEIGHT << 16
                assert self.dword(ax + 0xB8) == ui.MEMORY_VTABLE + self.delta
                assert self.dword(ax + 4) == self.sym["xl_notice_pixels"]
                for row in range(h):
                    self.write(GAME + (dest_y + row) * 1920 + dest_x,
                               self.read(self.dword(ax + 4) + (y + row) * ui.WIDTH + x, w))
                self.events.append("panel")
            else:
                assert ax == BACKING and self.reg("dx") == 0
                for row in range(h):
                    self.write(GAME + (dest_y + row) * 1920 + dest_x,
                               self.read(BACKING + 0x1000 + row * w, w))
                self.events.append("restore")
            pop = 16
        elif va == 0x4609D0:
            if self.frame is None:
                self.frame = self.read(GAME, len(self.original))
                self.events.append("wait")
        elif va == 0x4608F0:
            result = 1  # one modeled dismissal; no OS input is sent
        elif va == 0x405920:
            assert self.dword(ax) == 0  # menu style loads no parchment object
        elif va == 0x405A90:
            self.parchment = True
            self.cpu.emu_stop()
            return
        elif ip == FREE:
            assert ax == BACKING and self.reg("dx") == 2
            self.events.append("free")
        self.returned(result, pop)


class Native(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if PARENT is None:
            raise unittest.SkipTest("optional authenticated --parent required")
        cls.plan = PatchPlan(PARENT.read_bytes())
        ui.install(cls.plan)
        cls.image = cls.plan.build()

    def test_native_wait_restores_exact_rectangle_and_caller_state_at_both_bases(self):
        from unicorn.x86_const import UC_X86_REG_EFLAGS
        for delta in DELTAS:
            m = NoticeCpu(self.plan, delta, self.image)
            m.cpu.reg_write(UC_X86_REG_EFLAGS, 0x247)
            self.assertEqual(m.call("menu_message", LABEL), LABEL)
            self.assertEqual(m.cpu.reg_read(UC_X86_REG_EFLAGS), 0x247)
            self.assertEqual(m.remaps, [(18, ui.PALETTE + delta)])
            self.assertEqual(m.events, ["allocate", "save", "panel", "wait", "restore", "free"])
            self.assertEqual(m.read(GAME, len(m.original)), m.original)
            self.assertEqual(m.dword(ui.ACTIVE_FONT + delta), 21)
            self.assertEqual(m.dword(ui.TEXT_CURSOR + delta), 7)
            self.assertEqual(m.dword(ui.DEVICE + delta), 0x1234)
            self.assertEqual(m.dword(m.sym["xl_notice_active"]), 0)
            self.assertEqual(m.drawn, [(ui.LEFT + 20, ui.LEFT + ui.WIDTH - 21, ui.TOP + 30, 6,
                                       b"Cannot load this game.\nChoose another save.")])
            self.assertEqual(m.copies, [(0, BACKING, ui.LEFT, ui.TOP, ui.LEFT + ui.WIDTH - 1,
                                        ui.TOP + ui.HEIGHT - 1, 0, 0),
                                       (m.sym["xl_notice_surface"], 0, 0, 0,
                                        ui.WIDTH - 1, ui.HEIGHT - 1, ui.LEFT, ui.TOP),
                                       (BACKING, 0, 0, 0, ui.WIDTH - 1, ui.HEIGHT - 1, ui.LEFT, ui.TOP)])
            for y in range(1080):
                row = m.frame[y * 1920:(y + 1) * 1920]
                old = m.original[y * 1920:(y + 1) * 1920]
                if ui.TOP <= y < ui.TOP + ui.HEIGHT:
                    self.assertEqual(row[:ui.LEFT], old[:ui.LEFT])
                    self.assertEqual(row[ui.LEFT + ui.WIDTH:], old[ui.LEFT + ui.WIDTH:])
                    self.assertEqual(row[ui.LEFT], 32)
                    self.assertEqual(row[ui.LEFT + ui.WIDTH - 1], 32)
                else:
                    self.assertEqual(row, old)
            self.assertEqual(m.frame[(ui.TOP + 4) * 1920 + ui.LEFT + 4], 205)

    def test_ordinary_native_notice_keeps_its_parchment_path(self):
        import unicorn
        for delta in DELTAS:
            m = NoticeCpu(self.plan, delta, self.image)
            def at_original_parchment(cpu, ip, length, user):
                m.parchment = True
                cpu.emu_stop()
            m.cpu.hook_add(unicorn.UC_HOOK_CODE, at_original_parchment,
                           begin=0x4456DB + delta, end=0x4456DB + delta)
            with self.assertRaises(AssertionError):
                m.call(ui.MESSAGE, LABEL, 2)
            self.assertTrue(m.parchment)
            self.assertFalse(m.drawn)
            self.assertFalse(m.remaps)
            self.assertEqual(m.dword(m.sym["xl_notice_active"]), 0)

    def test_old_linear_primary_guard_silently_skips_the_same_message(self):
        for delta in DELTAS:
            m = NoticeCpu(self.plan, delta, self.image)
            entry = m.sym["xl_menu_message"]
            guard = b"\x83\x3d" + word(ui.PRIMARY + 0xD4 + delta) + b"\x08\x0f\x85"
            code = m.read(entry, 192)
            self.assertEqual(code.count(guard), 1)
            old_guard = b"\x83\x3d" + word(ui.PRIMARY + 4 + delta) + b"\x00\x0f\x84"
            m.write(entry + code.index(guard), old_guard)
            self.assertEqual(m.call("menu_message", LABEL), LABEL)
            self.assertFalse(m.events)
            self.assertFalse(m.drawn)

    def test_without_style_hook_same_call_still_loads_gameplay_parchment(self):
        for delta in DELTAS:
            m = NoticeCpu(self.plan, delta, self.image)
            m.write(0x4453EC + delta, bytes.fromhex(ui.SITES[0x4453EC]))
            # The original path allocates a sprite before loading pergamin.s32.
            # Stop at that boundary, so no proprietary artwork is needed.
            import unicorn
            def allocate_sprite(cpu, ip, length, user):
                if m.reg("ax") == 4112:
                    m.parchment = True
                    cpu.emu_stop()
            # Replace the allocation callback for this control with a narrow
            # stop at the original 4112-byte sprite allocation instruction.
            m.cpu.hook_add(unicorn.UC_HOOK_CODE, allocate_sprite,
                           begin=0x4456DB + delta, end=0x4456DB + delta)
            with self.assertRaises(AssertionError):
                m.call("menu_message", LABEL)
            self.assertTrue(m.parchment)
            self.assertFalse(m.drawn)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--parent", type=Path)
    args, rest = parser.parse_known_args()
    PARENT = args.parent
    unittest.main(argv=[sys.argv[0], *rest])
