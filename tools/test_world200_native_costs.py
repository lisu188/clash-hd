"""World200 movement edits and optional in-memory native CPU checks.

Without --parent this exercises authored code only. The optional argument must
be the exact local Complete HD 1920x1080 parent. No PE is written or run.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.patcher.partial_tile_clip import _Assembler
from src.patcher.pe_extension import _old_relocations, inspect_pe
from src.world200 import native_costs
from src.world200.patch_plan import GAME_BYTES, GAME_DATA, OCCUPANCY, TERRAIN, TRAPS, PatchPlan
from tools.world200_native_init_cpu import _load_image, _tools, require

PARENT = None
BASES = (0x400000, 0x2400000)
GD, STACK, STOP, TEMP = 0x20000000, 0x70000000, 0x7F000000, 0x30000000
ARMY, STRIDE = GD + 0x23EE6, 725
PROFILE = TEMP + 0x200
TYPE_DATA, BRIDGES = 0x512568, 0x52556C


class WorldCPU:
    """Load one image with normal PE fixups and initially empty live planes."""

    def __init__(self, raw, base):
        _, self.unicorn, registers = _tools()
        pe = inspect_pe(raw)
        self.delta = base - pe.image_base
        image = _load_image(raw, pe, _old_relocations(raw, pe)[1], base)
        self.cpu = cpu = self.unicorn.Uc(self.unicorn.UC_ARCH_X86, self.unicorn.UC_MODE_32)
        cpu.mem_map(base, len(image))
        cpu.mem_write(base, bytes(image))
        for addr, size in ((GD, GAME_BYTES), (STACK, 0x10000), (STOP, 0x1000), (TEMP, 0x40000)):
            cpu.mem_map(addr, size)
        self.reg = {name: getattr(registers, "UC_X86_REG_" + name)
                    for name in ("EAX", "EDX", "EBX", "ECX", "EBP", "EDI", "ESI", "ESP", "EIP", "EFLAGS")}
        self.write(GAME_DATA + self.delta, "I", GD)
        self.write(GD + 0x222E0, "II", 200, 200)
        cpu.mem_write(GD + OCCUPANCY, b"\xff\xff" * 40000)
        cpu.mem_write(GD + TERRAIN, struct.pack("<HHH8x", 0, 65535, 65535) * 40000)
        self.write(ARMY, "HHBBh", 0, 0, 1, 0, 0)
        self.write(ARMY + 6 + 31, "h", -1)
        self.write(TYPE_DATA + self.delta + 29, "9B", 3, 7, 11, 13, 17, 19, 23, 29, 0)
        self.call(0x413B10)  # Actual terrain -> movement class initialization.

    def write(self, addr, fmt, *values):
        self.cpu.mem_write(addr, struct.pack("<" + fmt, *values))

    def read(self, addr, fmt="I"):
        return struct.unpack("<" + fmt, self.cpu.mem_read(addr, struct.calcsize("<" + fmt)))[0]

    def call(self, va, eax=0, edx=0, ebx=0, ecx=0, *, args=(), limit=20000000, end=STOP):
        sp = STACK + 0xF000
        self.write(sp, "I" * (len(args) + 1), end, *args)
        saved = dict(ESI=0x5EED, EDI=0xDEED, EBP=0xBEEF)
        for name, value in dict(EAX=eax, EDX=edx, EBX=ebx, ECX=ecx, ESP=sp, EFLAGS=2, **saved).items():
            self.cpu.reg_write(self.reg[name], value & 0xFFFFFFFF)
        self.cpu.emu_start(va + self.delta, end, count=limit)
        ip = self.cpu.reg_read(self.reg["EIP"])
        require(ip == end, f"CPU budget exceeded at {ip:08X} calling {va:08X}")
        for name, value in dict(ESP=sp + 4 + len(args) * 4, **saved).items():
            require(self.cpu.reg_read(self.reg[name]) == value, f"{va:08X} corrupted {name}")
        return self.cpu.reg_read(self.reg["EAX"])


def _cost_scan(cpu):
    # Drive the actual weighted callback in native EBX X / ECX Y order, writing
    # one byte per cell. Do not incur 40,000 Python -> emulator transitions.
    a = _Assembler(TEMP)
    a.emit("60 fc 31f6 bf")
    a.u32(TEMP + 0x1000)
    a.label("cell")
    a.emit("89f0 31d2 b9c8000000 f7f1 89c3 89d1 b8")
    a.u32(ARMY)
    a.emit("ba")
    a.u32(PROFILE)
    a.emit("e8")
    a.u32(0x413F50 + cpu.delta - (TEMP + len(a.code) + 4))
    a.emit("aa 46 81fe409c0000")
    a.branch("0f82", "cell")
    a.emit("61 c3")
    cpu.cpu.mem_write(TEMP, a.finish())
    cpu.call(TEMP - cpu.delta)
    return bytes(cpu.cpu.mem_read(TEMP + 0x1000, 40000))


class CostContract(unittest.TestCase):
    def test_expanded_planes(self):
        self.assertLessEqual(TERRAIN + 40000 * 14, OCCUPANCY)
        self.assertLessEqual(OCCUPANCY + 40000 * 2, TRAPS)
        self.assertLessEqual(TRAPS + 40000, GAME_BYTES)

    def test_bounds_emit_two_unsigned_rejections(self):
        class Capture:
            @staticmethod
            def hook(va, before, body, reason):
                nonlocal code
                code = body(va)

        code = None
        native_costs._bounds(Capture(), 0, "56575583ec04", "fb", "f9")
        self.assertEqual(code, bytes.fromhex("81fbc8000000720331c0c3 81f9c8000000720331c0c3 56575583ec04"))

    def test_native_callbacks(self):
        if PARENT is None:
            self.skipTest("local parent not requested")
        plan = PatchPlan(PARENT.read_bytes())
        native_costs.install(plan)
        candidate = plan.build()
        for base in BASES:
            with self.subTest(base=hex(base)):
                self._exercise(WorldCPU(candidate, base))

    def _exercise(self, c):
        c.call(0x413920, PROFILE, ARMY)
        self.assertEqual(bytes(c.cpu.mem_read(PROFILE + 29, 9)), bytes([3, 7, 11, 13, 17, 19, 23, 29, 0]))
        expected = bytearray(40000)
        terrain, traps = bytearray(40000 * 14), bytearray(40000)
        for i in range(40000):
            x, y = divmod(i, 200)
            road = (x + 7 * y) % 17 == 4
            trap = (x * 3 + y) % 23 == 15
            site = (x + 13 * y) % 41 == 28
            traps[i] = 2 if trap else 1
            struct.pack_into("<HHH", terrain, i * 14, 0, 728 if site else 65535, 0 if road else 65535)
            expected[i] = 0 if trap or site else 3 if road else 7
        c.cpu.mem_write(GD + TERRAIN, bytes(terrain))
        c.cpu.mem_write(GD + TRAPS, bytes(traps))
        actual = _cost_scan(c)
        mismatch = next((i for i in range(40000) if expected[i] != actual[i]), None)
        self.assertIsNone(mismatch, "first differing X-major cell")
        x, y = 199, 183
        index = 200 * x + y
        cell, occupant = GD + TERRAIN + index * 14, GD + OCCUPANCY + 2 * index
        c.write(GD + TRAPS + index, "B", 0)
        c.write(cell, "HHH", 603, 65535, 65535)
        c.write(BRIDGES + c.delta, "I", 1)
        self.assertEqual(c.call(0x424370, x, y), 5)
        self.assertEqual(c.call(0x413DD0, 1, 0, x, y), 1)
        self.assertEqual(c.call(0x413F50, ARMY, PROFILE, x, y), 5)
        self.assertEqual(c.call(0x414350, 0, x, y), 5)
        for invalid in (-1, 500, 65535):
            self.assertEqual(c.call(0x414350, invalid, x, y), 0)
        c.write(cell + 4, "H", 0)
        self.assertEqual(c.call(0x413DD0, 1, 0, x, y), 3)
        for slot, owner, hidden, value in ((1, 0, 1, 3), (1, 0, 0, 0), (1, 1, 1, 0),
                                           (499, 0, 1, 3), (500, 0, 1, 0), (32768, 0, 0, 0)):
            c.write(occupant, "H", slot)
            if slot <= 500:
                c.write(ARMY + STRIDE * slot + 4, "B", owner)
                c.write(ARMY + STRIDE * slot + 720, "B", hidden)
            for fn, args in ((0x413F50, (ARMY, PROFILE, x, y)), (0x414350, (0, x, y)),
                             (0x413DD0, (1, 0, x, y))):
                self.assertEqual(c.call(fn, *args), value, (fn, slot, owner, hidden))
            self.assertEqual(c.call(0x414390, ARMY, x, y), 3)
            self.assertEqual(c.read(occupant, "H"), slot)
        for x, y in ((-1, 17), (17, -1), (200, 3), (3, 200), (0x10000, 0)):
            for fn, args in ((0x413F50, (ARMY, PROFILE, x, y)), (0x414350, (0, x, y)),
                             (0x413DD0, (1, 0, x, y)), (0x414390, (ARMY, x, y)),
                             (0x424370, (x, y)), (0x43FB10, (x, y))):
                self.assertEqual(c.call(fn, *args), 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--parent", type=Path)
    options, rest = parser.parse_known_args()
    PARENT = options.parent
    unittest.main(argv=[sys.argv[0], *rest])
