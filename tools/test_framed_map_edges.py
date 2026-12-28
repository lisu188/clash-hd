"""Synthetic, palette-independent map edge checks at two x86 load bases."""
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import framed_map_edges as edges
from src.patcher.framed_viewport import FramedViewport

try:
    import unicorn as uc
    from unicorn import x86_const as x
except ImportError:
    uc = None

CODE, STOP, DATA = 0x66C000, 0x66D000, 0x700000
SURFACE, PIXELS = 0x800000, 0x900080
FRAME, STACK = 0x810400, 0x811800


def word(value):
    return struct.pack("<I", value & 0xFFFFFFFF)


class FrameStatus(unittest.TestCase):
    def test_exact_emitted_painter_for_short_and_long_draw_plans(self):
        base = 0x560000
        native = bytes.fromhex("8b0490c35351525657")
        offsets = {edges.four_sided_frame.NATIVE_LOOKUP: 0, 0x406740: 4}
        with (patch.object(edges.clip, "verify_original"),
                patch.object(edges.clip, "file_offset", side_effect=lambda _, va, n: offsets[va]),
                patch.object(edges.maps.entry, "_read", side_effect=lambda p, va, n: p[va - base:va - base + n])):
            for size in ((802, 602), (1024, 768), (1366, 768), (900, 1182), (3840, 600), (3840, 2160)):
                with self.subTest(size=size):
                    layout = FramedViewport(*size)
                    painter = edges.four_sided_frame.emit_frame_helper(
                        native, base_va=base, width=layout.width, height=layout.height)
                    code = painter.code
                    va, old = edges._frame_success(native, code + code, layout, base)
                    self.assertEqual(va, base + len(code) - 32)
                    self.assertEqual(old, bytes.fromhex("c7451c01000000"))
                    for offset in (0, va - base, len(code) - 1):
                        altered = bytearray(code)
                        altered[offset] ^= 1
                        with self.assertRaises(edges.pe.PEExtensionError):
                            edges._frame_success(native, bytes(altered) + code, layout, base)


class Machine:
    def __init__(self, size, world, scroll=(0, 0), delta=0):
        self.vm = vm = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        self.delta = delta
        self.w, self.h = size
        self.length = self.w * self.h
        vm.mem_map(0x400000 + delta, 0x300000)
        vm.mem_map(DATA, 0x130000)
        vm.mem_map(PIXELS - 128, (self.length + 4351) & ~4095)
        code, self.labels = edges._emit(CODE, FramedViewport(*size))
        vm.mem_write(CODE + delta, code)
        vm.mem_write(edges.clip.GAME_DATA_GLOBAL + delta, word(DATA))
        vm.mem_write(DATA + 0x222E0, struct.pack("<4I", *world, *scroll))
        vm.mem_write(FRAME - 4, word(SURFACE))
        vm.mem_write(SURFACE, struct.pack("<HHI", *size, PIXELS))
        # Count calls and force a clobbered EBP in the native overlay stub.
        vm.mem_write(edges.clip.NATIVE_TARGETS["minimap"] + delta,
                     b"\xff\x05" + word(SURFACE + 16) + b"\x31\xed\xc3")

    def run(self, label, **values):
        vm = self.vm
        for name, value in dict(ebp=FRAME, esp=STACK, **values).items():
            vm.reg_write(getattr(x, "UC_X86_REG_" + name.upper()), value)
        vm.mem_write(STACK, word(STOP))
        vm.emu_start(self.labels[label] + self.delta, STOP, timeout=10000000)
        assert vm.reg_read(x.UC_X86_REG_EIP) == STOP
        assert vm.reg_read(x.UC_X86_REG_ESP) == STACK + 4
        assert vm.reg_read(x.UC_X86_REG_EBP) == FRAME
        return vm.reg_read(x.UC_X86_REG_EAX)

    def render(self, pixels, overlays):
        vm = self.vm
        vm.mem_write(PIXELS - 16, b"<" * 16 + pixels + b">" * 16)
        vm.mem_write(SURFACE + 16, word(0))
        vm.mem_write(FRAME + 28, word(0))
        regs = [x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX,
                x.UC_X86_REG_EDX, x.UC_X86_REG_ESI, x.UC_X86_REG_EDI]
        for i, reg in enumerate(regs):
            vm.reg_write(reg, 300 + i)
        vm.reg_write(x.UC_X86_REG_EFLAGS, 0x447)
        self.run("margins")
        assert [vm.reg_read(reg) for reg in regs] == list(range(300, 306))
        assert vm.reg_read(x.UC_X86_REG_EFLAGS) == 0x447
        assert vm.mem_read(FRAME + 28, 4) == word(1)
        assert vm.mem_read(SURFACE + 16, 4) == word(overlays)
        assert vm.mem_read(PIXELS - 16, 16) == b"<" * 16
        assert vm.mem_read(PIXELS + len(pixels), 16) == b">" * 16
        return vm.mem_read(PIXELS, len(pixels))


