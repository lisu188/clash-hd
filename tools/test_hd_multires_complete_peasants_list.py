#!/usr/bin/env python3
"""Check the destination list coordinates, native source and cleanup."""
import argparse
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import hd_multires_complete_peasants_list as recipe


class PeasantsListTests(unittest.TestCase):
    def test_selects_complete_hd_only(self):
        self.assertNotEqual(recipe.stage(), recipe.controls.stage())
        with self.assertRaises(ValueError):
            recipe.stage("classic")
        with self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown", "1920x1080")

    def test_emitter_exposes_all_three_paths(self):
        for resolution in recipe.RESOLUTIONS:
            w, h = map(int, resolution.split("x"))
            routine = recipe._emit(0x600000, {"state_va": 0x590000, "modal_entry_vas": {"is_active": 0x570000}},
                                   0x58F100, w, h)
            self.assertTrue({"origin", "copy", "leave"}.issubset(routine.entries))
            self.assertLess(len(routine.code), 512)


def cpu_case(width, height, delta):
    import unicorn
    from unicorn import x86_const as x86
    check = unittest.TestCase()
    base, state, active, leave = 0x600000, 0x590000, 0x570000, 0x58F100
    owner = {"state_va": state, "modal_entry_vas": {"is_active": active}}
    routine = recipe._emit(base, owner, leave, width, height)
    loaded = bytearray(routine.code)
    for offset in recipe.clip.absolute_relocation_offsets(routine):
        value, = struct.unpack_from("<I", loaded, offset)
        struct.pack_into("<I", loaded, offset, value + delta)
    machine = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
    machine.mem_map(0x400000 + delta, 0x220000)
    machine.mem_write(base + delta, bytes(loaded))
    machine.mem_write(active + delta, bytes.fromhex("b801000000c3"))
    stack, stop, native = 0x615000 + delta, 0x405000 + delta, 0x6E10000
    dx, dy = (width - 640) // 2, (height - 480) // 2
    x, y = recipe.NATIVE_X, recipe.NATIVE_Y
    registers = [x86.UC_X86_REG_EAX, x86.UC_X86_REG_EDX, x86.UC_X86_REG_EBX,
                 x86.UC_X86_REG_ECX, x86.UC_X86_REG_EBP, x86.UC_X86_REG_ESI, x86.UC_X86_REG_EDI]

    def store(addr, value):
        machine.mem_write(addr + delta, struct.pack("<I", value))

    def origins():
        return struct.unpack("<II", machine.mem_read(recipe.LIST_X + delta, 8))

    def run(name, target, regs, args, expected_regs, expected_args):
        machine.reg_write(x86.UC_X86_REG_ESP, stack)
        machine.reg_write(x86.UC_X86_REG_EFLAGS, 0x246)
        for reg, value in zip(registers, [*regs, 7, 8, 9]):
            machine.reg_write(reg, value)
        machine.mem_write(stack, struct.pack("<5I", stop, *args))
        machine.emu_start(routine.entries[name] + delta, target, count=256)
        check.assertEqual(machine.reg_read(x86.UC_X86_REG_EIP), target)
        check.assertEqual(machine.reg_read(x86.UC_X86_REG_ESP), stack + (4 if target == stop else 0))
        check.assertEqual(machine.reg_read(x86.UC_X86_REG_EFLAGS) & 0x8D5, 0x246 & 0x8D5)
        check.assertEqual([machine.reg_read(reg) for reg in registers], [*expected_regs, 7, 8, 9])
        check.assertEqual(struct.unpack("<4I", machine.mem_read(stack + 4, 16)), tuple(expected_args))

    store(state + recipe.controls.canvas.STATE["native"], native)
    store(recipe.controls.TABLE, recipe.controls.ORIGINS[0][0] + dx)
    regs, args = [x, y, 3, 5], [1, 2, 3, 4]
    run("origin", stop, regs, args, regs, args)
    check.assertEqual(origins(), (x + dx, y + dy))
    for row in (0, 4):
        top = y + row * 18
        physical_regs = [native, 0, x + dx, top + dy]
        physical_args = [x + dx + 266, top + dy + 18, x + dx, top + dy]
        native_regs = [native, 0, x, top]
        native_args = [x + 266, top + 18, x + dx, top + dy]
        run("copy", 0x4024E0 + delta, physical_regs, physical_args, native_regs, native_args)
        other = [native + 4, *physical_regs[1:]]
        run("copy", 0x4024E0 + delta, other, physical_args, other, physical_args)
    run("leave", leave + delta, regs, args, regs, args)
    check.assertEqual(origins(), (x, y))
    store(state + recipe.controls.canvas.STATE["fault"], 1)
    run("origin", 0x436610 + delta, regs, args, regs, args)
    check.assertEqual(origins(), (x, y))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpu", action="store_true")
    args = parser.parse_args()
    if not unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(PeasantsListTests)).wasSuccessful():
        raise SystemExit(1)
    if args.cpu:
        for resolution in recipe.RESOLUTIONS:
            for delta in (0, 0x30000):
                cpu_case(*map(int, resolution.split("x")), delta)
            print(resolution, "native and rebased list semantics passed")
