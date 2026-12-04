"""Verify the standalone 1080p tactical input and real-cell dispatch contract."""

from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_1080_core as core


class Core1080(unittest.TestCase):
    def test_native_preimages(self):
        blob, patches = core.build_core()
        self.assertEqual(len(blob), 5457)
        self.assertEqual(len(patches), 34)
        before = core.frozen.CORE_CODE
        fields = {}
        for name, va, _, _ in core.frozen.ASSEMBLY_BLOCKS:
            for old, new, size, positions in core.FIELDS.get(name, ()):
                for pos in positions:
                    k = va - core.frozen.CORE_CODE_VA + pos
                    fields[k] = old, new, size
        candidate = bytearray(blob)
        for start, (old, new, size) in fields.items():
            self.assertEqual(int.from_bytes(candidate[start : start + size], "little"), new)
            candidate[start : start + size] = old.to_bytes(size, "little")
        self.assertEqual(bytes(candidate), before)

    def test_native_core_cpu(self):
        try:
            import unicorn as uc
            from unicorn import x86_const as x
        except ImportError:
            self.skipTest("optional x86 Unicorn required")
        blob, patches = core.build_core()
        cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(0x400000, 0x210000)
        cpu.mem_map(0x700000, 0x2000)
        cpu.mem_write(core.frozen.CORE_CODE_VA, blob)
        for _, offset, _, new, _ in patches:
            cpu.mem_write(offset + 0x400C00, bytes.fromhex(new))
        # The unmodified tile body is a recording sink. Its displaced five
        # PUSH instructions were executed by the real visibility hook.
        cpu.mem_write(0x42FFB5, bytes.fromhex("83c414c3"))
        cpu.mem_write(0x4024E0, bytes.fromhex("c21000"))

        def put(address, value):
            cpu.mem_write(address, struct.pack("<I", value & 0xFFFFFFFF))

        def reg(r):
            return cpu.reg_read(r)

        def run(va):
            put(0x701000, 0x600000)
            cpu.reg_write(x.UC_X86_REG_ESP, 0x701000)
            cpu.emu_start(va, 0x600000, count=100000)
            self.assertEqual(reg(x.UC_X86_REG_EIP), 0x600000)
            self.assertEqual(reg(x.UC_X86_REG_ESP), 0x701004)

        state = 0x5D0000
        put(0x532048, state)
        put(0x5202E0, 0x5E0000)
        visits = []
        copies = []

        def observe(machine, pc, size, user_data):
            if pc == 0x42FFB5:
                visits.append((reg(x.UC_X86_REG_EAX), reg(x.UC_X86_REG_EDX)))
            if pc == 0x4024E0:
                copies.append(struct.unpack("<4I", cpu.mem_read(reg(x.UC_X86_REG_ESP) + 4, 16)))

        cpu.hook_add(uc.UC_HOOK_CODE, observe)
        for width in (1, 14, 16, 20):
            put(state + 804, width)
            put(state + 800, 7)
            for shift in (0, 2, 6):
                cpu.mem_write(0x54512C, bytes([shift]))
                for sx, sy in (
                    (31, 16),
                    (32, 15),
                    (32, 16),
                    (31 + 64 * width, 463),
                    (32 + 64 * width, 463),
                    (32, 464),
                    (1312, 16),
                    (1759, 16),
                    (1760, 16),
                    (1919, 1079),
                ):
                    put(0x544CFC, sx << shift)
                    put(0x544D00, sy << shift)
                    put(state + 808, 93)
                    put(state + 812, 4)
                    run(0x562100)
                    inside = 32 <= sx < 32 + width * 64 and 16 <= sy < 464
                    self.assertEqual(reg(x.UC_X86_REG_EFLAGS) & 1, int(not inside))
                    self.assertEqual(
                        (reg(x.UC_X86_REG_EAX), reg(x.UC_X86_REG_EDX)),
                        ((sx - 32) // 64, (sy - 16) // 64) if inside else (0xFFFFFFFF, 0xFFFFFFFF),
                    )
            visits.clear()
            copies.clear()
            run(0x562800)
            self.assertEqual(visits, [(col, row) for col in range(width) for row in range(7)])
            self.assertEqual(copies, [(1311, 463, 32, 16)])


if __name__ == "__main__":
    unittest.main()
