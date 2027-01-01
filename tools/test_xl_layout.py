"""Standard → XL → Standard on one PE image. No original needed by default.

With --original and --parent, build the independently authenticated v16
reference as well as the dual-layout candidate. --extended also runs existing
World200 CPU scenarios against the selected XL path of the new image.
"""
from __future__ import annotations

import argparse
from functools import lru_cache
import hashlib
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.patcher.pe_extension import _old_relocations, inspect_pe
from src.world200 import candidate, xl_layout as layout
from src.world200.patch_plan import DATA_LIMIT, FOG, GAME_BYTES, OCCUPANCY, TERRAIN, PatchPlan
from tools import test_world200_native_coverage as coverage, test_world200_native_draw as draw
from tools import test_world200_native_routes as routes
from tools import test_world200_native_costs as costs
from tools.test_world200_native_costs import ARMY, BASES, GD, PROFILE, WorldCPU
from tools.world200_native_init_cpu import _load_image, _tools

ORIGINAL = PARENT = None
EXTENDED = False


class LayoutContract(unittest.TestCase):
    def test_scratch_is_disjoint_and_bounded(self):
        # Isolate the allocator from the authenticated PE constructor.
        plan = object.__new__(PatchPlan)
        plan.data_va, plan.symbols, plan._zero_end, plan._data = 0x800000, {}, 0, bytearray()
        start = plan.scratch("payload", 1299611)
        self.assertEqual(start, plan.data_va + DATA_LIMIT)
        self.assertEqual(plan.data("label", bytes(16)), plan.data_va)
        second = plan.scratch("fac", 4194305)
        self.assertEqual(second & 15, 0)
        self.assertGreaterEqual(second, start + 1299611)
        self.assertEqual(len(plan._data), 16)
        for args in (("label", 1), ("fac", 1), ("", 1), ("last", True),
                     ("last", 0), ("last", -1), ("huge", 3 * 1024 * 1024)):
            with self.assertRaises(ValueError):
                plan.scratch(*args)
        self.assertEqual(plan._zero_end, second + 4194305 - plan.data_va)

    def test_short_branch_and_moved_pointer(self):
        # A forward skip over MOV EAX,[addr] and a conditional back edge.
        raw = bytes.fromhex("7405 a100205200 75f7")
        block = layout.Block(0x410000, raw, raw, ((3,), (3,)), ((0, 7), (0, 7)), "fixture")
        fields = []
        blob = layout._dispatch(block, 0x620000, 0x610000, fields)
        self.assertEqual(blob[:7], bytes.fromhex("518b0d00006200"))
        self.assertEqual(fields, [3, 17, 40])
        for off in (10, 33):
            self.assertEqual(blob[off:off+17], bytes.fromhex("0f8405000000 a100205200 0f85efffffff"))
            self.assertEqual(0x610000 + off + 22 + struct.unpack_from("<i", blob, off + 18)[0],
                             0x410000 + len(raw))

    def test_fail_closed(self):
        with self.assertRaises(ValueError):
            layout.prepare(b"MZ", b"MZ")
        block = layout.Block(0x410000, bytes(5), bytes(5), ((), ()), ((0,), ()), "bad relative")
        with self.assertRaisesRegex(ValueError, "relative transfer"):
            layout._translated(block, 0, 0x610000)
        self.assertTrue(layout.STAGE.endswith("-validation"))
        self.assertNotEqual(layout.STAGE, candidate.STAGE)


@lru_cache(maxsize=1)
def _images():
    if PARENT is None:
        raise unittest.SkipTest("local --original and --parent required")
    base, parent = ORIGINAL.read_bytes(), PARENT.read_bytes()
    plan = layout.prepare(base, parent)
    return plan, plan.build()


