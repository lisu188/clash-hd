"""Exercise the actual Shift adapters on a synthetic, rebased 8-bit map."""

from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import map_shift_bar as bar

try:
    import unicorn as uc
    from unicorn import x86_const as x86
except ImportError:
    uc = x86 = None


STATUS, TOGGLE, CODE, DATA = 0x700000, 0x700100, 0x740000, 0x780000
HINT = 0x700200
GAME, HEADER, PIXELS, STACK = 0x1100000, 0x1200000, 0x1300000, 0x15FF000
LEFT, RIGHT = 0x2A, 0x36
MENU, BG = bar.menu, bar.bg


class FixturePlan:
    def __init__(self):
        self.memory, self.edits = {}, {}
        self.cursor = DATA
        bar.install(self, STATUS, TOGGLE, HINT)

    def data(self, name, payload):
        va = self.cursor
        self.memory[va] = payload
        self.cursor += len(payload)
        return va

    def code(self, name, body):
        self.memory[CODE] = body(CODE)
        return CODE

    def edit(self, va, before, after, reason):
        self.edits[va] = before
        self.memory[va] = after


class Layout(unittest.TestCase):
    def test_only_the_two_map_calls_are_changed(self):
        plan = FixturePlan()
        self.assertEqual(plan.edits, {0x40A46F: bytes.fromhex("e84cf90000"),
                                      0x563831: bytes.fromhex("e81b680400")})
        self.assertEqual((bar.BAR.left, bar.BAR.top, bar.BAR.right, bar.BAR.bottom),
                         (1696, 1000, 1887, 1063))
        tiles = {bar._tile(i) for i in range(bar.DISABLED_TILE, bar.RESERVED + 1)}
        self.assertEqual(len(tiles), 7)
        self.assertEqual({len(tile) for tile in tiles}, {64 * 32})
        self.assertEqual(len(bar._badge()), 9 * 9)

    def test_compass_and_state_indicators_fit_one_cell(self):
        self.assertEqual(len(bar._COMPASS), 26)
        self.assertEqual({len(row) for row in bar._COMPASS}, {43})
        off, on, reserved = (bar._tile(mode) for mode in (bar.OFF, bar.ON, bar.RESERVED))
        for y, row in enumerate(bar._COMPASS):
            for x, pixel in enumerate(row):
                if pixel != " ":
                    pos = (y + 3) * 64 + 8 + x
                    self.assertEqual((off[pos], on[pos]), (bar._INK[pixel],) * 2)
        self.assertIn(181, on)
        self.assertNotIn(181, off)
        self.assertNotIn(181, reserved)
        self.assertNotIn(0, off + on + reserved)
        self.assertEqual(len(bar.HINTS), 15)
        self.assertEqual({len(row) for row in bar.HINTS}, {3})
        for row in bar.HINTS:
            for text in row:
                self.assertTrue(0 < len(text.encode("ascii")) < 32)
                self.assertNotIn("%", text)


