#!/usr/bin/env python3
"""Verify the bounded native map presentation adapter on live-size rectangle splits."""
import argparse
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import hd_multires_complete_present_bounds as recipe


class PresentBoundsTests(unittest.TestCase):
    def test_scope_and_sites(self):
        self.assertNotEqual(recipe.stage(), recipe.parent.stage())
        self.assertEqual(len(set(recipe.CALLS)), 5)
        with self.assertRaises(ValueError):
            recipe.stage("classic")
        with self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown", "1920x1080")


def cpu_cases(width, height, delta):
    import unicorn
    from unicorn import x86_const as x86
    check = unittest.TestCase()
    base = 0x600000
    bundle = recipe.native.emit_guard(base)
    loaded = bytearray(bundle.code)
    for offset in recipe.native.clip.absolute_relocation_offsets(bundle):
        value, = struct.unpack_from("<I", loaded, offset)
        struct.pack_into("<I", loaded, offset, value + delta)
    machine = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
    machine.mem_map(0x400000 + delta, 0x220000)
    machine.mem_write(base + delta, bytes(loaded))
    stack, returned, source = 0x615000 + delta, 0x405000 + delta, 0x550000 + delta
    machine.mem_write(recipe.native.MAP + delta, struct.pack("<I", source))
    machine.mem_write(recipe.native.PRIMARY + delta, struct.pack("<HH", width, height))
    registers = [x86.UC_X86_REG_EAX, x86.UC_X86_REG_EDX, x86.UC_X86_REG_EBX,
                 x86.UC_X86_REG_ECX, x86.UC_X86_REG_ESI, x86.UC_X86_REG_EDI, x86.UC_X86_REG_EBP]

    def run(size, rect, expected, *, foreign=False):
        left, top, right, bottom = rect
        machine.mem_write(source, struct.pack("<HH", *size))
        machine.mem_write(stack, struct.pack("<5I", returned, right, bottom, left, top))
        values = [source, int(foreign), left, top, 5, 6, 7]
        for reg, value in zip(registers, values):
            machine.reg_write(reg, value)
        machine.reg_write(x86.UC_X86_REG_ESP, stack)
        machine.reg_write(x86.UC_X86_REG_EFLAGS, 0x246)
        target = recipe.native.BLIT + delta if expected is not None else returned
        machine.emu_start(base + delta, target, count=256)
        check.assertEqual(machine.reg_read(x86.UC_X86_REG_EIP), target)
        check.assertEqual(machine.reg_read(x86.UC_X86_REG_ESP), stack if expected is not None else stack + 20)
        check.assertEqual(machine.reg_read(x86.UC_X86_REG_EFLAGS) & 0x8D5, 0x246 & 0x8D5)
        if expected is None:
            values[0] = 0
        check.assertEqual([machine.reg_read(reg) for reg in registers], values)
        if expected is not None:
            check.assertEqual(struct.unpack("<4I", machine.mem_read(stack + 4, 16)), expected)

    # Native640 while the primary is HD, and the same calls on the restored map.
    run((640, 480), (32, 16, width - 33, 750), (639, 479, 32, 16))
    run((640, 480), (32, 750, 606, 463), None)
    run((width, height), (32, 750, 606, 463), None)
    run((width, height), (32, 16, width - 33, height - 17), (width - 33, height - 17, 32, 16))
    run((640, 480), (32, 750, 606, 463), (606, 463, 32, 750), foreign=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpu", action="store_true")
    parser.add_argument("--original", type=Path)
    parser.add_argument("--resolution", action="append", choices=recipe.RESOLUTIONS)
    args = parser.parse_args()
    if not unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(PresentBoundsTests)).wasSuccessful():
        raise SystemExit(1)
    for resolution in args.resolution or recipe.RESOLUTIONS:
        if args.cpu:
            for delta in (0, 0x30000):
                cpu_cases(*map(int, resolution.split("x")), delta)
            print(resolution, "native640, full-size, empty and foreign copies passed", flush=True)
        if args.original:
            image, meta, probe = recipe.build_candidate(args.original.read_bytes(), resolution)
            assert meta["candidate_sha256"] == recipe.pe._sha(image)
            assert meta["probe_sha256"] == recipe.pe._sha(probe.encode())
            print(resolution, meta["candidate_sha256"], meta["probe_sha256"], flush=True)
