"""Synthetic CPU fixtures for the World200 startup and slot hooks.

No game input, wrapper, file I/O or proprietary code is used. The fixture
models the Watcom and game callbacks at their calling boundaries. It does
not verify engine behaviour inside those callbacks.
"""

from __future__ import annotations

from dataclasses import replace
from importlib.util import find_spec
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.world200 import native_start as start
from src.world200.generator import generate_world


GAME = 0x1600000
STACK = 0x1D08000
HANDLE = 0x1D09000
LABEL = 0x1D0A000
STOP = 0x1D0B000
TEST_LABEL = b"World 200 test\0\0"


def word(value):
    return struct.pack("<I", value & 0xFFFFFFFF)


class RecordingPlan:
    """Collect independently emitted bodies and relocation fields in memory."""

    def __init__(self, world, slot=None):
        self.world = world
        self.resume_slot = slot
        self.symbols = {}
        self.chunks = {}
        self.data_next, self.code_next = 0x800000, 0x700000
        self.surface_setup = bytes.fromhex("bb08000000")

    def read(self, va, size):
        if (va, size) != (0x4013E7, 5):
            raise ValueError("unexpected inherited site")
        return self.surface_setup

    def data(self, name, payload, *, reserve=0):
        addr = self.data_next
        self.data_next += (len(payload) + reserve + 15) & -16
        self.symbols[name] = addr
        self.chunks[addr] = payload + bytes(reserve), ()
        return addr

    def code(self, name, body, *, fixups):
        addr = self.code_next
        chunk = body(addr)
        self.code_next += (len(chunk) + 15) & -16
        self.symbols[name] = addr
        self.chunks[addr] = chunk, tuple(fixups)
        return addr

    def edit(self, va, before, after, reason, *, fixups=()):
        if len(before) != len(after) or not reason or va in self.chunks:
            raise ValueError("invalid test plan edit")
        self.chunks[va] = after, tuple(fixups or ())

    def hook(self, va, before, body, reason, *, fixups, resume):
        def assembled(addr):
            code = body(addr)
            if resume:
                code += b"\xe9" + word(va + len(before) - addr - len(code) - 5)
            return code

        addr = self.code(f"hook_{va:08x}", assembled, fixups=fixups)
        jump = b"\xe9" + word(addr - va - 5)
        self.edit(va, before, jump.ljust(len(before), b"\x90"), reason)
        return addr


class StartSourceTests(unittest.TestCase):
    def test_require_the_inherited_indexed_surface_before_registration(self):
        plan = RecordingPlan(generate_world(13))
        plan.surface_setup = bytes.fromhex("bb10000000")
        with self.assertRaisesRegex(ValueError, "indexed surface"):
            start.install(plan)
        self.assertFalse(plan.symbols)

    def test_bad_launch_arguments_rejected_before_registration(self):
        world = generate_world(0)
        for plan in (RecordingPlan(world, True), RecordingPlan(world, 11),
                     RecordingPlan(world, -1), RecordingPlan(replace(world, theme=1))):
            with self.assertRaises(ValueError):
                start.install(plan)
            self.assertFalse(plan.symbols)

    def test_seed_limits_and_private_slot_layout(self):
        self.assertEqual(start.SLOT_BYTES, 1299610)
        self.assertEqual(start.SEED_OFFSET, 1291414)
        for seed, slot in ((0, 0), (0xFFFFFFFF, 10)):
            plan = RecordingPlan(generate_world(seed), slot)
            start.install(plan)
            self.assertNotIn(0x4013E7, plan.chunks)
            self.assertEqual(plan.chunks[plan.symbols["world200_seed"]][0], word(seed))
            self.assertEqual(plan.chunks[plan.symbols["world200_format_bin"]][0], b"world200\\%d.bin\0")
            self.assertEqual(plan.chunks[plan.symbols["world200_format_fac"]][0], b"world200\\%d.fac\0")
            self.assertEqual(plan.chunks[0x40141E][0], b"\xe9" + word(0x401555 - 0x401423))
            self.assertEqual([plan.chunks[va][0][-1] for va in
                              (0x44C2E1, 0x44C313, 0x44C338, 0x44C36A)], [14, 29, 8, 16])


