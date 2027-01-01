"""CPU checks for the original New Game picker; no game or display is started."""

from __future__ import annotations

import argparse
from importlib.util import find_spec
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher.pe_extension import _old_relocations
from src.world200 import xl_flow, xl_picker as picker
from src.world200.patch_plan import PatchPlan
from tools.test_world200_native_start import RecordingPlan, word
from tools.world200_native_init_cpu import _load_image

STACK, STOP, LAST = 0x1D08000, 0x1D0B000, 0x800000
PARENT = None


class PickerPlan(RecordingPlan):
    def __init__(self):
        super().__init__(None)
        self.data_next = LAST + 16
        self.symbols["xl_last_map"] = LAST
        self.symbols["xl_new_failed"] = LAST + 4
        self.chunks[LAST] = word(20), ()
        self.chunks[LAST + 4] = word(0), ()
        self.preimage = {va: bytes.fromhex(value) for va, value in picker.SITES.items()}

    def read(self, va, size):
        return self.preimage[va][:size]

    def edit(self, va, before, after, reason, *, fixups=()):
        if self.read(va, len(before)) != before:
            raise ValueError("test preimage mismatch")
        super().edit(va, before, after, reason, fixups=fixups)


class SourceTests(unittest.TestCase):
    def test_bad_dependencies_and_each_old_byte_fail_before_registration(self):
        for name in picker.REQUIRED:
            for value in (None, True, 0, 0x100000000):
                plan = PickerPlan()
                plan.symbols[name] = value
                old = plan.symbols.copy()
                with self.assertRaisesRegex(ValueError, "dependency"):
                    picker.install(plan)
                self.assertEqual(plan.symbols, old)
        for va in picker.SITES:
            plan = PickerPlan()
            plan.preimage[va] = b"\xcc" + plan.preimage[va][1:]
            with self.assertRaisesRegex(ValueError, "old bytes"):
                picker.install(plan)
            self.assertEqual(plan.symbols, {"xl_last_map": LAST, "xl_new_failed": LAST + 4})

    def test_only_bounded_added_names_and_picker_sites_are_installed(self):
        plan = PickerPlan()
        symbols = picker.install(plan)
        self.assertEqual(plan.chunks[symbols["xl_picker_names"]][0],
                         b"Valdoren XL\0\0Kharadan XL\0\0")
        self.assertEqual({va for va in plan.chunks if va < 0x600000}, set(picker.SITES))
        self.assertTrue(set(picker.SITES).isdisjoint(xl_flow.SITES))
        self.assertNotIn(picker.NAMES, plan.chunks)
        self.assertEqual(plan.chunks[symbols["xl_picker_active"]][0], bytes(4))

    def test_authenticated_parent_composes_with_flow_and_builds(self):
        if PARENT is None:
            self.skipTest("optional authenticated local parent")
        plan = PatchPlan(PARENT.read_bytes())
        plan.data("xl_mode", bytes(4))
        for name in xl_flow.REQUIRED[1:]:
            plan.code(name, lambda _: b"\xb8\x01\0\0\0\xc3")
        xl_flow.install(plan)
        picker.install(plan)
        self.assertGreater(len(plan.build()), len(plan.parent))
        self.assertEqual({edit.va for edit in plan.edits},
                         set(picker.SITES) | set(xl_flow.SITES) | set(xl_flow.xl_notice.SITES))


