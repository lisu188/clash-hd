"""Synthetic x86 lifecycle regressions; no game, display, files or input launch."""

from __future__ import annotations

import argparse
from importlib.util import find_spec
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.world200 import xl_flow as flow
from src.world200.native_start import _Body
from src.world200.patch_plan import PatchPlan
from tools.test_world200_native_start import RecordingPlan, word

GAME, STACK, STOP, LOBBY = 0x1600000, 0x1D08000, 0x1D0B000, 0x1D0C000
MODE, SWITCH, CREATE, LOAD = 0x800000, 0x680000, 0x680010, 0x680020
TAIL, QUEUE, CLEANUP, VICTORY = 0x690100, 0x690000, 0x690080, 0x690090
MENU_SMALL = flow.pages.SMALL
PARENT = None


class FlowPlan(RecordingPlan):
    def __init__(self):
        super().__init__(None)
        self.data_next = MODE + 16
        self.symbols.update(xl_mode=MODE, xl_switch_layout=SWITCH,
                            xl_create_game=CREATE, xl_load_pair=LOAD)
        self.chunks[MODE] = bytes(4), ()
        self.preimage = {va: bytes.fromhex(value) for va, value in (flow.SITES | flow.xl_notice.SITES).items()}
        self.preimage[0x40BA83] = flow.pages._call(
            0x40BA83, "8b98f1220200", flow.pages.STEP["put-back"], "menu")[2]

    def read(self, va, size):
        return self.preimage[va][:size]

    def edit(self, va, before, after, reason, *, fixups=()):
        if self.read(va, len(before)) != before:
            raise ValueError("test preimage mismatch")
        super().edit(va, before, after, reason, fixups=fixups)


class SourceTests(unittest.TestCase):
    def test_bad_dependencies_and_parent_fail_before_registration(self):
        for name in flow.REQUIRED:
            for value in (None, True, 0, 0x100000000):
                plan = FlowPlan()
                plan.symbols[name] = value
                before = plan.symbols.copy()
                with self.assertRaisesRegex(ValueError, "dependency"):
                    flow.install(plan)
                self.assertEqual(plan.symbols, before)
        for site in (*flow.SITES, *flow.xl_notice.SITES, 0x40BA83):
            plan = FlowPlan()
            plan.preimage[site] = b"\xcc" + plan.preimage[site][1:]
            with self.assertRaises(ValueError):
                flow.install(plan)
            self.assertEqual(len(plan.symbols), len(flow.REQUIRED))

    def test_only_menu_entries_are_installed_and_state_is_outside_game(self):
        plan = FlowPlan()
        symbols = flow.install(plan)
        self.assertEqual(set(flow.SITES) | set(flow.xl_notice.SITES), {va for va in plan.chunks if va < 0x600000})
        self.assertNotIn(0x40155F, plan.chunks)
        for name in ("pending_slot", "pending_mode", "last_map", "phase", "ready", "running"):
            self.assertGreaterEqual(symbols["xl_" + name], MODE)
        self.assertEqual(plan.chunks[symbols["xl_last_map"]][0], word(20))

    def test_authenticated_parent_accepts_every_old_byte_and_builds(self):
        if not PARENT:
            self.skipTest("optional authenticated local parent")
        plan = PatchPlan(Path(PARENT).read_bytes())
        plan.data("xl_mode", bytes(4))
        for name in flow.REQUIRED[1:]:
            plan.code(name, lambda _: b"\xb8\x01\0\0\0\xc3")
        flow.install(plan)
        image = plan.build()
        self.assertGreater(len(image), len(plan.parent))
        self.assertEqual({edit.va for edit in plan.edits}, set(flow.SITES) | set(flow.xl_notice.SITES))


