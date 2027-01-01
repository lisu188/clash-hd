"""XL ending regressions with optional authenticated native CPU replay."""

from __future__ import annotations

import argparse
from importlib.util import find_spec
import itertools
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher.pe_extension import _old_relocations, inspect_pe
from src.world200 import xl_end as ending, xl_flow
from src.world200.patch_plan import PatchPlan
from tools.test_world200_native_start import RecordingPlan, word
from tools.world200_native_init_cpu import _load_image

GAME, STACK, STOP, MODE, READY = 0x1600000, 0x1D08000, 0x1D0B000, 0x800000, 0x800004
CLEAR = 0x1D0C000
PARENT = None


class EndPlan(RecordingPlan):
    def __init__(self):
        super().__init__(None)
        self.data_next = MODE + 16
        self.symbols.update(xl_mode=MODE, xl_ready=READY)
        self.chunks[MODE] = word(1) + word(1), ()
        self.preimage = {va: bytes.fromhex(value) for va, value in ending.SITES.items()}

    def read(self, va, size):
        return self.preimage[va][:size]

    def edit(self, va, before, after, reason, *, fixups=()):
        if self.read(va, len(before)) != before:
            raise ValueError("test preimage mismatch")
        super().edit(va, before, after, reason, fixups=fixups)


class SourceTests(unittest.TestCase):
    def test_bad_dependencies_and_both_old_calls_fail_before_registration(self):
        for name in ending.REQUIRED:
            for value in (None, True, 0, 0x100000000):
                plan = EndPlan()
                plan.symbols[name] = value
                before = plan.symbols.copy()
                with self.assertRaisesRegex(ValueError, "dependency"):
                    ending.install(plan)
                self.assertEqual(plan.symbols, before)
        for va in ending.SITES:
            plan = EndPlan()
            plan.preimage[va] = b"\xcc" + plan.preimage[va][1:]
            with self.assertRaisesRegex(ValueError, "old bytes"):
                ending.install(plan)
            self.assertEqual(set(plan.symbols), set(ending.REQUIRED))

    def test_only_two_local_calls_and_bounded_three_language_texts(self):
        plan = EndPlan()
        symbols = ending.install(plan)
        self.assertEqual({va for va in plan.chunks if va < 0x600000}, set(ending.SITES))
        self.assertNotIn(0x4623C0, plan.chunks)
        for name in ending.TEXTS:
            data = plan.chunks[symbols["xl_end_" + name + "_text"]][0]
            self.assertEqual(len(data), 3 * ending.TEXT_BYTES)
            for language in range(3):
                self.assertEqual(data[(language + 1) * ending.TEXT_BYTES - 1], 0)
        self.assertNotIn("menu", ending.TEXTS["continue"][1])
        self.assertNotIn("continues", ending.TEXTS["eliminated"][1])

    def test_authenticated_parent_composes_with_session_flow(self):
        if PARENT is None:
            self.skipTest("optional authenticated local parent")
        plan = PatchPlan(PARENT.read_bytes())
        plan.data("xl_mode", bytes(4))
        for name in xl_flow.REQUIRED[1:]:
            plan.code(name, lambda _: b"\xb8\x01\0\0\0\xc3")
        xl_flow.install(plan)
        ending.install(plan)
        self.assertEqual({edit.va for edit in plan.edits},
                         set(xl_flow.SITES) | set(ending.SITES) | set(xl_flow.xl_notice.SITES))
        self.assertGreater(len(plan.build()), len(plan.parent))


