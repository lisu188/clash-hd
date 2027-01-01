"""Source-only backdrop execution. All maps and palettes here are synthetic."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.patcher import battle_hd_complete_backdrop as recipe
from src.patcher import battle_hd_complete_choice as prompt
from src.patcher import battle_hd_complete_notices as messages
from src.patcher import complete_center_backdrop as hd
from src.patcher import complete_center_notices as notices

try:
    import unicorn as uc
    from unicorn import x86_const as x86
except ImportError:
    uc = x86 = None


def dword(value):
    return struct.pack("<I", value)


def reference(source, target):
    """Nearest destination RGB index, resolving ties by the lowest index."""
    colors = [tuple(target[i:i+3]) for i in range(0, 1024, 4)]
    result = []
    for i in range(0, 1024, 4):
        r, g, b = source[i:i+3]
        fog = ((4*r + 3*g + b) // 16 + 8, (2*r + 5*g + b) // 16 + 12,
               (2*r + 3*g + 3*b) // 16 + 16)
        result.append(min(range(256), key=lambda k: sum((a - b)**2 for a, b in zip(colors[k], fog))))
    return bytes(result)


def palette(factor):
    return bytes(v for i in range(256) for v in (i, factor * i % 256, 255 - i, 0))


class Layout(unittest.TestCase):
    def test_adapter_and_coverage(self):
        code, labels = hd.emit()
        self.assertLess(hd.CODE + len(code), hd.LIMIT)
        self.assertEqual(len(code), len(hd.emit()[0]))
        self.assertIn("fade", labels)
        touched = set()
        for _, changes in hd.backdrop_edits():
            for va, old, new, purpose in changes:
                self.assertEqual(len(old), len(new))
                self.assertNotEqual(old, new)
                self.assertTrue(purpose)
                span = set(range(va, va + len(old)))
                self.assertFalse(touched & span)
                touched |= span
        self.assertEqual(sum((r-l+1)*(b-t+1) for l, t, r, b in hd.EXTERIOR),
                         hd.PIXELS - 640 * 480)
        self.assertEqual(hd.END - hd.SNAPSHOT, 2 * hd.PIXELS)
        self.assertTrue(recipe.STAGE.endswith("-haze-validation"))
        self.assertNotEqual(recipe.parent.CANDIDATE_SHA256, recipe.CANDIDATE_SHA256)

    def test_choice_uses_separate_space_and_requires_its_predecessor(self):
        choice = prompt.choice
        code, labels = choice.emit()
        self.assertLessEqual(choice.window.CODE + len(choice.window.emit()[0]), choice.CODE)
        self.assertLessEqual(choice.CODE + len(code), choice.window.LIMIT)
        self.assertLessEqual(choice.window.LEFT + 4, choice.TOKEN)
        self.assertLessEqual(choice.TOKEN + 4, choice.window.trim.PAINT)
        install, show, close = choice.edits()
        self.assertEqual(install[:3], (choice.CODE, bytes(len(code)), code))
        for edit, target, entry in ((show, choice.cursor.HIDE, "show_choice"),
                                    (close, choice.cursor.SHOW, "close_choice")):
            va, old, new, purpose = edit
            self.assertTrue(purpose)
            self.assertEqual(old, hd._branch(va, target))
            self.assertEqual(new, hd._branch(va, labels[entry]))
        self.assertTrue(prompt.STAGE.endswith("-haze-choice-validation"))
        self.assertNotEqual(prompt.CANDIDATE_SHA256, prompt.parent.CANDIDATE_SHA256)
        with self.assertRaises(ValueError):
            prompt._install(b"unknown")
        with self.assertRaises(ValueError):
            prompt.build_candidate(b"unknown", prompt.RESOLUTION)

    def test_notice_stage_rejects_unknown_images(self):
        from src.patcher import battle_hd_complete_end_turn as end
        self.assertIs(messages.parent, end)
        self.assertTrue(prompt.source_hashes().items() <= messages.source_hashes().items())
        self.assertTrue(messages.STAGE.endswith("-haze-start-validation"))
        self.assertNotEqual(messages.CANDIDATE_SHA256, prompt.CANDIDATE_SHA256)
        with self.assertRaises(ValueError):
            messages._install(b"unknown")
        with self.assertRaises(ValueError):
            messages.build_candidate(b"unknown", messages.RESOLUTION)

    def test_notice_hooks_keep_the_native_cursor_calls(self):
        choice = notices.choice
        code, labels = notices.emit()
        self.assertLessEqual(choice.window.CODE + len(choice.window.emit()[0]), notices.CODE)
        from src.patcher import battle_hd_complete_solo as solo
        self.assertLessEqual(notices.CODE + len(code), solo.CODE)
        install, *hooks = notices.edits()
        self.assertEqual(install[:3], (notices.CODE, bytes(len(code)), code))
        self.assertEqual(len({h[0] for h in hooks}), 8)
        for show, close, _ in notices.SITES:
            for va, original, entry in ((show, choice.cursor.HIDE, f"show_{show:x}"),
                                        (close, choice.cursor.SHOW, "close_notice")):
                self.assertIn((va, hd._branch(va, original), hd._branch(va, labels[entry])),
                              [row[:3] for row in hooks])

    def test_unrecognized_inputs_rejected(self):
        with self.assertRaises(ValueError):
            recipe._install(b"unknown")
        with self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown", "1920x1080")


@unittest.skipUnless(uc, "Unicorn is required for 32-bit instruction execution")
class Backdrop(unittest.TestCase):
    SP, STOP, HEADER, DATA, PALETTE = 0x2020000, 0x2000000, 0x2010000, 0x2100000, 0x2004000

    def initialize(self, delta=0):
        self.vm = vm = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        self.delta = delta
        vm.mem_map(hd.BASE + delta, (hd.END - hd.BASE + 4095) & ~4095)
        vm.mem_map(self.STOP, 0x400000)
        code, self.labels = hd.emit()
        vm.mem_write(hd.CODE + delta, code)
        for va in (hd.ENTER_NATIVE, hd.LEAVE_NATIVE, hd.VALID_ACTIVE):
            vm.mem_write(va + delta, bytes.fromhex("b801000000c3"))
        vm.mem_write(hd.BLIT + delta, bytes.fromhex("c21000"))
        vm.mem_write(hd.PUBLISH + delta, b"\xc3")
        self.blit = []
        self.published = []

        def observe(vm, address, _size, _):
            if address == hd.PUBLISH + delta:
                self.published.append(bytes(vm.mem_read(self.DATA, hd.PIXELS)))
            else:
                sp = vm.reg_read(x86.UC_X86_REG_ESP)
                right, bottom, left, top = struct.unpack("<4I", vm.mem_read(sp + 4, 16))
                self.assertEqual(vm.reg_read(x86.UC_X86_REG_EAX), self.HEADER)
                self.assertEqual(vm.reg_read(x86.UC_X86_REG_EDX), hd.PRIMARY + delta)
                self.assertEqual(vm.reg_read(x86.UC_X86_REG_EBX), left)
                self.assertEqual(vm.reg_read(x86.UC_X86_REG_ECX), top)
                self.blit.append((left, top, right, bottom))

        for va in (hd.BLIT, hd.PUBLISH):
            vm.hook_add(uc.UC_HOOK_CODE, observe, begin=va + delta, end=va + delta)
        self.source = palette(3)
        self.original = bytes(range(256)) * (hd.PIXELS // 256)
        vm.mem_write(self.DATA - 1, b"L" + self.original + b"R")
        vm.mem_write(self.HEADER, dword(0x04380780) + dword(self.DATA))
        vm.mem_write(self.HEADER + 0xB8, dword(hd.MEMORY_VTABLE + delta))
        vm.mem_write(hd.PRIMARY + delta, dword(0x04380780))
        vm.mem_write(hd.PRIMARY + delta + 0xD4, dword(8))
        vm.mem_write(hd.PRIMARY + delta + 0xDC, self.source)
        for va in (hd.PHYSICAL, hd.MAP):
            vm.mem_write(va + delta, dword(self.HEADER))
        vm.mem_write(hd.PHYSICAL_PIXELS + delta, dword(self.DATA))

    def call(self, name, callback=0, *, stack=None, **kwargs):
        vm, delta = self.vm, self.delta
        registers = dict(EAX=0x75, EDX=0x22, ECX=hd.MAP_OWNER + delta, EBX=20,
                         ESI=7, EDI=self.DATA, EBP=0x4444, ESP=self.SP)
        registers.update(kwargs)
        for key, value in registers.items():
            vm.reg_write(getattr(x86, "UC_X86_REG_" + key), value)
        vm.mem_write(self.SP, dword(self.STOP) + (stack if stack is not None else bytes(8) + dword(callback)))
        stop = hd.FADE + len(hd.FADE_HEAD) + delta if name == "fade" else self.STOP
        vm.emu_start(self.labels[name] + delta, stop, timeout=15_000_000)
        self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), stop)
        registers["ESP"] += -40 if name == "fade" else 4
        if name in ("enter", "leave"):
            registers["EAX"] = 1
        for key, value in registers.items():
            self.assertEqual(vm.reg_read(getattr(x86, "UC_X86_REG_" + key)), value, key)
        self.assertEqual(vm.mem_read(self.DATA - 1, 1), b"L")
        self.assertEqual(vm.mem_read(self.DATA + hd.PIXELS, 1), b"R")

    def test_relocated_castle_and_facility_switch(self):
        delta = 0x600000
        self.initialize(delta)
        vm = self.vm
        self.call("enter")
        vm.mem_write(hd.PRIMARY + delta + 0xDC, bytes(1024))
        for factor in (5, 11, 5):
            target = palette(factor)
            vm.mem_write(self.PALETTE, target)
            before = bytes(vm.mem_read(self.DATA, hd.PIXELS))
            self.call("fade", EAX=hd.PRIMARY + delta, EDX=self.PALETTE)
            expected = self.original.translate(reference(self.source, target))
            self.assertEqual(bytes(vm.mem_read(hd.SHADED + delta, hd.PIXELS)), expected)
            self.assertEqual(self.blit[-4:], list(hd.EXTERIOR))
            actual = bytes(vm.mem_read(self.DATA, hd.PIXELS))
            for y in range(1080):
                start, end = y * 1920, (y + 1) * 1920
                row = expected[start:end]
                if 300 <= y < 780:
                    row = row[:640] + before[start+640:start+1280] + row[1280:]
                self.assertEqual(actual[start:end], row, y)
            self.call("margin")
            self.assertEqual(bytes(vm.mem_read(self.DATA, hd.PIXELS)), expected)
        self.call("leave")
        self.assertEqual(bytes(vm.mem_read(self.DATA, hd.PIXELS)), self.original)
        self.call("fade", EAX=hd.PRIMARY + delta, EDX=self.PALETTE)
        self.assertEqual(len(self.blit), 12)

    def test_inactive_or_unrelated_fades_do_not_publish(self):
        self.initialize()
        self.call("fade", EAX=hd.PRIMARY, EDX=self.PALETTE)
        self.call("enter")
        self.call("fade", EAX=self.HEADER, EDX=self.PALETTE)
        self.call("fade", EAX=hd.PRIMARY, EDX=0)
        self.call("fade", EAX=hd.PRIMARY, EDX=self.PALETTE, EBX=0)
        self.vm.mem_write(hd.VALID_ACTIVE, b"\x31\xc0\xc3")
        self.call("fade", EAX=hd.PRIMARY, EDX=self.PALETTE)
        self.assertFalse(self.blit)
        self.assertEqual(self.vm.mem_read(self.DATA, hd.PIXELS), self.original)

    def test_menu_exit_repaints_only_live_terrain_after_recompose(self):
        delta = 0x600000
        self.initialize(delta)
        vm = self.vm
        vm.mem_write(hd.PRESENT + delta, b"\xc3")
        vm.mem_write(hd.RENDERER + delta, dword(hd.MAP_OWNER + delta))
        calls = []

        def observe(vm, _address, _size, _):
            names = ("EAX", "EBX", "ECX", "EDX")
            calls.append(tuple(vm.reg_read(getattr(x86, "UC_X86_REG_" + n)) for n in names))

        vm.hook_add(uc.UC_HOOK_CODE, observe, begin=hd.PRESENT + delta, end=hd.PRESENT + delta)
        vm.mem_write(hd.RECOMPOSE + delta, b"\xc3")
        self.call("return", EAX=0)
        vm.mem_write(hd.RENDERER + delta, dword(0))
        self.call("return", EAX=1)
        vm.mem_write(hd.RENDERER + delta, dword(hd.MAP_OWNER + delta))
        for field in (hd.PHASE, hd.ACTIVE):
            vm.mem_write(field + delta, dword(1))
            self.call("return", EAX=1)
            vm.mem_write(field + delta, dword(0))
        self.assertFalse(calls)
        self.call("return", EAX=1)
        self.assertEqual(calls, [(32, 1040, 1695, 1063)])
        self.assertEqual(vm.mem_read(self.DATA, hd.PIXELS), self.original)

    def prepare_choice(self, delta):
        choice = prompt.choice
        self.initialize(delta)
        vm = self.vm
        for va, before, after, _ in choice.window.trim.trim_edits():
            self.assertEqual(bytes(vm.mem_read(va + delta, len(before))), before)
            vm.mem_write(va + delta, after)
        code, labels = choice.emit()
        vm.mem_write(choice.CODE + delta, code)
        self.labels.update(labels)
        self.pointer = []

        def observe(_vm, address, _size, _):
            self.pointer.append((address - delta, len(self.published)))

        for va in (choice.cursor.HIDE, choice.cursor.SHOW):
            vm.mem_write(va + delta, b"\xc3")
            vm.hook_add(uc.UC_HOOK_CODE, observe, begin=va + delta, end=va + delta)
        vm.mem_write(self.SP + 0xe8, dword(hd.MAP_OWNER + delta))
        vm.mem_write(hd.RENDERER + delta, dword(hd.MAP_OWNER + delta))
        return choice

    def test_lead_or_auto_shades_only_the_published_map(self):
        for delta in (0, 0x600000):
            c = self.prepare_choice(delta)
            vm = self.vm
            self.call("show_choice", EFLAGS=0x646)
            self.assertEqual(self.published, [self.original.translate(reference(self.source, self.source))])
            self.assertEqual(vm.mem_read(self.DATA, hd.PIXELS), self.original)
            self.assertEqual(vm.mem_read(c.TOKEN + delta, 4), dword(self.HEADER))
            self.assertEqual(vm.mem_read(hd.ACTIVE + delta, 8), bytes(8))
            changed = self.original[::-1]
            vm.mem_write(self.DATA, changed)
            self.call("close_choice", EFLAGS=0x646)
            self.assertEqual(vm.mem_read(c.TOKEN + delta, 4), bytes(4))
            self.assertEqual(self.published[1:], [changed])
            self.assertEqual(self.pointer, [(c.cursor.HIDE, 0), (c.cursor.SHOW, 2)])
            self.call("close_choice")
            self.assertEqual(len(self.published), 2)

    def test_lead_or_auto_rejects_foreign_or_replaced_map(self):
        c = self.prepare_choice(0)
        vm = self.vm
        for address, invalid in ((self.SP + 0xe8, 0), (hd.PHASE, 1), (hd.ACTIVE, 3),
                                 (c.window.BOARD, 1), (hd.MAP, 0), (self.HEADER, 0x01E00280),
                                 (self.HEADER + 4, 0), (self.HEADER + 0xB8, 0), (hd.PRIMARY + 0xD4, 16)):
            prior = bytes(vm.mem_read(address, 4))
            vm.mem_write(address, dword(invalid))
            self.call("show_choice")
            self.assertEqual(vm.mem_read(c.TOKEN, 4), bytes(4))
            vm.mem_write(address, prior)
        self.assertFalse(self.published)
        for address, invalid in ((hd.RENDERER, 0), (self.HEADER + 4, self.DATA + 1)):
            self.call("show_choice")
            count = len(self.published)
            self.assertEqual(vm.mem_read(c.TOKEN, 4), dword(self.HEADER))
            previous = bytes(vm.mem_read(address, 4))
            vm.mem_write(address, dword(invalid))
            self.call("close_choice")
            self.assertEqual(vm.mem_read(c.TOKEN, 4), bytes(4))
            self.assertEqual(len(self.published), count)
            vm.mem_write(address, previous)
            self.assertEqual(vm.mem_read(self.DATA, hd.PIXELS), self.original)

    def test_notices_at_both_load_addresses(self):
        # Enter at each patched CALL. Offsets below come from the original
        # callers and include neither a return address nor a saved register.
        sites = ((0x4453C8, 0x4458A8, 4), (0x4464FA, 0x44689E, 180),
                 (0x446963, 0x446C64, 172), (0x446FAA, 0x4472D6, 184))
        for delta in (0, 0x600000):
            c = self.prepare_choice(delta)
            vm = self.vm
            for va, _, new, _ in notices.edits():
                vm.mem_write(va + delta, new + b"\xc3")
                self.labels[va] = va
            shade = self.original.translate(reference(self.source, self.source))
            owner = dword(hd.MAP_OWNER + delta)
            token = c.TOKEN + delta
            for show, close, offset in sites:
                stack = b"Z" * (offset - 4) + owner + b"Z" * 248
                self.published.clear()
                self.pointer.clear()
                self.call(show, stack=stack, EFLAGS=0x646)
                self.assertEqual(vm.mem_read(self.SP + 4, len(stack)), stack)
                self.assertEqual(self.published, [shade])
                self.assertEqual(vm.mem_read(self.DATA, hd.PIXELS), self.original)
                self.assertEqual(vm.mem_read(token, 4), dword(self.HEADER))
                self.assertEqual(vm.mem_read(hd.ACTIVE + delta, 8), bytes(8))

                vm.mem_write(hd.RENDERER + delta, dword(0x4617A0 + delta))
                self.call(show, stack=stack)
                self.call(close, EFLAGS=0x646)
                self.assertEqual(vm.mem_read(token, 4), dword(self.HEADER))
                vm.mem_write(hd.RENDERER + delta, owner)
                changed = self.original[::-1]
                vm.mem_write(self.DATA, changed)
                self.call(close, EFLAGS=0x646)
                self.assertEqual(self.published[1:], [changed])
                self.assertEqual(vm.mem_read(token, 4), bytes(4))
                self.assertEqual(self.pointer, [(c.cursor.HIDE, 0), (c.cursor.HIDE, 1),
                                                (c.cursor.SHOW, 1), (c.cursor.SHOW, 2)])
                vm.mem_write(self.DATA, self.original)

                # Neither a foreign renderer nor a live battlefield is a map.
                self.call(show, stack=bytes(256))
                vm.mem_write(c.window.BOARD + delta, dword(1))
                self.call(show, stack=stack)
                self.call(close)
                vm.mem_write(c.window.BOARD + delta, bytes(4))
                self.assertEqual(len(self.published), 2)
                self.assertEqual(vm.mem_read(token, 4), bytes(4))

    def test_menu_callback_owner_and_flags(self):
        self.initialize()
        expected = self.original.translate(reference(self.source, self.source))
        self.call("menu", 0)
        self.assertTrue(self.vm.reg_read(x86.UC_X86_REG_EFLAGS) & 64)
        self.call("menu", 0x400000)
        self.assertFalse(self.vm.reg_read(x86.UC_X86_REG_EFLAGS) & 64)
        self.call("menu", hd.ACTIONS[0], ECX=0)
        self.assertFalse(self.published)
        for action in hd.ACTIONS:
            self.call("menu", action)
            self.assertFalse(self.vm.reg_read(x86.UC_X86_REG_EFLAGS) & 64)
            self.assertEqual(self.vm.mem_read(self.DATA, hd.PIXELS), self.original)
        self.assertEqual(len(self.published), 3)
        for published in self.published:
            self.assertEqual(published, expected)


if __name__ == "__main__":
    unittest.main()
