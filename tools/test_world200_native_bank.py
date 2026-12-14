"""Execute authored bank code against an independent storage/ABI contract."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.world200 import native_bank as bank


class BankContract(unittest.TestCase):
    def test_layout_and_host_address_contract(self):
        self.assertEqual((bank.TERRAIN, bank.OCCUPANCY, bank.TRAPS, bank.VISIBILITY, bank.BANK_BYTES),
                         (16, 560016, 640016, 680016, 705016))
        self.assertEqual(bank.expected_address(0x1000, "terrain", 199, 199),
                         (0x1000 + 16 + 39999 * 14, 0))
        self.assertEqual(bank.expected_address(0x1000, "visibility", 199, 199, 4),
                         (0x1000 + 705015, 128))
        for args in ((0, "traps", 0, 0), (3, "traps", 0, 0),
                     (0xFFFFFFFF, "traps", 0, 0), (4, "traps", 200, 0),
                     (4, "visibility", 0, 0, 5), (4, "unknown", 0, 0)):
            with self.assertRaises(ValueError):
                bank.expected_address(*args)
        code = bank.emit()
        self.assertEqual([name for name, _ in code.entries],
                         ["initialize", "terrain", "occupancy", "traps", "visibility"])
        self.assertEqual(code, bank.emit())


@unittest.skipUnless(find_spec("unicorn"), "optional pinned Unicorn x86 CPU required")
class BankCPU(unittest.TestCase):
    def setUp(self):
        import unicorn as uc
        from unicorn import x86_const as x
        self.uc, self.x = uc, x
        self.payload = bank.emit()

    def machine(self, code_base=0x100000):
        cpu = self.uc.Uc(self.uc.UC_ARCH_X86, self.uc.UC_MODE_32)
        cpu.mem_map(code_base, 0x2000)
        cpu.mem_write(code_base, self.payload.code)
        self.stop = code_base + 0x1000
        self.base = 0x300010
        self.guard_start = self.base - 16
        size = ((bank.BANK_BYTES + 32 + 4095) // 4096) * 4096
        cpu.mem_map(self.guard_start, size)
        cpu.mem_write(self.guard_start, b"\xA5" * size)
        cpu.mem_map(0x600000, 0x4000)
        self.sp = 0x602000
        self.code_base = code_base
        return cpu

    def call(self, cpu, name, *, base=None, column=0, row=0, player=0):
        x = self.x
        regs = (x.UC_X86_REG_EAX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                x.UC_X86_REG_EBX, x.UC_X86_REG_EBP, x.UC_X86_REG_ESI, x.UC_X86_REG_EDI)
        values = [self.base if base is None else base, row, column, player,
                  0x01234567, 0x87654321, 0xABCDEF01]
        for reg, value in zip(regs, values):
            cpu.reg_write(reg, value)
        cpu.reg_write(x.UC_X86_REG_ESP, self.sp)
        cpu.reg_write(x.UC_X86_REG_EFLAGS, 0x646)  # Caller DF must survive initialization.
        args = struct.pack("<4I", self.stop, 0x12345678, 0x87654321, 0xCAFEBABE)
        cpu.mem_write(self.sp, args)
        cpu.emu_start(self.code_base + self.payload.offset(name), self.stop, count=500000)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), self.stop)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), self.sp + 4)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EFLAGS), 0x646)
        self.assertEqual(bytes(cpu.mem_read(self.sp, len(args))), args)
        outputs = (0, 2) if name == "visibility" else (0,)
        for index, (reg, expected) in enumerate(zip(regs, values)):
            if index not in outputs:
                self.assertEqual(cpu.reg_read(reg), expected, (name, index))
        return cpu.reg_read(x.UC_X86_REG_EAX), cpu.reg_read(x.UC_X86_REG_EDX)

    def initialize(self, cpu):
        self.assertEqual(self.call(cpu, "initialize", row=bank.BANK_BYTES), (1, 0))

    def test_initialization_all_bytes_and_canaries(self):
        for code_base in (0x100000, 0x12100000):
            cpu = self.machine(code_base)
            self.initialize(cpu)
            data = bytes(cpu.mem_read(self.base, bank.BANK_BYTES))
            self.assertEqual(data[:16], struct.pack("<4I", bank.MAGIC, 1, 705016, 0))
            self.assertEqual(data[16:560016], struct.pack("<HHHII", 0, 65535, 65535, 0, 0) * 40000)
            self.assertEqual(data[560016:640016], b"\xFF\xFF" * 40000)
            self.assertEqual(data[640016:], bytes(65000))
            self.assertEqual(bytes(cpu.mem_read(self.base - 16, 16)), b"\xA5" * 16)
            self.assertEqual(bytes(cpu.mem_read(self.base + bank.BANK_BYTES, 16)), b"\xA5" * 16)
            # Reinitialization clears prior-session terrain, objects and fog.
            cpu.mem_write(self.base + 16, b"\xAB" * (bank.BANK_BYTES - 16))
            self.initialize(cpu)
            self.assertEqual(bytes(cpu.mem_read(self.base, bank.BANK_BYTES)), data)

    def test_addressing_asymmetric_axes_boundaries_and_all_player_slots(self):
        cpu = self.machine(0x12100000)
        self.initialize(cpu)
        points = [(a, b) for a in (0, 7, 8, 99, 100, 127, 128, 199)
                  for b in (0, 99, 100, 127, 128, 199)]
        points += [(index % 200, index // 200) for index in (32767, 32768, 39999)]
        before = bytes(cpu.mem_read(self.base, bank.BANK_BYTES))
        for column, row in points:
            for name, offset, stride in (("terrain", 16, 14), ("occupancy", 560016, 2), ("traps", 640016, 1)):
                result, preserved_column = self.call(cpu, name, column=column, row=row, player=4)
                self.assertEqual(result, self.base + offset + (row * 200 + column) * stride)
                self.assertEqual(preserved_column, column)
            for player in range(5):
                result, mask = self.call(cpu, "visibility", column=column, row=row, player=player)
                self.assertEqual(result, self.base + 680016 + player * 5000 + row * 25 + column // 8)
                self.assertEqual(mask, 1 << (column % 8))
        self.assertEqual(bytes(cpu.mem_read(self.base, bank.BANK_BYTES)), before)

    def test_invalid_inputs_return_zero_without_touching_bank(self):
        cpu = self.machine()
        untouched = bytes(cpu.mem_read(self.base - 16, bank.BANK_BYTES + 32))
        for base, length in ((self.base, bank.BANK_BYTES - 1), (self.base, bank.BANK_BYTES + 1),
                             (0, bank.BANK_BYTES), (self.base + 1, bank.BANK_BYTES),
                             (0xFFFFFFFC, bank.BANK_BYTES)):
            self.assertEqual(self.call(cpu, "initialize", base=base, row=length)[0], 0)
        self.assertEqual(bytes(cpu.mem_read(self.base - 16, bank.BANK_BYTES + 32)), untouched)
        self.initialize(cpu)
        data = bytes(cpu.mem_read(self.base, bank.BANK_BYTES))
        for name in ("terrain", "occupancy", "traps", "visibility"):
            for args in (dict(column=200), dict(row=200), dict(column=0xFFFFFFFF),
                         dict(row=0xFFFFFFFF), dict(base=0), dict(base=self.base + 1),
                         dict(base=0xFFFFFFFC)):
                self.assertEqual(self.call(cpu, name, **args)[0], 0)
            for offset in range(0, 16, 4):
                cpu.mem_write(self.base + offset, b"\xFE" * 4)
                result = self.call(cpu, name, column=199, row=199, player=4)
                self.assertEqual(result[0], 0)
                if name == "visibility":
                    self.assertEqual(result[1], 0)
                cpu.mem_write(self.base + offset, data[offset:offset + 4])
        for player in (5, 0xFFFFFFFF):
            self.assertEqual(self.call(cpu, "visibility", player=player), (0, 0))
        self.assertEqual(bytes(cpu.mem_read(self.base, bank.BANK_BYTES)), data)


if __name__ == "__main__":
    unittest.main()
