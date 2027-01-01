"""CPU-only checks for the packed 640x480 player turn image on the HD map."""

import hashlib
import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import complete_center_turn as turn, framed_backdrop as framed


SITE, CODE, LIMIT = 0x40A8D6, 0x631C00, 0x632000
CAPTIONS, TEXT = (0x40A985, 0x40A9B2, 0x40A9E2), 0x40C150
PACKED = hashlib.shake_256(b"synthetic turn rows").digest(640 * 480)


class TurnEditTests(unittest.TestCase):
    def test_post_decode_call_and_all_three_languages(self):
        self.assertEqual((turn.SITE, turn.CODE, turn.LIMIT), (SITE, CODE, LIMIT))
        edits = {}
        for site, old, new, purpose in turn.coordinate_edits():
            self.assertTrue(purpose)
            self.assertEqual(len(old), len(new))
            self.assertNotIn(site, edits)
            edits[site] = old, new
        self.assertEqual(set(edits), {SITE, *CAPTIONS, CODE})
        padding, body = edits[CODE]
        self.assertEqual(padding, bytes(len(body)))
        self.assertGreater(len(body), 0)
        self.assertLessEqual(CODE + len(body), LIMIT)
        for site in (SITE, *CAPTIONS):
            old, new = edits[site]
            if site == SITE:
                self.assertEqual(old, b"\xb8\x06\0\0\0")
            else:
                self.assertEqual(old, struct.pack("<Bi", 0xE8, TEXT - site - 5))
            opcode, displacement = struct.unpack("<Bi", new)
            self.assertEqual(opcode, 0xE8)
            self.assertIn(site + 5 + displacement, range(CODE, CODE + len(body)))


@unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
class TurnSurfaceTests(unittest.TestCase):
    def test_centered_pixels_index_zero_margins_and_return(self):
        # The packed image occupies the first 160 HD rows. The remaining
        # bytes represent a stale map and must disappear on every edge.
        matte = bytes(1920 * 300)
        rows = (bytes(640) + PACKED[i:i + 640] + bytes(640) for i in range(0, len(PACKED), 640))
        expected = matte + b"".join(rows) + matte
        for delta, flags in ((0, 0x203), (0x12000000, 0x646)):
            with self.subTest(delta=hex(delta), flags=hex(flags)):
                actual = self.exercise(delta=delta, flags=flags)
                if actual != expected:
                    index = next(i for i, (a, b) in enumerate(zip(actual, expected)) if a != b)
                    self.fail(f"wrong turn pixel at ({index % 1920}, {index // 1920})")

    def test_original_and_other_surface_sizes_untouched(self):
        for size in ((640, 480), (1920, 480), (640, 1080), (1080, 1920)):
            with self.subTest(size=size):
                self.exercise(size=size)

    def test_missing_and_wrapping_buffers_bypass(self):
        for mode in ("no_surface", "no_pixels", "wrap"):
            with self.subTest(mode=mode):
                self.exercise(mode=mode, delta=0x12000000, flags=0x647)

    def test_caption_bounds_and_native_tail_call(self):
        for caption in CAPTIONS:
            for delta in (0, 0x12000000):
                for size, mode in (((1920, 1080), "valid"), ((640, 480), "valid"),
                                   ((1920, 480), "valid"), ((640, 1080), "valid"),
                                   ((1920, 1080), "no_surface"), ((1920, 1080), "no_pixels"),
                                   ((1920, 1080), "wrap")):
                    with self.subTest(caption=hex(caption), delta=hex(delta), size=size, mode=mode):
                        self.exercise(site=caption, size=size, mode=mode, delta=delta, flags=0x647)

    def test_expanded_turn_rows_and_caption_for_presets_and_custom_sizes(self):
        for width, height in ((800, 600), (802, 602), (1024, 768), (1280, 720), (1280, 960),
                              (1366, 768), (1918, 1078), (2560, 1440), (3440, 1440), (3840, 2160)):
            size = width, height
            x, y = (width - 640) // 2, (height - 480) // 2
            with self.subTest(size=size):
                target = bytearray(width * height)
                for row in range(480):
                    at = (row + y) * width + x
                    target[at:at+640] = PACKED[640*row:640*(row+1)]
                actual = self.exercise(size=size, canvas=size, flags=0x647, delta=0x12000000)
                self.assertTrue(actual == target, "picture or margins differ")
                for site in CAPTIONS:
                    self.exercise(site=site, size=size, canvas=size)

    def test_framed_turn_leaves_unrelated_surfaces_and_caption_arguments_alone(self):
        canvas = 1366, 768
        for size, mode in (((640, 480), "valid"), ((1366, 766), "valid"), ((1364, 768), "valid"),
                           (canvas, "no_surface"), (canvas, "no_pixels"), (canvas, "wrap")):
            for site in (SITE, *CAPTIONS):
                with self.subTest(site=hex(site), size=size, mode=mode):
                    self.exercise(site=site, size=size, canvas=canvas, mode=mode, delta=0x12000000)

    def exercise(self, *, site=SITE, size=(1920, 1080), mode="valid", delta=0, flags=0x203, canvas=None):
        import unicorn as uc
        from unicorn import x86_const as x

        cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(0x400000 + delta, 0x240000)
        cpu.mem_map(0x800000, 0x3000)
        if canvas:
            g = framed.geometry(framed.maps.FramedViewport(*canvas), 0x810000, 0x900000)
            code, calls = framed.turn_adapter(CODE, g)
            self.assertEqual([va for va, *_ in calls], [SITE, *CAPTIONS])
            cpu.mem_write(CODE + delta, code)
            for va, old, target, purpose in calls:
                self.assertTrue(purpose)
                self.assertIn(target, range(CODE, CODE + len(code)))
                expected = bytes.fromhex("b806000000") if va == SITE else struct.pack("<Bi", 0xE8, TEXT - va - 5)
                self.assertEqual(old, expected)
                cpu.mem_write(va + delta, framed.maps._branch(0xE8, va, target))
        else:
            for address, _, code, _ in turn.coordinate_edits():
                cpu.mem_write(address + delta, code)
        expected_size = canvas or (1920, 1080)
        surface = 0 if mode == "no_surface" else 0x800000
        pixels = {"no_pixels": 0, "wrap": 0xFFF00000}.get(mode, 0x900040)
        cpu.mem_write(0x5202E0 + delta, struct.pack("<I", surface))
        if surface:
            cpu.mem_write(surface, struct.pack("<HHI", *size, pixels))
            cpu.mem_protect(surface, 0x1000, uc.UC_PROT_READ)
        length = size[0] * size[1]
        left_guard, right_guard = b"\xA7" * 64, b"\x7A" * 64
        if mode == "valid" and site == SITE:
            mapped = (length + 128 + 4095) & ~4095
            cpu.mem_map(pixels - 64, mapped)
            frame = PACKED + b"\xD3" * (length - len(PACKED))
            cpu.mem_write(pixels - 64, left_guard + frame + right_guard)
            if size != expected_size:
                cpu.mem_protect(pixels - 64, mapped, uc.UC_PROT_READ)

        sp = 0x802000
        regs = (x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP)
        values = (0x111, 0x222, 0x333, 0x444, 0x555, 0x666)
        for reg, value in zip(regs, values):
            cpu.reg_write(reg, value)
        caption = site in CAPTIONS
        if caption:
            # Arguments at the CALL site, followed by two stack canaries.
            args = (0, 639, 370, 3, 0x815000, 0x816000, 0x12345678, 0x87654321)
            cpu.mem_write(sp, struct.pack("<8I", *args))
        else:
            cpu.mem_write(sp, b"sentinel")
        cpu.reg_write(x.UC_X86_REG_ESP, sp)
        cpu.reg_write(x.UC_X86_REG_EFLAGS, flags)
        cpu.reg_write(x.UC_X86_REG_EAX, 0xDEADBEEF)
        end = delta + (TEXT if caption else site + 5)
        cpu.emu_start(site + delta, end, count=3_500_000)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), end)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EAX), 0xDEADBEEF if caption else 6)
        if caption:
            self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), sp - 4)
            if mode == "valid" and size == expected_size:
                args = (0, size[0] - 1, (size[1] - 480) // 2 + 370, *args[3:])
            self.assertEqual(struct.unpack("<9I", cpu.mem_read(sp - 4, 36)),
                             (site + delta + 5, *args))
        else:
            self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), sp)
            self.assertEqual(cpu.mem_read(sp, 8), b"sentinel")
        self.assertEqual(tuple(cpu.reg_read(reg) for reg in regs), values)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EFLAGS), flags)
        self.assertEqual(cpu.mem_read(0x5202E0 + delta, 4), struct.pack("<I", surface))
        if mode == "valid" and not caption:
            self.assertEqual(cpu.mem_read(pixels - 64, 64), left_guard)
            self.assertEqual(cpu.mem_read(pixels + length, 64), right_guard)
            result = cpu.mem_read(pixels, length)
            if size != expected_size:
                self.assertTrue(result == frame)
            return result


if __name__ == "__main__":
    unittest.main()
