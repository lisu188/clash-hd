"""Verify the executed frame and surrounding pixels without loading the game."""

from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import test_complete_center_backdrop as fixtures
from src.patcher import battle_hd_complete_trim as recipe
from src.patcher import complete_center_trim as trim

bg = trim.bg


def lookup(source, target, *, dim=False):
    colors = [tuple(target[i:i+3]) for i in range(0, 1024, 4)]
    result = []
    for i in range(0, 1024, 4):
        color = source[i:i+3]
        if dim:
            color = [c * 3 // 4 for c in color]
        result.append(min(range(256), key=lambda k: sum((a - b)**2 for a, b in zip(color, colors[k]))))
    return bytes(result)


def reference(snapshot, source, target):
    """Independent per-pixel model. Bounds and original seam locations are fixed."""
    output = bytearray(snapshot.translate(fixtures.reference(source, target)))
    paint = lookup(source, target)
    shadow = lookup(target, target, dim=True)
    for y in range(276, 804):
        for x in range(600, 1320):
            inner = max(640 - x, x - 1279, 300 - y, y - 779)
            outer = max(606 - x, x - 1313, 282 - y, y - 797)
            i = y * 1920 + x
            if inner <= 0:
                continue
            if outer > 0:
                passes = 1 + (outer <= 3) + (outer == 1)
            elif inner <= 2:
                passes = 2 + (inner == 1)
            else:
                u, v = x - 606, y - 282
                if v < 16 or v >= 500:
                    sx = u if u < 351 else u - 68 if u < 676 else u + 1212
                    sy = v if v < 16 else v + 564
                else:
                    sx = u if u < 32 else u + 1212
                    sy = v if v < 155 else v - 36
                output[i] = paint[snapshot[sy * 1920 + sx]]
                continue
            for _ in range(passes):
                output[i] = shadow[output[i]]
    return bytes(output)


class Layout(unittest.TestCase):
    def test_patch_geometry(self):
        self.assertTrue(recipe.STAGE.endswith("-haze-trim-validation"))
        self.assertLess(len(recipe.STAGE), 512)
        self.assertEqual(recipe.parent.STAGE, recipe.STAGE.replace("-trim-validation", "-validation"))
        self.assertNotEqual(recipe.parent.CANDIDATE_SHA256, recipe.CANDIDATE_SHA256)
        self.assertEqual(trim.WINDOW, (640, 300, 1280, 780))
        left, top, right, bottom = trim.FRAME
        self.assertEqual((left + right, top + bottom), (1920, 1080))
        self.assertLessEqual(trim.CODE + len(trim.emit()), trim.LIMIT)
        touched = set()
        for va, old, new, purpose in trim.trim_edits():
            self.assertTrue(old and purpose)
            self.assertNotEqual(old, new)
            self.assertEqual(len(old), len(new))
            span = set(range(va, va + len(old)))
            self.assertFalse(touched & span)
            touched.update(span)

    def test_exact_native_border_coverage_without_caption(self):
        used = set()
        for sx, sy, dx, dy, width, height in trim.strips():
            for y in range(height):
                for x in range(width):
                    i, j = sx + x, sy + y
                    self.assertTrue(0 <= i < 1920 and 0 <= j < 1080)
                    self.assertTrue(i < 32 or i >= 1888 or j < 16 or j >= 1064)
                    self.assertFalse(j >= 1064 and 798 <= i < 1122)
                    point = (dx + x, dy + y)
                    self.assertNotIn(point, used)
                    used.add(point)
        expected = {(x, y) for x in range(606, 1314) for y in range(282, 798)
                    if x < 638 or x >= 1282 or y < 298 or y >= 782}
        self.assertEqual(used, expected)

    def test_invalid_stencils_and_original_fail_closed(self):
        for dest, source in (
            ((-1, 0, 1, 1), None), ((1919, 1079, 2, 1), None),
            ((639, 300, 2, 1), None), ((645, 290, 1, 11), None),
            ((638, 302, 2, 3), (800, 1064)), ((638, 302, 2, 3), (320, 32)),
        ):
            with self.subTest(dest=dest, source=source), self.assertRaises(ValueError):
                trim._rectangle(bg._Code(trim.CODE), "unsafe", dest, source)
        with self.assertRaises(ValueError):
            recipe._install(b"unknown")
        with self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown", "1920x1080")


@unittest.skipUnless(fixtures.uc, "Unicorn is required for 32-bit instruction execution")
class FrameExecution(unittest.TestCase):
    def make(self, delta):
        env = fixtures.Backdrop()
        env.initialize(delta)
        env.original = random.Random(703).randbytes(bg.PIXELS)
        env.vm.mem_write(env.DATA, env.original)
        for va, old, new, _ in trim.trim_edits():
            self.assertEqual(bytes(env.vm.mem_read(va + delta, len(old))), old)
            env.vm.mem_write(va + delta, new)
        return env

    def test_relocated_entry_palette_changes_and_exit(self):
        delta = 0x600000
        env = self.make(delta)
        vm = env.vm
        env.call("enter")
        for factor in (5, 11, 5):
            target = fixtures.palette(factor)
            expected = reference(env.original, env.source, target)
            vm.mem_write(env.PALETTE, target)
            previous = bytes(vm.mem_read(env.DATA, bg.PIXELS))
            env.call("fade", EAX=bg.PRIMARY + delta, EDX=env.PALETTE)
            self.assertTrue(bytes(vm.mem_read(bg.SHADED + delta, bg.PIXELS)) == expected)
            self.assertEqual(env.blit[-4:], list(bg.EXTERIOR))
            self.assertTrue(bytes(vm.mem_read(bg.SNAPSHOT + delta, bg.PIXELS)) == env.original)
            screen = bytes(vm.mem_read(env.DATA, bg.PIXELS))
            for y in range(1080):
                start, end = y * 1920, (y + 1) * 1920
                row = expected[start:end]
                if 300 <= y < 780:
                    row = row[:640] + previous[start+640:start+1280] + row[1280:]
                self.assertEqual(screen[start:end], row, y)
            # Reuse and a mirror draw must never accumulate another shadow.
            env.call("fade", EAX=bg.PRIMARY + delta, EDX=env.PALETTE)
            self.assertTrue(bytes(vm.mem_read(env.DATA, bg.PIXELS)) == screen)
            env.call("margin")
            self.assertTrue(bytes(vm.mem_read(env.DATA, bg.PIXELS)) == expected)
        env.call("leave")
        self.assertTrue(bytes(vm.mem_read(env.DATA, bg.PIXELS)) == env.original)
        self.assertEqual(vm.mem_read(bg.READY + delta, 4), bytes(4))

    def test_exact_write_coverage_even_when_the_shadow_is_black(self):
        # A shadow painted on black can leave the same palette index behind.
        # Record the writes themselves using a black snapshot and two black palettes.
        delta = 0x600000
        env = self.make(delta)
        vm = env.vm
        start = bg.SHADED + delta
        touched = bytearray(bg.PIXELS)

        def mark(vm, access, address, size, value, user_data):
            offset = address - start
            self.assertTrue(0 <= offset <= bg.PIXELS - size)
            touched[offset:offset+size] = b"\x01" * size

        vm.mem_write(bg.ACTIVE + delta, fixtures.dword(1))
        vm.reg_write(fixtures.x86.UC_X86_REG_EBP, bg.BASE + delta)
        vm.reg_write(fixtures.x86.UC_X86_REG_ESP, env.SP)
        vm.hook_add(fixtures.uc.UC_HOOK_MEM_WRITE, mark, begin=start, end=start + bg.PIXELS - 1)
        end = trim.FINISH + delta + len(trim.STORE_READY)
        vm.emu_start(trim.FINISH + delta, end, timeout=10_000_000)
        self.assertEqual(vm.reg_read(fixtures.x86.UC_X86_REG_EIP), end)
        self.assertEqual(vm.reg_read(fixtures.x86.UC_X86_REG_ESP), env.SP)
        self.assertEqual(vm.mem_read(bg.READY + delta, 4), fixtures.dword(1))
        self.assertEqual(touched.count(1), 72960)
        for y in range(1080):
            expected = bytearray(1920)
            if 276 <= y < 804:
                expected[600:1320] = b"\x01" * 720
            if 300 <= y < 780:
                expected[640:1280] = bytes(640)
            self.assertEqual(touched[y*1920:(y+1)*1920], expected, y)
        self.assertTrue(bytes(vm.mem_read(start, bg.PIXELS)) == bytes(bg.PIXELS))

    def test_irregular_menu_outlines_remain_native(self):
        env = self.make(0)
        expected = env.original.translate(fixtures.reference(env.source, env.source))
        for action in bg.ACTIONS:
            env.call("menu", action)
            self.assertTrue(env.published[-1] == expected)
            self.assertTrue(bytes(env.vm.mem_read(env.DATA, bg.PIXELS)) == env.original)
        self.assertEqual(env.vm.mem_read(trim.PAINT, 512), bytes(512))

    def test_rejected_owner_never_gets_a_frame(self):
        env = self.make(0)
        env.call("enter")
        env.vm.mem_write(bg.VALID_ACTIVE, b"\x31\xc0\xc3")
        # A fade outside a validated owner must not touch the previous screen.
        env.call("fade", EAX=bg.PRIMARY, EDX=env.PALETTE)
        self.assertFalse(env.blit)
        self.assertEqual(env.vm.mem_read(trim.PAINT, 512), bytes(512))
        self.assertTrue(bytes(env.vm.mem_read(env.DATA, bg.PIXELS)) == env.original)


if __name__ == "__main__":
    unittest.main()
