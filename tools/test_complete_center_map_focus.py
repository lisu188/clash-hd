"""Ordinary-map focus, detail placement and predecessor checks without game files."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_south as parent
from src.patcher import battle_hd_complete_focus as recipe
from src.patcher import complete_center_map_focus as focus
from src.patcher import complete_center_south as south
from src.patcher import complete_single_footer as footer
from src.patcher import complete_center_ai_present as ai


class RecipeTests(unittest.TestCase):
    def test_isolated_stage_and_authentication(self):
        self.assertEqual(recipe.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(recipe.STAGE, parent.STAGE.removesuffix("-validation") + "-mapfocus-validation")
        self.assertEqual(recipe.REVISION, "complete_hd_tactical_map_focus_1080_v1")
        self.assertIn("src/patcher/complete_center_map_focus.py", recipe.source_hashes())
        with patch.object(parent, "build_candidate") as build, self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown", "1920x1080")
        build.assert_not_called()
        with self.assertRaises(ValueError):
            recipe._install(bytes(2093056))
        with patch.object(recipe, "source_hashes", return_value={}), patch.object(recipe.pe, "_identity"):
            with self.assertRaisesRegex(ValueError, "authenticated southern frame"):
                recipe.issue(b"", b"", {}, "")

    def test_only_expected_sites_and_free_padding(self):
        self.assertEqual(recipe.coordinate_edits(), focus.coordinate_edits() + footer.coordinate_edits())
        edits = {va: (old, new) for va, old, new, purpose in recipe.coordinate_edits()}
        self.assertEqual(len(edits), 14)
        for va, data in ((0x40DC94, "3b9ee8220200"), (0x408D40, "e84b190100"),
                         (0x42391E, "e86d6dffff"), (0x441066, "e82596fdff"),
                         (0x44133E, "e84d93fdff"), (0x42CC12, "e8e92e2000"),
                         (0x42CDBB, "e8402d2000"), (0x42CD1F, "e8eb2d2000"),
                         (0x41FE39, "894c2410894c2420"),
                         (0x420316, "b880020000"), (0x42033D, "b8e0010000")):
            self.assertEqual(edits[va][0], bytes.fromhex(data))
        self.assertEqual(edits[0x420316][1], struct.pack("<BI", 0xB8, 1920))
        self.assertEqual(edits[0x42033D][1], struct.pack("<BI", 0xB8, 1080))
        self.assertEqual(edits[0x631800][0], bytes(len(edits[0x631800][1])))
        self.assertLessEqual(max(va + len(old) for va, old, *_ in ai.coordinate_edits()), 0x631800)
        self.assertLessEqual(0x631800 + len(edits[0x631800][1]), 0x631C00)
        for _, old, new, purpose in recipe.coordinate_edits():
            self.assertTrue(purpose)
            self.assertNotEqual(old, new)
            self.assertEqual(len(old), len(new))


@unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
class FocusCPU(unittest.TestCase):
    GAME, STACK, TABLE, SPRITE = 0x800000, 0x830000, 0x840000, 0x850000

    def machine(self, delta, *, edits=None):
        import unicorn as uc
        from unicorn import x86_const as x
        self.delta = delta
        self.regs = (x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                     x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP, x.UC_X86_REG_ESP, x.UC_X86_REG_EFLAGS)
        self.ip = x.UC_X86_REG_EIP
        self.cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        self.cpu.mem_map(0x400000 + delta, 0x240000)
        self.cpu.mem_map(self.GAME, 0x60000)
        for va, _, code, _ in recipe.coordinate_edits() if edits is None else edits:
            self.cpu.mem_write(va + delta, code)

    def start(self, pc, end, eax, ebx, ecx=100, count=120):
        regs = (eax & 0xFFFFFFFF, ebx & 0xFFFFFFFF, ecx, 0x9999, self.GAME,
                0x11223344, 0x55443322, self.STACK, 0x646 if self.delta else 0x202)
        for reg, value in zip(self.regs, regs):
            self.cpu.reg_write(reg, value)
        self.cpu.emu_start(pc + self.delta, end + self.delta, count=count)
        self.assertEqual(self.cpu.reg_read(self.ip), end + self.delta)
        return regs, tuple(self.cpu.reg_read(reg) for reg in self.regs)

    def minimap(self, width, height, x, y, before, expected):
        self.cpu.mem_write(self.GAME + 0x222DC, struct.pack("<6i", -888, width, height, *before, -999))
        self.cpu.mem_write(self.STACK, b"sentinel")
        regs, after = self.start(0x40DC94, 0x40DCF1 if before == expected else 0x40DCE7, y, x)
        self.assertEqual(regs, after)
        self.assertEqual(self.cpu.mem_read(self.GAME + 0x222DC, 24),
                         struct.pack("<6i", -888, width, height, *expected, -999))
        self.assertEqual(self.cpu.mem_read(self.STACK, 8), b"sentinel")

    def test_clicked_tile_at_center_or_nearest_bound(self):
        for delta in (0, 0x12000000):
            self.machine(delta)
            self.minimap(100, 100, 65, 32, (51, 23), (51, 24))
            self.minimap(100, 100, 65, 32, (51, 24), (51, 24))
            self.minimap(50, 50, 49, 49, (21, 33), (21, 34))
            self.minimap(50, 50, 49, 49, (21, 34), (21, 34))
            for w, h in ((1, 1), (12, 50), (100, 9), (29, 16), (30, 17), (50, 50), (100, 100)):
                for t in range(max(w, h)):
                    x, y = t % w, h - 1 - t % h
                    expected = max(0, min(w - 29, x - 14)), max(0, min(h - 16, y - 8))
                    self.minimap(w, h, x, y, (0, 0), expected)

    def test_invalid_dimension_or_tile_never_moves_either_axis(self):
        self.machine(0x10000000)
        for w, h, x, y in ((50, 50, 50, 25), (50, 50, 25, 50), (100, 100, -1, 29),
                           (100, 100, 5, -1), (100, 100, 2147483647, 0), (100, 100, 5, -2147483648),
                           (0, 50, 0, 2), (-1, 50, 0, 0), (50, 0, 3, 0), (50, 101, 28, 8), (101, 50, 30, 25)):
            self.minimap(w, h, x, y, (3, 4), (3, 4))

    def mouse(self, x, y, shift):
        self.cpu.mem_write(self.delta + 0x544CFC, struct.pack("<ii", x << shift, y << shift))
        self.cpu.mem_write(self.delta + 0x54512C, bytes([shift]))

    @staticmethod
    def origin(x, y, w, h):
        if not (0 <= x < 1920 and 0 <= y < 1080) or w > 1856 or h > 984:
            return (1920 - w) // 2, (1080 - h) // 2

        def anchor(pos, size, gap, low, high):
            start = pos + gap if pos + gap + size <= high else pos - gap - size
            return max(low, min(start, high - size))

        return anchor(x, w, 32, 32, 1888), anchor(y, h, 16, 16, 1000)

    def test_map_portrait_and_battle_tips_follow_pointer_and_preserve_arguments(self):
        for delta in (0, 0x13000000):
            self.machine(delta)
            for site in (0x408D40, 0x42391E, 0x441066, 0x44133E, 0x42CC12, 0x42CDBB, 0x42CD1F):
                target, w, h = (0x431940, 188, 75) if site == 0x42CD1F else (0x41A690, 201, 116)
                for x, y, shift in ((47, 1025, 2), (1216, 371, 0), (0, 0, 2), (1919, 1079, 0),
                                    (1880, 22, 1), (1655, 868, 2), (1656, 869, 2), (-1, 200, 1)):
                    with self.subTest(site=hex(site), x=x, y=y, delta=delta):
                        self.mouse(x, y, shift)
                        self.cpu.mem_write(self.STACK, b"argument")
                        regs, after = self.start(site, target, 100, self.TABLE, ecx=0x1177)
                        left, top = self.origin(x, y, w, h)
                        self.assertEqual(after, (left, regs[1], regs[2], top, *regs[4:7], self.STACK - 4, regs[-1]))
                        self.assertEqual(self.cpu.mem_read(self.STACK - 4, 12),
                                         struct.pack("<I", site + 5 + delta) + b"argument")
                        self.assertTrue(32 <= left <= 1888 - w and 16 <= top <= 1000 - h)
                        if x >= 0:
                            self.assertFalse(left <= x < left + w and top <= y < top + h)

    def test_building_save_draw_and_restore_share_pointer_relative_locals(self):
        for delta in (0, 0x14000000):
            self.machine(delta)
            for w, h in ((247, 134), (248, 135), (1, 1), (1920, 1080), (0, 134),
                         (247, 1081), (1921, 138), (65535, 0), (None, 1), (None, None)):
                for x, y in ((1552, 849), (1660, 870), (0, 0), (1919, 1079)):
                    with self.subTest(w=w, h=h, x=x, y=y):
                        self.mouse(x, y, 2)
                        frame = bytearray(range(80))
                        struct.pack_into("<I", frame, 12, self.TABLE if h is not None else 0)
                        self.cpu.mem_write(self.STACK, bytes(frame))
                        self.cpu.mem_write(self.TABLE, struct.pack("<I", self.SPRITE if w is not None else 0))
                        self.cpu.mem_write(self.SPRITE, struct.pack("<HH", w or 0, h or 0))
                        regs, after = self.start(0x41FE39, 0x41FE41, 0xBC, 0x5555)
                        self.assertEqual(regs, after)
                        valid = w and h and w <= 1920 and h <= 1080
                        left, top = self.origin(x, y, w, h) if valid else (100, 100)
                        struct.pack_into("<I", frame, 16, left)
                        struct.pack_into("<I", frame, 32, top)
                        self.assertEqual(self.cpu.mem_read(self.STACK, len(frame)), frame)

    def test_single_southern_edge_only_changes_the_nonplayable_strip(self):
        for delta in (0, 0x12000000):
            for origin, guard in ((34, 1), (33, 1), (34, 0)):
                self.machine(delta, edits=south.coordinate_edits())
                for site, old, code, _ in footer.coordinate_edits():
                    self.assertEqual(self.cpu.mem_read(delta + site, len(old)), old)
                    self.cpu.mem_write(delta + site, code)
                self.cpu.mem_write(delta + 0x5633C5, struct.pack("<BiB", 0xB8, guard, 0xC3))
                pixels = 0x900000
                self.cpu.mem_write(delta + 0x5202E0, struct.pack("<II", self.TABLE, self.GAME))
                self.cpu.mem_write(self.GAME + 0x222E0, struct.pack("<4i", 50, 50, 21, origin))
                self.cpu.mem_write(self.TABLE, struct.pack("<HHI", 1920, 1080, pixels))
                size = 1920 * 1080
                self.cpu.mem_map(pixels, (size + 4095) & ~4095)
                before = bytearray((bytes(range(251)) * (size // 251 + 1))[:size])
                for row in range(1032, 1040):
                    before[row * 1920 + 32:row * 1920 + 232] = bytes(200)
                self.cpu.mem_write(pixels, bytes(before))
                regs, after = self.start(0x5637D3, 0x5637D8, 151, 152, count=800000)
                self.assertEqual(after, (guard, *regs[1:]))
                expected = before.copy()
                if origin == 34 and guard:
                    seed = 0x496DC371
                    for y in range(24):
                        for x in range(32, 1696):
                            seed = (seed * 214013 + 2531011) & 0xFFFFFFFF
                            source = (1032 + ((seed >> 16) & 7)) * 1920 + x
                            expected[(1040 + y) * 1920 + x] = before[source] if seed >> 24 < 248 - 10 * y else 0
                self.assertTrue(self.cpu.mem_read(pixels, size) == expected, "map, command area or frame changed")


if __name__ == "__main__":
    unittest.main()
