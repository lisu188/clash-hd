"""Exercise the menu loader call with synthetic buttons or a local MAIN.S32."""

import hashlib
from importlib.util import find_spec
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_campaign as recipe, campaign_label as label
from hd_layout_asset_composition import decode_sprite

ARCHIVE = None
ROWS = ((0x5C1F - 4096, 133), (0x7D51 - 4096, 156))


class CampaignStage(unittest.TestCase):
    def test_only_the_main_menu_load_call(self):
        self.assertEqual(label.hook(recipe.CODE)[:3], (0x447A6A, bytes.fromhex("e821e0fbff"), recipe.CODE))
        self.assertTrue(recipe.STAGE.endswith("-haze-campaign-validation"))
        self.assertLessEqual(len(recipe.STAGE), 512)
        self.assertNotEqual(recipe.parent.STAGE, recipe.STAGE)
        self.assertNotEqual(recipe.parent.CANDIDATE_SHA256, recipe.CANDIDATE_SHA256)
        self.assertIn("src/patcher/campaign_label.py", recipe.source_hashes())
        with self.assertRaises(ValueError):
            recipe._install(b"unknown predecessor")
        with self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown executable", "1920x1080")


@unittest.skipUnless(find_spec("unicorn"), "requires Unicorn")
class CampaignButton(unittest.TestCase):
    def run_call(self, pixels, *, language=1, delta=0, code=recipe.CODE, fault=None):
        import unicorn as uc
        from unicorn import x86_const as x

        cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        table, data, stack = 0x900000, 0x904000, 0x91FF00
        cpu.mem_map(0x400000 + delta, 0x300000)
        cpu.mem_map(table, 0x20000)
        cpu.mem_write(data, pixels)
        cpu.mem_write(0x511130 + delta, bytes([language]))
        cpu.mem_write(table + 0x1000, struct.pack("<III", data, 36, 89450))
        for index, record in ((7, 0x5A21), (10, 0x76DA)):
            sprite = table + 0x2000 + index * 32
            cpu.mem_write(table + 4 * index, struct.pack("<I", sprite))
            cpu.mem_write(sprite + 10, struct.pack("<I", data + record + 10 - 4096))
        if fault is not None:
            cpu.mem_write(table + fault, bytes(4))

        # Stand in for the loader only. Return its register values with
        # the direction flag set so an unbalanced save/restore is visible.
        cpu.mem_write(0x405A90 + delta, b"\xb8" + struct.pack("<I", table) + b"\xfd\xc3")
        cpu.mem_write(0x447A6A + delta, struct.pack("<Bi", 0xE8, code - 0x447A6F))
        cpu.mem_write(code + delta, label.emit(code))
        cpu.reg_write(x.UC_X86_REG_ESP, stack)
        cpu.reg_write(x.UC_X86_REG_EFLAGS, 0x247)
        registers = (x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX, x.UC_X86_REG_EBP,
                     x.UC_X86_REG_ESI, x.UC_X86_REG_EDI)
        for i, register in enumerate(registers):
            cpu.reg_write(register, 100 + i)
        cpu.emu_start(0x447A6A + delta, 0x447A6F + delta, count=600000)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), 0x447A6F + delta)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EAX), table)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), stack)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EFLAGS), 0x647)
        self.assertEqual([cpu.reg_read(r) for r in registers], list(range(100, 106)))
        return bytes(cpu.mem_read(data, len(pixels)))

    def test_center_ink_and_insert_g_in_both_states(self):
        original = bytearray([50]) * (89450 - 4096)
        expected = original.copy()
        for pressed, (start, pitch) in enumerate(ROWS):
            height = 11 - pressed
            # Include the dot above i, the p descender and the edge shades.
            shifts = [(40 + 3*pressed, -1), (52, -1), (60, -2), (61, -2),
                      (75, -3), (87, -3), (95, -3), (100, 7), (101, 7),
                      (107 - pressed, 7), (108 - pressed, 7)]
            for y in range(-3, height):
                at = start + pitch*y
                for x, move in shifts:
                    if (y < 0 and x != 95) or (y >= height - 3 and x != 75):
                        continue
                    ink = 119 if x == 108 - pressed else 115
                    original[at+x] = expected[at+x+move-pressed] = ink
            # Rightmost bit is the right edge of the newly drawn letter.
            rows = [25, 54] + [102] * (height - 7) + [54, 22, 6, 76, 56]
            for y, row in enumerate(rows):
                at = start + pitch*y + 97 - pressed
                for bit in range(7):
                    if row & (64 >> bit):
                        expected[at+bit] = 115
        # Use the synthetic allocation's fingerprint only for this fixture.
        checksum = 0x811C9DC5
        for byte in original:
            checksum = (checksum ^ byte) * 0x1000193 & 0xFFFFFFFF
        source = bytes(original)
        self.assertEqual(self.run_call(source), source)
        with patch.object(label, "PAYLOAD_FNV32", checksum):
            for args in ({}, dict(code=0x66D6DC, delta=0x12000000)):
                self.assertEqual(self.run_call(source, **args), bytes(expected))
            for language in (0, 2):
                self.assertEqual(self.run_call(source, language=language), source)
            for fault in (0x1000, 0x1004, 0x1008, 7*4, 10*4, 0x2000 + 10*32 + 10):
                self.assertEqual(self.run_call(source, fault=fault), source)
            for other in (source[:-1] + b"!", bytes(expected)):
                self.assertEqual(self.run_call(other), other)

    def test_installed_english_button_pixels(self):
        if ARCHIVE is None:
            self.skipTest("local --maximum-res path not supplied")
        with ARCHIVE.open("rb") as stream:
            stream.seek(3626462)
            member = stream.read(89450)
        self.assertEqual(hashlib.sha256(member).hexdigest(),
                         "1ba2f28aa80133cc4be6bbd03baacbbfb9228a28c7530ef87c6f059158fedcbb")
        fixed = member[:4096] + self.run_call(member[4096:])
        for index, count, digest in (
                (7, 357, "8e5ce548f884aa9fef9f241dda9241cf2922cbed429eaef9cccef1e39d7e6e76"),
                (10, 318, "6bdbabeb0f08a6c0247d5dc8ad117e46c1c7795f81fc9be08f68263354e20a98")):
            before, after = (decode_sprite(data, index) for data in (member, fixed))
            self.assertEqual((after.width, after.height), (154, 33))
            ink = [(x, y) for y in range(10, 24) for x in range(34, 117)
                   if after.pixels[y * after.width + x] == 115]
            xs, ys = zip(*ink)
            self.assertEqual(min(xs), after.width - 1 - max(xs), "unequal Campaign side margins")
            self.assertLessEqual(abs(min(ys) + max(ys) - (after.height - 1)), 1)
            # Also keep the visual weight of the strokes and their edge
            # shades within half a pixel of the oval's horizontal center.
            strokes = [x for y in range(10, 24) for x in range(34, 117)
                       if after.pixels[y * after.width + x] >= 115]
            self.assertAlmostEqual(sum(strokes) / len(strokes), (after.width - 1) / 2, delta=0.5)
            changed = [i for i, pair in enumerate(zip(before.pixels, after.pixels)) if pair[0] != pair[1]]
            self.assertEqual(len(changed), count)
            self.assertTrue(all(39 <= i % 154 < 116 and 10 <= i // 154 < 24 for i in changed))
            self.assertEqual(hashlib.sha256(bytes(after.pixels)).hexdigest(), digest)
        for index in (1, 4, 13, 16, 19, 22, 25, 28, 31, 34):
            self.assertEqual(decode_sprite(member, index), decode_sprite(fixed, index))


if __name__ == "__main__":
    if "--maximum-res" in sys.argv:
        pos = sys.argv.index("--maximum-res")
        ARCHIVE = Path(sys.argv[pos + 1])
        del sys.argv[pos:pos + 2]
    unittest.main()
