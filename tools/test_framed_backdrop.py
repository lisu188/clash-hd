"""Execute the custom castle backdrop on synthetic surfaces at two image bases."""
from pathlib import Path
import struct
import sys
import unittest

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).parent)]
from src.patcher import framed_backdrop as mod
from src.patcher.framed_viewport import FramedViewport
import test_complete_center_backdrop as fixtures
import test_complete_center_trim as trim

bg = mod.bg
SIZES = ((802, 602), (900, 1182), (1918, 1078), (1370, 770), (3840, 2160))
ENTRIES = dict(try_enter=bg.ENTER_NATIVE, try_leave=bg.LEAVE_NATIVE, is_active=bg.VALID_ACTIVE)


def shape(size):
    return mod.geometry(FramedViewport(*size), bg.PHASE, bg.STATE)


def expected(size, original, source, target):
    """Use distance from the window and the frame, independent of the drawing loops."""
    w, h = size
    x0, y0 = (w - 640) // 2, (h - 480) // 2
    result = bytearray(original.translate(fixtures.reference(source, target)))
    shade = trim.lookup(target, target, dim=True)
    paint = trim.lookup(source, target)
    for y in range(y0 - 24, y0 + 504):
        for x in range(x0 - 40, x0 + 680):
            inside = max(x0 - x, x - x0 - 639, y0 - y, y - y0 - 479)
            outside = max(x0 - x - 34, x - x0 - 673, y0 - y - 18, y - y0 - 497)
            address = w * y + x
            if inside <= 0:
                continue
            if outside > 0:
                passes = 1 + (outside <= 3) + (outside == 1)
            elif inside <= 2:
                passes = 2 + (inside == 1)
            else:
                u, v = x - x0 + 34, y - y0 + 18
                sx = u if u < 676 else w - 708 + u
                if v < 16 or v >= 500:
                    sy = v if v < 16 else h - 516 + v
                    if v >= 500 and w < 1546:
                        if 224 <= u < 676:
                            sx = 167 + (u - 224) % 57
                    elif 351 <= u < 676:
                        sx = u - 68
                else:
                    sy = v if v < 155 else v - 36
                result[address] = paint[original[sy * w + sx]]
                continue
            for _ in range(passes):
                result[address] = shade[result[address]]
    return bytes(result)


