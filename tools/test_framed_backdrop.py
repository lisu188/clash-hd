"""Exercise framed castles, parchment dialogs and encounters on synthetic displays."""
from pathlib import Path
import re
import struct
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).parent)]
from src.patcher import framed_backdrop as mod, framed_pages as menu_pages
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


class Pages(unittest.TestCase):
    def test_notice_adapter_matches_the_frozen_1080p_layout(self):
        from src.patcher import framed_notices

        original = framed_notices.notices
        entries = original.choice.emit()[1]
        code, controls = framed_notices.emit(
            original.CODE, SimpleNamespace(encounter=original.choice.TOKEN),
            dict(show_encounter=entries["show_choice"], close_encounter=entries["close_choice"]))
        install, *expected = original.edits()
        self.assertEqual(code, install[2])
        self.assertEqual(controls, expected)

    def test_notice_slot_rejects_modified_and_claimed_padding(self):
        from src.patcher import framed_notices

        region = dict(group="framed-castle-backdrop", va=0x6AFE00, offset=0x1000, old_hex="", new_hex="00"*512)
        info = dict(code_va=0x6B0000)
        first = dict(group="single-player-turns", offset=0x1000, new_hex="90"*277)
        self.assertEqual(framed_notices._padding([region, first], info), (0x6AFF40, 0x6B0000))
        for edits in ([dict(region, new_hex="00"*511+"01")], [region, dict(first, new_hex="90"*321)]):
            with self.assertRaisesRegex(ValueError, "padding"):
                framed_notices._padding(edits, info)

    def test_movies_menus_and_players_use_the_same_origin(self):
        for w, h in (*SIZES, (1366, 768), (1280, 720), (800, 2160), (3840, 600), (1920, 1080)):
            with self.subTest(width=w, height=h):
                left, top = (w - 640) // 2, (h - 480) // 2
                g = menu_pages.geometry(w, h, bg.STATE)
                code, controls = menu_pages.emit_pages(0x66D000, g)
                rows = {at: new for at, old, new, purpose in controls}
                self.assertEqual(len(rows), len(controls))
                # Multiplayer must call the installed Load adapters. The
                # corresponding 1080p address holds data in a Framed image.
                copy = mod.maps._code(left, top)[1]
                load = {site: mod.maps.PADDING for site in (0x448D5F, 0x448ED2, 0x4493F8)}
                load.update(dict.fromkeys((0x448D7E, 0x449389), copy))
                calls = {at: at + 5 + struct.unpack_from("<i", new, 1)[0]
                         for at, new in rows.items() if new[0] == 0xE8}
                for at, target in load.items():
                    self.assertEqual(calls[at], target, hex(at))
                for at in calls.keys() - load.keys():
                    self.assertIn(calls[at], range(0x66D000, 0x66D000 + len(code)), hex(at))
                # Skip only the startup call. Both movie players and the
                # native argument parser must remain available afterwards.
                depth, entry = 0x4013E7, 0x4479F0
                self.assertEqual(rows[depth], struct.pack("<BI", 0xBB, 8))
                before, = (old for at, old, _, _ in controls if at == entry)
                self.assertEqual(before, b"\xe8" + struct.pack("<i", 0x447840 - entry - 5))
                self.assertEqual(rows[entry], b"\x90" * 5)
                for leave in (0x4014EF, 0x447840, 0x4485C2, 0x461D98, 0x461F81):
                    self.assertFalse(any(at <= leave < at + len(new) for at, new in rows.items()))
                self.assertTrue(all(old != new and len(old) == len(new) and why
                                    for _, old, new, why in controls))
                self.assertLessEqual(len(code), 512)
                self.assertEqual(struct.unpack("<4i", rows[0x519A00]), (left, top, left + 640, top + 480))
                self.assertEqual(rows[0x4E9950], b"\x90\x90")
                for at, value in ((0x4622A9, top + 80), (0x4622BF, top + 100),
                                  (0x448019, left + 176), (0x448239, top + 129),
                                  (0x448DBB, top + 144), (0x4480CF, left + 356),
                                  (0x4480E5, top + 134), (0x451AED, h - 1), (0x451AFA, w - 1),
                                  (0x4052C2, h), (0x4054AC, w), (0x40520F, w * h)):
                    self.assertEqual(int.from_bytes(rows[at][-4:], "little"), value)
                if (w, h) == (1920, 1080):
                    from src.patcher import complete_center_pages as pages
                    from src.patcher import complete_center_story as story
                    from src.patcher import complete_center_window_places as places
                    reference = dict(places.place_edits()) | dict(pages.page_edits())
                    reference["intro"] = story.coordinate_edits()
                    fixed = {at: after for group in reference.values() for at, _, after, _ in group
                             if at < places.CODE and at != pages.SHADED}
                    self.assertEqual(set(rows), set(fixed) | {depth, entry})
                    for at, expected in fixed.items():
                        if expected[0] != 0xE8:
                            self.assertEqual(rows[at], expected, hex(at))

    @unittest.skipUnless(fixtures.uc, "Unicorn x86 CPU required")
    def test_return_to_title_and_movie_calls_at_both_load_addresses(self):
        from test_complete_center_map_menu import Emulated, dword, x86
        from src.patcher import complete_center_pages as pages
        from src.patcher import complete_center_window_places as places

        cpu = Emulated()
        for w, h, delta in ((1366, 768, 0), (802, 602, 0x600000), (3840, 2160, 0x600000)):
            vm = cpu.memory(delta)
            g = menu_pages.geometry(w, h, 0x66E000)
            code, edits = menu_pages.emit_pages(0x66D000, g)
            vm.mem_write(0x66D000 + delta, code)
            rows = {at: new for at, _, new, _ in edits}
            for at, new in rows.items():
                vm.mem_write(at + delta, new)

            def word(at, value=None):
                if value is not None:
                    vm.mem_write(at + delta, dword(value))
                return int.from_bytes(vm.mem_read(at + delta, 4), "little")

            left, top = (w - 640) // 2, (h - 480) // 2
            stack = cpu.STACK + 0x1000
            big, small = 0x580000 + delta, 0x581000 + delta
            # The native initializer takes its bit depth in EBX. With 16
            # it leaves the 8-bit primary null until the last intro exits.
            cpu.run_to(vm, 0x4013E7, 0x4013EC, delta, {}, {"EBX": 16}, None)
            self.assertEqual(vm.reg_read(x86.UC_X86_REG_EBX), 8)
            before = {"EAX": big, "EBX": 1, "ECX": small, "EDX": 7}
            cpu.run_to(vm, 0x4479F0, 0x4479F5, delta, {}, before, None)
            for name, value in before.items():
                self.assertEqual(vm.reg_read(getattr(x86, "UC_X86_REG_" + name)), value)
            word(pages.PICTURE, small)
            vm.mem_write(pages.STORE + delta, b"\xa3" + dword(pages.PICTURE + delta))
            cpu.run_to(vm, pages.STORE - 5, pages.STORE + 5, delta, {}, {"EAX": big}, None)
            self.assertEqual((word(pages.PICTURE), word(g.menu_picture)), (big, small))
            word(pages.WORK, big)
            vm.mem_write(big, struct.pack("<HH", w, h))
            word(0x5800B8, 0x582000 + delta)
            word(0x582000, 0x583000 + delta)
            seen = cpu.run_to(vm, 0x40BA83, 0x40BA89, delta, {0x583000: b"\xc3", pages.CLEAR: b"\xc3"},
                              {"EAX": big}, lambda vm, at: at)
            self.assertEqual(seen, [0x583000, pages.CLEAR])
            self.assertEqual((word(pages.PICTURE), word(pages.WORK), word(g.menu_picture)), (small, small, 0))

            def regs(vm, _at):
                return vm.reg_read(x86.UC_X86_REG_EAX), vm.reg_read(x86.UC_X86_REG_EBX)

            for at, target, eax, ebx in ((0x4657C9, places.NEW, 40 + 1024, 0),
                                         (0x4622D6, places.PLAY, 40, left + 100)):
                seen = cpu.run_to(vm, at, at + 5, delta, {target: b"\xc3"}, {"EAX": 40, "EBX": 0}, regs)
                self.assertEqual(seen, [(eax, ebx)])
            vm.mem_write(stack - 4 + 0x94, dword(296))
            cpu.run_to(vm, 0x462260, 0x462260 + len(rows[0x462260]),
                       delta, {}, {"EAX": 0x1234, "EDX": 168}, None)
            state = cpu.registers(vm)
            self.assertEqual((state["EBX"], state["ECX"]), (left + 80, top + 80))
            self.assertEqual(struct.unpack("<II", vm.mem_read(stack - 8, 8)), (left + 375, top + 247))


