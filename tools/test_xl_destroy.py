"""Original building destruction keeps a spatial record after construction ends.

Optional original-backed tests run the real destruction, retraction, save and
load bodies. Debug output and CLIPS calls are modeled. No validator is changed,
and the fixture does not establish a later rules-engine cleanup or game session.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.world200 import live_slots, native_start as start, persistence, xl_pairs
from tools.test_world200_native_costs import BASES, GD, WorldCPU
from tools.test_xl_pair_orders import cohort
from tools.test_xl_pairs import DELTAS, GAME, LABEL, Session, payload

ORIGINAL = PARENT = None
DESTROY, RETRACT, DEBUG, RETRACT_FACT, EVENT = 0x41FB50, 0x4553A0, 0x419120, 0x47FB90, 0x455D20
SLOT, X, Y = 4, 31, 77
BUILDING = start.BUILDING_BASE + SLOT * start.BUILDING_STRIDE


def footprint(kind):
    size = 2 if kind in (1, 2) else 1
    return tuple((X + x, Y + y) for x in range(size) for y in range(size))


def building_record(native, owner, kind):
    result = bytearray(native)
    result[BUILDING:BUILDING + start.BUILDING_STRIDE] = bytes(start.BUILDING_STRIDE)
    struct.pack_into("<BBBBB", result, BUILDING, X, Y, owner, 0, kind)
    struct.pack_into("<h", result, BUILDING + 16, 0)
    for unit in range(12):
        struct.pack_into("<h", result, BUILDING + 18 + 31 * unit, -1)
    struct.pack_into("<I", result, BUILDING + 463, 17)  # Modeled CLIPS fact handle.
    return bytes(result)


def fixture(version, kind=2):
    if version == 0:
        binary, fac = payload(0)
        native = bytearray(building_record(binary[16:], 1, kind))
        for x, y in footprint(kind):
            struct.pack_into("<H", native, 556374 + (100*x+y)*2, 0x8000 | SLOT)
        return binary[:16] + native, fac
    item = cohort(version)
    owner = 4 if version == 4 else 1
    occupancy = bytearray(item.world.occupancy)
    for x, y in footprint(kind):
        struct.pack_into("<H", occupancy, (200*y+x)*2, 0x8000 | SLOT)
    item = replace(item, native_state=building_record(item.native_state, owner, kind),
                   world=replace(item.world, occupancy=bytes(occupancy)))
    # Keep public input framing in the fixture, including legacy v2 staging.
    item = persistence.decode_save(persistence.encode_save(item))
    return live_slots._pack(item), item.fac


class DestroySession(Session):
    def __init__(self, plan, delta, image):
        import unicorn
        super().__init__(plan, delta, image)
        self.destroy_events = []
        self.retracted = []
        self.native_entries = []
        for va in (DESTROY, RETRACT, DEBUG, RETRACT_FACT, EVENT):
            self.cpu.hook_add(unicorn.UC_HOOK_CODE, self.destroy_callback,
                              begin=va + delta, end=va + delta)

    def destroy_callback(self, cpu, address, length, user):
        va = address - self.delta
        if va in (DESTROY, RETRACT):
            self.native_entries.append(va)
            return  # Observe entry; execute the original native body.
        if va == RETRACT_FACT:
            self.retracted.append(self.reg("ax"))
        elif va == EVENT:
            owner, slot = self.reg("ax"), self.reg("dx")
            self.destroy_events.append((owner, slot))
            self.fac += f"(zginal-zamek {owner} {slot})\n".encode("ascii")
        self.returned(0)


class Source(unittest.TestCase):
    def test_synthetic_starting_castles_are_valid_in_standard_and_every_public_version(self):
        for version in (0, 2, 3, 4):
            for kind in (0, 1, 2, 3):
                binary, fac = fixture(version, kind)
                if version == 0:
                    persistence.validate_standard(binary[16:], fac)
                else:
                    item = live_slots._unpack(binary, fac)
                    self.assertEqual(item.participants, 31 if version == 4 else None)


class NativeDestroy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if PARENT is None:
            raise unittest.SkipTest("local --original and --parent required")
        cls.original = ORIGINAL.read_bytes()
        cls.plan = xl_pairs.prepare(cls.original, PARENT.read_bytes())
        cls.image = cls.plan.build()
        # Destruction has no XL rewrite. Retraction uses the authenticated
        # layout selector only when reading occupancy to identify the castle.
        cls.original_span = cls.plan.read(DESTROY, 0x1B7)
        from src.patcher.pe_extension import inspect_pe
        pe = inspect_pe(cls.original)
        offset = pe.file_offset(DESTROY - pe.image_base, len(cls.original_span))
        assert cls.original_span == cls.original[offset:offset + len(cls.original_span)]

    def test_original_destroy_retains_each_footprint_and_reports_its_id(self):
        for base in BASES:
            for kind in (0, 1, 2, 3):
                with self.subTest(base=hex(base), kind=kind):
                    c = WorldCPU(self.original, base)
                    binary, _ = fixture(0, kind)
                    c.cpu.mem_write(GD, binary[16:])
                    before = bytes(c.cpu.mem_read(GD + 556374, 20000))
                    events, retracted = [], []

                    def callback(cpu, address, length, user):
                        if address - c.delta == EVENT:
                            events.append((cpu.reg_read(c.reg["EAX"]), cpu.reg_read(c.reg["EDX"])))
                        elif address - c.delta == RETRACT_FACT:
                            retracted.append(cpu.reg_read(c.reg["EAX"]))
                        sp = cpu.reg_read(c.reg["ESP"])
                        cpu.reg_write(c.reg["EIP"], c.read(sp))
                        cpu.reg_write(c.reg["ESP"], sp + 4)
                        cpu.reg_write(c.reg["EAX"], 0)

                    for va in (DEBUG, RETRACT_FACT, EVENT):
                        c.cpu.hook_add(c.unicorn.UC_HOOK_CODE, callback,
                                       begin=va + c.delta, end=va + c.delta)
                    c.call(DESTROY, GD + BUILDING)
                    self.assertEqual(c.read(GD + BUILDING + 16, "h"), -1)
                    self.assertEqual(c.read(GD + BUILDING + 4, "B"), kind)
                    self.assertEqual(c.read(GD + BUILDING + 463), 0)
                    self.assertEqual(events, [(1, SLOT)])
                    self.assertEqual(retracted, [17])
                    self.assertEqual(bytes(c.cpu.mem_read(GD + 556374, 20000)), before)

    def test_native_save_and_load_keep_destroyed_buildings_in_each_layout(self):
        for delta in DELTAS:
            for version in (0, 2, 3, 4):
                with self.subTest(delta=hex(delta), version=version):
                    m = DestroySession(self.plan, delta, self.image)
                    mode = int(version != 0)
                    m.install_data(mode, fixture(version))
                    plane, count = (start.OCCUPANCY, 80000) if mode else (556374, 20000)
                    before = m.read(GAME + plane, count)
                    m.call(DESTROY, GAME + BUILDING, preserve=False)
                    self.assertEqual(m.native_entries, [DESTROY, RETRACT])
                    self.assertEqual(m.destroy_events, [(4 if version == 4 else 1, SLOT)])
                    self.assertEqual(m.retracted, [17])
                    self.assertEqual(struct.unpack("<h", m.read(GAME + BUILDING + 16, 2))[0], -1)
                    self.assertEqual(m.read(GAME + plane, count), before)
                    self.assertEqual(m.save(), 1)
                    _, binary, fac = m.verified(mode)
                    self.assertIn(b"(zginal-zamek ", fac)
                    self.assertEqual(struct.unpack_from("<h", binary, 16 + BUILDING + 16)[0], -1)
                    m.write(GAME, b"\x7e" * start.GAME_BYTES)
                    self.assertEqual(m.load(mode), 1)
                    self.assertEqual(m.read(GAME + plane, count), before)
                    self.assertEqual(m.read(GAME + BUILDING + 4, 1), b"\x02")
                    self.assertEqual(struct.unpack("<h", m.read(GAME + BUILDING + 16, 2))[0], -1)
                    self.assertFalse(any(kind == "building" and slot == SLOT for kind, slot in m.links))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original", type=Path)
    parser.add_argument("--parent", type=Path)
    args, rest = parser.parse_known_args()
    if bool(args.parent) != bool(args.original):
        parser.error("--original and --parent are required together")
    ORIGINAL, PARENT = args.original, args.parent
    unittest.main(argv=[sys.argv[0], *rest])