@unittest.skipUnless(uc, "Unicorn is required for 32-bit instruction execution")
class MapEdges(unittest.TestCase):
    def test_only_exposed_space_fades_and_four_frame_edges_stay_intact(self):
        for size, world, scroll, margins in (
            ((832, 672), (10, 8), (0, 0), (64, 64, 64, 64)),
            ((900, 1182), (13, 17), (0, 0), (2, 2, 31, 31)),
            ((900, 1182), (100, 100), (87, 83), (0, 4, 0, 62)),
            ((3840, 2160), (50, 50), (0, 17), (288, 288, 0, 16)),
        ):
            with self.subTest(size=size, world=world):
                w, h = size
                a, b, t, u = margins
                left, right, top, bottom = 32 + a, w - 32 - b, 16 + t, h - 16 - u
                source = bytearray(b"\xf4" * (w * h))
                for y in range(top, bottom):
                    source[y*w+left:y*w+right] = bytes([4+y % 180]) * (right-left)
                m = Machine(size, world, scroll, 0x1000000)
                data = m.render(source, 1)
                self.assertEqual(m.render(source, 1), data)
                self.assertEqual(data[:16*w], source[:16*w])
                self.assertEqual(data[-16*w:], source[-16*w:])
                for y in range(16, h - 16):
                    row = data[y*w:(y+1)*w]
                    self.assertEqual(row[:32] + row[-32:], b"\xf4" * 64)
                    self.assertNotIn(244, row[32:-32])
                    if top <= y < bottom:
                        self.assertEqual(row[left:right], source[y*w+left:y*w+right])
                    if y < top-32 or y >= bottom+32:
                        self.assertEqual(row[32:-32], b"\1" * (w-64))
                    if a > 32:
                        self.assertEqual(row[32:left-32], b"\1" * (a-32))
                        self.assertEqual(row[right+32:-32], b"\1" * (b-32))
                if a >= 32:
                    # Each eight-pixel band has strictly less terrain moving out.
                    for start, direction in ((left-1, -1), (right, 1)):
                        counts = [sum(data[y*w+start+direction*i] != 1
                                      for y in range(top, bottom) for i in range(d, d+8))
                                  for d in range(0, 32, 8)]
                        self.assertTrue(counts[0] > counts[1] > counts[2] > counts[3] > 0)

    def test_no_margin_or_invalid_world_is_a_no_op(self):
        for world in ((12, 10), (100, 100), (0, 5), (10, 101), (0xFFFFFFFF, 3)):
            m = Machine((832, 672), world)
            original = bytes(range(256)) * (m.length // 256)
            self.assertEqual(m.render(original, 0), original)
        m = Machine((832, 672), (5, 5))
        for at, value in ((FRAME-4, 0), (SURFACE, 0), (SURFACE+4, 0),
                          (SURFACE+4, 0xFFFFFF00), (edges.clip.GAME_DATA_GLOBAL, 0)):
            prev = bytes(m.vm.mem_read(at, 4))
            m.vm.mem_write(at, word(value))
            self.assertEqual(m.render(original, 0), original)
            m.vm.mem_write(at, prev)

    def test_rendered_fog_cannot_reveal_terrain(self):
        m = Machine((832, 672), (1, 1))
        fog = b"\1" * m.length
        self.assertEqual(m.render(fog, 1), fog)

    def test_tile_origins_and_mouse_inverse_at_both_sides(self):
        for size, world in (((832, 672), (1, 1)), ((832, 672), (10, 8)),
                            ((900, 1182), (13, 17)), ((3840, 2160), (50, 50))):
            for delta in (0, 0x1000000):
                m = Machine(size, world, delta=delta)
                for i, (axis, border, register) in enumerate((("x", 32, "ebx"), ("y", 16, "edx"))):
                    pad = max(0, size[i] // 2 - border - world[i]*32)
                    self.assertEqual(m.run("pad." + axis), pad)
                    for index in (0, 1, (size[i]-2*border-1)//64):
                        m.vm.mem_write(FRAME - 52 - i*4, word(index))
                        m.vm.mem_write(FRAME + (28, 16)[i], word(index))
                        pixel = min(size[i]-border-1, border + pad + 64*index)
                        self.assertEqual(m.run("paint." + axis), pixel)
                        m.run("present")
                        self.assertEqual(m.vm.reg_read((x.UC_X86_REG_EAX, x.UC_X86_REG_EBX)[i]), pixel)
                    for rel in (-1, 0, 63, 64, world[i]*64-1, world[i]*64):
                        raw = border + pad + rel
                        cell = m.run("guard." + axis, **{register: raw})
                        self.assertEqual(cell < world[i], 0 <= rel < world[i]*64)
                        if cell < world[i]:
                            self.assertEqual(m.run("lookup." + axis, edx=raw-border), rel)
                            self.assertEqual(cell, rel//64)

    def test_pixel_guard_rejects_both_fades_at_the_first_and_last_pixel(self):
        for size, world in (((832, 672), (1, 1)), ((3266, 1080), (50, 50)), ((3440, 1440), (50, 50))):
            for delta in (0, 0x1000000):
                m = Machine(size, world, delta=delta)
                start = CODE + 0x802
                length = edges.gate.AXIS_BYTES
                data = bytearray(edges.gate.world_gate(FramedViewport(*size), start, start + 2*length + 11,
                                                       small_world=True))
                for i, axis in enumerate("xy"):
                    pos = (i+1)*length - 22
                    branch = edges.maps._branch(0xE8, start+pos, m.labels["guard." + axis])
                    data[pos:pos+8] = branch + b"\x90"*3
                m.labels["pixel"] = start - 2
                m.vm.mem_write(start - 2 + delta, b"\x9c\x60" + data)
                x = (size[0] - world[0]*64)//2
                y = max(16, (size[1] - world[1]*64)//2)
                for px in (32, x-1, x, x+world[0]*64-1, x+world[0]*64, size[0]-33):
                    for py in (16, y, size[1]-17):
                        valid = x <= px < x+world[0]*64 and y <= py < y+world[1]*64
                        self.assertEqual(m.run("pixel", ebx=px, edx=py, esi=DATA), int(valid))

    def test_only_the_incremental_caller_retains_the_fade(self):
        for delta in (0, 0x1000000):
            m = Machine((832, 672), (10, 8), delta=delta)
            vm = m.vm
            stub, caller, fill = CODE+0x800, CODE+0x900, CODE+0xA00
            vm.mem_write(stub + delta, edges._clear(stub, caller, fill))
            vm.mem_write(fill + delta, b"\xff\x05" + word(SURFACE+16) + b"\xc2\x08\x00")
            for offset, count in ((1, 1), (0, 1), (-1, 2)):
                vm.mem_write(FRAME + 32, word(caller + delta + offset))
                vm.mem_write(STACK, word(STOP) + word(9) + word(1) + word(99))
                vm.reg_write(x.UC_X86_REG_EAX, SURFACE)
                vm.reg_write(x.UC_X86_REG_ESP, STACK)
                vm.reg_write(x.UC_X86_REG_EBP, FRAME)
                vm.emu_start(stub + delta, STOP, count=20)
                self.assertEqual(vm.reg_read(x.UC_X86_REG_EIP), STOP)
                self.assertEqual(vm.reg_read(x.UC_X86_REG_EAX), SURFACE)
                self.assertEqual(vm.reg_read(x.UC_X86_REG_ESP), STACK+12)
                self.assertEqual(vm.mem_read(SURFACE+16, 4), word(count))

    def test_animated_scan_stops_before_padding(self):
        for world, scroll in (((10, 8), (0, 0)), ((100, 100), (42, 18))):
            m = Machine((832, 672), world, scroll)
            for i, axis in enumerate("xy"):
                limit = min(world[i], scroll[i] + (12, 10)[i])
                for index in (limit-1, limit):
                    if i:
                        m.run("scan.y", eax=scroll[i], edi=index)
                    else:
                        m.run("scan.x", eax=DATA, edx=scroll[i], ebx=index)
                    self.assertEqual(bool(m.vm.reg_read(x.UC_X86_REG_EFLAGS) & 64), index == limit)


if __name__ == "__main__":
    unittest.main()