class Geometry(unittest.TestCase):
    def test_probe_checks_installed_minimap_helper(self):
        maps = mod.maps
        clip = maps.minimap.clip
        base = 0x400000
        start = maps.minimap.CAVE_RVA
        helper = maps.intersection.HELPER_RVA
        code = maps.intersection.VERTICAL_CLIP
        image = bytearray(start + len(clip.MINIMAP_CLIP_CAVE))
        hook = maps.minimap.HOOK_RVA
        image[hook:hook + len(clip.MINIMAP_CLIP_HOOK)] = clip.MINIMAP_CLIP_HOOK
        image[start:] = clip.MINIMAP_CLIP_CAVE
        image[helper:] = code
        view = SimpleNamespace(image_base=base, headers_size=16, sections=(), file_offset=lambda rva, n: rva)
        edits = [dict(va=base + helper, new_hex=code.hex())]
        with patch.object(maps.pe, "inspect_pe", return_value=view):
            probe = maps._probe(bytes(image), [], [], "test-validation", "1366x768", edits)
            checked = set()
            for address, value in re.findall(r"by\(([0-9a-f]+)\) != ([0-9a-f]+)", probe):
                rva = int(address, 16) - base
                self.assertEqual(int(value, 16), image[rva], hex(rva))
                checked.add(rva)
            self.assertTrue(set(range(start, len(image))) <= checked)
            image[helper] ^= 1
            with self.assertRaises(ValueError):
                maps._probe(bytes(image), [], [], "test-validation", "1366x768", edits)

    def test_exact_1080p_rails_and_castle_entry(self):
        g = shape((1920, 1080))
        self.assertEqual(list(mod.strips(g)), list(mod.trim.strips()))
        code, labels, clear = mod.emit(g, bg.CODE, ENTRIES)
        before, previous = bg.emit()
        self.assertEqual(code[:labels["fade"] - bg.CODE], before[:previous["fade"] - bg.CODE])
        self.assertEqual(clear, bg.CLEAR)

    def test_menu_controls_follow_every_admitted_axis(self):
        for index in range(1521):
            w, h = 800 + index * 2, 600 + (index % 781) * 2
            code, edits = mod.menus.emit_controls(0x61A000, FramedViewport(w, h))
            self.assertLessEqual(len(code), 0x200)
            rows = {va: (old, new) for va, old, new, _ in edits}
            self.assertEqual(len(rows), 51)
            for va, old, size in ((0x41C969, 640, w), (0x41C993, 480, h)):
                self.assertEqual(rows[va], (struct.pack("<BI", 0xB8, old), struct.pack("<BI", 0xB8, size)))
            self.assertEqual(len(rows), len(edits))
            for va in (0x512348, 0x51234C, 0x512354, 0x512358):
                before, after = (int.from_bytes(b, "little") for b in rows[va])
                self.assertEqual(after - before, (w - 567) // 2 - 32)
            x, y = (w - 640) // 2, (h - 480) // 2
            for va, offset in ((0x517E00, x), (0x517E04, y), (0x517E35, x), (0x517E39, y),
                               (0x444F7E, x), (0x444F89, x), (0x444F9C, y)):
                before, after = (int.from_bytes(b[-4:], "little") for b in rows[va])
                self.assertEqual(after - before, offset)
            for i in range(6):
                before, after = (struct.unpack("<II", b) for b in rows[0x519410 + 53 * i])
                self.assertEqual(after, (before[0]+x, before[1]+y+7))
            for base, dy in ((0x518600, y), (0x519380, y + 7)):
                for i in range(3):
                    before, after = (struct.unpack("<III", b) for b in rows[base + 36*i])
                    self.assertEqual(after, (before[0]+x, before[0]+x+150, before[2]+dy))

    def test_system_menu_matches_the_1080p_coordinates(self):
        from src.patcher import complete_center_options as options, complete_center_lead as lead

        def offset(va, call, base):
            return va + 5 + struct.unpack("<i", call[1:])[0] - base

        _, edits = mod.menus.emit_controls(mod.menus.top.CODE, FramedViewport(1920, 1080))
        rows = {va: (old, new) for va, old, new, _ in edits}
        for va, old, new, _ in (*options.coordinate_edits()[:-2], *mod.menus.slots.coordinate_edits(),
                                *lead.coordinate_edits()):
            if va in (0x444807, 0x444826):
                # The custom startup list has the same two entry points at a
                # different address. Compare targets relative to that list.
                self.assertEqual(rows[va][0], old)
                self.assertEqual(rows[va][1][:1], b"\xe8")
                self.assertEqual(offset(va, rows[va][1], mod.maps.PADDING),
                                 offset(va, new, mod.menus.slots.startup.PADDING))
            else:
                self.assertEqual(rows[va], (old, new))
        reference = mod.menus.top.coordinate_edits()[:-1] + mod.menus.backing.coordinate_edits()[:-1]
        for va, new in {va: new for va, _, new, _ in reference}.items():
            self.assertEqual(rows[va][1], new)

    def test_battle_frame_and_six_descriptors_on_every_axis(self):
        for i in range(1521):
            w, h = 800 + i*2, 600 + (i % 781)*2
            g = shape((w, h))
            labels = dict(tactical_enter=0x613000, tactical_leave=0x613100, tactical_frame=0x613200,
                          tactical_setup=0x613300)
            _, calls, edits = mod.tactical.emit(0x614000, g, labels)
            x, y = (w-640)//2, (h-480)//2
            records = {va: (old, new) for va, old, new, _ in edits}
            self.assertEqual(len(set(records) | {c[0] for c in calls}), len(calls)+len(edits))
            # The native announcement and retreat prompt share the same inset.
            for horizontal, vertical in ((0x42D7E8, 0x42D80F), (0x42DB54, 0x42DB81)):
                self.assertEqual(records[horizontal][1], struct.pack("<BI", 0xB8, w - 64))
                self.assertEqual(records[vertical][1], struct.pack("<BI", 0xB8, h))
            for j in range(6):
                old, new = records[0x514B78 + j*53]
                u, v = struct.unpack("<ii", old)
                self.assertEqual(struct.unpack("<ii", new), (x+u, y+v))
                self.assertTrue(480 <= u < 640 and 0 <= v < 464)
            self.assertEqual(g.window, (x, y, x+640, y+480))
            for columns in range(1, 21):
                left, top, right, bottom = mod.tactical.window(g, columns)
                self.assertEqual((left + right, top + bottom), (w, h))
                self.assertEqual(bottom - top, 480)
                self.assertGreaterEqual(right - left, 640)
                self.assertLessEqual(right - left - 160, w - 160 - 12)
                self.assertEqual(right-left, 192+64*max(7, min(columns, (w-204)//64)))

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


@unittest.skipUnless(fixtures.uc, "Unicorn x86 CPU required")
class Menus(unittest.TestCase):
    def execute(self, size, delta):
        from src.patcher import framed_system_menu as menus

        uc, x86 = fixtures.uc, fixtures.x86
        w, h = size
        n = w*h
        g = shape(size)
        vm = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        vm.mem_map(bg.BASE + delta, (g.end - bg.BASE + 4095) & ~4095)
        vm.mem_map(Execution.STOP, 0xA00000)
        code, labels, _ = mod.emit(g, bg.CODE, ENTRIES)
        vm.mem_write(bg.CODE + delta, code)
        calls, published = [], []

        def observe(vm, address, _length, _context):
            calls.append(address - delta)
            if address == bg.PUBLISH + delta:
                self.assertEqual(vm.reg_read(x86.UC_X86_REG_EAX), Execution.HEADER)
                published.append(bytes(vm.mem_read(Execution.DATA, n)))

        for va in (bg.PUBLISH, menus.pages.HIDE, menus.pages.SHOW, menus.RESTORE_RESOURCE,
                   mod.maps.controls.REPAINT, mod.maps.controls.CONTINUE):
            vm.mem_write(va + delta, b"\xc3")
            vm.hook_add(uc.UC_HOOK_CODE, observe, begin=va + delta, end=va + delta)

        def put(va, value):
            vm.mem_write(va + delta, fixtures.dword(value))

        def call(label, callback, owner=bg.MAP_OWNER, saved=4 + 0xE4):
            calls.clear()
            published.clear()
            regs = dict(EAX=7, EBX=8, EDX=9, ESI=10, EDI=11, EBP=12,
                        ESP=Execution.SP, ECX=owner+delta)
            for key, value in regs.items():
                vm.reg_write(getattr(x86, "UC_X86_REG_" + key), value)
            vm.mem_write(Execution.SP, fixtures.dword(Execution.STOP))
            vm.mem_write(Execution.SP + 4, bytes(256))
            vm.mem_write(Execution.SP + 12, fixtures.dword(callback + delta if callback else 0))
            vm.mem_write(Execution.SP + saved, fixtures.dword(owner + delta))
            vm.emu_start(labels[label] + delta, Execution.STOP, timeout=15_000_000)
            self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), Execution.STOP)
            regs["ESP"] += 4
            for key, value in regs.items():
                self.assertEqual(vm.reg_read(getattr(x86, "UC_X86_REG_" + key)), value, key)
            if label == "show_menu":
                self.assertEqual(bool(vm.reg_read(x86.UC_X86_REG_EFLAGS) & 64), not callback)
            self.assertTrue(vm.mem_read(Execution.DATA - 1, n + 2) == b"L" + original + b"R")

        original = (bytes(range(253)) * (n // 253 + 1))[:n]
        palette = fixtures.palette(3)
        vm.mem_write(Execution.DATA - 1, b"L" + original + b"R")
        vm.mem_write(Execution.HEADER, struct.pack("<HHI", w, h, Execution.DATA))
        vm.mem_write(Execution.HEADER + 0xB8, fixtures.dword(bg.MEMORY_VTABLE + delta))
        vm.mem_write(bg.PRIMARY + delta, struct.pack("<HH", w, h))
        vm.mem_write(bg.PRIMARY + delta + 0xDC, palette)
        put(bg.MAP, Execution.HEADER)
        put(bg.PRIMARY + 0xD4, 8)
        put(menus.pages.VISIBLE, 1)
        save, load, options = bg.ACTIONS
        for action in (0, 0x401000):
            call("show_menu", action)
            self.assertFalse(calls)
        for field, rejected, reset in (
                (Execution.HEADER, (w+2) | h << 16, w | h << 16),
                (Execution.HEADER + 4, 0, Execution.DATA),
                (Execution.HEADER + 0xB8, bg.MEMORY_VTABLE + delta + 4, bg.MEMORY_VTABLE + delta)):
            vm.mem_write(field, fixtures.dword(rejected))
            call("show_menu", save)
            self.assertFalse(calls)
            vm.mem_write(field, fixtures.dword(reset))
        call("show_menu", save, 0x4617A0)
        self.assertFalse(calls)
        for field, rejected, restore in ((g.active, 1, 0), (g.phase, 1, 0), (bg.PRIMARY + 0xD4, 16, 8),
                                         (bg.MAP, 0, Execution.HEADER)):
            put(field, rejected)
            call("show_menu", save)
            self.assertFalse(calls)
            put(field, restore)
        put(bg.RENDERER, bg.MAP_OWNER + delta)
        put(menus.PENDING_SLOT, 0xFFFFFFFF)
        # Check the whole surface, including every pixel where a rectangular
        # frame or an additional shadow would show through the parchment.
        shaded = original.translate(fixtures.reference(palette, palette))
        for action in (save, load, options):
            call("show_menu", action)
            self.assertEqual(calls, [menus.pages.HIDE, bg.PUBLISH, menus.pages.SHOW])
            self.assertEqual(len(published), 1)
            self.assertTrue(published[0] == shaded)
            self.assertEqual(vm.mem_read(g.active + delta, 8), bytes(8))
            call("resume_map", action)
            self.assertEqual(calls, [menus.RESTORE_RESOURCE, menus.pages.HIDE,
                                     mod.maps.controls.REPAINT, menus.pages.SHOW])
        # The prompt borrows the shaded display until its native mouse-show
        # call. The saved renderer on the stack is the only owner at entry.
        put(menus.pages.VISIBLE, 0)
        put(bg.RENDERER, 0x4617A0 + delta)
        call("show_encounter", 0, 0x4617A0)
        self.assertEqual(calls, [menus.pages.HIDE])
        for field in (g.phase, g.active, 0x532048):
            put(field, 1)
            call("show_encounter", 0)
            self.assertEqual(calls, [menus.pages.HIDE])
            put(field, 0)
        for restored in (False, True):
            call("show_encounter", 0)
            self.assertEqual(calls, [menus.pages.HIDE, menus.pages.HIDE, bg.PUBLISH])
            self.assertTrue(published == [shaded])
            put(bg.RENDERER, (bg.MAP_OWNER if restored else 0x4617A0) + delta)
            call("close_encounter", 0)
            self.assertEqual(calls, ([bg.PUBLISH] if restored else []) + [menus.pages.SHOW])
            self.assertTrue(published == ([original] if restored else []))
            self.assertEqual(vm.mem_read(g.encounter + delta, 4), bytes(4))
            call("close_encounter", 0)
            self.assertEqual(calls, [menus.pages.SHOW])
        # Run through each native CALL, including the saved map renderer
        # at the caller's own offset. A nested window must keep the snapshot.
        from src.patcher import framed_notices

        code, controls = framed_notices.emit(bg.CODE - 192, g, labels)
        self.assertLessEqual(len(code), 192)
        vm.mem_write(bg.CODE - 192 + delta, code)
        for va, _, new, _ in controls:
            vm.mem_write(va + delta, new + b"\xc3")
            labels[va] = va
        for show, close, saved in ((0x4453C8, 0x4458A8, 4), (0x4464FA, 0x44689E, 180),
                                   (0x446963, 0x446C64, 172), (0x446FAA, 0x4472D6, 184)):
            put(bg.RENDERER, 0x4617A0 + delta)
            call(show, 0, 0x4617A0, saved)
            self.assertEqual(calls, [menus.pages.HIDE])
            call(show, 0, saved=saved)
            self.assertEqual(published, [shaded])
            self.assertEqual(vm.mem_read(Execution.SP + saved, 4), fixtures.dword(bg.MAP_OWNER + delta))
            call(show, 0, saved=saved)
            self.assertEqual(calls, [menus.pages.HIDE])
            call(close, 0)
            self.assertEqual(calls, [menus.pages.SHOW])
            self.assertEqual(vm.mem_read(g.encounter + delta, 4), fixtures.dword(Execution.HEADER))
            put(bg.RENDERER, bg.MAP_OWNER + delta)
            call(close, 0)
            self.assertEqual(calls, [bg.PUBLISH, menus.pages.SHOW])
            self.assertEqual(published, [original])
            self.assertEqual(vm.mem_read(g.encounter + delta, 4), bytes(4))

        put(menus.PENDING_SLOT, 9)
        call("resume_map", load)
        self.assertEqual(calls, [menus.RESTORE_RESOURCE])
        put(bg.RENDERER, 0x4617A0 + delta)
        call("resume_map", save)
        self.assertEqual(calls, [menus.RESTORE_RESOURCE])

    def test_parchment_uses_only_the_shaded_map_and_restores_it(self):
        for size, base in (((802, 602), 0), ((1918, 1078), 0x600000)):
            self.execute(size, base)


@unittest.skipUnless(fixtures.uc, "Unicorn x86 CPU required")
class Tactical(unittest.TestCase):
    def execute(self, size, delta, columns):
        t = mod.tactical
        uc, x86 = fixtures.uc, fixtures.x86
        g = shape(size)
        x, y, right, _ = t.window(g, columns)
        width = 64 * min(columns, t.capacity(g.width))
        side = right - 160
        n, sp, stop = g.pixels, Execution.SP, Execution.STOP
        header, data = Execution.HEADER, Execution.DATA
        vm = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        vm.mem_map(bg.BASE + delta, (g.end - bg.BASE + 4095) & ~4095)
        vm.mem_map(stop, 0xA00000)
        code, labels, _ = mod.emit(g, bg.CODE, ENTRIES)
        combat, calls, edits = t.emit(bg.CODE + len(code), g, labels)
        vm.mem_write(bg.CODE + delta, code + combat)
        for va, _, new, _ in edits:
            vm.mem_write(va + delta, new)
        entry = {va: target for va, _, target, _ in calls}
        events, published, cells = [], [], []

        def put(va, value):
            vm.mem_write(va + delta, fixtures.dword(value))

        def get(reg):
            return vm.reg_read(getattr(x86, "UC_X86_REG_" + reg))

        def observe(vm, address, _length, _context):
            if address == 0x42FFB0 + delta:
                cells.append((get("EAX"), get("EDX")))
                return
            events.append(address - delta)
            if address == t.HELP + delta:
                self.assertEqual((get("EAX"), get("EBX"), get("EDX")),
                                 (g.width//2 - 221, y+465, g.width//2+92))
            if address == bg.PUBLISH + delta:
                self.assertEqual(get("EAX"), header)
                published.append(bytes(vm.mem_read(data, n)))
            if address == bg.BLIT + delta:
                self.assertEqual(get("EAX"), header)
                self.assertEqual((get("EBX"), get("ECX")), (32, 16))
                self.assertEqual(struct.unpack("<4I", vm.mem_read(get("ESP")+4, 16)),
                                 (width+31, 463, x+32, y+16))

        for va in (bg.PUBLISH, bg.BLIT, t.SWITCH, t.RELEASE, t.SHOW, 0x460F90,
                   0x42FFB0, t.FRAME_RESOURCE, t.HELP, t.BUTTONS):
            cleanup = {bg.BLIT: 16, t.HELP: 4}.get(va, 0)
            vm.mem_write(va + delta, struct.pack("<BH", 0xC2, cleanup))
            vm.hook_add(uc.UC_HOOK_CODE, observe, begin=va + delta, end=va + delta)

        def run(site, end=stop, **regs):
            events.clear()
            cells.clear()
            published.clear()
            for reg, value in dict(dict(EAX=7, EBX=8, EDX=9, ESI=10, EDI=11, EBP=12,
                                        ESP=sp, ECX=6), **regs).items():
                vm.reg_write(getattr(x86, "UC_X86_REG_" + reg), value & 0xFFFFFFFF)
            vm.mem_write(sp, fixtures.dword(stop))
            addr = entry[site] if isinstance(site, int) else labels[site]
            vm.emu_start(addr + delta, end, timeout=45_000_000)
            self.assertEqual(get("EIP"), end)
            self.assertTrue(vm.mem_read(data-1, 1) == b"L" and vm.mem_read(data+n, 1) == b"R")

        original = (bytes(range(253)) * (n // 253 + 1))[:n]
        palette = fixtures.palette(3)
        vm.mem_write(data-1, b"L" + original + b"R")
        vm.mem_write(header, struct.pack("<HHI", *size, data))
        vm.mem_write(header + 0xB8, fixtures.dword(bg.MEMORY_VTABLE + delta))
        vm.mem_write(bg.PRIMARY + delta, struct.pack("<HH", *size))
        vm.mem_write(Execution.PALETTE, palette)
        put(t.PALETTE, Execution.PALETTE)
        put(bg.MAP, header)
        put(bg.PRIMARY + 0xD4, 8)
        put(bg.RENDERER, bg.MAP_OWNER + delta)
        for field, rejected, restore in ((g.active, 1, 0), (g.phase, 1, 0), (t.BOARD, 1, 0),
                                         (t.PALETTE, 0, Execution.PALETTE),
                                         (bg.RENDERER, 0x4617A0+delta, bg.MAP_OWNER+delta)):
            put(field, rejected)
            run(0x42EA3D)
            self.assertEqual(events, [t.SWITCH])
            self.assertEqual(vm.mem_read(g.active + delta, 4), fixtures.dword(int(field == g.active)))
            put(field, restore)
        run(0x42EA3D)
        self.assertEqual(vm.mem_read(g.active + delta, 4), fixtures.dword(3))
        self.assertTrue(vm.mem_read(g.snapshot + delta, n) == original)
        self.assertEqual(vm.mem_read(g.source + delta, 1024), palette)
        expected = bytearray(original.translate(fixtures.reference(palette, palette)))
        dim = trim.lookup(palette, palette, dim=True)
        for row in range(y-6, y+486):
            for col in range(x-6, right+6):
                pos = row*g.width + col
                gap = max(x-col, col-right+1, y-row, row-y-479)
                if gap <= 0:
                    expected[pos] = 0
                else:
                    for _ in range(1 + (gap <= 3) + (gap == 1)):
                        expected[pos] = dim[expected[pos]]
        board = header + 0x3000
        vm.mem_write(board + 0x320, struct.pack("<4I", 7, columns, 0, 0))
        template = bytes(1+i % 246 for i in range(640))
        for row in range(480):
            rail = row < 16 or row >= 464
            strip = template[32:480] if row < 16 else template[32:116]
            length = side-x-32
            middle = (strip * (length//len(strip)+1))[:length] if rail else bytes(length)
            pos = (row+y)*g.width+x
            expected[pos:pos+right-x] = template[:32] + middle + template[480:]
            if row >= 464:
                plate = (row+y)*g.width+g.width//2-226
                expected[plate:plate+324] = template[154:478]
        for setup, command in ((0x42EB74, 0x42EF77), (0x42E8D1, 0x42E9AA)):
            vm.mem_write(data, b"\xd2"*n)
            run(setup)
            self.assertEqual(events, [t.FRAME_RESOURCE])
            self.assertEqual(vm.mem_read(t.TARGET + delta, 4), fixtures.dword(header))
            self.assertTrue(vm.mem_read(data, n) == bytes(n))
            for row in range(480):
                vm.mem_write(data + g.width*row, template)
            put(t.BOARD, board)
            run(command)
            self.assertEqual(events, [bg.PUBLISH, t.HELP, t.BUTTONS])
            self.assertEqual(vm.mem_read(t.TARGET + delta, 4), fixtures.dword(bg.PRIMARY+delta))
            self.assertTrue(published == [expected])
            self.assertTrue(vm.mem_read(data, n) == bytes(n))
            self.assertEqual(get("ESP"), sp+4)
            for i, (sx, sy) in enumerate(t.COMMANDS):
                self.assertEqual(vm.mem_read(0x514B78 + i*53 + delta, 8), struct.pack("<II", side+sx-480, y+sy))
        for left, top, reject in t.PICKS:
            for site, origin, extent in ((left, x+32, width), (top, y+16, 448)):
                for p in (-1, 0, 63, 64, extent-1, extent):
                    inside = 0 <= p < extent
                    run(site, stop if inside else reject + delta, EDX=(origin+p)*64 + 63)
                    self.assertEqual(get("ESP"), sp+4)
                    self.assertEqual(get("EDX"), p & 0xFFFFFFFF)
        table = header + 0x5000
        vm.mem_write(table + 0x34, fixtures.dword(stop))
        for site in (0x431015, 0x431049):
            run(site, EBP=table, EDI=table)
            self.assertEqual(get("EBX"), g.width-305)
            self.assertEqual(struct.unpack("<4I", vm.mem_read(sp+4, 16)), (g.width-160, 0, g.width-1, 367))
        for visible in (0, 1):
            # Only a cropped field may pan. Reject stale camera offsets.
            last = columns - width//64
            vm.mem_write(board + 0x328, struct.pack("<ii", -3 if not visible else 44, 5))
            put(t.MOUSE + 0x38, visible)
            run(t.FULL, 0x430E82 + delta)
            start = last if visible else 0
            self.assertEqual(cells, [(i+start, j) for i in range(width//64) for j in range(7)])
            self.assertEqual(events, [0x460F90, bg.BLIT] + ([t.SHOW] if visible else []))
            self.assertEqual(get("ESP"), sp)
            for cell, row in ((start-1, 0), (start, -1), (start, 0), (start+width//64-1, 6),
                              (start+width//64, 6), (start, 7)):
                run(0x42C0F0, EAX=cell, EDX=row)
                self.assertEqual(get("EAX"), int(
                    start <= cell < start+width//64 and 0 <= row < 7))
        for col in (0, columns-1):
            vm.mem_write(board + 0x358, struct.pack("<HH", col, 3))
            run(0x426E20, EAX=0)
            self.assertEqual(get("EAX"), board)
            self.assertEqual(struct.unpack("<ii", vm.mem_read(board+0x328, 8)), (last if col else 0, 0))
        run(0x42F53D)
        self.assertEqual(events, [t.RELEASE])
        self.assertEqual(vm.mem_read(g.active + delta, 4), fixtures.dword(3))
        put(t.BOARD, 0)
        vm.mem_write(data, b"\xa4"*n)
        run(0x42F53D)
        self.assertEqual(events, [bg.PUBLISH, t.RELEASE])
        self.assertTrue(published == [bytes(n)])
        self.assertEqual(vm.mem_read(g.active + delta, 8), bytes(8))
        run(0x42EB74)
        put(t.BOARD, board)
        run(0x42EF77)
        self.assertTrue(published == [bytes(n)])

    def test_battle_entry_grid_redraw_and_release(self):
        for size, base, columns in (((1366, 768), 0, 16), ((802, 602), 0x600000, 14),
                                    ((1280, 960), 0x600000, 16), ((1024, 768), 0, 6),
                                    ((844, 768), 0, 20)):
            with self.subTest(size=size, columns=columns):
                self.execute(size, base, columns)


if __name__ == "__main__":
    unittest.main()
