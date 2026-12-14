"""CPU and reference contracts for the expanded native map importer."""

from __future__ import annotations

from importlib.util import find_spec
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.world200 import native_bank as bank
from src.world200 import native_map_import as importer

PAGE = 4096
BANK_BASE = 0x30000000
MAP_BASE = 0x20000000
STACK_BASE = 0x60000000
STACK_SIZE = 0x10000
STACK_TOP = STACK_BASE + 0xC000
CODE_BASES = (0x10000000, 0x12000000)
STOP = 0x71000000


def make_map(theme: int = 23) -> bytes:
    layers = []
    for layer in range(3):
        data = bytearray(importer.WORD_LAYER_BYTES)
        for x in range(200):
            for y in range(200):
                value = (layer * 13001 + x * 257 + y * 17 + 3) & 0xFFFF
                struct.pack_into("<H", data, (x * 200 + y) * 2, value)
        layers.append(bytes(data))
    traps = bytes((x * 7 + y * 11) & 31 for x in range(200) for y in range(200))
    return b"".join((*layers, traps, bytes((theme,))))


def expected_bank(raw: bytes) -> bytes:
    imported = importer.import_native_map(raw)
    world = imported.buffers
    return (struct.pack("<4I", bank.MAGIC, bank.REVISION, bank.BANK_BYTES, 0)
            + world.terrain + world.occupancy + world.traps + world.visibility)


