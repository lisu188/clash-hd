"""Exercise the HD failed-read fix in the game's existing isolated mouse-poll fixture."""
import os
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import hd_multires_mouse_poll as repair
import test_ordinary_map_native_poll_cpu as native


class PatchedPoll(native.Machine):
    def __init__(self, dependency, address, **options):
        self.helper = repair.emit(address)
        super().__init__(dependency, **options)
        uc, _ = dependency
        self.uc.mem_map(address, 4096, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        self.uc.mem_write(address, self.helper.code)
        self.uc.mem_write(native.RETURN, b"\xe9" + struct.pack("<i", address - native.RETURN - 5))

    def code(self, machine, address, size, data):
        if self.helper.base_va <= address < self.helper.base_va + len(self.helper.code):
            self.instructions += 1
            return
        super().code(machine, address, size, data)
        if address == self.GET_STATE and self.read_result == 1:
            machine.mem_write(self.BUFFER, self.FRESH)

    def write(self, machine, access, address, size, value, data):
        if self.helper.base_va <= self.reg("EIP") < self.helper.base_va + len(self.helper.code):
            if size != 4 or address not in range(self.BUFFER, self.BUFFER+16, 4) or value != 0:
                raise AssertionError("invalid write outside failed mouse packet")
            return
        super().write(machine, access, address, size, value, data)


class PublicHelperTests(unittest.TestCase):
    def test_patch_in_isolation(self):
        """Run only the project's emitted helper. Stop before the game continuation."""
        uc, regs = native.machine_tools()
        stack = 0x30000000
        sp = stack + 0x100
        resume = repair.RESULT_VA + len(repair.INPUT_LOST_COMPARE)
        for base in (0x700000, 0x1700000):
            helper = repair.emit(base)
            for hr in (0, 1, 0x7FFFFFFF, 0x80000000, 0x80004005, native.NOTACQUIRED, native.INPUTLOST):
                with self.subTest(address=hex(base), result=hex(hr)):
                    cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
                    cpu.mem_map(base, 4096, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
                    cpu.mem_write(base, helper.code)
                    cpu.mem_map(resume & ~4095, 4096, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
                    cpu.mem_map(stack, 4096, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
                    frame = bytes(range(128))
                    cpu.mem_write(sp, frame)
                    cpu.reg_write(regs.UC_X86_REG_EAX, hr)
                    cpu.reg_write(regs.UC_X86_REG_ESP, sp)
                    stores = []
                    cpu.hook_add(uc.UC_HOOK_MEM_WRITE,
                                 lambda m, a, dst, size, value, ctx: stores.append((dst, size, value)))
                    cpu.emu_start(base, resume, count=64)
                    self.assertEqual(cpu.reg_read(regs.UC_X86_REG_EIP), resume)
                    self.assertEqual(cpu.reg_read(regs.UC_X86_REG_ESP), sp)
                    self.assertEqual(cpu.reg_read(regs.UC_X86_REG_EAX), hr)
                    self.assertEqual(bool(cpu.reg_read(regs.UC_X86_REG_EFLAGS) & 0x40), hr == native.INPUTLOST)
                    expected = bytearray(frame)
                    if hr & 0x80000000:
                        expected[0x50:0x60] = bytes(16)
                    self.assertEqual(bytes(cpu.mem_read(sp, len(frame))), expected)
                    self.assertEqual(stores, [(sp+n, 4, 0) for n in range(0x50, 0x60, 4)]
                                     if hr & 0x80000000 else [])


class MousePollTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("CLASH_HD_MOUSE_POLL_ORIGINAL"), "explicit local original required")
    def test_exact_candidate_and_probe(self):
        original = Path(os.environ["CLASH_HD_MOUSE_POLL_ORIGINAL"]).read_bytes()
        image, metadata, probe = repair.build_candidate(original, repair.RESOLUTION, profile=repair.PROFILE)
        self.assertEqual(repair.pe._sha(image), repair.CANDIDATE_SHA256)
        self.assertEqual(repair.pe._sha(probe.encode("ascii")),
                         "e47ca75f128666184619b5850067910e007df6adea3eaf2493886a67c5e85a25")
        self.assertEqual(metadata["input_packet_contract"]["packet_bytes"], 16)
        self.assertFalse(metadata["launcher_registered"] or metadata["manual_input_proof"])

    @unittest.skipUnless(os.environ.get(native.ORIGINAL_ENV), "explicit local original required")
    def test_device_results(self):
        tools = native.machine_tools()
        for address in (0x700000, 0x1700000):
            for hresult, acquire_result in ((0, 0), (1, 0), (native.NOTACQUIRED, 0), (0x80004005, 0),
                                             (native.INPUTLOST, 0), (native.INPUTLOST, native.NOTACQUIRED)):
                with self.subTest(address=hex(address), hresult=hex(hresult), acquire=hex(acquire_result)):
                    model = PatchedPoll(tools, address, read_result=hresult, acquire_result=acquire_result).run()
                    expected = bytes(16) if hresult & 0x80000000 else model.FRESH
                    self.assertEqual(bytes(model.uc.mem_read(model.BUFFER, 16)), expected)
                    self.assertEqual([r[0] for r in model.calls],
                                     [model.GET_STATE] + ([model.ACQUIRE] if hresult == native.INPUTLOST else []))
                    self.assertEqual(model.samples["copy"], (acquire_result if hresult == native.INPUTLOST else hresult, model.FRAME))
                    self.assertEqual(tuple(model.word(model.BACKEND+n) for n in (0x10,0x14,0x28,0x30,0x2c)),
                                     (*struct.unpack_from("<II",expected), *expected[12:15]))
                    self.assertEqual([model.reg(r) for r in model.SAVED], list(model.SAVED.values()))
                    self.assertEqual(model.reg("ESP"), model.ENTRY+4)


if __name__ == "__main__":
    unittest.main()