@unittest.skipUnless(find_spec("unicorn"), "requires unicorn==2.1.4")
class CpuTests(unittest.TestCase):
    def prepare(self, delta=0, *, native=False, patched=True):
        import unicorn
        from unicorn import x86_const
        self.delta, self.native = delta, native
        self.plan = EndPlan()
        self.s = ending.install(self.plan)
        self.mode, self.ready = MODE, READY
        self.cpu = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
        if native:
            plan = PatchPlan(PARENT.read_bytes())
            self.mode = plan.data("xl_mode", word(1))
            self.ready = plan.data("xl_ready", word(1))
            self.s = ending.install(plan)
            raw = plan.build() if patched else plan.parent
            pe = inspect_pe(raw)
            image = _load_image(raw, pe, _old_relocations(raw, pe)[1], pe.image_base + delta)
            self.cpu.mem_map(pe.image_base + delta, len(image))
            self.cpu.mem_write(pe.image_base + delta, bytes(image))
        else:
            self.cpu.mem_map(0x400000 + delta, 0x600000)
            for address, (payload, fields) in self.plan.chunks.items():
                data = bytearray(payload)
                for field in fields:
                    struct.pack_into("<I", data, field,
                                     struct.unpack_from("<I", data, field)[0] + delta)
                self.cpu.mem_write(address + delta, bytes(data))
        self.cpu.mem_map(GAME, 0x100000)
        self.cpu.mem_map(STACK - 0x8000, 0x10000)
        self.ids = {r: getattr(x86_const, "UC_X86_REG_E" + r.upper())
                    for r in ("ax", "bx", "cx", "dx", "si", "di", "bp", "sp", "ip", "flags")}
        self.put(ending.GAME, GAME)
        self.put_game(ending.MISSION, -1)
        self.events, self.messages, self.hide_registers, self.video_calls = [], [], [], []
        self.modal_button = "left"
        self.modal_presented = False
        self.modal_polls = 0
        callbacks = [ending.MESSAGE, ending.HIDE_POINTER, ending.STOP_MUSIC]
        if native:
            callbacks += [0x441720, 0x4623C0, 0x404F20, 0x43EB50, CLEAR,
                          0x419120, 0x405920, 0x460EA0, 0x4609D0, 0x4608F0, 0x460900, 0x4605D0]
            self.put(0x51D578, CLEAR + 0x100)
            self.cpu.mem_write(CLEAR + 0x138, word(CLEAR))
            for slot in range(500):
                self.cpu.mem_write(GAME + 147174 + 725 * slot + 6, b"\xff\xff")
            for slot in range(100):
                self.cpu.mem_write(GAME + 509674 + 467 * slot + 4, b"\xff")
        for va in callbacks:
            address = va if va == CLEAR else va + delta
            self.cpu.hook_add(unicorn.UC_HOOK_CODE, self.callback, begin=address, end=address)

    def put(self, va, value):
        self.cpu.mem_write(va + self.delta, word(value))

    def get(self, va):
        return struct.unpack("<I", self.cpu.mem_read(va + self.delta, 4))[0]

    def put_game(self, offset, value):
        self.cpu.mem_write(GAME + offset, word(value))

    def get_game(self, offset):
        return struct.unpack("<I", self.cpu.mem_read(GAME + offset, 4))[0]

    def roster(self, rows):
        for seat, (active, human) in enumerate(rows):
            self.put_game(ending.PLAYER + ending.STRIDE * seat, active)
            self.put_game(ending.PLAYER + ending.STRIDE * seat + ending.HUMAN, human)

    def reg(self, name):
        return self.cpu.reg_read(self.ids[name])

    def set_reg(self, name, value):
        self.cpu.reg_write(self.ids[name], value & 0xFFFFFFFF)

    def ret(self, value=None):
        if value is not None:
            self.set_reg("ax", value)
        sp = self.reg("sp")
        self.set_reg("ip", struct.unpack("<I", self.cpu.mem_read(sp, 4))[0])
        self.set_reg("sp", sp + 4)

    def callback(self, _cpu, address, _size, _context):
        site = address if address == CLEAR else address - self.delta
        if site == ending.MESSAGE:
            self.assertEqual(self.reg("dx"), 2)
            self.assertNotIn("hide", self.events, "outcome hid the pointer before dismissal")
            self.events.append("message")
            self.messages.append(bytes(self.cpu.mem_read(self.reg("ax"), ending.TEXT_BYTES)).split(b"\0", 1)[0])
            # The popup may use volatile state. The original hide call must see its inputs.
            for name in ("ax", "bx", "cx", "dx", "si", "di", "bp"):
                self.set_reg(name, 0xD0000000 + self.ids[name])
            self.set_reg("flags", 0x202)
        elif site == ending.HIDE_POINTER:
            self.events.append("hide")
            self.hide_registers.append(tuple(self.reg(name) for name in ("ax", "bx", "cx", "dx", "si", "di", "bp")))
        elif site == ending.STOP_MUSIC:
            self.events.append("stop_music")
        elif site in (0x441720, 0x4623C0, 0x404F20, CLEAR):
            self.events.append({0x441720: "resume_music", 0x4623C0: "video",
                                0x404F20: "fade", CLEAR: "clear"}[site])
            if site == 0x4623C0:
                self.video_calls.append((self.reg("ax"), self.reg("dx")))
        elif site == 0x460EA0:
            self.modal_presented = True
        elif site in (0x4608F0, 0x460900):
            self.assertTrue(self.modal_presented)
            self.modal_polls += 1
            self.ret(int(site == (0x4608F0 if self.modal_button == "left" else 0x460900)))
            return
        self.ret(0 if site == 0x43EB50 else None)

    def execute(self, entry, *, end=None, **registers):
        initial = dict(ax=0x544CD8 + self.delta, bx=0xB2, cx=0xC3, dx=0xD4,
                       si=0x51, di=0xD1, bp=0xB9, flags=0x246, sp=STACK)
        initial.update(registers)
        for name, value in initial.items():
            self.set_reg(name, value)
        self.cpu.mem_write(STACK, word(STOP))
        destination = STOP if end is None else end + self.delta
        self.cpu.emu_start(entry + self.delta, destination, count=200000)
        self.assertEqual(self.reg("ip"), destination, f"did not finish {entry:08x}")
        self.assertEqual(self.reg("sp"), STACK + (4 if end is None else 0))
        return self.reg("ax")

    def expected_message(self, name, language=1):
        language = language if language in (0, 1, 2) else 0
        return ending.TEXTS[name][language].translate(ending.LETTERS).encode("latin-1")

    def test_every_remaining_roster_distinguishes_continuing_and_sole_human(self):
        for delta in (0, 0x2000000):
            self.prepare(delta)
            self.cpu.mem_write(ending.LANGUAGE + delta, b"\1")
            for eliminated in range(5):
                for choices in itertools.product(((0, 1), (1, 0), (1, 1)), repeat=4):
                    rows = list(choices)
                    rows.insert(eliminated, (0, 1))
                    self.roster(rows)
                    self.events, self.messages = [], []
                    self.execute(0x4510F3, end=0x451107)
                    active = sum(bool(a) for a, _ in rows)
                    humans = sum(bool(a and h) for a, h in rows)
                    expected = "defeat" if not humans else "continue" if active >= 2 else "eliminated"
                    self.assertEqual(self.messages, [self.expected_message(expected)])
                    self.assertEqual(self.events, ["message", "hide", "stop_music"])
                    self.assertEqual(self.hide_registers[-1],
                                     (0x544CD8 + delta, 0xB2, 0xC3, 0xD4, 0x51, 0xD1, 0xB9))

    def test_all_messages_use_each_locale_and_unknown_falls_back(self):
        for delta in (0, 0x2000000):
            self.prepare(delta)
            for language in (0, 1, 2, 255):
                self.cpu.mem_write(ending.LANGUAGE + delta, bytes([language]))
                for name, rows in (("defeat", [(0, 1), (1, 0)]),
                                   ("eliminated", [(0, 1), (1, 1)]),
                                   ("continue", [(0, 1), (1, 1), (1, 0)]),
                                   ("victory", [(1, 1)])):
                    self.roster(rows + [(0, 1)] * (5 - len(rows)))
                    self.events, self.messages = [], []
                    self.execute(0x451187 if name == "victory" else 0x4510F3,
                                 end=0x4511C0 if name == "victory" else 0x451107)
                    self.assertEqual(self.messages, [self.expected_message(name, language)])

    def test_standard_campaign_unready_and_invalid_mode_keep_the_original_call(self):
        for delta in (0, 0x2000000):
            self.prepare(delta)
            for mode, ready, mission in ((0, 1, -1), (0, 1, 8), (1, 1, 8),
                                          (1, 0, -1), (2, 1, -1), (1, 2, -1)):
                self.put(self.mode, mode)
                self.put(self.ready, ready)
                self.put_game(ending.MISSION, mission)
                for entry in ending.SITES:
                    self.events, self.messages = [], []
                    self.execute(entry, end=entry + 5)
                    self.assertEqual(self.events, ["hide"])
                    self.assertFalse(self.messages)

    def test_native_hotseat_outcomes_and_exact_original_standard_presentation(self):
        if PARENT is None:
            self.skipTest("optional authenticated local parent")
        cases = (([(1, 1), (1, 1), (1, 0), (0, 1), (0, 0)], "continue", 0),
                 ([(1, 1), (0, 1), (1, 0), (0, 0), (1, 0)], "defeat", 1),
                 ([(1, 1), (0, 1), (0, 0), (0, 0), (1, 1)], "eliminated", 0))
        for delta in (0, 0x2000000):
            for rows, name, result in cases:
                self.prepare(delta, native=True)
                self.cpu.mem_write(ending.LANGUAGE + delta, b"\1")
                self.roster(rows)
                before = bytes(self.cpu.mem_read(GAME, 0x100000))
                self.assertEqual(self.execute(0x450FD0, ax=0), result)
                expected = bytearray(before)
                expected[ending.PLAYER:ending.PLAYER + 4] = bytes(4)
                self.assertEqual(bytes(self.cpu.mem_read(GAME, 0x100000)), bytes(expected))
                self.assertEqual(self.messages, [self.expected_message(name)])
                self.assertEqual(self.events, ["message", "hide", "stop_music"] +
                                 ([] if result else ["resume_music"]))
            for mission in (-1, 8):
                for victory in (False, True):
                    observations = []
                    for patched in (False, True):
                        self.prepare(delta, native=True, patched=patched)
                        if patched:
                            self.put(self.mode, 0 if mission == -1 else 1)
                        self.put_game(ending.MISSION, mission)
                        self.roster([(1, 1), (0, 1), (0, 0), (0, 0), (0, 0)] if victory else cases[0][0])
                        result = self.execute(0x451150 if victory else 0x450FD0, ax=0)
                        observations.append((result, self.events, self.messages, self.video_calls,
                                             self.hide_registers,
                                             bytes(self.cpu.mem_read(GAME, 0x100000))))
                    self.assertEqual(observations[0], observations[1])

    def test_native_sole_winner_and_other_active_seats(self):
        if PARENT is None:
            self.skipTest("optional authenticated local parent")
        for delta in (0, 0x2000000):
            for winner in range(5):
                self.prepare(delta, native=True)
                self.cpu.mem_write(ending.LANGUAGE + delta, b"\1")
                rows = [(0, 1)] * 5
                rows[winner] = (1, 1)
                self.roster(rows)
                before = bytes(self.cpu.mem_read(GAME, 0x100000))
                self.assertEqual(self.execute(0x451150, ax=winner), 1)
                self.assertEqual(self.events, ["message", "hide", "stop_music"])
                self.assertEqual(self.messages, [self.expected_message("victory")])
                self.assertEqual(bytes(self.cpu.mem_read(GAME, 0x100000)), before)
                rows[(winner + 1) % 5] = (1, 0)
                self.roster(rows)
                self.events, self.messages = [], []
                self.assertEqual(self.execute(0x451150, ax=winner), 0)
                self.assertFalse(self.events)

    def test_native_caller_flags_and_next_human_view_before_final_victory(self):
        if PARENT is None:
            self.skipTest("optional authenticated local parent")
        for delta in (0, 0x2000000):
            for outcome in ("continue", "eliminated", "defeat"):
                self.prepare(delta, native=True)
                rows = {"continue": [(1, 1), (0, 1), (1, 1), (0, 0), (1, 0)],
                        "eliminated": [(1, 1), (0, 1), (0, 1), (0, 0), (1, 1)],
                        "defeat": [(1, 1), (1, 0), (0, 1), (0, 0), (1, 0)]}[outcome]
                final = outcome == "defeat"
                self.roster(rows)
                self.put(0x5202EC, 0)
                for flag in (0x5202F8, 0x5202FC, 0x520300, 0x520304):
                    self.put(flag, 0)
                self.execute(0x40B1A6, end=0x40B0F8, bp=0)
                self.assertEqual([self.get(flag) for flag in (0x5202F8, 0x5202FC, 0x520300, 0x520304)],
                                 [int(final), 1, int(final), 0])
                if final:
                    continue
                self.put_game(147143, 0)  # viewed player
                self.put_game(140000, 100)
                self.put_game(140004, 100)
                next_human = 2 if outcome == "continue" else 4
                self.put_game(140039 + next_human * ending.STRIDE, 24)
                self.put_game(140043 + next_human * ending.STRIDE, 33)
                expected = bytearray(self.cpu.mem_read(GAME, 0x100000))
                # The authenticated centered-camera adapter converts the saved
                # native view by (-10, -5); it does not change player fog.
                for offset, value in ((147139, next_human), (147143, next_human),
                                       (140008, 14), (140012, 28)):
                    struct.pack_into("<I", expected, offset, value)
                self.events, self.messages = [], []
                self.execute(0x40AAB6, end=0x40ABF1)
                self.assertEqual(self.get(0x5202EC), next_human)
                self.assertEqual(bytes(self.cpu.mem_read(GAME, 0x100000)), bytes(expected))
                self.assertEqual(self.execute(0x451150, ax=next_human), int(outcome == "eliminated"))
                self.assertEqual(self.events, ["message", "hide", "stop_music"] if outcome == "eliminated" else [])

    def test_native_victory_caller_sets_completion_without_defeat_or_advance(self):
        if PARENT is None:
            self.skipTest("optional authenticated local parent")
        for delta in (0, 0x2000000):
            self.prepare(delta, native=True)
            self.roster([(0, 1), (0, 0), (0, 1), (0, 0), (1, 1)])
            self.cpu.mem_write(GAME + 147174 + 6, b"\0\0")
            self.cpu.mem_write(GAME + 147174 + 4, b"\4")
            self.put(0x5202EC, 4)
            for flag in (0x5202F8, 0x5202FC, 0x520300, 0x520304):
                self.put(flag, 0)
            self.execute(0x40B1A6, end=0x40B229, bp=0)
            self.assertEqual([self.get(flag) for flag in (0x5202F8, 0x5202FC, 0x520300, 0x520304)],
                             [1, 0, 0, 1])

    def test_native_modal_presents_before_either_button_can_dismiss(self):
        if PARENT is None:
            self.skipTest("optional authenticated local parent")
        for delta in (0, 0x2000000):
            self.prepare(delta, native=True)
            for button in ("left", "right"):
                self.modal_button = button
                self.modal_presented, self.modal_polls = False, 0
                self.execute(0x4453F9, end=0x44582D)
                self.assertTrue(self.modal_presented)
                self.assertEqual(self.modal_polls, 1 if button == "left" else 2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--parent", type=Path)
    options, remaining = parser.parse_known_args()
    PARENT = options.parent
    unittest.main(argv=[sys.argv[0], *remaining])