@unittest.skipUnless(find_spec("unicorn"), "requires unicorn==2.1.4")
class StartCpuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = generate_world(13)
        cls.plan = RecordingPlan(cls.world)
        start.install(cls.plan)

    def setUp(self):
        self.prepare(0)

    def prepare(self, delta, plan=None):
        import unicorn
        from unicorn import x86_const
        plan = plan or self.plan
        self.delta = delta
        self.symbols = {n: v + delta for n, v in plan.symbols.items()}
        self.cpu = cpu = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
        cpu.mem_map(0x400000 + delta, 0x600000)
        cpu.mem_map(GAME, start.GAME_BYTES)
        cpu.mem_map(STACK - 0x8000, 0x10000)
        for addr, (chunk, fields) in plan.chunks.items():
            code = bytearray(chunk)
            for pos in fields:
                original, = struct.unpack_from("<I", code, pos)
                struct.pack_into("<I", code, pos, original + delta)
            cpu.mem_write(addr + delta, bytes(code))
        cpu.mem_write(start.GAME_DATA + delta, word(GAME))
        cpu.mem_write(GAME, b"\xaa" * start.GAME_BYTES)
        cpu.mem_write(LABEL, TEST_LABEL)
        self.ids = {r: getattr(x86_const, "UC_X86_REG_E" + r.upper())
                    for r in ("ax", "bx", "cx", "dx", "si", "di", "bp", "sp", "ip")}
        self.files = {}
        self.events = []
        self.failure = None
        self.stacks = {}
        self.castles = []
        self.loaded = False
        for address in (start.MEMSET, 0x451E20, 0x44B0F5, 0x44AD60, 0x40D330,
                        0x40F510, 0x422BE0, 0x41D030, 0x41E730, 0x41D930, 0x451EC0,
                        0x44C2A0, start.PLAY, 0x4443C0, 0x4443D0, start.FOPEN, start.FCLOSE,
                        start.FREAD, start.FWRITE, 0x47B4C0, 0x47B890, start.LOAD):
            cpu.hook_add(unicorn.UC_HOOK_CODE, self.callback, begin=address + delta, end=address + delta)
        for address in (0x401564, 0x40BACA, 0x444484, 0x4444E9, 0x4444B3, 0x44461E,
                        0x444683, 0x47B59E, 0x47B8ED, 0x47B8F6):
            cpu.hook_add(unicorn.UC_HOOK_CODE, lambda uc, *_: uc.emu_stop(),
                         begin=address + delta, end=address + delta)

    def read(self, addr, length):
        return bytes(self.cpu.mem_read(addr, length))

    def reg(self, name):
        return self.cpu.reg_read(self.ids[name])

    def set_reg(self, name, value):
        self.cpu.reg_write(self.ids[name], value)

    def execute(self, entry, *, returns=False, **regs):
        for name, value in regs.items():
            self.set_reg(name, value)
        self.set_reg("sp", STACK)
        if returns:
            self.cpu.mem_write(STACK, word(STOP))
        self.cpu.emu_start(entry + self.delta, STOP, count=2_000_000)
        if returns:
            self.assertEqual(self.reg("sp"), STACK + 4)
            self.assertEqual(self.reg("ip"), STOP)
        return self.reg("ax")

    def occupancy(self, x, y, value):
        self.cpu.mem_write(GAME + start.OCCUPANCY + 2 * (200 * x + y), struct.pack("<H", value))

    def callback(self, cpu, address, _length, _user):
        address -= self.delta
        eax, ebx, ecx, edx, sp = (self.reg(r) for r in ("ax", "bx", "cx", "dx", "sp"))
        self.events.append((address, eax, edx, ebx, ecx))
        pop, result = 0, 1
        if address == start.MEMSET:
            self.assertEqual((eax, edx, ebx), (GAME, 0, start.GAME_BYTES))
            cpu.mem_write(GAME, bytes(ebx))
        elif address == 0x44B0F5:
            # Model the expanded reset in the 0044B20A map suffix.
            cpu.mem_write(GAME + start.ROUTES, bytes(start.GAME_BYTES - start.ROUTES))
            self.assertEqual(self.read(GAME + 140000, 8), word(200) * 2)
            self.assertEqual(self.read(GAME + start.OCCUPANCY, 80000), b"\xff" * 80000)
            self.assertEqual(self.read(GAME + start.TRAPS, 40000), bytes(40000))
            self.assertEqual(self.read(GAME + start.FOG, 25000), bytes(25000))
            cpu.mem_write(GAME + 140017, word(-1))
            sp += 0x78 + 6 * 4  # Original map suffix unwinds its frame.
        elif address == 0x40F510:
            pop = 4
            y, = struct.unpack("<I", self.read(sp + 4, 4))
            self.assertEqual(ebx, 0)
            if self.failure == "unit":
                result = 0
            else:
                index = next(i for i in range(500) if i not in self.stacks)
                self.stacks[index] = (edx, ecx, y, [eax])
                self.occupancy(ecx, y, index)
        elif address == 0x422BE0:
            owner, x, y, cells = self.stacks.pop(eax)
            self.occupancy(x, y, 0xFFFF)
            self.assertEqual(self.stacks[edx][0], owner)
            self.assertEqual(abs(self.stacks[edx][1] - x), 1)
            self.assertEqual(self.stacks[edx][2], y)
            self.stacks[edx][3].extend(cells)
        elif address == 0x41D030:
            pop = 8
            self.assertEqual(self.read(sp + 4, 8), word(0x4FAC53 + self.delta) + word(1))
            self.assertEqual(ecx, 2)
            owner, x, y, units = self.stacks.pop(ebx)
            self.assertEqual((x, y), (eax, edx))
            base = GAME + start.BUILDING_BASE + start.BUILDING_STRIDE * owner
            cpu.mem_write(base + 430, b"\xfa\xc0")
            cpu.mem_write(base + 438, word(300))
            self.castles.append((owner, x, y, units))
            for dx in (0, 1):
                for dy in (0, 1):
                    self.occupancy(x + dx, y + dy, 0x8000 + owner)
        elif address in (0x41E730, 0x41D930):
            self.assertEqual(self.read(eax + 16, 2), bytes(2))
            self.assertEqual(self.read(eax + 430, 2), b"\x64\xc0")
            self.assertEqual(self.read(eax + 438, 4), word(250))
        elif address in (0x4443C0, 0x4443D0):
            ext = "bin" if address == 0x4443C0 else "fac"
            cpu.mem_write(edx, f"world200\\{eax}.{ext}\0".encode("ascii"))
        elif address == start.FOPEN:
            self.current = self.read(eax, 16).split(b"\0")[0].decode("ascii")
            self.assertTrue(self.current.startswith("world200\\"))
            if edx == 0x4F94AF + self.delta:
                self.files[self.current] = b""
            else:
                self.assertEqual(edx, 0x4F94B2 + self.delta)
            cpu.mem_write(HANDLE, bytes(24))
            result = HANDLE if self.current in self.files else 0
        elif address in (start.FREAD, start.FWRITE):
            self.assertEqual((edx, ecx), (1, HANDLE))
            if address == start.FREAD:
                content = self.files[self.current][:ebx]
                if content:
                    cpu.mem_write(eax, content)
                result = len(content)
            else:
                result = ebx - int(self.failure == "short-" + self.current[-3:])
                self.files[self.current] = self.read(eax, result)
                if self.failure == "stream" and self.current.endswith(".bin"):
                    cpu.mem_write(HANDLE + 12, b"\x20")
        elif address == start.FCLOSE:
            self.assertEqual(eax, HANDLE)
            result = int(self.failure == "close")
        elif address == 0x47B4C0:
            self.assertEqual((edx, ebx), (2, 0))
            name = self.read(eax, 16).split(b"\0")[0].decode("ascii")
            self.files[name] = b"(initial-fact)\n"
            cpu.mem_write(self.symbols["world200_fac_error"], word(int(self.failure == "fac-close")))
            result = int(self.failure != "fac")
        elif address in (0x47B890, start.LOAD):
            result = int(self.loaded)
        self.set_reg("ax", result)
        self.set_reg("sp", sp + 4 + pop)
        self.set_reg("ip", struct.unpack("<I", self.read(sp, 4))[0])

    def test_new_game_executes_native_callback_sequence_and_checks_occupancy(self):
        for delta in (0, 0x500000):
            with self.subTest(delta=delta):
                self.prepare(delta)
                self.execute(0x40155A)
                self.assertEqual(self.reg("ip"), 0x401564 + delta)
                self.assertEqual(self.reg("sp"), STACK)
                self.assertEqual([e[0] for e in self.events[-3:]], [0x451EC0, 0x44C2A0, start.PLAY])
                self.assertEqual(self.castles, [
                    (b.owner, b.column, b.row, list(b.garrison)) for b in self.world.buildings])
                self.assertEqual(self.stacks, {
                    a.id: (a.owner, a.column, a.row, list(a.units)) for a in self.world.armies})
                self.assertEqual(self.read(GAME + start.TERRAIN, 560000)[::14],
                                 self.world.to_map_bytes()[:80000:2])
                for p in self.world.players:
                    base = GAME + start.PLAYER_BASE + p.id * start.PLAYER_STRIDE
                    self.assertEqual(self.read(base, 4), word(p.active))
                    self.assertEqual(self.read(base + 4, 11), p.name.encode().ljust(11, b"\0"))
                    self.assertEqual(self.read(base + 23, 12), word(p.human) * 2 + word(p.intelligence))

    def test_landscape_start_tags_private_slots_and_copies_native_terrain(self):
        for revision, tag in start.LAYOUT_TAGS.items():
            world = generate_world(13, revision=revision)
            plan = RecordingPlan(world)
            start.install(plan)
            expected = start.transpose_cells(world.to_world_buffers().terrain, 14)
            for delta in (0, 0x500000):
                with self.subTest(revision=revision, delta=delta):
                    self.prepare(delta, plan)
                    self.execute(0x40155A)
                    self.assertEqual(self.events[-1][0], start.PLAY)
                    self.assertEqual(self.read(GAME + start.TERRAIN, 560000), expected)
                    self.assertEqual(self.read(GAME + start.ROUTES, start.ROUTE_BYTES),
                                     bytes(start.ROUTE_BYTES - 4) + tag)
        self.assertEqual(list(start.LAYOUT_TAGS.values()), [b"W2G3", b"W2G4"])

    def test_failed_or_misplaced_start_skips_play(self):
        for failure in ("unit", "mismatch"):
            with self.subTest(failure=failure):
                self.prepare(0)
                self.failure = failure
                if failure == "mismatch":
                    self.cpu.mem_write(self.symbols["world200_expected_occupancy"], b"\0\0")
                self.execute(0x40155A)
                self.assertEqual(self.reg("ip"), 0x401564)
                self.assertNotIn(start.PLAY, [row[0] for row in self.events])

    def test_rejected_load_never_starts_play(self):
        plan = RecordingPlan(self.world, slot=10)
        start.install(plan)
        self.prepare(0, plan)
        for entry, end, slot in ((0x40155A, 0x401564, 10), (0x40BAC0, 0x40BACA, 5)):
            for success in (True, False):
                self.events.clear()
                self.loaded = success
                self.execute(entry, ax=5)
                self.assertEqual(self.reg("ip"), end)
                self.assertEqual(self.events[0][:2], (start.LOAD, slot))
                self.assertEqual([row[0] for row in self.events].count(start.PLAY), int(success))

    def save(self, slot=3):
        self.cpu.mem_write(STACK, f"world200\\{slot}.bin\0".encode("ascii"))
        self.cpu.mem_write(GAME + 140000, word(200) * 2)
        self.cpu.mem_write(GAME + 140017, word(-1))
        self.cpu.mem_write(GAME + 147139, bytes(8))
        for index in range(5):
            address = GAME + start.PLAYER_BASE + index * start.PLAYER_STRIDE
            self.cpu.mem_write(address, word(int(index <= 1)))
            self.cpu.mem_write(address + 27, word(int(index == 0)))
        self.cpu.mem_write(GAME + start.ROUTES, (bytes(range(256)) * 32)[:-4] + b"W2G3")
        result = self.execute(0x44442F, di=slot, bp=LABEL)
        self.assertEqual((self.reg("ip"), self.reg("sp")), (0x444484 + self.delta, STACK))
        return result

    def test_slot_round_trip_preserves_planes_and_routes(self):
        for delta in (0, 0x500000):
            self.prepare(delta)
            self.cpu.mem_write(self.symbols["world200_seed"], word(0xFFFFFFFF))
            self.assertEqual(self.save(), 1)
            expected = (TEST_LABEL + b"".join(self.read(GAME + off, size) for off, size in start.PLANES)
                        + word(0xFFFFFFFF) + (bytes(range(256)) * 32)[:-4] + b"W2G3")
            self.assertEqual(self.files["world200\\3.bin"], expected)
            self.assertEqual(self.files["world200\\3.ok"], TEST_LABEL + start.MARKER)
            self.assertEqual(self.execute(0x444750, returns=True, ax=3), 1)
            self.assertEqual(self.execute(0x4446A0, returns=True), 1)
            self.execute(0x4446E0, returns=True, ax=3, dx=LABEL + 64)
            self.assertEqual(self.read(LABEL + 64, 17), TEST_LABEL + b"\0")
            self.cpu.mem_write(GAME, b"\x7b" * start.GAME_BYTES)
            self.cpu.mem_write(self.symbols["world200_seed"], word(0))
            self.execute(0x44449A, ax=3, di=3)
            self.assertEqual((self.reg("ip"), self.reg("sp")), (0x4444E9 + delta, STACK - 4))
            payload = (b"".join(self.read(GAME + off, size) for off, size in start.PLANES)
                       + self.read(self.symbols["world200_seed"], 4)
                       + self.read(GAME + start.ROUTES, start.ROUTE_BYTES))
            self.assertEqual(payload, expected[16:])
            self.assertEqual(self.read(GAME + start.ROUTES + start.ROUTE_BYTES, 256), bytes(256))
            self.execute(0x4445AF)
            self.assertEqual(self.reg("ip"), 0x44461E + delta)
            self.assertEqual(self.read(GAME + start.TERRAIN, 560000),
                             (b"\xaa" * 6 + bytes(8)) * 40000)
            self.assertEqual(self.read(GAME + start.OCCUPANCY, 80000), b"\xaa" * 80000)

    def test_failed_writes_dont_expose_incomplete_pairs(self):
        for failure in ("short-bin", "stream", "close", "fac", "fac-close", "short-.ok"):
            with self.subTest(failure=failure):
                self.files["world200\\3.ok"] = TEST_LABEL + start.MARKER
                self.failure = failure
                self.assertEqual(self.save(), 0)
                self.failure = None
                self.assertEqual(self.execute(0x444750, returns=True, ax=3), 0)
                self.assertEqual(self.execute(0x4446A0, returns=True), 0)
                self.execute(0x4446E0, returns=True, ax=3, dx=LABEL + 64)
                self.assertEqual(self.read(LABEL + 64, 4), b"---\0")

    def test_invalid_images_rejected_before_native_owner_write(self):
        self.assertEqual(self.save(), 1)
        original = dict(self.files)
        binary = original["world200\\3.bin"]
        marker = original["world200\\3.ok"]
        witness = self.read(GAME, start.GAME_BYTES)
        for name, bad in (("bin", binary[:-1]), ("bin", binary + b"x"),
                          ("bin", binary[:-4] + b"W2G5"),
                          ("bin", b"\0" * len(binary)), ("bin", b"x" + binary[1:]),
                          ("bin", binary[:140016] + word(100) + binary[140020:]),
                          ("ok", marker[:-1]), ("ok", marker + b"x"),
                          ("ok", TEST_LABEL + b"FAIL"), ("fac", b"")):
            with self.subTest(name=name, length=len(bad)):
                self.files = {**original, "world200\\3." + name: bad}
                self.assertEqual(self.execute(0x44449A, ax=3, di=3), 0)
                self.assertEqual((self.reg("ip"), self.reg("sp")), (0x4444B3, STACK))
                self.assertEqual(witness, self.read(GAME, start.GAME_BYTES))

    def test_slot_limits_and_native_fact_errors(self):
        self.assertEqual(self.save(10), 1)
        self.assertEqual(self.execute(0x444750, returns=True, ax=10), 1)
        self.assertEqual(self.execute(0x4446A0, returns=True), 0)
        for slot in (11, 0xFFFFFFFF):
            self.assertEqual(self.execute(0x444750, returns=True, ax=slot), 0)
            self.assertEqual(self.execute(0x44449A, ax=slot, di=slot), 0)
            self.assertEqual(self.reg("ip"), 0x4444B3)
        for success in (True, False):
            self.loaded = success
            self.execute(0x44467E)
            self.assertEqual(self.reg("ip"), 0x444683 if success else 0x4444B3)
        for status in (0, 0x10, 0x20, 0x30):
            self.cpu.mem_write(HANDLE + 12, bytes([status]))
            self.execute(0x47B599, ax=HANDLE)
            self.assertEqual(self.read(self.symbols["world200_fac_error"], 4), word(status & 0x20))
            self.execute(0x47B8E8, ax=HANDLE)
            self.assertEqual(self.reg("ip"), 0x47B8F6 if status & 0x20 else 0x47B8ED)


if __name__ == "__main__":
    unittest.main()
