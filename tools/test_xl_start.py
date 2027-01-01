"""CPU checks for native XL construction; Windows rendering is not exercised."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import replace
from importlib.util import find_spec
from itertools import product
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.world200 import generator, native_start as n, xl_generator as maps, xl_start as start
from src.world200 import xl_layout, xl_pairs, xl_flow, persistence, live_slots
from tools.test_world200_native_start import RecordingPlan, word, GAME, LABEL, STACK, STOP
from tools.test_xl_files import Cpu, DELTAS

ORIGINAL = PARENT = None
LOBBY = LABEL


class Plan(RecordingPlan):
    def __init__(self):
        super().__init__(None)
        self.preimage = {va: bytes.fromhex(old) for va, old in start.SITES.items()}
        self.data("xl_mode", word(1))
        self.data("xl_seed", bytes(4))

    def read(self, va, size):
        return self.preimage[va][:size]

    def scratch(self, name, size):
        return self.data(name, b"", reserve=size)


def players(mask=31, humans=1):
    return tuple(generator.PlayerStart(i, "Ruler " + str(i+1), bool(mask & 1 << i),
                                      bool(humans & 1 << i), i % 3, i % 2)
                 for i in range(5))


def lobby(choices):
    raw = bytearray(5*n.PLAYER_STRIDE)
    for p in choices:
        at = p.id*n.PLAYER_STRIDE
        raw[at+4:at+15] = p.name.encode("latin1").ljust(11, b"\0")
        for field, value in ((0, p.active), (27, p.human), (31, p.intelligence), (39, p.religion)):
            struct.pack_into("<I", raw, at+field, value)
    return bytes(raw)


class Constructor(Cpu):
    def __init__(self, plan, delta=0, image=None, *, genuine=False):
        import unicorn
        super().__init__(plan, delta, image)
        self.calls, self.stacks, self.castles = [], {}, []
        self.fail_at = None
        self.native = image is not None
        self.genuine = genuine
        self.write(GAME, b"\xa5"*n.GAME_BYTES)
        hooks = [n.MEMSET, 0x451E20, 0x44B0F5, 0x44AD60, 0x40D330, 0x40F510,
                 0x422BE0, 0x41D030, 0x41E730, 0x41D930, 0x451EC0, 0x44C2A0]
        if genuine:
            hooks = [0x451E20, 0x40D330, 0x451EC0, 0x419120,
                     0x43F9B0, 0x443B60, 0x41DB20, 0x40C5E0, 0x418FE0, 0x4551A0,
                     0x4521D0, 0x452250, 0x454F50, 0x455070, 0x4552D0, 0x455DC0, 0x455DF0,
                     0x40D890, 0x40DB80]
            self.clock = 10000
            for iat, target in ((0x4EA574, 0x30000F00), (0x4EA578, 0x30000F10)):
                self.write(iat+delta, word(target))
                self.write(target, b"\xc3")
                self.cpu.hook_add(unicorn.UC_HOOK_CODE, self.counter, begin=target, end=target)
            self.native_calls = Counter()
            for entry in (0x44B0F5, 0x44AD60, 0x40F510, 0x422BE0, 0x41D030,
                          0x41E730, 0x44C2A0, 0x40EDE0):
                self.cpu.hook_add(unicorn.UC_HOOK_CODE, self.observe, begin=entry+delta, end=entry+delta)
        for address in hooks:
            self.cpu.hook_add(unicorn.UC_HOOK_CODE, self.callback,
                              begin=address+delta, end=address+delta)

    def counter(self, cpu, address, length, user):
        self.clock += 13777
        self.write(self.dword(self.reg("sp")+4), struct.pack("<Q", 1_000_000 if address == 0x30000F10 else self.clock))
        self.returned(1, 4)

    def observe(self, cpu, address, length, user):
        # Observe entry only. Native instructions continue without replacement.
        self.native_calls[address-self.delta] += 1

    def call(self, name, ax=0, dx=0, bx=0, cx=0, *, preserve=True):
        # A fixed instruction budget avoids a Windows timer thread per one
        # of the 7,776 short lobby calls, while still bounding every replay.
        saved = dict(dx=dx, bx=bx, cx=cx, si=0x1234, di=0xABCDEF, bp=0x3210)
        for key, value in saved.items():
            self.set(key, value)
        self.set("ax", ax)
        self.set("sp", STACK)
        self.write(STACK, word(STOP))
        entry = self.sym["xl_"+name] if isinstance(name, str) else name+self.delta
        try:
            self.cpu.emu_start(entry, STOP, count=100_000_000)
        except Exception as error:
            raise AssertionError((name, {key: hex(self.reg(key)) for key in self.ids},
                                  [hex(va) for va in self.calls[-15:]],
                                  self.read(self.reg("sp"), 64).hex())) from error
        assert self.reg("ip") == STOP and self.reg("sp") == STACK+4, (name, hex(self.reg("ip")))
        if preserve:
            for key, value in saved.items():
                assert self.reg(key) == value, (key, self.reg(key), value)
        return self.reg("ax")

    def record(self, slot):
        return GAME+n.ARMY_BASE+slot*n.ARMY_STRIDE

    def occupancy(self, x, y, value):
        self.write(GAME+n.OCCUPANCY+2*(200*x+y), struct.pack("<H", value))

    def vision(self, seat, x, y):
        raw = bytearray(self.read(GAME+n.FOG+5000*seat, 5000))
        for dx in range(-5, 6):
            for dy in range(-5, 6):
                if dx*dx+dy*dy <= 25:
                    bit = (x+dx)*200+y+dy
                    raw[bit//8] |= 1 << (bit%8)
        self.write(GAME+n.FOG+5000*seat, bytes(raw))

    def units(self, address, kinds, seat, count):
        for i in range(count):
            self.write(address+31*i, struct.pack("<hB", kinds[i] if i < len(kinds) else -1, seat))

    def callback(self, cpu, address, length, user):
        address -= self.delta
        ax, dx, bx, cx, sp = (self.reg(r) for r in ("ax", "dx", "bx", "cx", "sp"))
        self.calls.append(address)
        result, pop = 1, 0
        if self.genuine:
            if address == 0x40D330:
                self.write(start.MINIMAP+self.delta, word(0x30000800))
            self.returned(1)
            return
        if address == n.MEMSET:
            assert (ax, dx, bx) == (GAME, 0, n.GAME_BYTES)
            self.write(GAME, bytes(n.GAME_BYTES))
        elif address == 0x44B0F5:
            self.stacks, self.castles = {}, []
            self.write(GAME+n.ROUTES, bytes(n.GAME_BYTES-n.ROUTES))
            self.write(GAME+n.OCCUPANCY, b"\xff"*80000)
            for i in range(500):
                self.units(self.record(i)+6, (), 0, 10)
            for i in range(100):
                self.write(GAME+n.BUILDING_BASE+i*n.BUILDING_STRIDE+4, b"\xff")
            self.write(GAME+140017, word(-1))
            self.write(GAME+586374, word(-1))
            self.set("sp", sp+0x78+24)
        elif address == 0x44AD60:
            self.write(ax, bytes(n.PLAYER_STRIDE))
            for field, value in ((27, 1), (35, 1), (39, 1), (43, -1)):
                self.write(ax+field, word(value))
        elif address == 0x40D330:
            self.write(start.MINIMAP+self.delta, word(0 if self.fail_at == "minimap" else 0x30000800))
        elif address == 0x40F510:
            pop = 4
            y = self.dword(sp+4)
            if self.fail_at == "unit":
                result = 0
            else:
                slot = next(i for i in range(500) if i not in self.stacks)
                self.stacks[slot] = [dx, cx, y, [ax]]
                self.write(self.record(slot), struct.pack("<hhBB", cx, y, dx, 0))
                self.units(self.record(slot)+6, [ax], dx, 10)
                self.occupancy(cx, y, slot + int(self.fail_at == "allocator"))
                self.vision(dx, cx, y)
        elif address == 0x422BE0:
            if self.fail_at == "group":
                result = 0
            else:
                seat, x, y, kinds = self.stacks.pop(ax)
                self.stacks[dx][3] += kinds
                self.units(self.record(ax)+6, (), seat, 10)
                self.units(self.record(dx)+6, self.stacks[dx][3], seat, 10)
                self.occupancy(x, y, 65535)
        elif address == 0x41D030:
            pop = 8
            if self.fail_at == "castle":
                result = 0
            else:
                seat, x, y, kinds = self.stacks.pop(bx)
                self.units(self.record(bx)+6, (), seat, 10)
                slot = len(self.castles)
                self.castles.append((seat, x, y, kinds))
                base = GAME+n.BUILDING_BASE+slot*n.BUILDING_STRIDE
                self.write(base, struct.pack("<BBBBB", x, y, seat, seat, 2))
                self.units(base+18, kinds, seat, 12)
                self.write(base+430, b"\xfa\xc0")
                for ox in (0, 1):
                    for oy in (0, 1):
                        self.occupancy(x+ox, y+oy, 32768+slot)
                if self.fail_at == "owner":
                    self.write(base+2, b"\x05")
        elif address == 0x41E730:
            assert self.read(ax+430, 2) == b"\x64\xc0"
            assert self.dword(ax+438) == 250
        elif address == 0x41D930:
            if self.fail_at == "occupancy":
                self.occupancy(0, 0, 0)
            if self.fail_at == "fog":
                self.write(GAME+n.FOG+5000*4, b"\x01")
        elif address == 0x44C2A0:
            active, humans = [], []
            for seat, (y, x) in enumerate(maps.STARTS):
                base = GAME+n.PLAYER_BASE+seat*n.PLAYER_STRIDE
                if self.dword(base):
                    active.append(seat)
                    if self.dword(base+27):
                        humans.append(seat)
                    self.write(base+15, word(x-14)+word(y-8))
            self.write(GAME+147139, word(active[0]))
            self.write(GAME+147143, word(humans[0]))
            result = active[0]*n.PLAYER_STRIDE
            if self.fail_at == "camera":
                self.write(GAME+n.PLAYER_BASE+active[0]*n.PLAYER_STRIDE+15, word(0))
        self.returned(result, pop)

    def create(self, map_id, choices):
        self.write(LOBBY, lobby(choices))
        return self.call("create_game", map_id, LOBBY)


class SourceTests(unittest.TestCase):
    def test_dependencies_and_displaced_bytes_fail_before_registration(self):
        for key in start.REQUIRED:
            plan = Plan()
            del plan.symbols[key]
            previous = plan.symbols.copy()
            with self.assertRaises(ValueError):
                start.install(plan)
            self.assertEqual(previous, plan.symbols)
        for va in start.SITES:
            plan = Plan()
            plan.preimage[va] = b"\xcc"+plan.preimage[va][1:]
            with self.assertRaises(ValueError):
                start.install(plan)
            self.assertEqual(set(plan.symbols), set(start.REQUIRED))


@unittest.skipUnless(find_spec("unicorn"), "requires Unicorn")
class CpuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = Plan()
        start.install(cls.plan)

    def test_every_roster_and_both_maps_create_dense_equal_native_assets(self):
        for mask in range(1, 32):
            if mask.bit_count() < 2:
                continue
            for map_id in (20, 21):
                delta = DELTAS[map_id-20]
                choices = players(mask, mask & -mask)
                with self.subTest(mask=mask, map_id=map_id, delta=delta):
                    c = Constructor(self.plan, delta)
                    self.assertEqual(c.create(map_id, choices), 1)
                    world = maps.generate_world(map_id, choices)
                    self.assertEqual(c.castles, [(b.owner, b.column, b.row, list(b.garrison)) for b in world.buildings])
                    self.assertEqual(c.stacks, {a.id: [a.owner, a.column, a.row, list(a.units)] for a in world.armies})
                    self.assertEqual(c.read(GAME+n.TERRAIN, 560000), n.transpose_cells(world.to_world_buffers().terrain, 14))
                    self.assertEqual(c.read(GAME+n.OCCUPANCY, 80000), n.transpose_cells(world.to_world_buffers().occupancy, 2))
                    self.assertEqual(c.read(GAME+n.ROUTES, n.ROUTE_BYTES), bytes(n.ROUTE_BYTES-8)+word(mask)+b"W2X1")
                    self.assertEqual(c.dword(c.sym["xl_seed"]), world.seed)
                    for p in world.players:
                        base = GAME+n.PLAYER_BASE+p.id*n.PLAYER_STRIDE
                        self.assertEqual(c.read(base+4, 11), p.name.encode().ljust(11, b"\0"))
                        for field, value in ((0, p.active), (23, p.active and p.human), (27, p.human),
                                             (31, p.intelligence), (39, p.religion)):
                            self.assertEqual(c.dword(base+field), value)
                    self.assertEqual(c.calls[-2:], [0x451EC0, 0x44C2A0])
                    self.assertEqual(c.dword(c.sym["xl_seeding"]), 0)

    def test_all_menu_rosters_validate_and_normalize_without_world_changes(self):
        c = Constructor(self.plan)
        before = c.read(GAME, n.GAME_BYTES)
        accepted = 0
        for types in product(range(6), repeat=5):
            # Native menu: computers 0..2; religious/nonreligious humans 3/4; closed 5.
            choices = tuple(generator.PlayerStart(i, "Ruler", kind != 5, kind in (3, 4),
                                                 kind if kind < 3 else 0, int(kind != 4))
                            for i, kind in enumerate(types))
            valid = sum(p.active for p in choices) >= 2 and any(p.active and p.human for p in choices)
            c.write(LOBBY, lobby(choices))
            self.assertEqual(c.call("validate_lobby", dx=LOBBY), int(valid))
            if valid:
                accepted += 1
                self.assertEqual(c.dword(c.sym["xl_participants"]), maps.participant_mask(choices))
                for p in maps.normalize_players(choices):
                    self.assertEqual(c.dword(c.sym["xl_lobby"]+p.id*n.PLAYER_STRIDE+39), p.religion)
        self.assertEqual(accepted, 6742)
        self.assertEqual(c.read(GAME, n.GAME_BYTES), before)
        self.assertEqual(c.calls, [])

    def test_invalid_choices_leave_live_world_and_resources_unchanged(self):
        invalid = []
        base = lobby(players())
        for field, value in ((0, 2), (27, 2), (31, 3), (39, 2)):
            raw = bytearray(base)
            struct.pack_into("<I", raw, field, value)
            invalid.append(bytes(raw))
        for name in (b"\0"*11, b"A"*11, b"\x1f\0"+b"\0"*9, b"\x7f\0"+b"\0"*9):
            raw = bytearray(base)
            raw[4:15] = name
            invalid.append(bytes(raw))
        for delta in DELTAS:
            c = Constructor(self.plan, delta)
            before = c.read(GAME, n.GAME_BYTES)
            for raw in invalid:
                c.write(LOBBY, raw)
                self.assertEqual(c.call("create_game", 20, LOBBY), 0)
            for map_id in (0, 19, 22, 0xFFFFFFFF):
                self.assertEqual(c.create(map_id, players()), 0)
            c.write(c.sym["xl_mode"], word(0))
            self.assertEqual(c.create(20, players()), 0)
            self.assertEqual(c.read(GAME, n.GAME_BYTES), before)
            self.assertEqual(c.calls, [])

    def test_failed_calls_and_changed_results_never_report_success_then_retry(self):
        for failure in ("unit", "group", "castle", "allocator", "owner", "minimap", "occupancy", "fog", "camera"):
            with self.subTest(failure=failure):
                c = Constructor(self.plan)
                c.fail_at = failure
                self.assertEqual(c.create(20, players()), 0)
                self.assertEqual(c.dword(c.sym["xl_seeding"]), 0)
                c.fail_at = None
                self.assertEqual(c.create(21, players(0b11010, 0b01010)), 1)

    def test_native_names_and_all_human_hotseat_keep_their_choices(self):
        choices = tuple(generator.PlayerStart(i, "\xc1\xfe" + str(i), True, True, 0, i % 2) for i in range(5))
        for delta in DELTAS:
            c = Constructor(self.plan, delta)
            self.assertEqual(c.create(20, choices), 1)
            for p in choices:
                base = GAME+n.PLAYER_BASE+p.id*n.PLAYER_STRIDE
                self.assertEqual(c.read(base+4, 11), p.name.encode("latin1").ljust(11, b"\0"))
                self.assertEqual(c.dword(base+39), p.religion)

    def test_minimap_failure_skips_native_null_draw_only_in_xl(self):
        for delta in DELTAS:
            for mode, surface in ((1, 0), (0, 0), (1, 0x30000800)):
                c = Constructor(self.plan, delta)
                c.write(c.sym["xl_mode"], word(mode))
                c.write(start.MINIMAP+delta, word(0x12345678))
                c.write(start.RENDER+delta, word(0x12345678))
                probe = 0x30000900
                c.sym["xl_minimap_probe"] = probe
                c.write(probe, b"\x53\x51\x52\x56\xe9"+word(0x40D3BF+delta-probe-9))
                c.write(0x40D40F+delta, bytes.fromhex("5e5a595bc3"))
                # The normal continuation consumes EDX=4. Record reaching it.
                normal = b"\x89\x15"+word(LABEL+0x100)+b"\xe9"+word(0x40D40F-0x40D3C4-11)
                c.write(0x40D3C4+delta, normal)
                self.assertEqual(c.call("minimap_probe", surface), surface)
                failed = mode == 1 and surface == 0
                self.assertEqual(c.dword(LABEL+0x100), 0 if failed else 4)
                self.assertEqual(c.dword(start.MINIMAP+delta), 0 if failed else 0x12345678)
                self.assertEqual(c.dword(start.RENDER+delta), 0 if failed else 0x12345678)

    def test_authenticated_layout_composes_all_constructor_edits(self):
        if not ORIGINAL:
            self.skipTest("optional original and authenticated parent")
        plan = xl_layout.prepare(Path(ORIGINAL).read_bytes(), Path(PARENT).read_bytes())
        xl_pairs.install(plan)
        start.install(plan)
        xl_flow.install(plan)
        image = plan.build()
        for delta in DELTAS:
            c = Constructor(plan, delta, image)
            c.write(c.sym["xl_mode"], word(1))
            self.assertEqual(c.create(21, players(0b10101, 0b10000)), 1)

    def test_genuine_native_objects_and_fog_at_both_image_bases(self):
        if not ORIGINAL:
            self.skipTest("optional original and authenticated parent")
        plan = xl_layout.prepare(Path(ORIGINAL).read_bytes(), Path(PARENT).read_bytes())
        plan.data("xl_seed", bytes(4))
        start.install(plan)
        image = plan.build()
        for delta in DELTAS:
            for map_id, mask, humans in ((20, 31, 1), (21, 0b11010, 0b01010), (20, 0b10001, 0b10001)):
                with self.subTest(delta=delta, map_id=map_id, mask=mask):
                    c = Constructor(plan, delta, image, genuine=True)
                    c.write(c.sym["xl_mode"], word(1))
                    c.call(0x413B10, preserve=False)  # real terrain-cost classification
                    c.call(0x420770, preserve=False)  # real counter-frequency initialization
                    choices = players(mask, humans)
                    self.assertEqual(c.create(map_id, choices), 1)
                    expected = maps.generate_world(map_id, choices)
                    planes = replace(expected.to_world_buffers(),
                                     terrain=n.transpose_cells(c.read(GAME+n.TERRAIN, 560000), 14),
                                     occupancy=n.transpose_cells(c.read(GAME+n.OCCUPANCY, 80000), 2),
                                     visibility=live_slots._transpose_visibility(c.read(GAME+n.FOG, 25000)))
                    native = c.read(GAME, n.FIXED_BYTES)
                    active, original, armies, castles = persistence._native_records(native, planes, participant_mask=mask)
                    self.assertEqual(set(active), {p.id for p in choices if p.active})
                    self.assertEqual(set(original), set(active))
                    self.assertEqual(armies, {a.id: a.owner for a in expected.armies})
                    self.assertEqual(castles, {b.id: b.owner for b in expected.buildings})
                    self.assertEqual(planes.terrain, expected.to_world_buffers().terrain)
                    self.assertEqual(planes.occupancy, expected.to_world_buffers().occupancy)
                    for b in expected.buildings:
                        at = n.BUILDING_BASE+b.id*n.BUILDING_STRIDE
                        self.assertEqual(struct.unpack_from("<I", native, at+438)[0], b.gold)
                        self.assertEqual(struct.unpack_from("<H", native, at+430)[0] & 4095, b.peasants)
                        self.assertEqual(struct.unpack_from("<H", native, at+16)[0], 0)
                        self.assertEqual(tuple(struct.unpack_from("<h", native, at+18+31*i)[0] for i in range(12)),
                                         b.garrison+(-1,)*10)
                    for address, count in ((0x44B0F5, 1), (0x44AD60, 5), (0x40F510, 17*mask.bit_count()),
                                           (0x422BE0, 12*mask.bit_count()), (0x41D030, mask.bit_count()),
                                           (0x41E730, mask.bit_count()), (0x44C2A0, 1)):
                        self.assertEqual(c.native_calls[address], count)
                    self.assertGreater(c.native_calls[0x40EDE0], 100)
                    self.assertEqual(c.calls[-1], 0x451EC0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--original")
    parser.add_argument("--parent")
    opts, rest = parser.parse_known_args()
    ORIGINAL, PARENT = opts.original, opts.parent
    if bool(ORIGINAL) != bool(PARENT):
        parser.error("--original and --parent must both be supplied")
    unittest.main(argv=[sys.argv[0], *rest])