@unittest.skipUnless(find_spec("unicorn"), "requires unicorn==2.1.4")
class CpuTests(unittest.TestCase):
    def prepare(self, delta=0):
        import unicorn
        from unicorn import x86_const
        self.delta = delta
        self.plan = FlowPlan()
        self.s = flow.install(self.plan)
        self.cpu = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
        self.cpu.mem_map(0x400000 + delta, 0x600000)
        self.cpu.mem_map(GAME, 0x100000)
        self.cpu.mem_map(STACK - 0x8000, 0x18000)
        self.ids = {r: getattr(x86_const, "UC_X86_REG_E" + r.upper())
                    for r in ("ax", "bx", "cx", "dx", "si", "di", "bp", "sp", "ip", "flags")}
        for address, (payload, fields) in self.plan.chunks.items():
            self.write_code(address, payload, fields)
        self.put(flow.GAME, GAME)
        self.put(flow.NATIVE_PENDING, -1)
        self.put_game(flow.MISSION, -1)
        self.events, self.actions, self.depths = [], [], []
        self.resources = 0
        self.standard_result = 0
        self.lobby = LOBBY
        self.create_failure = False
        self.load_failure = False
        self.switch_failure = False
        self.fail_switch_number = None
        self.switch_calls = 0
        self.load_mission = -1
        self.presented = []
        self.menu_black = False
        self.frozen = None
        self.legacy_control = False

        # A deliberately small native model: four saved registers, real tail
        # outcomes, original campaign frame size, and external calls modeled.
        self.write_code(flow.PLAY, bytes.fromhex("53515256"))
        self.write_code(flow.EPILOGUE, bytes.fromhex("31c05e5a595bc3"))
        self.assemble(TAIL, self.native_tail)
        self.assemble(QUEUE, self.queue_in_play)
        self.assemble(flow.CAMPAIGN, self.campaign_frame)
        self.write_code(0x4603B7, bytes.fromhex("89d8e8a2ffffff") +
                        b"\xe9" + word(0x4603DF - 0x4603C3))
        self.write_code(0x4603E4, bytes.fromhex("83c41c5f5e595bc3"))
        callbacks = (SWITCH, CREATE, LOAD, flow.INITIALIZE, flow.SCENARIO,
                     flow.UNLOAD, flow.DESTROY_MINIMAP, flow.RESET_RULES,
                     flow.pages.STEP["put-back"], self.s["xl_menu_message"], 0x460360,
                     0x444490, 0x462480, 0x4623C0, 0x460F90,
                     CLEANUP, VICTORY, flow.PLAY + 4, 0x44AD60)
        for address in callbacks:
            self.cpu.hook_add(unicorn.UC_HOOK_CODE, self.callback,
                              begin=address + delta, end=address + delta)

    def write_code(self, address, payload, fields=()):
        data = bytearray(payload)
        for offset in fields:
            struct.pack_into("<I", data, offset,
                             struct.unpack_from("<I", data, offset)[0] + self.delta)
        self.cpu.mem_write(address + self.delta, bytes(data))

    def assemble(self, address, emit):
        a = _Body(address)
        emit(a)
        self.write_code(address, a.finish(), [r.offset for r in a.relocations])

    def native_tail(self, a):
        a.transfer(CLEANUP)
        a.ptr("833d", flow.NATIVE_PENDING)
        a.emit("ff")
        a.branch("0f85", "reload")
        a.ptr("a1", flow.GAME)
        a.transfer(flow.pages.STEP["put-back"])
        a.ptr("a1", flow.GAME)
        a.imm("8b98", flow.MISSION)
        a.emit("83fbff")
        a.branch("0f84", "end")
        a.ptr("833d", 0x520304)
        a.emit("00")
        a.branch("0f84", "end")
        for mission in (9, 19):
            a.emit("83fb" + f"{mission:02x}")
            a.branch("0f84", "victory")
        a.transfer(0x40BACC, "e9")
        a.label("reload")
        a.transfer(0x40BAB6, "e9")
        a.label("victory")
        a.transfer(VICTORY)
        a.label("end")
        a.transfer(flow.EPILOGUE, "e9")

    def queue_in_play(self, a):
        a.emit("89d8")
        a.transfer(self.s["xl_queue_load"])
        a.ptr("891d", flow.NATIVE_PENDING)
        a.transfer(TAIL, "e9")

    def campaign_frame(self, a):
        a.emit("53515657 83ec1c 89c3")
        a.transfer(0x4603B2, "e9")

    def reg(self, name):
        return self.cpu.reg_read(self.ids[name])

    def set_reg(self, name, value):
        self.cpu.reg_write(self.ids[name], value & 0xFFFFFFFF)

    def get(self, address):
        return struct.unpack("<I", self.cpu.mem_read(address + self.delta, 4))[0]

    def put(self, address, value):
        self.cpu.mem_write(address + self.delta, word(value))

    def put_game(self, offset, value):
        self.cpu.mem_write(GAME + offset, word(value))

    def state(self, name):
        return self.get(self.s["xl_" + name])

    def execute(self, entry, *, resume=None, **registers):
        if isinstance(entry, str):
            entry = self.s["xl_" + entry]
        self.set_reg("sp", STACK)
        self.cpu.mem_write(STACK, word(STOP))
        for name, value in registers.items():
            self.set_reg(name, value)
        end = STOP if resume is None else resume + self.delta
        self.cpu.emu_start(entry + self.delta, end, count=3_000_000)
        self.assertEqual(self.reg("ip"), end)
        self.assertEqual(self.reg("sp"), STACK + (4 if resume is None else 0))
        return self.reg("ax")

    def ret(self, value=None):
        if value is not None:
            self.set_reg("ax", value)
        sp = self.reg("sp")
        self.set_reg("ip", struct.unpack("<I", self.cpu.mem_read(sp, 4))[0])
        self.set_reg("sp", sp + 4)

    def callback(self, _cpu, address, _size, _context):
        site = address - self.delta
        mode = self.get(MODE)
        if site == SWITCH:
            self.assertEqual(self.resources, 0, "layout changed before old cleanup")
            self.events.append(("switch", self.reg("ax")))
            self.switch_calls += 1
            failed = self.switch_failure or self.switch_calls == self.fail_switch_number
            if not failed:
                self.put(MODE, self.reg("ax"))
            return self.ret(not failed)
        if site == flow.INITIALIZE:
            if not self.legacy_control:
                self.assertEqual(self.state("ready"), 0)
            self.assertEqual(self.resources, 0)
            self.events.append(("initialize", mode))
            self.resources = 1
            self.put(flow.PALETTE, 0x2000000)
        elif site in (CREATE, flow.SCENARIO):
            self.assertEqual(self.reg("dx"), self.lobby)
            self.assertEqual(mode, int(site == CREATE))
            self.events.append(("create", self.reg("ax"), mode))
            self.put_game(flow.MISSION, -1)
            self.put(flow.MINIMAP, 0x2001000)
            self.put(MENU_SMALL, 1)
            return self.ret(int(not self.create_failure) if site == CREATE else self.standard_result)
        elif site == LOAD:
            self.assertEqual(self.frozen, (self.reg("ax"), self.reg("dx")))
            self.assertEqual(mode, self.reg("dx"))
            self.assertEqual(self.state("ready"), 0)
            self.events.append(("load", self.reg("ax"), mode))
            self.put_game(flow.MISSION, self.load_mission)
            self.put(flow.MINIMAP, 0x2001000)
            return self.ret(not self.load_failure)
        elif site == 0x444490:
            self.events.append(("legacy-load-failure",))
            return self.ret(0)
        elif site == 0x44AD60:
            self.cpu.mem_write(self.reg("ax"), bytes(1423))
        elif site == flow.UNLOAD:
            self.events.append(("release", mode))
            self.assertEqual(self.resources, 1)
            self.resources = 0
        elif site == flow.DESTROY_MINIMAP:
            self.events.append(("destroy-minimap", bool(self.get(flow.MINIMAP))))
        elif site == flow.RESET_RULES:
            self.events.append(("reset-rules",))
        elif site == flow.pages.STEP["put-back"]:
            self.assertEqual(self.resources, 0)
            self.events.append(("menu", bool(self.get(MENU_SMALL))))
            self.put(MENU_SMALL, 0)
            self.set_reg("bx", struct.unpack("<I", self.cpu.mem_read(GAME + flow.MISSION, 4))[0])
        elif site == self.s["xl_menu_message"]:
            self.assertFalse(self.menu_black, "error dialog opened while the palette was black")
            self.assertEqual(self.resources, 0)
            self.assertEqual(self.state("ready"), 0)
            self.assertEqual(self.get(MENU_SMALL), 0)
            self.presented.append(bytes(self.cpu.mem_read(self.reg("ax"), 128)).split(b"\0")[0])
            self.events.append(("error",))
        elif site == 0x460360:
            self.assertEqual(mode, 0)
            self.events.append(("mission", self.reg("ax")))
            self.put_game(flow.MISSION, self.reg("ax"))
            self.put(MENU_SMALL, 1)
        elif site == VICTORY:
            self.events.append(("victory", self.reg("bx")))
        elif site in (0x462480, 0x4623C0, 0x460F90):
            self.events.append(("native-page", site))
        elif site == CLEANUP:
            self.assertEqual(self.resources, 1)
            self.events.append(("cleanup", mode))
            self.resources = 0
        elif site == flow.PLAY + 4:
            self.assertEqual(self.state("ready"), 1)
            self.assertEqual(self.state("phase"), 2)
            self.events.append(("play", mode))
            self.depths.append(self.reg("sp"))
            self.put(flow.NATIVE_PENDING, -1)
            self.put(0x520304, 0)
            action = self.actions.pop(0) if self.actions else ("quit",)
            if action[0] == "load":
                _, slot, target = action
                self.frozen = slot, target
                self.set_reg("bx", slot)
                self.set_reg("dx", target)
                self.set_reg("ip", QUEUE + self.delta)
            else:
                if action[0] == "finish":
                    self.put(0x520304, 1)
                self.set_reg("ip", TAIL + self.delta)
            return
        self.ret()

    def new(self, map_id, *, native_hooks=False):
        self.put(flow.SELECTED_MAP, map_id)
        if native_hooks:
            self.execute(0x44819C, resume=0x4481A1)
            self.execute(0x448217, resume=0x448221, ax=map_id, dx=LOBBY)
        else:
            self.execute("new_prepare")
            self.execute("new_game", ax=map_id, dx=LOBBY)

    def queued(self, slot, mode):
        self.assertEqual(self.execute("queue_load", ax=slot, dx=mode), 1)
        self.frozen = slot, mode

    def clean(self):
        self.assertEqual(self.resources, 0)
        for name in ("phase", "ready", "running"):
            self.assertEqual(self.state(name), 0, name)
        for name in ("pending_slot", "pending_mode"):
            self.assertEqual(self.state(name), 0xFFFFFFFF, name)
        self.assertEqual(self.get(flow.PALETTE), 0)
        self.assertEqual(self.get(flow.MINIMAP), 0)

    def test_queue_and_cancel_preserve_layout_and_non_result_registers(self):
        for delta in (0, 0x2000000):
            self.prepare(delta)
            sentinel = dict(bx=0x1234, cx=0x2345, dx=1, si=0x3456, di=0x4567, bp=0x5678)
            self.assertEqual(self.execute("queue_load", ax=9, **sentinel), 1)
            self.assertEqual(self.get(MODE), 0)
            for reg, value in sentinel.items():
                self.assertEqual(self.reg(reg), value)
            for slot, mode in ((-1, 0), (10, 0), (3, -1), (3, 2)):
                self.assertEqual(self.execute("queue_load", ax=slot, dx=mode), 0)
                self.assertEqual((self.state("pending_slot"), self.state("pending_mode")), (9, 1))
            self.execute("cancel_load")
            self.assertEqual(self.state("pending_slot"), 0xFFFFFFFF)
            self.assertEqual(self.state("pending_mode"), 0xFFFFFFFF)

    def test_standard_zero_and_sparse_success_and_xl_choice(self):
        for delta in (0, 0x2000000):
            for map_id, result in ((0, 0), (19, 4269), (20, 1), (21, 1)):
                self.prepare(delta)
                self.standard_result = result
                self.new(map_id, native_hooks=True)
                self.assertEqual(self.state("last_map"), map_id)
                self.assertEqual([x for x in self.events if x[0] == "play"], [("play", int(map_id >= 20))])
                self.assertEqual(self.events[:3], [("switch", int(map_id >= 20)),
                                                ("initialize", int(map_id >= 20)),
                                                ("create", map_id, int(map_id >= 20))])
                self.clean()

    def test_bad_id_switch_failure_and_xl_setup_failure_never_play(self):
        for delta in (0, 0x2000000):
            for fault in (-2, 22, 255, "switch", "constructor"):
                self.prepare(delta)
                self.put(self.s["xl_last_map"], 19)
                self.switch_failure = fault == "switch"
                self.create_failure = fault == "constructor"
                self.new(fault if isinstance(fault, int) else 20)
                self.assertFalse(any(x[0] == "play" for x in self.events))
                self.assertEqual(self.state("last_map"), 19)
                self.execute("menu_notice")
                self.assertEqual(len(self.presented), 1)
                self.assertEqual(sum(x[0] == "release" for x in self.events), int(fault == "constructor"))
                self.clean()
                self.execute("release_partial")
                self.clean()

    def test_both_menu_load_entries_select_mode_before_initialization(self):
        for delta in (0, 0x2000000):
            for site, end in ((0x448B6F, 0x448B79), (0x44A4FA, 0x44A504)):
                for target in (0, 1):
                    self.prepare(delta)
                    self.put(MODE, 1 - target)
                    self.queued(3, target)
                    self.execute(site, resume=end, ax=3)
                    self.assertEqual(self.events[:3], [("switch", target), ("initialize", target), ("load", 3, target)])
                    self.assertEqual(self.state("last_map"), 20)
                    self.clean()

    def test_completed_and_failed_entry_adapters_return_native_zero(self):
        for delta in (0, 0x2000000):
            for failed in (False, True):
                self.prepare(delta)
                self.create_failure = failed
                self.new(21)
                self.assertEqual(self.reg("ax"), 0)
                self.clean()
                self.prepare(delta)
                self.queued(9, 1)
                self.load_failure = failed
                self.execute("load_and_play", ax=9)
                self.assertEqual(self.reg("ax"), 0)
                self.clean()

    def test_authenticated_failed_load_delivers_notice_after_native_menu_palette(self):
        if not PARENT:
            self.skipTest("optional authenticated local parent")
        import unicorn
        from src.patcher.pe_extension import _old_relocations
        parent = PatchPlan(Path(PARENT).read_bytes())
        fields = _old_relocations(parent.parent, parent.pe)[1]
        for delta in (0, 0x2000000):
            self.prepare(delta)
            for address, size in ((0x448B07, 0x77), (0x447B81, 0x7D)):
                rva = address - parent.pe.image_base
                self.write_code(address, parent.read(address, size),
                                [v - rva for v in fields if rva <= v < rva + size])
            for site in (0x448B61, 0x448B6F, 0x447BF1):
                if site in self.plan.chunks:
                    self.write_code(site, *self.plan.chunks[site])
            sequence = []

            def screen_callback(_cpu, address, _size, _context):
                site = address - delta
                if site == 0x404F20:
                    self.menu_black = True
                    sequence.append("fade-out")
                elif site == 0x405020:
                    self.assertEqual(self.reg("ax"), 0x51D4C0 + delta)
                    self.assertEqual(self.reg("dx"), 0x543D80 + delta)
                    self.assertEqual(self.reg("bx"), 60)
                    self.menu_black = False
                    sequence.append("fade-in")
                elif site == 0x460EA0:
                    sequence.append("menu-cursor-present")
                self.ret()
                if site == 0x46F140:  # native CSS_StopSound consumes its two arguments
                    self.set_reg("sp", self.reg("sp") + 8)

            for address in (0x404F20, 0x405020, 0x405920, 0x46F140,
                            0x419D80, 0x460CB0, 0x460D80, 0x460EA0):
                self.cpu.hook_add(unicorn.UC_HOOK_CODE, screen_callback,
                                  begin=address + delta, end=address + delta)
            self.put(0x544190, 1)
            self.put(0x5441E0, 9)
            self.queued(9, 1)
            self.load_failure = True
            self.execute(0x448B07, resume=0x447D61)
            self.assertTrue(self.menu_black)
            self.assertEqual(self.presented, [])
            self.assertEqual(self.state("error"), 1)
            self.clean()
            self.execute(0x447B81, resume=0x447BFE)
            self.assertEqual(sequence, ["fade-out", "fade-in", "menu-cursor-present"])
            self.assertEqual(len(self.presented), 1)
            self.assertEqual(self.state("error"), 1)  # diagnostic survives dismissal
            self.execute(0x447BF1, resume=0x447BF7)
            self.assertEqual(len(self.presented), 1)

    def test_authenticated_secondary_new_game_starts_standard_after_xl(self):
        if not PARENT:
            self.skipTest("optional authenticated local parent")
        from src.patcher.pe_extension import _old_relocations
        parent = PatchPlan(Path(PARENT).read_bytes())
        fields = _old_relocations(parent.parent, parent.pe)[1]
        for delta in (0, 0x2000000):
            for map_id in (0, 19, 20, 21, 22, -1):
                self.prepare(delta)
                self.put(MODE, 1)
                self.put(flow.SELECTED_MAP, map_id)
                self.put(self.s["xl_last_map"], 21)
                self.cpu.mem_write(0x544188 + delta, bytes((3, 0, 5, 5, 5)))
                # Execute the complete native wrapper, including its 7 KiB
                # stack roster and all original return-register restoration.
                address, size = 0x449B2C, 0xFF
                rva = address - parent.pe.image_base
                self.write_code(address, parent.read(address, size),
                                [v - rva for v in fields if rva <= v < rva + size])
                for site in (0x449B5C, 0x449BD8):
                    if site in self.plan.chunks:
                        self.write_code(site, *self.plan.chunks[site])
                self.lobby = STACK - 24 - 0x1BCC
                self.execute(0x449B50)
                valid = map_id in (0, 19)
                self.assertEqual(sum(e[0] == "play" for e in self.events), int(valid))
                self.assertEqual(self.get(MODE), 0 if valid else 1)
                self.assertEqual(self.state("last_map"), map_id if valid else 21)
                self.assertEqual(self.reg("ax"), 0)
                self.execute("menu_notice")
                self.assertEqual(len(self.presented), int(not valid))
                self.clean()

    def test_failed_reload_restores_menu_once_and_can_start_again(self):
        for delta in (0, 0x2000000):
            for initial, target in ((0, 1), (20, 0), (20, 1)):
                self.prepare(delta)
                self.actions = [("load", 3, target)]
                self.load_failure = True
                self.new(initial)
                names = [e[0] for e in self.events]
                self.assertEqual(names.count("play"), 1)
                self.assertEqual(names.count("cleanup"), 1)
                self.assertEqual(names.count("release"), 1)
                self.assertEqual([e for e in self.events if e[0] == "menu"], [("menu", True)])
                self.assertLess(names.index("cleanup"), names.index("load"))
                self.assertLess(names.index("release"), names.index("menu"))
                self.clean()
                self.load_failure = False
                self.new(19)
                self.new(21)
                self.clean()
                self.assertEqual(self.state("last_map"), 21)

    def test_mismatch_and_cancel_do_not_load_or_replace_live_mode(self):
        for delta in (0, 0x2000000):
            self.prepare(delta)
            self.queued(3, 1)
            self.execute("cancel_load")
            self.assertEqual(self.get(MODE), 0)
            self.assertFalse(self.events)
            self.queued(3, 1)
            self.execute("load_and_play", ax=4)
            self.assertFalse(any(e[0] in ("switch", "initialize", "load", "play") for e in self.events))
            self.assertEqual(self.get(MODE), 0)
            self.clean()

    def test_repeated_loads_and_campaigns_have_bounded_stack(self):
        for delta in (0, 0x2000000):
            self.prepare(delta)
            self.actions = [("load", 3, n % 2) for n in range(1000)]
            self.new(20)
            self.assertEqual(len(self.depths), 1001)
            self.assertEqual(len(set(self.depths)), 1)
            self.clean()
            self.prepare(delta)
            self.load_mission = 8
            self.actions = [(kind, 3, 0) if kind == "load" else (kind,)
                            for _ in range(100) for kind in ("finish", "load")]
            self.execute(flow.CAMPAIGN, ax=8)
            self.assertEqual(len(set(self.depths)), 1)
            self.assertEqual(sum(e == ("mission", 9) for e in self.events), 100)
            self.clean()

    def test_campaign_initialization_and_terminal_missions(self):
        for delta in (0, 0x2000000):
            for mission in (0, 10, 8, 18, 9, 19):
                self.prepare(delta)
                self.put(MODE, 1)
                self.actions = [("finish",)] if mission >= 8 and mission != 10 else []
                self.execute(flow.CAMPAIGN, ax=mission)
                missions = [e[1] for e in self.events if e[0] == "mission"]
                self.assertEqual(missions, [mission, mission + 1] if mission in (8, 18) else [mission])
                self.assertEqual([e[1] for e in self.events if e[0] == "victory"],
                                 [mission] if mission in (9, 19) else [])
                self.assertEqual(self.events[:2], [("switch", 0), ("initialize", 0)])
                self.assertEqual(self.state("last_map"), 20)
                self.clean()

    def test_loaded_free_game_cannot_advance_abandoned_campaign(self):
        for delta in (0, 0x2000000):
            self.prepare(delta)
            self.actions = [("load", 3, 1), ("finish",)]
            self.load_mission = -1
            self.execute(flow.CAMPAIGN, ax=8)
            self.assertEqual([e for e in self.events if e[0] == "mission"], [("mission", 8)])
            self.assertFalse(any(e[0] == "victory" for e in self.events))
            self.clean()

    def test_legacy_failed_reload_control_reaches_play_with_failed_data(self):
        self.prepare()
        self.legacy_control = True  # The old tail has no readiness transition.
        self.write_code(0x40BAB6, bytes.fromhex(
            "e885fbffff a1641b5100 e8cb890300 e896fbffff ebe3"))
        self.actions = [("load", 3, 1)]
        self.new(20)
        self.assertIn(("legacy-load-failure",), self.events)
        self.assertEqual(sum(e[0] == "play" for e in self.events), 2)
        self.assertEqual(len(set(self.depths)), 2)

    def test_error_scroll_uses_each_language_and_unknown_falls_back(self):
        for delta in (0, 0x2000000):
            for language in (0, 1, 2, 255):
                self.prepare(delta)
                self.cpu.mem_write(0x511130 + delta, bytes([language]))
                self.create_failure = True
                self.new(20)
                self.assertEqual(self.presented, [])
                self.execute("menu_notice")
                expected = flow.ERROR_TEXTS[language if language < 3 else 0]
                self.assertEqual(self.presented, [expected.translate(flow.LETTERS).encode("latin-1")])

    def test_notice_is_one_shot_and_preserves_menu_registers_and_flags(self):
        for delta in (0, 0x2000000):
            self.prepare(delta)
            registers = dict(ax=0x1234, bx=0x2345, cx=0x3456, dx=0x4567,
                             si=0x5678, di=0x6789, bp=0x789A, flags=0x246)
            self.execute("recover")
            self.assertEqual(self.presented, [])
            self.assertEqual(self.state("notice_pending"), 1)
            self.clean()
            for _ in range(2):
                self.execute("menu_notice", **registers)
                self.assertEqual({name: self.reg(name) for name in registers}, registers)
                self.assertEqual(len(self.presented), 1)
                self.assertEqual(self.state("notice_pending"), 0)
                self.assertEqual(self.state("error"), 1)
            # The normal idle gate still reads the native menu exit flag.
            self.put(0x543D78, 7)
            self.execute(0x447BF1, resume=0x447BF7, **registers)
            self.assertEqual(self.reg("dx"), 7)
            self.assertEqual(self.reg("flags"), registers["flags"])
            self.assertEqual(len(self.presented), 1)
            self.execute("initialize", ax=0)
            self.assertEqual(self.state("error"), 0)
            self.assertEqual(self.state("notice_pending"), 0)
            self.execute("release_partial")
            self.clean()

    def test_changed_new_game_choice_and_failed_campaign_continuation_recover_once(self):
        for delta in (0, 0x2000000):
            self.prepare(delta)
            self.put(flow.SELECTED_MAP, 0)
            self.execute("new_prepare")
            self.execute("new_game", ax=20, dx=LOBBY)
            self.assertFalse(any(e[0] in ("create", "play") for e in self.events))
            self.execute("menu_notice")
            self.assertEqual(len(self.presented), 1)
            self.clean()
            self.prepare(delta)
            self.fail_switch_number = 2
            self.actions = [("finish",)]
            self.execute(flow.CAMPAIGN, ax=8)
            self.assertEqual([e for e in self.events if e[0] == "mission"], [("mission", 8)])
            self.execute("menu_notice")
            self.assertEqual(len(self.presented), 1)
            self.clean()

    def authenticated_control_spans(self):
        from src.patcher.pe_extension import _old_relocations
        parent = PatchPlan(Path(PARENT).read_bytes())
        fields = _old_relocations(parent.parent, parent.pe)[1]
        for address, size in ((0x40BA73, 0x68), (0x460370, 0x7C),
                              (0x448210, 0x11), (0x448B61, 0x18), (0x44A4F0, 0x16)):
            rva = address - parent.pe.image_base
            offsets = [value - rva for value in fields if rva <= value < rva + size]
            self.assertTrue(all(offset <= size - 4 for offset in offsets))
            self.write_code(address, parent.read(address, size), offsets)
        for address in (0x40BAB6, 0x40BACC, 0x4603B2, 0x4603DF,
                        0x448217, 0x448B61, 0x448B6F, 0x44A4F3, 0x44A4FA):
            self.write_code(address, *self.plan.chunks[address])

        def actual_tail(a):
            a.transfer(CLEANUP)
            a.transfer(0x40BA73, "e9")

        self.assemble(TAIL, actual_tail)

    def test_authenticated_native_tail_campaign_and_menu_callers(self):
        if not PARENT:
            self.skipTest("optional authenticated local parent")
        for delta in (0, 0x2000000):
            for mission in (8, 9, 18, 19):
                self.prepare(delta)
                self.authenticated_control_spans()
                self.put(MODE, 1)
                self.actions = [("finish",)]
                self.execute(flow.CAMPAIGN, ax=mission)
                expected = [mission, mission + 1] if mission in (8, 18) else [mission]
                self.assertEqual([e[1] for e in self.events if e[0] == "mission"], expected)
                self.clean()
            self.prepare(delta)
            self.authenticated_control_spans()
            self.actions = [("load", 3, 1)]
            self.load_failure = True
            self.new(19, native_hooks=True)
            self.assertEqual(sum(e[0] == "play" for e in self.events), 1)
            self.execute("menu_notice")
            self.assertEqual(len(self.presented), 1)
            self.clean()
            for entry, end in ((0x448B61, 0x448B79), (0x44A4F0, None)):
                self.prepare(delta)
                self.authenticated_control_spans()
                self.queued(3, 1)
                self.execute(entry, resume=end, ax=3, bx=3, di=1)
                self.assertEqual(sum(e[0] == "play" for e in self.events), 1)
                self.clean()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--parent", type=Path)
    args, remainder = parser.parse_known_args()
    PARENT = args.parent
    unittest.main(argv=[sys.argv[0], *remainder])