class MixedLayouts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan, cls.raw = _images()
        cls.parent = cls.plan.parent
        cls.reference, _ = candidate.build_candidate(ORIGINAL.read_bytes(), seed=13, parent_image=cls.parent)
        cls.switch = cls.plan.symbols["xl_switch_layout"]
        cls.mode = cls.plan.symbols["xl_mode"]

    def test_zero_filled_working_memory_costs_no_file_bytes(self):
        plan = layout.prepare(ORIGINAL.read_bytes(), self.parent)
        first = plan.scratch("payload", 1299611)
        last = plan.scratch("fac", 4194305) + 4194304
        image = plan.build()
        self.assertEqual(len(image), len(self.raw))
        view = inspect_pe(image)
        self.assertTrue(view.contains_memory(first - view.image_base, last - first + 1))
        self.assertFalse(view.contains_memory(last - view.image_base + 1))
        self.assertLess(view.sections[-1].raw_size, DATA_LIMIT)
        for base in BASES:
            mapped = _load_image(image, view, _old_relocations(image, view)[1], base)
            self.assertFalse(any(mapped[first - view.image_base:last + 1 - view.image_base]))
        candidate._replay(ORIGINAL.read_bytes(), self.parent, image, plan.records(image))

    def test_ownership_preimages_and_replay(self):
        plan = self.plan
        self.assertEqual(len(plan.edits), 735)
        records = plan.records(self.raw)
        self.assertTrue(all(row["stage"] == layout.STAGE for row in records))
        candidate._replay(ORIGINAL.read_bytes(), self.parent, self.raw, records)
        reverse = bytearray(self.raw)
        for row in reversed(records):
            off = row["file_offset"]
            after = bytes.fromhex(row["new_hex"])
            self.assertEqual(reverse[off:off + len(after)], after)
            reverse[off:off + len(after)] = bytes.fromhex(row["old_hex"])
        self.assertEqual(reverse, self.parent)
        for va in (0x4013E7, 0x40141E, 0x40155A, 0x40BAC0, 0x448217, 0x444750):
            off = plan.pe.file_offset(va - plan.pe.image_base, 5)
            self.assertEqual(self.raw[off:off + 5], self.parent[off:off + 5])
        with self.assertRaisesRegex(ValueError, "parent SHA"):
            layout.prepare(ORIGINAL.read_bytes(), self.parent[:-1] + bytes([self.parent[-1] ^ 1]))
        with self.assertRaisesRegex(ValueError, "old bytes"):
            plan.edit(0x4011A1, bytes(5), bytes(5), "bad preimage")
        with self.assertRaisesRegex(ValueError, "overlapping"):
            plan.edit(0x4011A1, plan.read(0x4011A1, 5), bytes(5), "overlap")
        with self.assertRaisesRegex(ValueError, "differs"):
            plan.records(self.raw[:-1] + bytes([self.raw[-1] ^ 1]))

    def test_every_displaced_transfer_and_relocation(self):
        cs, _, _ = _tools()
        decoder = cs.Cs(cs.CS_ARCH_X86, cs.CS_MODE_32)
        decoder.detail = True
        ref = layout.reference(self.plan)
        blocks = layout.blocks(ref)
        self.assertEqual(len(blocks), 733)
        moved = {block.va + i for block in blocks for i in range(1, len(block.original))}
        edges = 0
        for block in blocks:
            for xl, data in enumerate((block.original, block.expanded)):
                instructions = list(decoder.disasm(data, block.va))
                self.assertEqual(sum(ins.size for ins in instructions), len(data), hex(block.va))
                jumps = [ins for ins in instructions if ins.group(cs.CS_GRP_BRANCH_RELATIVE)]
                self.assertEqual(tuple(ins.address - block.va for ins in jumps),
                                 block.transfers[xl], hex(block.va))
                edges += len(jumps)
                for ins in jumps:
                    target = ins.operands[0].imm
                    if block.va <= target < block.va + len(data):
                        self.assertIn(target, [op.address for op in instructions])
                    else:
                        self.assertNotIn(target, moved, hex(ins.address))
                body, fields = layout._translated(block, xl, 0x680000)
                placed = list(decoder.disasm(body, 0x680000))
                self.assertEqual(len(placed), len(instructions) + 1)
                mapping = {ins.address: new.address for ins, new in zip(instructions, placed)}
                for ins, new in zip(instructions, placed):
                    if ins in jumps:
                        destination = ins.operands[0].imm
                        self.assertEqual(new.mnemonic, ins.mnemonic)
                        self.assertEqual(new.operands[0].imm, mapping.get(destination, destination))
                    else:
                        self.assertEqual(new.bytes, ins.bytes)
                self.assertEqual(placed[-1].operands[0].imm, block.va + len(data))
                self.assertEqual([body[i:i+4] for i in fields], [data[i:i+4] for i in block.pointers[xl]])
        self.assertEqual(edges, 347)

    def test_incorrect_stride_fails_before_deployment(self):
        # A reviewed operand can still be paired with the wrong replacement.
        with patch.object(layout.native_planes, "OCCUPANCY", OCCUPANCY + 2):
            with self.assertRaisesRegex(ValueError, "layout image changed"):
                layout.prepare(ORIGINAL.read_bytes(), self.parent)

    def test_switch_and_foreign_dimensions(self):
        for base in BASES:
            c = WorldCPU(self.raw, base)
            self.assertEqual(c.read(self.mode + c.delta), 0)
            for xl in (0, 1, 0):
                self.assertEqual(c.call(self.switch, xl), 1)
                for invalid in (-1, 2, 256):
                    self.assertEqual(c.call(self.switch, invalid), 0)
                    self.assertEqual(c.read(self.mode + c.delta), xl)
                for w, h in ((100, 100), (200, 200), (100, 200), (200, 100), (1, 60), (0, 0), (201, 201)):
                    c.write(GD + 140000, "IIII", w, h, 220, 220)
                    valid = (w, h) == (200, 200) if xl else 1 <= w <= 100 and 1 <= h <= 100
                    # The HD parent returns 2 for maps smaller than the viewport.
                    status = 0 if not valid else 2 if w < 29 or h < 16 else 1
                    self.assertEqual(c.call(0x5B7000, edx=GD), status)
                    self.assertEqual((c.read(GD + 140008), c.read(GD + 140012)),
                                     (max(w - 29, 0), max(h - 16, 0)) if valid else (220, 220))

    def exercise(self, c, xl):
        n = 200 if xl else 100
        x, y = n - 1, n - 1
        plane = GD + (TERRAIN if xl else 0)
        occupants = GD + (OCCUPANCY if xl else 556374)
        fog = GD + (FOG + 4 * 5000 if xl else 0x22331 + 4 * 1423)
        fsize = 5000 if xl else 1300
        # Both sets are mapped. Leave conspicuous data in every unused plane.
        c.cpu.mem_write(GD, b"\x5d" * 140000)
        c.cpu.mem_write(GD + TERRAIN, b"\x6a" * 560000)
        c.cpu.mem_write(GD + 556374, b"\x62" * 30000)
        c.cpu.mem_write(GD + OCCUPANCY, b"\x63" * 120000)
        c.cpu.mem_write(plane, struct.pack("<HHH8x", 0, 65535, 65535) * (n * n))
        c.cpu.mem_write(occupants, b"\xff" * (2 * n * n) + bytes(n * n))
        if xl:
            c.cpu.mem_write(GD + 0x134000, bytes(40000))
        c.cpu.mem_write(fog, bytes(fsize))
        c.write(GD + 140000, "IIII", n, n, 220, 220)
        c.write(GD + 147143, "I", 4)
        c.write(0x5202EC + c.delta, "I", 4)
        c.cpu.mem_write(0x40D890 + c.delta, b"\xc3")  # no minimap graphics in this particular comparison
        results = []

        def observe(site, *args):
            value = c.call(site, *args)
            results.append((value, tuple(c.cpu.reg_read(reg) for reg in c.reg.values())))
            return value

        self.assertEqual(observe(0x5B7000, 0, GD), 1)
        observe(0x413920, PROFILE, ARMY)
        for col, row in ((x, y), (n - 2, 1), (0, y), (x, 0), (0, 0)):
            index = col * n + row
            occupant = occupants + 2 * index
            c.write(plane + 14 * index + 4, "H", 0)
            self.assertEqual(observe(0x413F50, ARMY, PROFILE, col, row), 3)
            c.write(occupant, "H", 32768)
            self.assertEqual(observe(0x414390, ARMY, col, row), 3)
            self.assertEqual(c.read(occupant, "H"), 32768)
            self.assertEqual(observe(0x40EDE0, col, row, 4), 1)
            self.assertEqual(observe(0x40F060, col, row, 4), 1)
            byte = fog + col * (25 if xl else 13) + row // 8
            self.assertTrue(c.read(byte, "B") & (1 << (row % 8)))
        for col, row in ((n, 2), (n - 1, n), (1, -1), (-1, 1)):
            self.assertEqual(observe(0x40F060, col, row, 4), 0)
        return results, hashlib.sha256(c.cpu.mem_read(GD, GAME_BYTES)).digest()

    def test_identical_calls_and_game_memory_across_switches(self):
        for base in BASES:
            combined = WorldCPU(self.raw, base)
            references = [WorldCPU(img, base) for img in (self.parent, self.reference)]
            for xl in (0, 1, 0):
                with self.subTest(base=hex(base), mode=xl):
                    self.assertEqual(combined.call(self.switch, xl), 1)
                    # Synchronize only initial game data, then compare the entire
                    # allocation, including inactive planes, after each sequence.
                    ref = references[xl]
                    ref.cpu.mem_write(GD, bytes(combined.cpu.mem_read(GD, GAME_BYTES)))
                    self.assertEqual(self.exercise(combined, xl), self.exercise(ref, xl))


