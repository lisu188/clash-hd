"""Execute the 1080p battle window with synthetic maps, palettes and native blits."""

from pathlib import Path
import random
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import test_complete_center_backdrop as fixtures
from test_complete_center_trim import lookup
from src.patcher import battle_hd_complete_window as recipe

window = recipe.window
rail, bg = window.rail, window.bg
uc, x86, dword = fixtures.uc, fixtures.x86, fixtures.dword


class Layout(unittest.TestCase):
    def test_native_centers_and_bounds(self):
        for columns in range(1, 21):
            x0, y0, x1, y1 = rail.bounds(columns)
            self.assertEqual((x0 + x1, y0 + y1), (1920, 1080))
            self.assertEqual((x0 + 32 + x1 - 160, y0, y1), (1792, 300, 780))
            self.assertEqual(x1 - x0, 192 + 64 * max(columns, 6))
            self.assertLess(x0 + 32, rail.HELP[0])
            self.assertLess(rail.HELP[2], x1 - 160)
            self.assertGreaterEqual(rail.HELP[1], 764)
            self.assertLess(rail.HELP[1] + 13, y1)
        self.assertEqual(rail.bounds(14), (416, 300, 1504, 780))
        self.assertEqual(rail.bounds(16), (352, 300, 1568, 780))
        self.assertEqual(rail.positions(14), ((1362, 670), (1425, 670), (1362, 701),
                                              (1362, 732), (1425, 701), (1369, 300)))
        for bad in (True, 0, -1, 21, 14.0):
            with self.assertRaises(ValueError):
                rail.bounds(bad)

    def test_identity_and_nonoverlapping_edits(self):
        self.assertTrue(recipe.STAGE.endswith("-haze-box-validation"))
        self.assertLess(len(recipe.STAGE), 512)
        self.assertTrue(recipe.parent.STAGE.endswith("-haze-unit-validation"))
        self.assertNotEqual(recipe.parent.CANDIDATE_SHA256, recipe.CANDIDATE_SHA256)
        self.assertEqual(len(list(rail.x_fields())), 45)
        code, labels, operands = window.emit()
        self.assertIn("stats", labels)
        self.assertLessEqual(window.CODE + len(code), window.LIMIT)
        self.assertEqual(len(operands), 87)
        used = set()
        for va, old, new, purpose in window.edits():
            self.assertTrue(old and purpose)
            self.assertEqual(len(old), len(new))
            self.assertNotEqual(old, new)
            addresses = set(range(va, va + len(old)))
            self.assertFalse(used & addresses)
            used.update(addresses)
        with self.assertRaises(ValueError):
            recipe._install(b"unknown")
        with self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown", "1920x1080")


ART = random.Random(603).randbytes(640 * 480)


def backdrop(original, source, target, left, right, *, blank=False):
    """Model the six-pixel shadow independently of the generated loops."""
    buf = bytearray(bg.PIXELS) if blank else bytearray(original.translate(fixtures.reference(source, target)))
    dim = lookup(target, target, dim=True)
    for y in range(294, 786):
        for x in range(left - 6, right + 6):
            depth = max(left - x, x + 1 - right, 300 - y, y - 779)
            i = y * 1920 + x
            if depth <= 0:
                if x < left + 32:
                    sx = x - left
                elif x >= right - 160:
                    sx = 640 + x - right
                elif y < 316:
                    sx = 32 + (x - left - 32) % 448
                elif y >= 764:
                    sx = 154 + x - 734 if 734 <= x < 1058 else 32 + (x - left - 32) % 84
                else:
                    sx = None
                buf[i] = 0 if sx is None else ART[(y - 300) * 640 + sx]
            elif not blank:
                for _ in range(1 + (depth <= 3) + (depth == 1)):
                    buf[i] = dim[buf[i]]
    return buf