class Geometry(unittest.TestCase):
    def test_exact_1080p_rails_and_castle_entry(self):
        g = shape((1920, 1080))
        self.assertEqual(list(mod.strips(g)), list(mod.trim.strips()))
        code, labels, clear = mod.emit(g, bg.CODE, ENTRIES)
        before, previous = bg.emit()
        self.assertEqual(code[:labels["fade"] - bg.CODE], before[:previous["fade"] - bg.CODE])
        self.assertEqual(clear, bg.CLEAR)

    def test_every_even_width_and_height(self):
        for index in range(1521):
            w, h = 800 + index * 2, 600 + (index % 781) * 2
            g = shape((w, h))
            self.assertEqual(sum((x1-x0)*(y1-y0) for x0,y0,x1,y1 in g.margins), w*h - 640*480)
            self.assertEqual(g.end - g.snapshot, 2*w*h)
            for sx, sy, x, y, width, height in mod.strips(g):
                self.assertTrue(0 <= sx <= w-width and 0 <= sy <= h-height)
                self.assertTrue(0 <= x <= w-width and 0 <= y <= h-height)
                self.assertTrue(x + width <= g.window[0] or x >= g.window[2]
                                or y + height <= g.window[1] or y >= g.window[3])
                if sy + height > h - 16:
                    self.assertTrue(sx + width <= w // 2 - 165 or sx >= w - 32)


@unittest.skipUnless(fixtures.uc, "Unicorn x86 CPU required")
class Execution(unittest.TestCase):
    STOP, HEADER, DATA, PALETTE = 0x2000000, 0x2010000, 0x2100000, 0x2004000
    SP = 0x2020000

    def test_outside_pointer_cannot_read_the_building_mask(self):
        uc, x86 = fixtures.uc, fixtures.x86
        regs = x86.UC_X86_REG_EAX, x86.UC_X86_REG_EDX, x86.UC_X86_REG_EBX
        for delta in (0, 0x600000):
            vm = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
            vm.mem_map(bg.BASE + delta, 0x300000)
            obj, table, sample, entry, stack = (va + delta for va in
                                                 (0x600000, 0x601000, 0x602000, 0x680000, 0x690000))

            def dword(addr, value):
                vm.mem_write(addr, struct.pack("<I", value))

            dword(obj + 0xB8, table)
            vm.mem_write(sample, bytes.fromhex("b8 fa000000 c3"))
            for w, h in ((802, 602), (1366, 768), (3840, 2160)):
                # Give each geometry its own translated instruction block.
                entry += 0x1000
                vm.mem_write(entry, mod.maps._castle_hit(entry - delta, FramedViewport(w, h)))
                dx, dy = (w - 640) // 2, (h - 480) // 2
                for shift in (0, 3):
                    vm.mem_write(0x54512C + delta, bytes([shift]))
                    for x, y in ((-1, 200), (640, 200), (1, -1), (300, 480), (0, 0), (639, 479),
                                 (1247 - dx, 398 - dy), (w - dx - 1, h - dy - 1)):
                        inside = 0 <= x < 640 and 0 <= y < 480
                        dword(0x544CFC + delta, (dx + x) << shift)
                        dword(0x544D00 + delta, (dy + y) << shift)
                        # Even an accidental sample outside the mask must fail.
                        dword(table + 16, sample if inside else 0)
                        vm.reg_write(x86.UC_X86_REG_ESP, stack)
                        vm.reg_write(regs[0], obj)
                        vm.emu_start(entry, mod.maps.CASTLE_RESULT + delta, count=60)
                        self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), mod.maps.CASTLE_RESULT + delta)
                        self.assertEqual(vm.reg_read(x86.UC_X86_REG_ESP), stack)
                        self.assertEqual(vm.reg_read(regs[0]), 0xFA if inside else 0)
                        if inside:
                            self.assertEqual(tuple(vm.reg_read(reg) for reg in regs[1:]), (x, y))
                        self.assertEqual(vm.mem_read(0x511230 + delta, 4), struct.pack("<I", obj))

    def test_map_click_through_the_snapshot_call_still_checks_the_native_caller(self):
        # The real click starts under the default renderer. Calling the entry
        # point with the map renderer would bypass the two stack checks.
        import test_complete_center_castle_click as clicks

        for delta in (0, 0x600000):
            probe = clicks.CastleClick()
            probe.make(delta, repaired=False)
            gate = mod.maps._castle_gate(clicks.entry.GATE, clicks.ADMISSION)
            self.assertEqual([i for i, (a, b) in enumerate(zip(clicks.caller_check(), gate, strict=True))
                              if a != b], [0x39, 0x43])
            probe.put(clicks.entry.GATE, gate)
            code, labels, _ = mod.emit(shape((1920, 1080)), bg.CODE, ENTRIES)
            self.assertEqual(labels["enter"], bg.CODE)
            probe.put(bg.CODE, code)
            self.assertEqual(probe.open(EBX=1), 0)
            self.assertEqual(probe.open(ESI=1), 0)
            self.assertEqual(probe.open(), 1)
            other = 0x41F000
            probe.put(other, clicks.branch(other, clicks.OVERVIEW))
            self.assertEqual(probe.open(site=other), 0)

    def execute(self, size, delta):
        uc, x86 = fixtures.uc, fixtures.x86
        w, h = size
        n = w*h
        g = shape(size)
        vm = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        vm.mem_map(bg.BASE + delta, (g.end - bg.BASE + 4095) & ~4095)
        vm.mem_map(self.STOP, 0xA00000)
        code, labels, _ = mod.emit(g, bg.CODE, ENTRIES)
        vm.mem_write(bg.CODE + delta, code)
        for va in ENTRIES.values():
            vm.mem_write(va + delta, bytes.fromhex("b8 01000000 c3"))
        vm.mem_write(bg.BLIT + delta, bytes.fromhex("c2 1000"))
        blits = []

        def observe(vm, address, _length, _context):
            sp = vm.reg_read(x86.UC_X86_REG_ESP)
            r, b, l, t = struct.unpack("<4I", vm.mem_read(sp + 4, 16))
            self.assertEqual(vm.reg_read(x86.UC_X86_REG_EAX), self.HEADER)
            self.assertEqual(vm.reg_read(x86.UC_X86_REG_EDX), bg.PRIMARY + delta)
            self.assertEqual(vm.reg_read(x86.UC_X86_REG_EBX), l)
            self.assertEqual(vm.reg_read(x86.UC_X86_REG_ECX), t)
            blits.append((l, t, r+1, b+1))

        vm.hook_add(uc.UC_HOOK_CODE, observe, begin=bg.BLIT + delta, end=bg.BLIT + delta)

        def call(name):
            regs = dict(EAX=bg.PRIMARY + delta if name == "fade" else self.SP,
                        EDX=self.PALETTE, ECX=2, EBX=20, ESI=7, EDI=self.DATA, EBP=99, ESP=self.SP)
            for key, value in regs.items():
                vm.reg_write(getattr(x86, "UC_X86_REG_" + key), value)
            vm.mem_write(self.SP, fixtures.dword(self.STOP))
            stop = bg.FADE + len(bg.FADE_HEAD) + delta if name == "fade" else self.STOP
            vm.emu_start(labels[name] + delta, stop, timeout=15_000_000)
            self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), stop)
            regs["ESP"] += -40 if name == "fade" else 4
            if name in ("enter", "leave"):
                regs["EAX"] = 1
            for key, value in regs.items():
                self.assertEqual(vm.reg_read(getattr(x86, "UC_X86_REG_" + key)), value, key)
            self.assertEqual(vm.mem_read(self.DATA - 1, 1), b"L")
            self.assertEqual(vm.mem_read(self.DATA + n, 1), b"R")

        source, target = fixtures.palette(3), fixtures.palette(5)
        original = (bytes(range(253)) * (n // 253 + 1))[:n]
        vm.mem_write(self.DATA - 1, b"L" + original + b"R")
        vm.mem_write(self.HEADER, struct.pack("<HHI", w, h, self.DATA))
        vm.mem_write(self.HEADER + 0xB8, fixtures.dword(bg.MEMORY_VTABLE + delta))
        vm.mem_write(bg.PRIMARY + delta, struct.pack("<HH", w, h))
        vm.mem_write(bg.PRIMARY + delta + 0xD4, fixtures.dword(8))
        vm.mem_write(bg.PRIMARY + delta + 0xDC, source)
        for field in (bg.MAP, g.physical):
            vm.mem_write(field + delta, fixtures.dword(self.HEADER))
        vm.mem_write(g.physical_pixels + delta, fixtures.dword(self.DATA))
        vm.mem_write(self.PALETTE, target)
        call("fade")
        self.assertFalse(blits)
        call("enter")
        vm.mem_write(bg.PRIMARY + delta + 0xDC, bytes(1024))
        vm.mem_write(self.DATA, b"\xef" * n)
        call("fade")
        self.assertEqual(blits, list(g.margins))
        want = expected(size, original, source, target)
        self.assertTrue(bytes(vm.mem_read(g.shaded + delta, n)) == want)
        actual = bytes(vm.mem_read(self.DATA, n))
        x0, y0, x1, y1 = g.window
        for y in range(h):
            row = want[w*y:w*(y+1)]
            if y0 <= y < y1:
                row = row[:x0] + b"\xef" * 640 + row[x1:]
            self.assertEqual(actual[w*y:w*(y+1)], row, y)
        call("margin")
        self.assertTrue(bytes(vm.mem_read(self.DATA, n)) == want)
        call("leave")
        self.assertTrue(bytes(vm.mem_read(self.DATA, n)) == original)
        call("fade")
        self.assertEqual(len(blits), 4)

    def test_all_pixels_and_owner_release(self):
        for size in SIZES:
            for delta in (0, 0x12000000):
                with self.subTest(size=size, delta=delta):
                    self.execute(size, delta)


if __name__ == "__main__":
    unittest.main()