@unittest.skipUnless(uc, "Unicorn required for x86 execution")
class Interaction(unittest.TestCase):
    def setUp(self):
        self.delta = 0x2000000
        self.cpu = cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(0x400000 + self.delta, 0x400000)
        cpu.mem_map(GAME, 0x500000)
        for va, payload in FixturePlan().memory.items():
            cpu.mem_write(va + self.delta, payload)
        for va in (STATUS, TOGGLE, HINT, bar.GUARD, bar.POLL, MENU.PANEL, BG.PRESENT,
                   bar.SHOW, bar.CLEAR, bar.RESTORE, bar.COMPARE):
            cpu.mem_write(va + self.delta, b"\xc3")
            cpu.hook_add(uc.UC_HOOK_CODE, self.stub, begin=va + self.delta, end=va + self.delta)
        self.put(BG.RENDERER, BG.MAP_OWNER + self.delta)
        self.put(BG.MAP, HEADER)
        self.put(bar.DEVICE, HEADER)
        self.put(0x5202E4, GAME)
        self.put(0x5202EC, 1)
        cpu.mem_write(GAME + 0x23EC3, struct.pack("<I", 1))
        cpu.mem_write(GAME + 0x23EC7, struct.pack("<I", 1))
        cpu.mem_write(GAME + 0x22313 + 1423, struct.pack("<I", 1))
        cpu.mem_write(HEADER, struct.pack("<HHI", 1920, 1080, PIXELS))
        cpu.mem_write(PIXELS, b"\x91" * BG.PIXELS)
        self.status, self.toggles, self.hover = 1, 0, False
        self.help_mode, self.captions, self.visible = None, [], b""
        self.presented = 1
        self.native, self.presents, self.groups = [], [], []
        self.normal_bar()

    def put(self, va, value):
        self.cpu.mem_write(va + self.delta, struct.pack("<I", value & 0xFFFFFFFF))

    def get(self, va):
        return struct.unpack("<I", self.cpu.mem_read(va + self.delta, 4))[0]

    def normal_bar(self, colour=49):
        for y in range(64):
            self.cpu.mem_write(PIXELS + bar.ORIGIN + y * bar.PITCH, bytes([colour]) * 192)

    def tile(self, cell=0):
        address = PIXELS + bar.ORIGIN + cell // 3 * 32 * bar.PITCH + cell % 3 * 64
        return b"".join(self.cpu.mem_read(address + y * bar.PITCH, 64) for y in range(32))

    def stub(self, cpu, pc, *_):
        va = pc - self.delta
        result = 0
        if va == STATUS:
            result = self.status
        elif va == HINT:
            result = self.status if self.help_mode is None else self.help_mode
        elif va == bar.SHOW:
            esp = cpu.reg_read(x86.UC_X86_REG_ESP)
            kind, pointer = struct.unpack("<II", cpu.mem_read(esp + 4, 8))
            self.assertEqual(kind, 3)
            self.visible = bytes(cpu.mem_read(pointer, 32)).split(b"\0")[0]
            self.captions.append(self.visible.decode("ascii"))
        elif va == bar.COMPARE:
            self.assertEqual(cpu.reg_read(x86.UC_X86_REG_EAX), bar.CAPTION_TEXT + self.delta)
            p = cpu.reg_read(x86.UC_X86_REG_EDX)
            result = int(self.visible != bytes(cpu.mem_read(p, 32)).split(b"\0")[0])
        elif va == bar.CLEAR:
            self.visible = b""
        elif va == bar.RESTORE:
            self.captions.append(None)
        elif va == TOGGLE:
            self.assertIn(self.status, (1, 2))
            self.toggles += 1
            result = self.status = 3 - self.status
        elif va == bar.GUARD:
            result = int(self.get(BG.RENDERER) == BG.MAP_OWNER + self.delta
                         and not self.get(0x526990) and self.get(0x526994) in (0, 1))
        elif va == BG.PRESENT:
            rect = tuple(cpu.reg_read(r) for r in (x86.UC_X86_REG_EAX, x86.UC_X86_REG_EBX,
                                                   x86.UC_X86_REG_ECX, x86.UC_X86_REG_EDX))
            self.assertEqual(rect, (1696, 1000, 1887, 1063))
            self.presents.append(rect)
            result = self.presented
        else:
            self.assertEqual(cpu.reg_read(x86.UC_X86_REG_EAX), bar.ORDINARY + self.delta)
            if va == MENU.PANEL:
                self.assertEqual(cpu.reg_read(x86.UC_X86_REG_EDX), 0)
                self.groups.append(self.get(MENU.STATE))
                self.normal_bar(7 if self.get(MENU.STATE) else 49)
            else:
                self.assertEqual(va, bar.POLL)
                shift = self.get(bar.SCALE) & 31
                x, y = self.get(bar.X) >> shift, self.get(bar.Y) >> shift
                self.native.append((x, y, self.get(bar.BUTTONS)))
                inside = 1696 <= x <= 1887 and 1000 <= y <= 1063
                if inside and self.get(bar.BUTTONS) & 1:
                    result = 3
                elif inside != self.hover:
                    self.normal_bar()
                    result = 2 if inside else 1
                self.hover = inside
        cpu.reg_write(x86.UC_X86_REG_EAX, result)

    def run_call(self, site):
        regs = {x86.UC_X86_REG_ESP: STACK, x86.UC_X86_REG_EBP: 0xA1234567,
                x86.UC_X86_REG_ESI: 0xEEEEEEEE, x86.UC_X86_REG_EDI: 0x1234,
                x86.UC_X86_REG_ECX: 0x12345678, x86.UC_X86_REG_EBX: 0x9500, x86.UC_X86_REG_EDX: 0}
        for reg, value in regs.items():
            self.cpu.reg_write(reg, value)
        self.cpu.reg_write(x86.UC_X86_REG_EAX, bar.ORDINARY + self.delta)
        start = site + self.delta
        self.cpu.emu_start(start, start + 5, count=20000)
        self.assertEqual(self.cpu.reg_read(x86.UC_X86_REG_EIP), start + 5)
        for reg, value in regs.items():
            self.assertEqual(self.cpu.reg_read(reg), value)
        return self.cpu.reg_read(x86.UC_X86_REG_EAX)

    def poll(self, key=LEFT, down=0, x=1728, y=1016, scale=0):
        held = key if isinstance(key, tuple) else (key,)
        keyboard = bytes(0x80 if i == 0x12 or i in held else 0 for i in range(256))
        self.cpu.mem_write(bar.KEYS + self.delta, keyboard)
        self.put(bar.X, x << scale)
        self.put(bar.Y, y << scale)
        self.put(bar.SCALE, scale)
        self.put(bar.BUTTONS, down)
        result = self.run_call(bar.POLL_CALL)
        self.assertEqual(self.cpu.mem_read(bar.KEYS + self.delta, 256), keyboard)
        self.assertEqual(self.get(bar.X), (x << scale) & 0xFFFFFFFF)
        self.assertEqual(self.get(bar.Y), (y << scale) & 0xFFFFFFFF)
        return result

    def test_fresh_press_hover_leave_and_release_order(self):
        self.assertEqual(self.poll(None), 2)
        self.assertTrue(self.hover)
        self.assertEqual(self.poll(), 1)
        self.assertFalse(self.hover)
        self.assertEqual(self.tile(), bar._tile(bar.HOVER_OFF))
        self.assertEqual(self.poll(RIGHT, 1), 0)
        self.assertEqual(self.tile(), bar._tile(bar.HOVER_ON))
        self.poll(RIGHT, 1)
        self.poll(None, 1)
        self.assertEqual(self.tile(), bar._tile(bar.HOVER_ON))
        self.poll(LEFT, 1)
        self.poll(None, 1)
        self.assertEqual(self.toggles, 1)
        # A continuing press must not leave the Shift page and enter it again.
        self.assertEqual(self.native, [(1728, 1016, 0), (0, 1016, 0)])
        self.assertEqual(self.poll(None), 2)
        first = self.tile()
        changed = {(i % 64, i // 64) for i, pixel in enumerate(first) if pixel != 49}
        self.assertTrue(changed)
        self.assertTrue(all(4 <= x <= 12 and 4 <= y <= 12 for x, y in changed))
        self.assertEqual(self.poll(None, 1), 3)
        self.poll(LEFT, 1)
        self.assertEqual(self.toggles, 1)
        self.poll(RIGHT)
        self.poll(RIGHT, 1)
        self.assertEqual((self.toggles, self.status), (2, 1))
        self.poll(None)
        self.assertEqual(self.tile(), bytes([49]) * bar.TILE)

    def test_either_shift_keeps_the_same_page_and_click(self):
        self.poll(LEFT)
        self.poll((LEFT, RIGHT), 1)
        self.poll(RIGHT, 1)
        self.assertEqual(self.toggles, 1)
        self.assertEqual(self.tile(), bar._tile(bar.HOVER_ON))
        self.poll(RIGHT)
        self.poll((LEFT, RIGHT))
        self.poll(LEFT)
        self.assertEqual(self.tile(), bar._tile(bar.HOVER_ON))
        self.poll(None)
        self.assertNotEqual(self.tile(), bar._tile(bar.HOVER_ON))
        self.assertEqual(self.toggles, 1)

    def test_hover_locales_stops_redraw_and_native_caption_ownership(self):
        self.put(MENU.CAPTION, HEADER)
        for language in (0, 1, 2, 255):
            self.put(bar.LANGUAGE, language)
            for mode in range(len(bar.HINTS)):
                self.help_mode = mode
                self.poll()
                self.assertEqual(self.captions[-1], bar.HINTS[mode][1 if language == 255 else language])
                n = len(self.captions)
                self.poll()
                self.assertEqual(len(self.captions), n)
        self.visible = b"redrawn"
        self.poll()
        self.assertEqual(self.captions[-1], "Autoscout next turn (10 units)")
        self.poll(x=1780)
        self.assertIsNone(self.captions[-1])
        self.poll()
        self.visible = b"native caption"
        self.poll(None)
        self.assertEqual(self.visible, b"native caption")
        self.poll()
        self.poll(None)
        self.assertIsNone(self.captions[-1])

    def test_six_cells_scaled_edges_no_drag_in_or_right_button(self):
        self.put(0x526994, 1)
        self.poll()
        for i in range(1, 6):
            self.assertEqual(self.tile(i), bar._tile(bar.RESERVED))
        for x, y in ((1695, 1000), (1696, 999), (1760, 1000), (1824, 1000),
                     (1696, 1032), (1760, 1032), (1887, 1063), (-1, 1024)):
            self.poll(RIGHT, 0, x, y, 2)
            self.poll(RIGHT, 1, x, y, 2)
            self.poll(RIGHT, 1)
        self.poll()
        self.poll(LEFT, 2)
        self.assertEqual(self.toggles, 0)
        for x, y in ((1696, 1000), (1759, 1031)):
            self.poll()
            self.poll(RIGHT, 1, x, y, 2)
        self.assertEqual(self.toggles, 2)
        self.assertEqual(len(self.native), 1)

    def test_no_army_and_player_orders_are_inert(self):
        for self.status, visual in ((0, bar.DISABLED_TILE), (3, bar.QUEUED)):
            self.poll()
            self.poll(LEFT, 1)
            self.assertEqual(self.tile(), bar._tile(visual))
        self.assertEqual(self.toggles, 0)

    def test_full_and_single_cell_redraw_and_exact_surface_bounds(self):
        self.poll()
        self.poll()
        self.assertEqual(len(self.presents), 1)
        self.normal_bar()
        self.run_call(MENU.PAINTER)
        self.assertEqual(len(self.presents), 1)
        self.assertEqual(self.tile(), bar._tile(bar.HOVER_OFF))
        self.normal_bar()
        self.poll()
        self.assertEqual(len(self.presents), 2)
        self.assertEqual(self.tile(3), bar._tile(bar.RESERVED))
        expected = bytearray([0x91]) * BG.PIXELS
        for row in range(64):
            start = bar.ORIGIN + row * 1920
            expected[start:start + 192] = self.cpu.mem_read(PIXELS + start, 192)
        self.assertTrue(self.cpu.mem_read(PIXELS, BG.PIXELS) == expected)
        self.status = 2
        self.poll(None)
        marked = self.tile()
        self.run_call(MENU.PAINTER)
        self.assertEqual(self.tile(), marked)
        self.status = 1
        self.poll(None)
        self.assertEqual(self.tile(), bytes([49]) * bar.TILE)

    def test_native_groups_modals_keyboard_loss_and_other_controllers(self):
        self.poll()
        self.put(MENU.STATE, 1)
        for overlay in (0, 0x425120, 0x429EC0):
            self.put(MENU.OVERLAY, overlay)
            self.run_call(MENU.PAINTER)
            self.assertEqual(self.tile(), bytes([7]) * bar.TILE)
        self.put(MENU.STATE, 0)
        self.put(MENU.OVERLAY, 0)
        for va in (MENU.STATE, MENU.OVERLAY, BG.PHASE, BG.ACTIVE, 0x532048, 0x51A210,
                   0x520310, 0x526990, 0x5202EC, BG.RENDERER, bar.DISABLED):
            before = self.get(va)
            self.put(va, 2)
            self.poll()
            self.poll(LEFT, 1)
            self.put(va, before)
        self.assertEqual(self.toggles, 0)
        self.poll()
        self.poll(LEFT, 1)
        self.assertEqual(self.toggles, 1)
        self.assertEqual(self.poll(None, 1), 0)

    def test_held_click_cannot_escape_through_a_blocked_map(self):
        self.poll()
        self.poll(LEFT, 1)
        self.put(MENU.STATE, 1)
        self.assertEqual(self.poll(None, 1), 0)
        self.put(MENU.STATE, 0)
        self.assertEqual(self.poll(None, 1), 0)
        self.poll(None)
        self.assertEqual(self.poll(None, 1), 3)
        self.assertEqual(self.toggles, 1)

    def test_repaint_after_keyboard_loss_and_failed_present(self):
        self.presented = 0
        self.poll()
        self.presented = 1
        self.poll()
        self.assertEqual(len(self.presents), 2)
        self.cpu.mem_write(bar.KEYS + self.delta, bytes(256))
        self.run_call(MENU.PAINTER)
        self.assertTrue(self.tile() == bytes([49]) * bar.TILE)
        self.put(0x5202E8, 1)                 # native Join target selection
        self.poll()
        self.assertEqual(self.poll(LEFT, 1), 3)
        self.assertEqual(self.toggles, 0)


if __name__ == "__main__":
    unittest.main()
