"""Synthetic dialog frames for the native battle roster right-click hook."""

from importlib.util import find_spec
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_group_preview as parent
from src.patcher import battle_hd_complete_lead_info as recipe
from src.patcher import complete_center_barracks as barracks
from src.patcher import complete_center_lead_info as panel


class RecipeTests(unittest.TestCase):
    def test_isolated_stage_and_authentication(self):
        self.assertEqual(recipe.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(recipe.STAGE, parent.STAGE.removesuffix("-validation") + "-leadinfo-validation")
        self.assertEqual(recipe.REVISION, "complete_hd_tactical_lead_info_1080_v2")
        self.assertIn("src/patcher/complete_center_lead_info.py", recipe.source_hashes())
        with patch.object(parent, "build_candidate") as build, self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown", "1920x1080")
        build.assert_not_called()
        with self.assertRaises(ValueError):
            recipe._install(bytes(2093056))
        with patch.object(recipe, "source_hashes", return_value={}), patch.object(recipe.pe, "_identity"):
            with self.assertRaisesRegex(ValueError, "authenticated army preview"):
                recipe.issue(b"", b"", {}, "")

    def test_dialog_poll_scoped_help_sites_and_unused_padding_only(self):
        edits = {va: (old, new) for va, old, new, purpose in recipe.coordinate_edits()}
        self.assertEqual(set(edits), {0x41CE6B, 0x6306D0, 0x44E4D2, 0x44E5DC})
        self.assertEqual(edits[panel.SITE][0], bytes.fromhex("e860370400"))
        self.assertEqual(edits[panel.ALLOCATE][0], bytes.fromhex("b8bc000000"))
        self.assertEqual(edits[panel.TEXT][0], bytes.fromhex("e86fd8fbff"))
        self.assertFalse(any(edits[panel.CODE][0]))
        self.assertLessEqual(panel.CODE + len(edits[panel.CODE][1]), panel.LIMIT)
        for va, _, code, _ in barracks.coordinate_edits():
            self.assertTrue(va + len(code) <= panel.CODE or va >= panel.LIMIT)
        for _, old, new, purpose in recipe.coordinate_edits():
            self.assertTrue(purpose)
            self.assertNotEqual(old, new)
            self.assertEqual(len(old), len(new))


@unittest.skipUnless(find_spec("unicorn"), "requires x86 Unicorn")
class RosterTests(unittest.TestCase):
    def run_cell(self, *, side=0, slot=0, dx=16, dy=32, point=None, shift=0,
                 language=1, kind=7, buttons=2, count=None, delta=0, bad=None):
        import unicorn as uc
        from unicorn import x86_const as x

        cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(0x400000 + delta, 0x240000)
        cpu.mem_map(0x800000, 0x10000)
        sp = 0x808000
        for va, _, code, _ in recipe.coordinate_edits():
            cpu.mem_write(va + delta, code)

        def put(at, value):
            cpu.mem_write(at, struct.pack("<I", value & 0xFFFFFFFF))

        ox, oy = 679, 369
        left = ox + (371 if side else 18) + slot % 4 * 48
        top = oy + 110 + slot // 4 * 76
        px, py = point or (left + dx, top + dy)
        put(sp + 0xF0, ox)
        put(sp + 0xEC, oy)
        base = 0x804000
        put(sp + (0x110 if side else 0x114), 0 if bad == "base" else base)
        put(sp + (0x104 if side else 0x108), slot + 1 if count is None else count)
        cpu.mem_write(base, b"\xff" * 372)
        cpu.mem_write(base + 31*slot, struct.pack("<H", kind))
        put(panel.OWNER + delta, 0 if bad == "owner" else panel.PROMPT + delta)
        put(panel.DRAW + delta, 0 if bad == "surface" else panel.PRIMARY + delta)
        put(panel.PRIMARY + delta, 0x01E00280 if bad == "size" else 0x04380780)
        put(panel.CURSOR + 0x24 + delta, px << shift)
        put(panel.CURSOR + 0x28 + delta, py << shift)
        put(panel.SHIFT + delta, shift)
        put(panel.LANGUAGE + delta, language)
        table = panel.NAME_TABLE[0] + delta + 12
        names = [panel.NAME_TEXT[0] + delta + i*16 for i in range(3)]
        if kind < 35:
            put(panel.TYPES + 88*kind + delta, 0 if bad == "table" else table)
        for i, name in enumerate(names):
            put(table + i*4, 0 if bad == "name" and i == language else name)

        regs = [x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP, x.UC_X86_REG_ESP,
                x.UC_X86_REG_EFLAGS]
        initial = [panel.CURSOR + delta, 11, 12, 0, 14, 15, 16, sp, 0x203]
        for reg, value in zip(regs, initial):
            cpu.reg_write(reg, value)
        calls, entries = [], []
        for target in (panel.POLL, panel.HELP):
            cpu.mem_write(target + delta, b"\xc3")

        def observe(cpu, address, size, data):
            if address == panel.POLL + delta:
                calls.append("poll")
                # The input snapshot must come from this poll.
                put(panel.CURSOR + 0x2C + delta, buttons)
                cpu.reg_write(regs[0], 91)
            if address == panel.HELP + delta:
                calls.append("help")
                entry = cpu.reg_read(regs[0])
                entries.append(struct.unpack("<4h4I", cpu.mem_read(entry, 24)))
                for reg in regs[:7]:
                    cpu.reg_write(reg, 0)
                cpu.reg_write(regs[-1], 0x246)

        cpu.hook_add(uc.UC_HOOK_CODE, observe)
        end = panel.SITE + 5 + delta
        cpu.emu_start(panel.SITE + delta, end, count=200)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), end)
        self.assertEqual([cpu.reg_read(reg) for reg in regs], [91] + initial[1:])
        self.assertEqual(calls, ["poll", "help"] if entries else ["poll"])
        if entries:
            self.assertEqual(entries, [(left, top, left + 32, top + 63, *names, 0xFFFFFFFF)])
        return bool(entries)

    def label(self, delta=0, *, other=False, span=(178, 31), size=None, pixels=0x880000):
        """Replay the two shared native call frames, including a different caller."""
        import unicorn as uc
        from unicorn import x86_const as x

        cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(0x400000 + delta, 0x240000)
        cpu.mem_map(0x800000, 0x100000)
        sp, surface = 0x808000, 0x804000
        entry = sp + 0x64
        for va, _, code, _ in recipe.coordinate_edits():
            cpu.mem_write(va + delta, code)
        code = next(code for va, _, code, _ in recipe.coordinate_edits() if va == panel.CODE)
        calls = [panel.CODE + i + 5 for i in range(len(code) - 4)
                 if code[i] == 0xE8 and panel.CODE + i + 5 + struct.unpack_from("<i", code, i+1)[0] == panel.HELP]
        self.assertEqual(len(calls), 1)
        caller = calls[0] + delta + int(other)

        def put(at, value):
            cpu.mem_write(at, struct.pack("<I", value))

        def get(at):
            return struct.unpack("<I", cpu.mem_read(at, 4))[0]

        put(sp + 0x60, caller)
        put(sp + 0x2C, entry)
        start = (1064, 511, 1064 + span[0], 511 + span[1])
        offsets = (0x18, 0x34, 0x3C, 0x38)
        for offset, value in zip(offsets, start):
            put(sp + offset, value)
        cpu.mem_write(entry, struct.pack("<4h4I", 1050, 479, 1082, 542, 1, 2, 3, 0xFFFFFFFF))
        regs = [x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP, x.UC_X86_REG_ESP,
                x.UC_X86_REG_EFLAGS]
        initial = [9, 8, 7, 6, 5, surface, entry, sp, 0x243]
        for reg, value in zip(regs, initial):
            cpu.reg_write(reg, value)
        cpu.emu_start(panel.ALLOCATE + delta, panel.ALLOCATE + 5 + delta, count=200)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), panel.ALLOCATE + 5 + delta)
        self.assertEqual([cpu.reg_read(reg) for reg in regs], [0xBC] + initial[1:])
        bounds = tuple(get(sp + off) for off in offsets)
        accepted = not other and 0 <= span[0] <= 512 and 0 <= span[1] <= 64
        self.assertEqual(bounds, (1080, 551, 1096 + span[0], 563 + span[1]) if accepted else start)
        self.assertEqual(get(entry + 20), 0xFFFF if accepted else 0xFFFFFFFF)

        w, h = size or (bounds[2]-bounds[0]+1, bounds[3]-bounds[1]+1)
        cpu.mem_write(surface, struct.pack("<HHI", w, h, pixels))
        guard = 0x87FFF0
        data = b"\x7e" * (w*h + 32)
        cpu.mem_write(guard, data)
        cpu.mem_write(sp-12, struct.pack("<3I", 0, 0, 2))
        cpu.reg_write(x.UC_X86_REG_ESP, sp-12)
        cpu.emu_start(panel.TEXT + delta, panel.DRAW_TEXT + delta, count=200000)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), panel.DRAW_TEXT + delta)
        self.assertEqual([cpu.reg_read(reg) for reg in regs], [0xBC] + initial[1:7] + [sp-16, 0x243])
        self.assertEqual(get(sp-16), panel.TEXT + 5 + delta)
        self.assertEqual(get(sp-4), 2)
        painted = accepted and 17 <= w <= 529 and 13 <= h <= 77 and pixels == 0x880000
        self.assertEqual((get(sp-12), get(sp-8)), (8, 6) if painted else (0, 0))
        if painted:
            rows = [bytes(w), bytes([0]) + bytes([48])*(w-2) + bytes([0])]
            middle = bytes([0, 48]) + bytes([31])*(w-4) + bytes([48, 0])
            data = data[:16] + b"".join(rows + [middle]*(h-4) + rows[::-1]) + data[-16:]
        self.assertEqual(bytes(cpu.mem_read(guard, len(data))), data)

    def test_scoped_name_plate_and_native_fallback(self):
        for delta in (0, 0x2000000):
            self.label(delta)
            self.label(delta, other=True)
            self.label(delta, span=(512, 64))
        self.label(span=(513, 32))
        self.label(span=(178, 65))

    def test_unusable_scratch_surface_never_receives_a_frame(self):
        for size in ((16, 30), (530, 30), (250, 12), (250, 78)):
            self.label(size=size)
        self.label(pixels=0)
        self.label(pixels=0xFFFFFF00)

    def test_both_rosters_all_slots_languages_and_loaded_bases(self):
        for delta in (0, 0x2000000):
            for side, count in enumerate((10, 12)):
                for slot in range(count):
                    with self.subTest(delta=delta, side=side, slot=slot):
                        self.assertTrue(self.run_cell(side=side, slot=slot, delta=delta,
                                                     language=slot % 3, shift=slot % 4))

    def test_inclusive_corners_and_gutters(self):
        for side in (0, 1):
            self.assertTrue(self.run_cell(side=side, dx=0, dy=0, kind=0))
            self.assertTrue(self.run_cell(side=side, dx=32, dy=63, kind=34))
            for dx, dy in ((-1, 0), (0, -1), (33, 5), (10, 64), (47, 75)):
                self.assertFalse(self.run_cell(side=side, dx=dx, dy=dy))

    def test_empty_slots_buttons_and_invalid_inputs_preserve_the_left_path(self):
        for kwargs in (dict(slot=6, count=6), dict(count=0), dict(count=11),
                       dict(side=1, count=13), dict(count=-1), dict(kind=0xFFFF),
                       dict(kind=35), dict(language=3), dict(shift=32),
                       dict(point=(916, 461)), dict(point=(994, 461)),
                       dict(point=(-1, 500)), dict(point=(1920, 510)),
                       dict(buttons=0), dict(buttons=1), dict(buttons=3)):
            with self.subTest(kwargs=kwargs):
                self.assertFalse(self.run_cell(**kwargs))

    def test_wrong_owner_surface_or_name_declines_help(self):
        for bad in ("owner", "base", "size", "surface", "table", "name"):
            with self.subTest(bad=bad):
                self.assertFalse(self.run_cell(bad=bad))


if __name__ == "__main__":
    unittest.main()