def _extended(cls):
    if not EXTENDED:
        raise unittest.SkipTest("supply --extended to compare the additional game routines")
    cls.plan, cls.raw = _images()
    cls.symbols, cls.parent = cls.plan.symbols, cls.plan.parent


class XLScans(coverage.NativeCoverage):
    setUpClass = classmethod(_extended)

    def cpu(self, base=BASES[1]):
        c = super().cpu(base)
        self.assertEqual(c.call(self.symbols["xl_switch_layout"], 1), 1)
        return c


class XLOrders(routes.NativeRoutes):
    setUpClass = classmethod(_extended)

    def cpu(self, base=BASES[1]):
        c = super().cpu(base)
        self.assertEqual(c.call(self.symbols["xl_switch_layout"], 1), 1)
        return c


class XLPaint(draw.AuthenticatedDrawCpu):
    @classmethod
    def setUpClass(cls):
        _extended(cls)
        pe = inspect_pe(cls.raw)
        cls.capstone, cls.unicorn, cls.registers = _tools()
        fields = _old_relocations(cls.raw, pe)[1]
        cls.images = {base: bytes(_load_image(cls.raw, pe, fields, base)) for base in BASES}

    def machines(self):
        for cpu in super().machines():
            self.execute(self.symbols["xl_switch_layout"], EAX=1)
            self.assertEqual(self.reg("EAX"), 1)
            yield cpu

    def occupant_reader(self, va):
        # Validate each relocated reader independently of the observed PC.
        hook = self.symbols[f"hook_{va:08x}"]
        start = hook - 0x400000 + 10  # after PUSH/MOV/JECXZ/POP
        image = self.images[0x400000]
        self.assertIn(image[start:start+3], (b"\x66\x8b\x84", b"\x66\x8b\x82"))
        return hook + 10


class XLCosts(unittest.TestCase):
    setUpClass = classmethod(_extended)

    def test_costs(self):
        for base in BASES:
            c = WorldCPU(self.raw, base)
            self.assertEqual(c.call(self.symbols["xl_switch_layout"], 1), 1)
            costs.CostContract._exercise(self, c)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--original", type=Path)
    parser.add_argument("--parent", type=Path)
    parser.add_argument("--extended", action="store_true")
    args, rest = parser.parse_known_args()
    ORIGINAL, PARENT, EXTENDED = args.original, args.parent, args.extended
    if (ORIGINAL is None) != (PARENT is None) or EXTENDED and PARENT is None:
        parser.error("--original and --parent must both be provided for native checks")
    unittest.main(argv=[sys.argv[0], *rest])
