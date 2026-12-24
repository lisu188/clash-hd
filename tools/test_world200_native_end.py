"""Name the result of a 200x200 game before the program closes, in the game's three languages."""

from importlib.util import find_spec
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.world200 import native_end as end
from src.world200.generator import generate_world
from tools.test_world200_native_start import RecordingPlan, word

STACK = 0x200000


def plan():
    result = RecordingPlan(generate_world(13))
    end.install(result)
    return result


class Texts(unittest.TestCase):
    def test_every_ending_has_a_text_in_every_language(self):
        self.assertEqual(set(end.ENDINGS), {"victory", "defeat"})
        back = {code: letter for letter, code in end.LETTERS.items()}
        for name, (_site, before, texts) in end.ENDINGS.items():
            self.assertEqual(bytes.fromhex(before)[0], 0xE8)
            blob = end.texts(name)
            self.assertEqual((len(texts), len(blob)), (3, 3 * end.TEXT_BYTES))
            for n, text in enumerate(texts):
                row = blob[n * end.TEXT_BYTES:(n + 1) * end.TEXT_BYTES]
                line, zero, rest = row.partition(b"\0")
                self.assertTrue(zero and not rest.strip(b"\0"))
                self.assertNotIn(b"%", line)
                self.assertEqual(line.decode("latin-1").translate(back), text)

    def test_every_line_fits_between_the_tears_of_the_paper(self):
        # The scroll's own font is proportional. On the 2026-12-24 pictures the widest of
        # these lines keeps clear of both tears, and one more word would touch them.
        for _site, _before, texts in end.ENDINGS.values():
            for text in texts:
                lines = text.split("\n")
                self.assertEqual(len(lines), 4, text)
                self.assertLessEqual(max(map(len, lines[1:3])), 19, text)
                self.assertLessEqual(max(map(len, (lines[0], lines[3]))), 27, text)

    def test_a_defeat_does_not_count_castles_or_troops(self):
        # After a surrender the map still shows them, so the text has to be true there too.
        for text in end.ENDINGS["defeat"][2]:
            for word in ("castle", "troops", "zamk\u00f3w", "wojsk", "Burg", "Truppen"):
                self.assertNotIn(word, text)

    def test_only_the_two_calls_are_replaced(self):
        result = plan()
        self.assertEqual({va for va in result.chunks if va < 0x500000}, {0x451187, 0x4510F3})


@unittest.skipUnless(find_spec("unicorn"), "requires unicorn==2.1.4")
class Announce(unittest.TestCase):
    def finish(self, name, language, delta):
        import unicorn
        from unicorn import x86_const as x86
        result = plan()
        cpu = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
        cpu.mem_map(0x400000 + delta, 0x500000)
        cpu.mem_map(STACK - 0x1000, 0x2000)
        for va, (chunk, fields) in result.chunks.items():
            code = bytearray(chunk)
            for at in fields:
                struct.pack_into("<I", code, at, struct.unpack_from("<I", code, at)[0] + delta)
            cpu.mem_write(va + delta, bytes(code))
        cpu.mem_write(end.LANGUAGE + delta, bytes([language]))
        ids = {n: getattr(x86, "UC_X86_REG_E" + n) for n in ("AX", "BX", "CX", "DX", "SI", "DI", "BP", "SP")}
        values = dict(AX=0x544CD8, BX=2, CX=3, DX=0x32, SI=5, DI=6, BP=7, SP=STACK)
        for n, value in values.items():
            cpu.reg_write(ids[n], value)
        seen = []

        def stub(cpu, at, _size, _data):
            seen.append((at - delta, cpu.reg_read(ids["AX"]), cpu.reg_read(ids["DX"])))
            if at - delta == end.MESSAGE:
                seen[-1] += (bytes(cpu.mem_read(seen[-1][1], end.TEXT_BYTES)),)

        for va in (end.MESSAGE, end.HIDE_POINTER):
            cpu.mem_write(va + delta, bytes.fromhex("31c0 31d2 c3") if va == end.MESSAGE else b"\xc3")
            cpu.hook_add(unicorn.UC_HOOK_CODE, stub, begin=va + delta, end=va + delta)
        site = end.ENDINGS[name][0]
        cpu.emu_start(site + delta, site + 5 + delta, timeout=5_000_000, count=1000)
        self.assertEqual(cpu.reg_read(x86.UC_X86_REG_EIP), site + 5 + delta)
        self.assertEqual({n: cpu.reg_read(ids[n]) for n in ids}, values)
        return seen

    def test_the_result_is_shown_before_the_pointer_is_hidden(self):
        for delta in (0, 0x1000000):
            for name in end.ENDINGS:
                for language, row in ((0, 0), (1, 1), (2, 2), (3, 0), (255, 0)):
                    with self.subTest(name=name, language=language, delta=hex(delta)):
                        message, pointer = self.finish(name, language, delta)
                        blob = end.texts(name)[row * end.TEXT_BYTES:][:end.TEXT_BYTES]
                        self.assertEqual((message[0], message[2], message[3]), (end.MESSAGE, end.SCROLL, blob))
                        self.assertEqual(pointer, (end.HIDE_POINTER, 0x544CD8, 0x32))


if __name__ == "__main__":
    unittest.main()