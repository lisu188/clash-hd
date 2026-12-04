#!/usr/bin/env python3
"""Verify castle HUD return admission, panel rectangle and preserved native ABI."""
import argparse
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import hd_multires_complete_castle_hud as hud


class CastleHudTests(unittest.TestCase):
    def test_exact_stage_and_expected_parent(self):
        self.assertNotEqual(hud.stage(), hud.parent.stage())
        with self.assertRaises(ValueError):
            hud.stage("classic")
        with self.assertRaises(ValueError):
            hud.build_candidate(b"unknown", "1280x720")

    def test_each_preset_uses_its_own_six_cell_rectangle(self):
        entries = {"present_bands": 0x501000, "compose_panel": 0x502000, "present_map_rect": 0x503000}
        for size in hud.RESOLUTIONS:
            layout = hud.FramedViewport(*map(int, size.split("x")))
            bundle = hud.emit(0x600000, layout, entries)
            calls = [r for r in bundle.relocations if r.target == entries["present_map_rect"]]
            rects = [tuple(struct.unpack_from("<I", bundle.code, call.offset - n)[0] for n in (20, 15, 10, 5))
                     for call in calls]
            self.assertEqual(rects, [r.as_tuple() for r in (*layout.frame_bands, layout.action_bar)])
            self.assertFalse(hud.clip.absolute_relocation_offsets(bundle))


def cpu_case(size, delta):
    import unicorn
    from unicorn import x86_const as x86
    entries = {"present_bands": 0x501000, "compose_panel": 0x502000, "present_map_rect": 0x503000}
    layout = hud.FramedViewport(*map(int, size.split("x")))
    bundle = hud.emit(0x600000, layout, entries)
    check = unittest.TestCase()
    regs = (x86.UC_X86_REG_EAX, x86.UC_X86_REG_EBX, x86.UC_X86_REG_ECX, x86.UC_X86_REG_EDX,
            x86.UC_X86_REG_EBP, x86.UC_X86_REG_ESI, x86.UC_X86_REG_EDI)
    rects = [r.as_tuple() for r in (*layout.frame_bands, layout.action_bar)]
    for rejected_call in range(8):
        vm = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
        vm.mem_map(0x500000 + delta, 0x120000)
        vm.mem_write(bundle.base_va + delta, bundle.code)
        names = {address + delta: name for name, address in entries.items()}
        for addr in names:
            vm.mem_write(addr, b"\xc3")
        stack, stop = 0x61E000 + delta, 0x611000 + delta
        vm.mem_write(stack, struct.pack("<I", stop))
        observed, pieces = [], []
        starting = (1, 0xAB, 0xCD, 0xDE, 0xEF, 0x200, 0x300)

        def observe(machine, address, length, user):
            if address in names:
                name = names[address]
                observed.append(name)
                if name == "present_map_rect":
                    pieces.append(tuple(machine.reg_read(r) for r in regs[:4]))
                machine.reg_write(regs[0], int(len(observed) != rejected_call))

        vm.hook_add(unicorn.UC_HOOK_CODE, observe)
        for r, value in zip(regs, starting):
            vm.reg_write(r, value)
        vm.reg_write(x86.UC_X86_REG_ESP, stack)
        vm.reg_write(x86.UC_X86_REG_EFLAGS, 0x246)
        vm.emu_start(bundle.base_va + delta, stop, count=240)
        expected = ["present_bands", "compose_panel"] + ["present_map_rect"] * 5
        check.assertEqual(observed, expected[:rejected_call or 7])
        check.assertEqual(pieces, rects[:len(pieces)])
        check.assertEqual([vm.reg_read(r) for r in regs],
                          [int(rejected_call != 1), *starting[1:]])
        check.assertEqual(vm.reg_read(x86.UC_X86_REG_EFLAGS) & 0x8D5, 0x246 & 0x8D5)
        check.assertEqual(vm.reg_read(x86.UC_X86_REG_ESP), stack + 4)
        check.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), stop)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpu", action="store_true")
    args = parser.parse_args()
    if not unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(CastleHudTests)).wasSuccessful():
        raise SystemExit(1)
    if args.cpu:
        for size in hud.RESOLUTIONS:
            for delta in (0, 0x30000):
                cpu_case(size, delta)
            print(size, "five sized rectangle calls, all rejection paths and both load bases passed")