@unittest.skipUnless(uc, "Unicorn is required for 32-bit instruction execution")
class Execution(unittest.TestCase):
    STOP, SP, HEADER = 0x2000000, 0x2020000, 0x2010000
    DATA, PALETTE, BOARD = 0x2100000, 0x2004000, 0x2005000
    SCRATCH, VTABLE, FREE = 0x2007000, 0x2008000, 0x2009000

    def write(self, va, value):
        self.vm.mem_write(va + self.delta, dword(value) if isinstance(value, int) else value)

    def read(self, va, count=4):
        return bytes(self.vm.mem_read(va + self.delta, count))

    def screen(self):
        return bytes(self.vm.mem_read(self.DATA, bg.PIXELS))

    def setup_machine(self, delta):
        self.delta = delta
        self.vm = vm = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        vm.mem_map(bg.BASE + delta, (bg.END - bg.BASE + 4095) & ~4095)
        vm.mem_map(self.STOP, 0x400000)
        self.write(bg.CODE, bg.emit()[0])
        for va, before, after, _ in window.trim.trim_edits():
            self.assertEqual(self.read(va, len(before)), before)
            self.write(va, after)
        _, self.labels, _ = window.emit()
        for va, _, after, _ in window.edits():
            self.write(va, after)
        for va in (window.SWITCH, window.COMMANDS, window.RELEASE, 0x401E60):
            self.write(va, b"\xc3")
        self.write(window.FRAME, b"\xb8" + dword(self.SCRATCH) + b"\xc3")
        self.write(bg.BLIT, bytes.fromhex("c21000"))
        self.write(window.TOOLTIP, bytes.fromhex("c20400"))
        vm.mem_write(self.SCRATCH + 0xB8, dword(self.VTABLE))
        vm.mem_write(self.VTABLE, dword(self.FREE))
        vm.mem_write(self.FREE, b"\xc3")
        self.source = fixtures.palette(3)
        self.original = random.Random(37).randbytes(bg.PIXELS)
        vm.mem_write(self.HEADER, dword(0x04380780) + dword(self.DATA))
        vm.mem_write(self.HEADER + 0xB8, dword(bg.MEMORY_VTABLE + delta))
        vm.mem_write(self.DATA - 1, b"L" + self.original + b"R")
        vm.mem_write(self.PALETTE, self.source)
        self.write(window.PALETTE, self.PALETTE)
        self.write(bg.MAP, self.HEADER)
        self.write(bg.RENDERER, bg.MAP_OWNER + delta)
        self.write(bg.PRIMARY, 0x04380780)
        self.write(bg.PRIMARY + 0xD4, 8)
        # At entry the display palette at PRIMARY+0xdc is black after the fade.
        self.assertEqual(self.read(bg.PRIMARY + 0xDC, 1024), bytes(1024))
        self.calls = []
        for address in (bg.BLIT, window.TOOLTIP, window.COMMANDS, 0x401E60, self.FREE - delta):
            vm.hook_add(uc.UC_HOOK_CODE, self.observe, begin=address + delta, end=address + delta)

    def observe(self, vm, address, _size, _):
        reg = vm.reg_read
        eax, edx = reg(x86.UC_X86_REG_EAX), reg(x86.UC_X86_REG_EDX)
        ebx, ecx = reg(x86.UC_X86_REG_EBX), reg(x86.UC_X86_REG_ECX)
        sp = reg(x86.UC_X86_REG_ESP)
        if address == self.FREE:
            self.assertEqual((eax, edx), (self.SCRATCH, 2))
            self.calls.append("free")
        elif address == window.TOOLTIP + self.delta:
            self.assertEqual((eax, ebx, edx, ecx), (739, 765, 1052, 7))
            self.assertEqual(vm.mem_read(sp + 4, 4), dword(76))
            self.calls.append("help")
        elif address == window.COMMANDS + self.delta:
            self.calls.append("commands")
        elif address == 0x401E60 + self.delta:
            self.assertEqual(eax, self.HEADER)
            self.calls.append("blank")
            vm.mem_write(self.DATA, bytes(bg.PIXELS))
        else:
            right, bottom, x, y = struct.unpack("<4I", vm.mem_read(sp + 4, 16))
            if eax == self.HEADER:
                self.assertEqual((edx, ebx, ecx, x, y, right, bottom),
                                 (bg.PRIMARY + self.delta, 0, 0, 0, 0, 1919, 1079))
                self.calls.append("publish")
                return
            self.assertEqual((eax, edx), (self.SCRATCH, self.HEADER))
            self.assertTrue(ebx <= right < 640 and ecx <= bottom < 480)
            w, h = right - ebx + 1, bottom - ecx + 1
            self.assertTrue(x + w <= 1920 and y + h <= 1080)
            self.calls.append((ebx, ecx, w, h, x, y))
            for row in range(h):
                start = (ecx + row) * 640 + ebx
                vm.mem_write(self.DATA + (y + row) * 1920 + x, ART[start:start + w])

    def run_code(self, start, stop, registers):
        vm = self.vm
        for key, value in registers.items():
            vm.reg_write(getattr(x86, "UC_X86_REG_" + key), value)
        vm.mem_write(self.SP, dword(self.STOP))
        vm.emu_start(start, stop, timeout=15_000_000)
        self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), stop)
        return {key: vm.reg_read(getattr(x86, "UC_X86_REG_" + key)) for key in registers}

    def registers(self):
        return dict(EAX=7, EBX=8, ECX=9, EDX=10, ESI=11, EDI=12, EBP=13, ESP=self.SP, EFLAGS=0x646)

    def call(self, name):
        self.calls.clear()
        before = self.registers()
        after = self.run_code(self.labels[name] + self.delta, self.STOP, before)
        self.assertEqual(after, dict(before, ESP=self.SP + 4))
        self.assertEqual(self.vm.mem_read(self.DATA - 1, 1), b"L")
        self.assertEqual(self.vm.mem_read(self.DATA + bg.PIXELS, 1), b"R")

    def board(self, columns, rows=7):
        self.write(window.BOARD, self.BOARD)
        self.vm.mem_write(self.BOARD + 0x320, struct.pack("<II", rows, columns))

    def test_instruction_equivalence_including_cmp_flags_and_push_order(self):
        for delta, side in ((0, 1344), (0x600000, 1408)):
            self.setup_machine(delta)
            self.write(rail.SIDE, side)
            for site, op, dx in rail.x_fields():
                with self.subTest(address=hex(site), delta=delta):
                    # Compare the executed CALL and stub with native MOV, PUSH
                    # or CMP using the computed immediate. Include equality.
                    native = op + dword(side + dx)
                    scratch = self.FREE + 256
                    self.vm.mem_write(scratch, native)
                    for shift in (-1, 0, 1) if op == b"\x81\xfa" else (0,):
                        registers = dict(self.registers(), EDX=side + dx + shift)
                        expected = self.run_code(scratch, scratch + len(native), registers)
                        self.vm.mem_write(self.SP - 4, dword(0))
                        start = site + delta
                        self.assertEqual(self.run_code(start, start + len(native), registers), expected)
                        if op == b"\x68":
                            self.assertEqual(self.vm.mem_read(self.SP - 4, 4), dword(side + dx))

    def test_whole_frame_palette_reentry_stats_and_exit(self):
        for delta, cols in ((0, 14), (0x600000, 16)):
            self.setup_machine(delta)
            left, _, right, _ = rail.bounds(cols)
            side = right - 160
            # Include non-coordinate bytes in the comparison to detect a
            # command move that corrupts callbacks or other shared state.
            initial = bytearray(random.Random(91).randbytes(600))
            moved = initial.copy()
            for address, width, original, (dx, dy) in rail.tables():
                fmt = "<II" if width == 4 else "<HH"
                offset = address - rail.DESCRIPTORS
                struct.pack_into(fmt, initial, offset, *original)
                struct.pack_into(fmt, moved, offset, side + dx, 300 + dy)
            self.write(rail.DESCRIPTORS, bytes(initial))
            self.call("enter")
            self.assertEqual(self.read(bg.ACTIVE), dword(3))
            self.assertTrue(self.read(bg.SNAPSHOT, bg.PIXELS) == self.original)
            self.assertEqual(self.read(bg.SOURCE, 1024), self.source)
            self.board(cols)
            copies = [(0, 0, 32, 480, left, 300), (480, 0, 160, 480, side, 300)]
            for sy, width in ((0, 448), (464, 84)):
                copies += [(32, sy, min(width, side - x), 16, x, sy + 300)
                           for x in range(left + 32, side, width)]
            copies.append((154, 464, 324, 16, 734, 764))
            for i, factor in enumerate((5, 5, 7)):
                target = fixtures.palette(factor)
                self.vm.mem_write(self.PALETTE, target)
                self.vm.mem_write(self.DATA, b"\xff" * bg.PIXELS)
                self.call("initial" if not i else "frame")
                self.assertEqual(self.calls, copies + ["publish", "free"] + ([] if i else ["help", "commands"]))
                self.assertEqual(self.read(rail.DESCRIPTORS, len(moved)), moved)
                self.assertTrue(self.screen() == backdrop(self.original, self.source, target, left, right))
            self.call("stats")
            self.assertEqual(self.calls, [(480, 0, 160, 368, side, 300), "free"])
            self.call("leave")
            self.assertEqual(self.read(bg.ACTIVE), dword(3))  # board still attached
            self.write(window.BOARD, 0)
            self.vm.mem_write(self.DATA, b"returned")
            self.call("leave")
            self.assertEqual(self.read(bg.ACTIVE), dword(0))
            self.assertEqual(self.read(bg.READY), dword(0))
            self.assertEqual(self.read(rail.SIDE, 8), bytes(8))
            self.assertEqual(self.read(rail.DESCRIPTORS, len(initial)), initial)
            self.assertEqual(self.screen()[:8], b"returned")

    def test_reject_unsafe_surfaces_and_do_not_reuse_previous_map(self):
        self.setup_machine(0)
        self.write(bg.PHASE, 1)
        self.call("enter")
        self.assertEqual(self.read(bg.ACTIVE), dword(0))
        self.write(bg.PHASE, 0)
        self.write(bg.RENDERER, 0)
        self.call("enter")
        self.assertEqual(self.read(bg.ACTIVE), dword(0))
        for cols, rows in ((0, 7), (21, 7), (14, 8)):
            self.board(cols, rows)
            self.call("frame")
            self.assertFalse(self.calls)
            self.assertTrue(self.screen() == self.original)
        self.write(bg.SHADED, b"\xee" * bg.PIXELS)
        self.board(1)
        self.call("frame")
        self.assertEqual(self.calls[0], "blank")
        expected = backdrop(self.original, self.source, self.source, 672, 1248, blank=True)
        self.assertTrue(self.screen() == expected)
        self.assertEqual(self.read(rail.SIDE), dword(1088))
        self.vm.mem_write(self.HEADER + 0xB8, dword(0))
        self.call("stats")
        self.assertFalse(self.calls)


if __name__ == "__main__":
    unittest.main()
