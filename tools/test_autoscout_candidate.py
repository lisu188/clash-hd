"""Exercise the scouting callbacks, optionally also checking an authenticated local build."""

import argparse
from pathlib import Path
import struct
import sys
import unittest

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import test_map_autoscout as sim
from src.patcher import battle_hd_complete_autoscout as recipe
from src.patcher import map_autoscout as scout

CANDIDATE = None


class Layout(scout.Overlay):
    """Use the production code and data allocators and capture the proposed edits."""

    def __init__(self):
        self.code_va = 0xA44000
        self.data_va = self.code_va + scout.CODE_WINDOW
        self.text, self.art = bytearray(), bytearray()
        self.symbols = {"scout_state": self.data_va + scout.ART_WINDOW}
        self.sites = {}
        scout.install(self)

    def edit(self, va, before, after, reason):
        if not reason or va in self.sites:
            raise ValueError("unspecified or repeated hook")
        self.sites[va] = before, after


class Recipe(unittest.TestCase):
    def test_installed_scout_and_map_shortcuts(self):
        if not CANDIDATE:
            self.skipTest("supply --candidate EXE for the local 1080p Autoscout build")
        import test_map_end_turn as end
        import test_map_shortcuts as keys
        from src.patcher import complete_map_tabs as corners

        image = CANDIDATE.read_bytes()
        recipe.pe._identity(image, recipe.CANDIDATE_SHA256, "Autoscout candidate")
        view, layout = recipe.pe.inspect_pe(image), Layout()
        expected = {va: new for va, (_, new) in layout.sites.items()}
        expected.update({layout.code_va: layout.text, layout.data_va: layout.art})
        code, rows = corners.tabs.emit(corners.CODE, corners.tabs.bg.STATE, 1920, corners.menu.CODE)
        expected[corners.CODE] = code
        for address, _, payload, _ in rows:
            self.assertNotIn(address, expected)
            expected[address] = payload
        for va, data in expected.items():
            offset = view.file_offset(va - view.image_base, len(data))
            self.assertEqual(image[offset : offset + len(data)], data, hex(va))
        end.Keyboard().check_installed_branches(image, end.STATE, complete=True)
        keys.Commands().check_installed_commands(image, keys.CODE, end.STATE, complete=True)

    def test_bad_inputs_fail_before_the_image_can_be_edited(self):
        with self.assertRaisesRegex(ValueError, "retail executable SHA-256 mismatch"):
            recipe.build_candidate(b"unrecognized", "1920x1080")
        with self.assertRaisesRegex(ValueError, "Autoscout parent SHA-256 mismatch"):
            scout.Overlay(b"unrecognized")

    def test_hooks_are_separate_and_in_range(self):
        p = Layout()
        self.assertEqual(len(p.sites), 22)
        self.assertLess(len(p.text), scout.CODE_WINDOW)
        self.assertLessEqual(len(p.art), scout.ART_WINDOW)
        end = 0
        for address, (old, new) in sorted(p.sites.items()):
            self.assertGreaterEqual(address, end)
            self.assertEqual(len(old), len(new))
            self.assertEqual(new[0], 0xE8)
            self.assertEqual(new[5:], b"\x90" * (len(new) - 5))
            target = address + 5 + struct.unpack_from("<i", new, 1)[0]
            self.assertIn(target, range(p.code_va, p.code_va + len(p.text)))
            end = address + len(new)
        with self.assertRaises(ValueError):
            p.data("excess", bytes(scout.ART_WINDOW))
        with self.assertRaises(ValueError):
            p.code("status", lambda _: b"\xc3")


