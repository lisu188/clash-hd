"""World200 slot ABI tests. No game, debugger or window is launched.

With no arguments this script uses synthetic records and authored x86 hooks.
Optional --parent accepts only the reviewed Complete HD parent, builds both
resume candidates in memory and runs their WinMain and save paths in Unicorn.
File calls, CLIPS, renderer and player-entry callbacks are modeled. This does
not prove live filesystem, user input, AI or rendering behavior.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
from importlib.util import find_spec
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.patcher.pe_extension import _old_relocations, inspect_pe
from src.world200 import live_slots as slots
from src.world200 import native_start as start
from src.world200 import landscape
from src.world200.generator import generate_world
from src.world200.native_routes import LEGACY_QUEUE
from src.world200.patch_plan import PARENT_SHA256, PatchPlan
from src.world200.persistence import decode_save, encode_save
from tools import test_world200_native_start as fixture
from tools.test_world200_persistence import synthetic_snapshot


CASES = ((0, 0), (0xFFFFFFFF, 0x500000))
BINARY, FACTS, MARKER = (f"world200\\3.{suffix}" for suffix in ("bin", "fac", "ok"))
GAME, STACK = fixture.GAME, fixture.STACK
PARENT = None


def _check_parent(data: bytes) -> None:
    if hashlib.sha256(data).hexdigest() != PARENT_SHA256:
        raise ValueError("the supplied file is not the reviewed World200 parent")


def _sample(seed):
    item = synthetic_snapshot()
    native = bytearray(item.native_state)
    occupancy = bytearray(item.world.occupancy)
    # Construct the last 2x2 castle and retain the two asymmetric army records.
    building = start.BUILDING_BASE + start.BUILDING_STRIDE * 99
    struct.pack_into("<BBBBB", native, building, 150, 140, 1, 0, 2)
    struct.pack_into("<h", native, building + 16, 0)
    for n in range(12):
        struct.pack_into("<h", native, building + 18 + 31 * n, -1)
    for y in (140, 141):
        struct.pack_into("<HH", occupancy, 2 * (200 * y + 150), 0x8063, 0x8063)
    fog = bytearray(item.world.visibility)
    fog[127 * 25 + 16] = 1
    traps = bytearray(item.world.traps)
    traps[199 * 200 + 2] = 3
    terrain = bytearray(item.world.terrain)
    struct.pack_into("<HHHII", terrain, 14 * (128 * 200 + 199), 711, 0xffff, 0xffff, 0, 0)
    world = replace(item.world, occupancy=bytes(occupancy), visibility=bytes(fog),
                    traps=bytes(traps), terrain=bytes(terrain))
    return replace(item, seed=seed, native_state=bytes(native), world=world)


def _stage(machine, item):
    machine.files = {BINARY: slots._pack(item), FACTS: item.fac, MARKER: item.label + start.MARKER}
    # A missing copy from the private file must not pass via the embedded seed.
    machine.cpu.mem_write(machine.symbols["world200_seed"], fixture.word(item.seed ^ 0xFFFFFFFF))


def _verify_resume(t, staged):
    t.assertEqual(t.read(GAME + start.TERRAIN + 14 * (199 * 200 + 128), 2), struct.pack("<H", 711))
    t.assertEqual(t.read(GAME + start.OCCUPANCY + 2 * (128 * 200 + 127), 2), b"\x01\x00")
    t.assertEqual(t.read(GAME + start.OCCUPANCY + 2 * (151 * 200 + 141), 2), b"\x63\x80")
    t.assertEqual(t.read(GAME + start.FOG + 128 * 25 + 15, 1), b"\x80")
    t.assertEqual(t.read(GAME + start.TRAPS + 2 * 200 + 199, 1), b"\x03")
    expected = staged.native_routes
    if staged.generator_revision == landscape.REVISION:
        expected = expected[:-4] + b"W2G3"
    t.assertEqual(t.read(GAME + start.ROUTES, start.ROUTE_BYTES), expected)
    t.assertEqual(t.read(GAME + start.ARMY_BASE + 716, 4), fixture.word(LEGACY_QUEUE))
    t.assertEqual(t.read(t.symbols["world200_seed"], 4), fixture.word(staged.seed))


def _verify_save(t, staged):
    t.assertEqual(set(t.files), {BINARY, FACTS, MARKER})
    t.assertEqual(len(t.files[BINARY]), start.SLOT_BYTES)
    t.assertEqual(t.files[MARKER], fixture.TEST_LABEL + start.MARKER)
    # The file fixture emits an initial fact as a stand-in for the CLIPS call.
    # Supply the known matching synthetic rules when checking the HD container.
    t.assertEqual(t.files[FACTS], b"(initial-fact)\n")
    saved = slots._unpack(t.files[BINARY], staged.fac)
    t.assertEqual(saved.label, fixture.TEST_LABEL)
    t.assertEqual(saved.generator_revision, staged.generator_revision)
    t.assertEqual((saved.seed, saved.world), (staged.seed, staged.world))
    t.assertEqual(saved.native_routes, staged.native_routes)
    t.assertEqual(saved.routes, staged.routes)
    t.assertEqual(decode_save(encode_save(saved)), saved)
    return saved


class _ComposedImage:
    """Map only the checked candidate. Stop at PlayGame before any live game loop."""

    def __init__(self, plan, image, delta):
        import unicorn
        from unicorn import x86_const

        t = self.machine = fixture.StartCpuTests()
        t.delta = delta
        t.symbols = {name: address + delta for name, address in plan.symbols.items()}
        t.cpu = cpu = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
        view = inspect_pe(image)
        base = view.image_base + delta
        cpu.mem_map(base, (view.image_size + 4095) & -4096)
        cpu.mem_map(GAME, start.GAME_BYTES)
        cpu.mem_map(STACK - 0x8000, 0x10000)
        for section in view.sections:
            offset = section.raw_offset
            if offset and section.raw_size:
                cpu.mem_write(base + section.rva, image[offset:offset + section.raw_size])
        if delta:
            for rva in _old_relocations(image, view)[1]:
                value, = struct.unpack("<I", t.read(base + rva, 4))
                cpu.mem_write(base + rva, struct.pack("<I", value + delta))
        cpu.mem_write(start.GAME_DATA + delta, fixture.word(GAME))
        cpu.mem_write(GAME, b"\xaa" * start.GAME_BYTES)
        t.ids = {r: getattr(x86_const, "UC_X86_REG_E" + r.upper())
                 for r in ("ax", "bx", "cx", "dx", "si", "di", "bp", "sp", "ip")}
        t.events, t.failure, t.loaded = [], None, True
        self.links, self.fact_calls = [], []
        # Preserve the actual filename wrappers, copy loops, timer reset,
        # object scans, original save prologue and native epilogue.
        for va in (0x40B640, 0x4761CE, 0x451E20, 0x40F6E0, 0x4552D0,
                   0x47B890, 0x40C5E0, 0x418FE0, 0x40D330, 0x47B4C0,
                   start.FOPEN, start.FCLOSE, start.FREAD, start.FWRITE):
            cpu.hook_add(unicorn.UC_HOOK_CODE, self.callback, begin=va + delta, end=va + delta)

    def callback(self, cpu, address, length, user):
        t = self.machine
        va = address - t.delta
        eax, edx, sp = (t.reg(r) for r in ("ax", "dx", "sp"))
        result = 1
        if va in (0x47B890, 0x47B4C0):
            t.assertEqual(t.read(eax, len(FACTS) + 1), FACTS.encode("ascii") + b"\0")
            self.fact_calls.append(va)
        if va in (start.FOPEN, start.FCLOSE, start.FREAD, start.FWRITE, 0x47B890, 0x47B4C0):
            t.callback(cpu, address, length, user)
            return
        if va == 0x4761CE:  # sprintf(destination, format, slot), caller cleanup.
            destination, fmt, slot = struct.unpack("<III", t.read(sp + 4, 12))
            pattern = t.read(fmt, 16).split(b"\0")[0]
            t.assertIn(pattern, (b"world200\\%d.bin", b"world200\\%d.fac"))
            t.assertEqual(slot, 3)
            name = pattern % slot
            cpu.mem_write(destination, name + b"\0")
            result = len(name)
        elif va == 0x40F6E0:
            slot, remainder = divmod(eax - GAME - start.ARMY_BASE, start.ARMY_STRIDE)
            t.assertEqual(remainder, 0)
            self.links.append(("army", slot))
        elif va == 0x4552D0:
            self.links.append(("castle", edx))
        t.set_reg("ax", result)
        t.set_reg("sp", sp + 4)
        t.set_reg("ip", struct.unpack("<I", t.read(sp, 4))[0])

    def check(self, item):
        t = self.machine
        # Confirm both debugger stops still match the checked candidate. The
        # first CALL enters the human turn, the second is the in-game save.
        for source, target in ((0x40B8B1, 0x40B0A0), (0x44499F, 0x4443E0)):
            opcode, displacement = struct.unpack("<Bi", t.read(source + t.delta, 5))
            t.assertEqual((opcode, source + 5 + displacement), (0xE8, target))
        _stage(t, item)
        staged = slots._for_game(item)
        t.set_reg("sp", STACK)
        t.cpu.emu_start(0x40141E + t.delta, start.PLAY + t.delta, count=30_000_000)
        t.assertEqual((t.reg("ip"), t.reg("sp")), (start.PLAY + t.delta, STACK - 4))
        t.assertEqual(self.links, [("army", 0), ("army", 1), ("castle", 99)])
        t.assertEqual(self.fact_calls, [0x47B890])
        _verify_resume(t, staged)

        # Watcom SaveGame passes EAX=slot, EDX=16-byte label. Reproduce
        # the stack-only call used by a debugger with the original caller's
        # return address, stopping immediately after RET.
        t.cpu.mem_write(GAME + 140008, struct.pack("<II", 77, 91))
        post_call = 0x4449A4 + t.delta
        t.cpu.mem_write(STACK - 20, fixture.word(post_call) + fixture.TEST_LABEL)
        preserved = {name: 0x100 * (i + 1) for i, name in enumerate(("bx", "cx", "si", "di", "bp"))}
        for name, value in preserved.items():
            t.set_reg(name, value)
        t.set_reg("sp", STACK - 20)
        t.set_reg("ax", 3)
        t.set_reg("dx", STACK - 16)
        t.cpu.emu_start(0x4443E0 + t.delta, post_call, count=30_000_000)
        t.assertEqual((t.reg("ip"), t.reg("sp"), t.reg("ax")), (post_call, STACK - 16, 1))
        t.assertEqual({name: t.reg(name) for name in preserved}, preserved)
        t.assertEqual(self.fact_calls, [0x47B890, 0x47B4C0])
        saved = _verify_save(t, staged)
        t.assertEqual(struct.unpack_from("<II", saved.native_state, start.PLAYER_BASE + 15), (77, 91))


class SlotCpuTests(unittest.TestCase):
    def test_unrecognized_parent_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "reviewed World200 parent"):
            _check_parent(b"unrecognized")

    def test_synthetic_endpoints_are_valid_v2_and_v3_records(self):
        for seed, _ in CASES:
            with self.subTest(seed=seed):
                item = _sample(seed)
                self.assertEqual(decode_save(encode_save(item)), item)
                staged = slots._for_game(item)
                self.assertEqual(slots._unpack(slots._pack(item), item.fac), staged)
                self.assertEqual(decode_save(encode_save(staged)), staged)

    @unittest.skipUnless(find_spec("unicorn"), "requires unicorn==2.1.4")
    def test_authored_hooks_without_game_inputs(self):
        for seed, delta in CASES:
            with self.subTest(seed=seed, delta=delta):
                plan = fixture.RecordingPlan(generate_world(seed), slot=3)
                start.install(plan)
                t = fixture.StartCpuTests()
                t.prepare(delta, plan)
                item = _sample(seed)
                _stage(t, item)
                staged = slots._for_game(item)
                t.execute(0x44449A, ax=3, di=3)
                self.assertEqual(t.reg("ip"), 0x4444E9 + delta)
                _verify_resume(t, staged)
                t.cpu.mem_write(STACK, BINARY.encode("ascii") + b"\0")
                self.assertEqual(t.execute(0x44442F, di=3, bp=fixture.LABEL), 1)
                self.assertEqual(t.reg("ip"), 0x444484 + delta)
                _verify_save(t, staged)

    def test_composed_candidates_from_supplied_parent(self):
        if PARENT is None:
            self.skipTest("private composition requires --parent")
        from src.world200.candidate import MODULES

        parent = PARENT.read_bytes()
        _check_parent(parent)
        if not find_spec("unicorn"):
            self.fail("the requested private CPU check requires unicorn==2.1.4")
        for seed, delta in CASES:
            with self.subTest(seed=seed, delta=delta):
                plan = PatchPlan(parent, world=generate_world(seed, revision=landscape.REVISION), resume_slot=3)
                for module in MODULES:
                    module.install(plan)
                image = plan.build()
                item = _sample(seed)
                _ComposedImage(plan, image, delta).check(item)
                _ComposedImage(plan, image, delta).check(replace(item, generator_revision=landscape.REVISION))
                print(f"World200 slot CPU PASS seed={seed} relocation=0x{delta:X} "
                      f"modules={len(MODULES)} edits={len(plan.edits)} "
                      f"sha256={hashlib.sha256(image).hexdigest()} callbacks=modeled")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, help="local Complete HD 1920x1080 parent for private emulation")
    arguments, remaining = parser.parse_known_args()
    PARENT = arguments.parent
    unittest.main(argv=[sys.argv[0], *remaining])