@unittest.skipUnless(find_spec("unicorn"), "requires unicorn==2.1.4")
class NativeMapImportCpuTests(unittest.TestCase):
    def execute(self, raw: bytes, *, code_base: int, source_base: int = MAP_BASE,
                bank_base: int = BANK_BASE, length: int | None = None, flags: int = 0x602):
        import unicorn
        from unicorn import x86_const

        self.assertEqual(unicorn.__version__, "2.1.4")
        code = importer.emit(base_va=code_base)
        cpu = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
        cpu.mem_map(code_base, ((len(code.code) + PAGE - 1) // PAGE) * PAGE,
                    unicorn.UC_PROT_READ | unicorn.UC_PROT_EXEC)
        cpu.mem_write(code_base, code.code)
        bank_map = bank_base & -PAGE
        bank_end = bank_base + bank.BANK_BYTES
        source_map = source_base & -PAGE
        source_end = source_base + len(raw)
        source_overlaps_bank = source_base < bank_end and bank_base < source_end
        if source_overlaps_bank:
            union_start = min(bank_map, source_map)
            union_end = max(bank_end, source_end)
            union_size = ((union_end - union_start + PAGE - 1) // PAGE) * PAGE
            cpu.mem_map(union_start, union_size, unicorn.UC_PROT_READ | unicorn.UC_PROT_WRITE)
        else:
            bank_size = ((bank_end - bank_map + PAGE - 1) // PAGE) * PAGE
            source_size = ((source_end - source_map + PAGE - 1) // PAGE) * PAGE
            cpu.mem_map(bank_map, bank_size, unicorn.UC_PROT_READ | unicorn.UC_PROT_WRITE)
            cpu.mem_map(source_map, source_size, unicorn.UC_PROT_READ | unicorn.UC_PROT_WRITE)
        cpu.mem_write(bank_base, b"\xA5" * bank.BANK_BYTES)
        cpu.mem_write(source_base, raw)
        initial_bank = bytes(cpu.mem_read(bank_base, bank.BANK_BYTES))
        cpu.mem_map(STACK_BASE, STACK_SIZE, unicorn.UC_PROT_READ | unicorn.UC_PROT_WRITE)
        cpu.mem_map(STOP, PAGE, unicorn.UC_PROT_READ | unicorn.UC_PROT_EXEC)
        cpu.mem_write(STOP, b"\xCC")
        registers = {
            "EAX": bank_base, "ECX": importer.MAP_BYTES if length is None else length,
            "EDX": source_base, "EBX": 0xB16B00B5, "EBP": 0xA55A1234,
            "ESI": 0x13572468, "EDI": 0x24681357,
        }
        ids = {name: getattr(x86_const, "UC_X86_REG_" + name) for name in
               ("EAX", "ECX", "EDX", "EBX", "EBP", "ESI", "EDI", "ESP", "EIP", "EFLAGS")}
        for name, value in registers.items():
            cpu.reg_write(ids[name], value)
        cpu.reg_write(ids["EFLAGS"], flags)
        cpu.reg_write(ids["ESP"], STACK_TOP - 4)
        cpu.mem_write(STACK_TOP - 4, struct.pack("<I", STOP))
        cpu.reg_write(ids["EIP"], code_base + code.offset("import_map"))
        cpu.emu_start(code_base + code.offset("import_map"), STOP, count=3_000_000)
        actual = {name: cpu.reg_read(ids[name]) for name in registers}
        actual["EFLAGS"] = cpu.reg_read(ids["EFLAGS"])
        actual["ESP"] = cpu.reg_read(ids["ESP"])
        return cpu, actual, registers, flags, initial_bank

    def test_imports_all_layers_and_traps_at_asymmetric_boundaries(self):
        raw = make_map()
        for code_base in CODE_BASES:
            with self.subTest(code_base=hex(code_base)):
                cpu, actual, original, flags, _ = self.execute(raw, code_base=code_base)
                self.assertEqual(actual["EAX"], 24)
                for name, value in original.items():
                    if name != "EAX":
                        self.assertEqual(actual[name], value, name)
                self.assertEqual(actual["EFLAGS"], flags)
                self.assertEqual(actual["ESP"], STACK_TOP)
                self.assertEqual(bytes(cpu.mem_read(BANK_BASE, bank.BANK_BYTES)), expected_bank(raw))
                world = importer.import_native_map(raw).buffers
                for x, y in ((0, 0), (0, 199), (99, 100), (100, 99), (127, 128), (199, 199)):
                    index = y * 200 + x
                    self.assertEqual(bytes(cpu.mem_read(BANK_BASE + bank.TERRAIN + index * 14, 14)),
                                     world.terrain[index * 14:(index + 1) * 14])
                    self.assertEqual(cpu.mem_read(BANK_BASE + bank.TRAPS + index, 1),
                                     world.traps[index:index + 1])

    def test_import_preserves_direction_flag_and_accepts_source_after_bank(self):
        raw = make_map()
        source_base = BANK_BASE + bank.BANK_BYTES + 0x10000
        cpu, actual, original, flags, _ = self.execute(
            raw, code_base=CODE_BASES[1], source_base=source_base, flags=0x602 | 0x400
        )
        self.assertEqual(actual["EAX"], 24)
        self.assertEqual(actual["EFLAGS"], flags)
        self.assertEqual(actual["ESP"], STACK_TOP)
        for name, value in original.items():
            if name != "EAX":
                self.assertEqual(actual[name], value, name)
        self.assertEqual(bytes(cpu.mem_read(BANK_BASE, bank.BANK_BYTES)), expected_bank(raw))

    def test_bad_length_and_bad_traps_reject_without_mutating_bank(self):
        valid = make_map()
        invalid_traps = bytearray(valid)
        invalid_traps[importer.TRAP_OFFSET + 1234] = 0x80
        for raw, length in ((valid, importer.MAP_BYTES - 1),
                            (bytes(invalid_traps), importer.MAP_BYTES)):
            with self.subTest(length=length, invalid_trap=raw is not valid):
                cpu, actual, _, _, initial_bank = self.execute(raw, code_base=CODE_BASES[0], length=length)
                self.assertEqual(actual["EAX"], 0)
                self.assertEqual(bytes(cpu.mem_read(BANK_BASE, bank.BANK_BYTES)), initial_bank)

    def test_overlapping_source_and_bank_reject_before_initialization(self):
        raw = make_map()
        cpu, actual, _, _, initial_bank = self.execute(raw, code_base=CODE_BASES[0], source_base=BANK_BASE)
        self.assertEqual(actual["EAX"], 0)
        self.assertEqual(bytes(cpu.mem_read(BANK_BASE, bank.BANK_BYTES)), initial_bank)


class NativeMapImportReferenceTests(unittest.TestCase):
    def test_exact_native_envelope_and_five_bit_trap_contract(self):
        raw = make_map()
        imported = importer.import_native_map(raw)
        self.assertEqual(imported.theme, 23)
        self.assertEqual(len(imported.buffers.terrain), 560000)
        self.assertEqual(len(imported.buffers.occupancy), 80000)
        self.assertEqual(len(imported.buffers.traps), 40000)
        self.assertEqual(len(imported.buffers.visibility), 25000)
        self.assertEqual(imported.buffers.occupancy, b"\xff\xff" * 40000)
        self.assertEqual(imported.buffers.visibility, bytes(25000))

    def test_invalid_length_and_trap_bits_are_rejected(self):
        raw = make_map()
        with self.assertRaises(ValueError):
            importer.import_native_map(raw[:-1])
        invalid = bytearray(raw)
        invalid[importer.TRAP_OFFSET + 17] = 0x20
        with self.assertRaises(ValueError):
            importer.import_native_map(bytes(invalid))

    def test_source_conversion_preserves_all_three_native_word_layers(self):
        raw = make_map()
        imported = importer.import_native_map(raw)
        for x, y in ((0, 0), (0, 199), (99, 100), (100, 99), (127, 128), (199, 199)):
            native = x * 200 + y
            expanded = y * 200 + x
            expected = tuple(struct.unpack_from("<H", raw, layer + native * 2)[0]
                             for layer in importer.NATIVE_LAYER_OFFSETS)
            actual = struct.unpack_from("<HHHII", imported.buffers.terrain, expanded * 14)
            self.assertEqual(actual, (*expected, 0, 0))
            self.assertEqual(imported.buffers.traps[expanded], raw[importer.TRAP_OFFSET + native])


if __name__ == "__main__":
    unittest.main()