@unittest.skipUnless(sim.uc, "Unicorn needed for installed callback tests")
class Installed(unittest.TestCase):
    def board(self, base=0x10400000):
        self.p = p = Layout()
        self.b = b = sim.Board(base)
        b.state = b.va(p.symbols["scout_state"])
        b.cpu.mem_write(b.va(p.code_va), bytes(p.text))
        b.cpu.mem_write(b.va(p.data_va), bytes(p.art))
        for site, (old, new) in p.sites.items():
            b.cpu.mem_write(b.va(site), new)
            if old[0] == 0xE8:
                target = site + 5 + struct.unpack_from("<i", old, 1)[0]
                b.cpu.mem_write(b.va(target), b"\xc3")
        b.stack(0, 1, 2, (12, 14))
        b.reveal(6)
        self.assertEqual(self.call("toggle"), 2)
        return b

    def call(self, entry, a=0, b=0, d=0, caller=0):
        m, p, x86 = self.b, self.p, sim.x86
        regs = [getattr(x86, "UC_X86_REG_E" + r) for r in ("AX", "BX", "DX", "CX", "SI", "DI", "BP", "FLAGS")]
        args = [a, b, d, 718, 819, 920, 1021, 0x247]
        for r, value in zip(regs, args):
            m.cpu.reg_write(r, value)
        m.cpu.reg_write(x86.UC_X86_REG_ESP, sim.SP)
        m.put(sim.SP, sim.STOP)
        # PlayGame's caller is four saved dwords above its entry hook.
        m.put(sim.SP + 16, m.va(caller) if caller else 0)
        if isinstance(entry, int):
            start = m.va(entry)
            until = start + len(p.sites[entry][0])
        else:
            start, until = m.va(p.symbols[entry]), sim.STOP
        m.cpu.emu_start(start, until, count=15_000_000)
        self.assertEqual(m.cpu.reg_read(x86.UC_X86_REG_EIP), until)
        self.assertEqual(m.cpu.reg_read(x86.UC_X86_REG_ESP), sim.SP + 4 * (until == sim.STOP))
        actual = [m.cpu.reg_read(r) for r in regs]
        self.assertEqual(actual[1:], args[1:])
        if until != sim.STOP:
            self.assertEqual(actual[0], a)
        return actual[0]

    def test_human_entry_consumes_once_and_restores_the_original_store(self):
        for base in (0x400000, 0x10400000):
            b = self.board(base)
            b.put(b.va(0x5202F8), 1)
            self.call(scout.TURN_SITE)
            self.assertEqual(b.get(b.va(0x5202F8)), 0)
            self.assertEqual(b.budgets(0), [0, 2])
            self.assertEqual(len(b.charges), 3)
            self.assertEqual(self.call("status"), 2)
            self.call(scout.TURN_SITE)
            self.assertEqual(b.get(b.state + 56), 1)

    def test_cancelled_reload_and_real_reset_are_separate(self):
        b = self.board()
        self.call(0x40B67B, caller=0x40BACA)
        self.assertEqual(self.call("status"), 2)
        for site in (0x44468D, 0x40B67B):
            b.put(b.va(self.p.symbols["shift_bar_state"]), 0x01010101)
            self.call(site)
            self.assertEqual(self.call("status"), 1)
            self.assertEqual(b.get(b.va(self.p.symbols["shift_bar_state"])), 3)
            self.assertEqual(self.call("toggle"), 2)

    def test_native_movement_with_no_route_is_not_a_manual_override(self):
        b = self.board()
        self.call(0x41035B)
        self.assertEqual(self.call("status"), 2)
        b.put(sim.army(0) + 316, 3)
        self.call(0x41035B)
        self.assertEqual(b.get(b.state + 60, "B"), 0)
        self.assertEqual(b.get(sim.army(0) + 316), 3)

    def test_transfer_forgets_both_slots_and_creation_cannot_inherit_a_flag(self):
        b = self.board()
        b.stack(7, 4, 3)
        b.select(7)
        self.assertEqual(self.call("toggle"), 2)
        self.call(0x423224, a=sim.army(0), b=sim.army(7))
        self.assertEqual(self.call("status"), 1)
        b.select(0)
        self.assertEqual(self.call("status"), 1)
        self.call("toggle")
        self.call(0x40F663, a=0)
        self.assertEqual(self.call("status"), 1)

    def test_builder_and_ambush_keep_the_original_registers(self):
        b = self.board()
        self.call(0x41D331)
        self.assertEqual(self.call("toggle"), 2)
        b.put(b.state + 20, 1)
        b.put(b.state + 24, 0)
        b.put(sim.army(0) + 316, 1)
        self.call(0x4104D7, a=1)
        self.assertEqual(b.get(sim.army(0) + 316), 0)
        self.assertEqual(b.budgets(0), [12, 14])
        self.assertEqual(b.get(b.state + 60, "B"), 0)


if __name__ == "__main__":
    options = argparse.ArgumentParser(add_help=False)
    options.add_argument("--candidate", type=Path)
    args, sys.argv[1:] = options.parse_known_args()
    CANDIDATE = args.candidate
    if CANDIDATE and not sim.uc:
        options.error("Unicorn is required for installed tests")
    unittest.main()