@unittest.skipUnless(find_spec("unicorn"), "requires unicorn==2.1.4")
class CpuTests(unittest.TestCase):
    def prepare(self, delta=0, *, native=False, patched=True):
        import unicorn
        from unicorn import x86_const
        self.delta, self.native = delta, native
        self.plan = PickerPlan()
        self.s = picker.install(self.plan)
        self.cpu = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
        if native:
            plan = PatchPlan(PARENT.read_bytes())
            plan.data("xl_last_map", word(20))
            plan.data("xl_new_failed", word(0))
            self.s = picker.install(plan)
            self.last = plan.symbols["xl_last_map"]
            raw = plan.build() if patched else plan.parent
            from src.patcher.pe_extension import inspect_pe
            pe = inspect_pe(raw)
            image = _load_image(raw, pe, _old_relocations(raw, pe)[1], pe.image_base + delta)
            self.cpu.mem_map(pe.image_base + delta, len(image))
            self.cpu.mem_write(pe.image_base + delta, bytes(image))
        else:
            self.cpu.mem_map(0x400000 + delta, 0x600000)
            self.last = LAST
            for address, (payload, fields) in self.plan.chunks.items():
                data = bytearray(payload)
                for field in fields:
                    struct.pack_into("<I", data, field,
                                     struct.unpack_from("<I", data, field)[0] + delta)
                self.cpu.mem_write(address + delta, bytes(data))
        self.cpu.mem_map(STACK - 0x8000, 0x10000)
        self.ids = {r: getattr(x86_const, "UC_X86_REG_E" + r.upper())
                    for r in ("ax", "bx", "cx", "dx", "si", "di", "bp", "sp", "ip", "flags")}
        self.draws, self.presses, self.font, self.texts = 0, 0, None, []
        callbacks = [picker.PRESS]
        if native:
            callbacks += [0x643781, 0x643760, 0x40BAE0, 0x5AA1EA, 0x460EA0,
                          0x4608F0, 0x4425E0, 0x4609D0]
            self.put(0x544D10, 0)
            self.cpu.mem_write(0x54512C + delta, b"\0")
        else:
            callbacks.append(picker.DRAW)
        for va in callbacks:
            self.cpu.hook_add(unicorn.UC_HOOK_CODE, self.callback,
                              begin=va + delta, end=va + delta)

    def put(self, va, value):
        self.cpu.mem_write(va + self.delta, word(value))

    def get(self, va):
        return struct.unpack("<I", self.cpu.mem_read(va + self.delta, 4))[0]

    def reg(self, name):
        return self.cpu.reg_read(self.ids[name])

    def set_reg(self, name, value):
        self.cpu.reg_write(self.ids[name], value & 0xFFFFFFFF)

    def ret(self, value=None, consumed=0):
        if value is not None:
            self.set_reg("ax", value)
        sp = self.reg("sp")
        self.set_reg("ip", struct.unpack("<I", self.cpu.mem_read(sp, 4))[0])
        self.set_reg("sp", sp + 4 + consumed)

    def callback(self, _cpu, address, _size, _context):
        address -= self.delta
        if address == picker.PRESS:
            self.presses += 1
        elif address == picker.DRAW:
            self.draws += 1
        elif address == 0x40BAE0:
            self.font = self.reg("ax")
        elif address == 0x5AA1EA:
            x, y, pointer = struct.unpack("<III", self.cpu.mem_read(self.reg("sp") + 4, 12))
            label = bytes(self.cpu.mem_read(pointer, 13)).split(b"\0", 1)[0]
            self.texts.append((x, y, self.font, pointer - self.delta, label))
        if address == 0x4608F0:
            self.ret(1)
        else:
            self.ret(consumed={0x643781: 16, 0x643760: 4}.get(address, 0))

    def execute(self, entry, *, end=None, **registers):
        if isinstance(entry, str):
            entry = self.s["xl_picker_" + entry]
        initial = dict(ax=0xA1, bx=0xB2, cx=0xC3, dx=0xD4,
                       si=0x51, di=0xD1, bp=0xB9, flags=0x246, sp=STACK)
        initial.update(registers)
        for name, value in initial.items():
            self.set_reg(name, value)
        self.cpu.mem_write(STACK, word(STOP))
        destination = STOP if end is None else end + self.delta
        self.cpu.emu_start(entry + self.delta, destination, count=100000)
        self.assertEqual(self.reg("ip"), destination, f"did not finish {entry:08x}")
        self.assertEqual(self.reg("sp"), STACK + (4 if end is None else 0))
        return self.reg("ax")

    def active(self, value=1):
        self.put(self.s["xl_picker_active"], value)

    @staticmethod
    def top(map_id):
        return 11 if map_id >= 20 else max(map_id - 10, 0)

    def test_open_defaults_remembers_all_ids_and_does_not_change_last_choice(self):
        for delta in (0, 0x2000000):
            self.prepare(delta)
            for map_id in (*range(22), -1, 22, 0x80000000):
                self.put(self.last, map_id)
                self.execute("open")
                selected = map_id if 0 <= map_id < 22 else 20
                self.assertEqual(self.get(picker.SELECTED), selected)
                self.assertEqual(self.get(picker.SCROLL), self.top(selected))
                self.assertEqual(self.get(self.last), map_id & 0xFFFFFFFF)
                self.assertEqual(self.get(self.s["xl_picker_active"]), 1)
                self.assertEqual(self.reg("flags"), 0x246)
                self.assertEqual([self.reg(r) for r in ("ax", "bx", "cx", "dx", "si", "di", "bp")],
                                 [0xA1, 0xB2, 0xC3, 0xD4, 0x51, 0xD1, 0xB9])

    def test_open_and_close_hooks_preserve_native_control_values(self):
        for delta in (0, 0x2000000):
            self.prepare(delta)
            self.execute(0x447EE9, end=0x447EFF, ax=-1, bp=0)
            self.assertEqual(self.get(picker.NAME_EDIT), 0xFFFFFFFF)
            self.assertEqual(self.reg("ax"), 0x1010)
            self.assertEqual((self.get(picker.SELECTED), self.get(picker.SCROLL)), (20, 11))
            self.execute(0x44814B, end=0x448150)
            self.assertEqual(self.reg("ax"), 0x544CD8 + delta)
            self.assertEqual(self.get(self.s["xl_picker_active"]), 0)
            self.active()
            self.execute(0x44957D, end=0x449583, dx=0)
            self.assertEqual(self.get(picker.SELECTED), 0)
            self.assertEqual(self.get(self.s["xl_picker_active"]), 0)
            self.assertEqual(self.get(self.last), 20)

    def test_cancel_does_not_remember_selection_or_expose_xl_in_secondary(self):
        for delta in (0, 0x2000000):
            self.prepare(delta)
            self.execute("open")
            self.execute("select", ax=21)
            self.execute(0x44814B, end=0x448150)
            self.assertEqual(self.get(self.last), 20)
            self.execute("open")
            self.assertEqual((self.get(picker.SELECTED), self.get(picker.SCROLL)), (20, 11))
            # Secondary opening clears active even if entered from stale UI state.
            self.execute(0x44957D, end=0x449583, dx=0)
            self.put(picker.SCROLL, 0)
            for value in (20, 21):
                self.assertEqual(self.execute("select", ax=value), 0xFFFFFFFF)
                self.assertEqual(self.get(picker.SELECTED), 0)
            self.execute("open")
            self.assertEqual(self.get(picker.SELECTED), 20)

    def test_row_bound_uses_unsigned_main_or_secondary_catalog_limits(self):
        for delta in (0, 0x2000000):
            self.prepare(delta)
            for active, count in ((1, 22), (0, 20), (2, 20)):
                self.active(active)
                for value in (*range(23), -1, 0x80000000):
                    accepted = 0 <= value < count
                    self.execute(0x449396, end=0x44939B if accepted else 0x4493CB, cx=value)
                    self.assertEqual(self.reg("ax"), 0xA1)
                    self.assertEqual(self.reg("cx"), value & 0xFFFFFFFF)

    def test_all_22_names_and_selections_in_each_locale(self):
        for delta in (0, 0x2000000):
            self.prepare(delta)
            for language in (0, 1, 2):
                self.cpu.mem_write(0x511130 + delta, bytes([language]))
                self.active()
                for map_id in range(22):
                    self.put(picker.SCROLL, self.top(map_id))
                    self.assertEqual(self.execute("select", ax=map_id), map_id)
                    self.assertEqual(self.get(picker.SELECTED), map_id)
                    pointer = self.execute("name", ax=map_id)
                    if map_id < 20:
                        self.assertEqual(pointer, picker.NAMES + 13 * map_id + delta)
                    else:
                        label = bytes(self.cpu.mem_read(pointer, 13)).rstrip(b"\0").decode("ascii")
                        self.assertEqual(label, picker.XL_NAMES[map_id - 20])
                    self.assertEqual(self.reg("cx"), 0xC3)
                    self.assertEqual(self.reg("dx"), 0xD4)

    def test_invalid_or_nonvisible_selections_keep_the_previous_choice(self):
        for delta in (0, 0x2000000):
            self.prepare(delta)
            for active, top, value in ((1, 11, -1), (1, 11, 22), (1, 11, 0x80000000),
                                       (1, 0, 21), (1, 11, 0), (1, -1, 10), (1, 12, 21),
                                       (0, 9, 20), (0, 9, 21), (0, 10, 19), (2, 9, 20)):
                self.active(active)
                self.put(picker.SCROLL, top)
                self.put(picker.SELECTED, 7)
                self.assertEqual(self.execute("select", ax=value), 0xFFFFFFFF)
                self.assertEqual(self.get(picker.SELECTED), 7)
            for active, value in ((1, -1), (1, 22), (0, 20), (0, 21), (2, 20)):
                self.active(active)
                pointer = self.execute("name", ax=value)
                self.assertEqual(bytes(self.cpu.mem_read(pointer, 1)), b"\0")

    def test_scroll_reaches_every_row_stops_at_bounds_and_clamps_invalid_top(self):
        for delta in (0, 0x2000000):
            self.prepare(delta)
            for active, maximum in ((1, 11), (0, 9), (2, 9)):
                self.active(active)
                self.put(picker.SCROLL, 0)
                for step in range(30):
                    self.execute(0x4494B0)
                    self.assertEqual(self.get(picker.SCROLL), min(step + 1, maximum))
                for step in range(30):
                    self.execute(0x4494E0)
                    self.assertEqual(self.get(picker.SCROLL), max(maximum - step - 1, 0))
                for bad in (-1, 100, 0x80000000):
                    for entry in (0x4494B0, 0x4494E0):
                        self.put(picker.SCROLL, bad)
                        self.execute(entry)
                        self.assertEqual(self.get(picker.SCROLL), maximum)
                self.assertEqual(self.reg("cx"), 0xC3)
                self.assertEqual(self.reg("dx"), 0xD4)
            self.assertEqual(self.draws, self.presses)

    def test_each_selection_hook_accepts_only_the_visible_catalog(self):
        for delta in (0, 0x2000000):
            self.prepare(delta)
            for active, count in ((1, 22), (0, 20)):
                self.active(active)
                for entry, rejected in ((0x448112, 0x448132), (0x449483, 0x449480),
                                         (0x449793, 0x4497B3)):
                    for map_id in range(count):
                        self.put(picker.SCROLL, self.top(map_id))
                        self.execute(entry, end=entry + 5, ax=map_id)
                        self.assertEqual(self.get(picker.SELECTED), map_id)
                    for map_id in (-1, count, 0x80000000):
                        self.put(picker.SELECTED, 7)
                        self.execute(entry, end=rejected, ax=map_id)
                        self.assertEqual(self.get(picker.SELECTED), 7)

    def test_authenticated_draw_and_all_actual_click_paths(self):
        if PARENT is None:
            self.skipTest("optional authenticated local parent")
        for delta in (0, 0x2000000):
            self.prepare(delta, native=True)
            for language in (0, 1, 2):
                self.cpu.mem_write(0x511130 + delta, bytes([language]))
                for active, count in ((1, 22), (0, 20)):
                    self.active(active)
                    for map_id in range(count):
                        top = self.top(map_id)
                        self.put(picker.SCROLL, top)
                        self.put(picker.SELECTED, map_id)
                        self.texts.clear()
                        self.execute(picker.DRAW)
                        self.assertEqual(len(self.texts), 11)
                        self.assertEqual([text[1] for text in self.texts], list(range(134, 376, 22)))
                        self.assertEqual([text[2] for text in self.texts].count(21), 1)
                        highlighted = self.texts[map_id - top]
                        self.assertEqual(highlighted[2], 21)
                        if map_id >= 20:
                            self.assertEqual(highlighted[4].decode("ascii"), picker.XL_NAMES[map_id - 20])
                        for entry, end, x, y in ((0x4480C2, 0x448132, 1000, 434),
                                                  (0x449743, 0x4497B3, 360, 134),
                                                  (0x449420, None, 360, 134)):
                            self.put(picker.SELECTED, 0xFFFFFFFF)
                            self.put(0x544CFC, x)
                            self.put(0x544D00, y + 22 * (map_id - top) + 10)
                            self.execute(entry, end=end)
                            self.assertEqual(self.get(picker.SELECTED), map_id)

    def test_original_blank_row_selects_nonexistent_map_but_secondary_rejects_it(self):
        if PARENT is None:
            self.skipTest("optional authenticated local parent")
        for delta in (0, 0x2000000):
            for patched in (False, True):
                self.prepare(delta, native=True, patched=patched)
                if patched:
                    self.active(0)
                self.put(picker.SCROLL, 19)
                self.put(picker.SELECTED, 7)
                self.put(0x544CFC, 360)
                self.put(0x544D00, 166)
                self.execute(0x449420)
                self.assertEqual(self.get(picker.SELECTED), 7 if patched else 20)
                self.execute(0x4494B0)
                self.assertEqual(self.get(picker.SCROLL), 9 if patched else 19)

    def test_native_start_keeps_invalid_rosters_and_names_in_the_picker(self):
        if PARENT is None:
            self.skipTest("optional authenticated local parent")
        for delta in (0, 0x2000000):
            self.prepare(delta, native=True)
            names = b"".join(bytes([65 + seat]) * 10 + b"\0" for seat in range(5))
            for types, accepted in (([5, 5, 5, 5, 5], False), ([3, 5, 5, 5, 5], False),
                                    ([0, 1, 5, 5, 5], False), ([5, 4, 5, 0, 3], True),
                                    ([3, 4, 3, 4, 3], True)):
                self.cpu.mem_write(0x544188 + delta, bytes(types))
                self.cpu.mem_write(0x5441A0 + delta, names)
                self.put(picker.SELECTED, 21)
                self.put(0x544190, 0)
                self.put(0x543D78, 0)
                self.execute(0x448E10)
                self.assertEqual(self.get(0x544190), int(accepted))
                self.assertEqual(self.get(0x543D78), int(accepted))
                self.assertEqual(bytes(self.cpu.mem_read(0x544188 + delta, 5)), bytes(types))
                self.assertEqual(bytes(self.cpu.mem_read(0x5441A0 + delta, 55)), names)

    def test_failed_xl_start_restores_choices_after_native_defaults_once(self):
        if PARENT is None:
            self.skipTest("optional authenticated local parent")
        import unicorn
        from tools.test_world200_xl_flow import CpuTests as FlowCpu
        parent = PatchPlan(PARENT.read_bytes())
        fields = _old_relocations(parent.parent, parent.pe)[1]
        chosen_types = bytes((5, 4, 0, 3, 5))
        chosen_names = b"".join(name.ljust(11, b"\0") for name in
                                (b"Closed", b"Long name!", b"\x98\x80AI", b"A%name", b"Fifth"))
        defaults = b"Default\0\0\0\0" * 5
        for delta in (0, 0x2000000):
            for outcome in ("constructor", "layout", "success", "later-load", "cancel"):
                f = FlowCpu()
                f.prepare(delta)
                f.plan.preimage.update({va: bytes.fromhex(value) for va, value in picker.SITES.items()})
                picker.install(f.plan)
                for address, (payload, relocations) in f.plan.chunks.items():
                    f.write_code(address, payload, relocations)
                address, size = 0x447E92, 0x6D
                rva = address - parent.pe.image_base
                f.write_code(address, parent.read(address, size),
                             [v - rva for v in fields if rva <= v < rva + size])
                f.write_code(0x447EE9, *f.plan.chunks[0x447EE9])

                def defaults_callback(_cpu, address, _size, _context):
                    if address - delta == 0x473FD8:
                        f.cpu.mem_write(f.reg("ax"), bytes([f.reg("dx") & 255]) * f.reg("bx"))
                    else:
                        f.cpu.mem_write(0x5441A0 + delta, defaults)
                    f.ret()

                for address in (0x473FD8, 0x44E2A0):
                    f.cpu.hook_add(unicorn.UC_HOOK_CODE, defaults_callback,
                                   begin=address + delta, end=address + delta)
                f.put(f.s["xl_last_map"], 19)
                f.put(picker.SELECTED, 21)
                f.put(0x544190, int(outcome != "cancel"))
                f.cpu.mem_write(0x544188 + delta, chosen_types)
                f.cpu.mem_write(0x5441A0 + delta, chosen_names)
                f.execute(0x44814B, resume=0x448150)
                if outcome != "cancel":
                    f.create_failure = outcome == "constructor"
                    f.switch_failure = outcome == "layout"
                    f.new(21)
                if outcome == "later-load":
                    f.queued(3, 0)
                    f.load_failure = True
                    f.execute("load_and_play", ax=3)
                f.execute("menu_notice")
                for reopening in range(2):
                    f.execute(0x447E92, resume=0x447EFF, bx=5)
                    restore = reopening == 0 and outcome in ("constructor", "layout")
                    self.assertEqual(bytes(f.cpu.mem_read(0x544188 + delta, 5)),
                                     chosen_types if restore else bytes((3, 0, 2, 1, 5)))
                    self.assertEqual(bytes(f.cpu.mem_read(0x5441A0 + delta, 55)),
                                     chosen_names if restore else defaults)
                    expected_map = 21 if outcome in ("success", "later-load") else 19
                    self.assertEqual(f.state("last_map"), expected_map)
                    self.assertEqual(f.get(picker.SELECTED), expected_map)
                    self.assertEqual(f.get(picker.NAME_EDIT), 0xFFFFFFFF)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--parent", type=Path)
    options, remaining = parser.parse_known_args()
    PARENT = options.parent
    unittest.main(argv=[sys.argv[0], *remaining])
