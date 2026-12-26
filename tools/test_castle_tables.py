"""Run the resolution patcher's six castle adapters with synthetic state only."""
from types import SimpleNamespace
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import castle_tables as castle

BASE = 0x400000
EXTENT = 0x190000
SIZES = ((802, 604), (1918, 1078), (3840, 600), (800, 2160), (3840, 2160),
         (1280, 720), (1366, 768), (3440, 1440))


def synthetic(width, height):
    def offset(rva, _size):
        return rva - (0xC00 if rva < 0xEA000 else 0x1E00)

    view = SimpleNamespace(image_base=BASE, image_size=EXTENT, file_offset=offset,
                           contains_memory=lambda rva: 0 <= rva < EXTENT)
    before, after = bytearray(0x120000), bytearray(0x120000)
    for row in castle._legacy_patches(width, height).values():
        old, new = bytes.fromhex(row.old_hex), bytes.fromhex(row.new_hex)
        before[row.offset:row.offset + len(old)] = old
        after[row.offset:row.offset + len(new)] = new
    return bytes(before), bytes(after), view


class TableChecks(unittest.TestCase):
    def test_only_the_expected_parent_and_version_are_admitted(self):
        with self.assertRaisesRegex(ValueError, "original"):
            castle._install(b"", b"", 1918, 1078, "0" * 64)
        raw, previous, view = synthetic(1918, 1078)
        with self.assertRaisesRegex(ValueError, "preimage"):
            castle._plan(raw, previous, view, 1920, 1080)
        code, sites, rows, absolute = castle._plan(raw, previous, view, 1918, 1078)
        self.assertEqual((len(code), len(sites), len(rows), len(set(absolute))), (379, 6, 6, 24))
        for item in sites + rows:
            for index in (0, len(item.old) - 1):
                damaged = bytearray(previous)
                damaged[item.offset + index] ^= 1
                with self.assertRaisesRegex(ValueError, "preimage"):
                    castle._plan(raw, damaged, view, 1918, 1078)
        reverted = bytearray(previous)
        for edit in rows:
            reverted[edit.offset:edit.offset + len(edit.old)] = edit.new
        for site in sites:
            offset = site.offset
            reverted[offset:offset + len(site.old)] = raw[offset:offset + len(site.old)]
        self.assertEqual(bytes(reverted), raw)
        with self.assertRaisesRegex(ValueError, "branch"):
            castle._relocate(b"\xe8\0\0\0\0", 0x400000, 0x600000, [(0, 0x400006)])

    def test_native_calls_returns_and_pointer_state_at_two_bases(self):
        for size in SIZES:
            code, sites, _, absolute = castle._plan(*synthetic(*size), *size)
            for delta in (0, 0x300000):
                with self.subTest(size=size, delta=delta):
                    self.check_controls(size, code, sites, absolute, delta)

    def check_controls(self, size, code, sites, absolute, delta):
        from unicorn import Uc, UC_ARCH_X86, UC_MODE_32
        from unicorn.x86_const import (UC_X86_REG_EAX as AX, UC_X86_REG_EBX as BX, UC_X86_REG_ECX as CX,
                                       UC_X86_REG_EDX as DX, UC_X86_REG_EIP as IP, UC_X86_REG_ESP as SP)
        width, height = size
        cpu = Uc(UC_ARCH_X86, UC_MODE_32)
        cpu.mem_map(BASE + delta, EXTENT + 4096)
        top = 0x500000 + delta
        cpu.reg_write(SP, top)
        for hook in sites:
            cpu.mem_write(hook.va + delta, hook.new)
        payload = bytearray(code)
        for rva in absolute:
            pos = rva - EXTENT
            word, = struct.unpack_from("<I", payload, pos)
            struct.pack_into("<I", payload, pos, word + delta)
        cpu.mem_write(BASE + EXTENT + delta, bytes(payload))
        cpu.mem_write(0x54512C + delta, b"\x02")
        cpu.mem_write(0x5202E0 + delta, struct.pack("<I", 0x11000000))
        local = (151 * 4, 201 * 4)
        screen = (local[0] + (width - 640) * 2, local[1] + (height - 480) * 2)
        cpu.mem_write(0x544CFC + delta, struct.pack("<II", *screen))
        cpu.reg_write(CX, 0x10001234)
        cpu.reg_write(DX, 0x10005678)

        def run(start, end):
            # The previous pass may have executed the new stop address.
            cpu.ctl_flush_tb()
            cpu.emu_start(start + delta, end + delta, count=55)
            self.assertEqual(cpu.reg_read(IP), end + delta)

        def pointer():
            return struct.unpack("<II", cpu.mem_read(0x544CFC + delta, 8))

        # Poll entry saves EDX, the exit restores it and returns to the caller.
        cpu.mem_write(top - 4, struct.pack("<I", 0x436000 + delta))
        cpu.reg_write(SP, top - 4)
        run(0x435B90, 0x435B96)
        self.assertEqual((cpu.reg_read(AX), pointer()), (0x51D4C0 + delta, local))
        cpu.reg_write(DX, 0)
        run(0x435BB3, 0x436000)
        self.assertEqual((cpu.reg_read(DX), cpu.reg_read(SP), pointer()), (0x10005678, top, screen))
        for site, test, resume in ((0x435DF5, 0x419DC0, 0x435DFA), (0x435A17, 0x435580, 0x435A1C)):
            cpu.mem_write(test + delta, b"\xc3")
            run(site, test)
            self.assertEqual(pointer(), local)
            cpu.reg_write(AX, 99)
            run(test, resume)
            self.assertEqual((pointer(), cpu.reg_read(AX), cpu.reg_read(CX), cpu.reg_read(SP)),
                             (screen, 99, 0x10001234, top))
        # Both authored copies still pass the original blitter its rectangle,
        # four stack arguments, and the correct pair of surface pointers.
        cpu.mem_write(0x4024E0 + delta, b"\xc2\x10\x00")
        for site, surface, left, y, args, register, value in (
            (0x4352B3, 0x11000000, 401, 288, (593, 357, width - 214, height - 72), DX, 0x51D4C0),
            (0x435DA5, 0x51D4C0 + delta, 285, 350, (450, 425, 285, height - 76), AX, 0x544CD8),
        ):
            run(site, 0x4024E0)
            self.assertEqual([cpu.reg_read(reg) for reg in (AX, DX, BX, CX)],
                             [surface, 0x11000000, left, y])
            self.assertEqual(struct.unpack("<4I", cpu.mem_read(cpu.reg_read(SP) + 4, 16)), args)
            run(0x4024E0, site + 5)
            self.assertEqual((cpu.reg_read(register), cpu.reg_read(SP)), (value + delta, top))


if __name__ == "__main__":
    unittest.main()
