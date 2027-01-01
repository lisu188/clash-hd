"""Construct either fixed XL map through native object and rules routines.

EAX selects 20/21; EDX points to the five native lobby records. The callable
preserves other registers and returns Boolean EAX. Layout and resource lifetime
belong to xl_flow. No standalone entry point or stable recipe is changed.
"""
from __future__ import annotations

import struct

from . import generator as g, native_start as n, xl_generator as maps
from .xl_files import function

REQUIRED = ("xl_mode", "xl_seed")
SITES = {0x40D6D0: "56575583ec0c", 0x40D3BF: "ba04000000"}
MINIMAP, RENDER = 0x52334C, 0x511230


def _set(a, address, value):
    a.ptr("c705", address)
    a.u32(value)


def _eq(a, opcode, offset, value, *, byte=False, short=False):
    a.imm(opcode, offset)
    if byte:
        a.emit(f"{value:02x}")
    elif short:
        a.emit(struct.pack("<H", value & 65535).hex())
    else:
        a.u32(value)
    a.branch("0f85", "fail")


def _lobby(a, s):
    """Freeze and validate setup choices before touching a world or resource."""
    a.emit("60 fc 85d2")
    a.branch("0f84", "fail")
    a.emit("89d6")
    a.ptr("bf", s["xl_lobby"])
    a.copy(5 * n.PLAYER_STRIDE)
    a.ptr("be", s["xl_lobby"])
    # EBP active count, EBX membership, EDI humans, EDX next AI religion.
    a.emit("31ed 31db 31ff ba01000000")
    for seat in range(5):
        for field, maximum in ((0, 1), (27, 1), (31, 2), (39, 1)):
            a.emit("837e" + f"{field:02x}{maximum:02x}")
            a.branch("0f87", "fail")
        a.emit("807e0400")
        a.branch("0f84", "fail")
        a.emit("b90b000000 8d4604")
        a.label(f"name{seat}")
        a.emit("803800")
        a.branch("0f84", f"named{seat}")
        a.emit("803820")
        a.branch("0f82", "fail")
        a.emit("80387f")
        a.branch("0f84", "fail")
        a.emit("40 49")
        a.branch("0f85", f"name{seat}")
        a.branch("e9", "fail")
        a.label(f"named{seat}")
        a.emit("833e00")
        a.branch("0f84", f"closed{seat}")
        a.emit("45")
        a.imm("81cb", 1 << seat)
        a.emit("837e1b01")
        a.branch("0f85", f"computer{seat}")
        a.emit("47")
        a.branch("e9", f"closed{seat}")
        a.label(f"computer{seat}")
        a.emit("895627 83f201")
        a.label(f"closed{seat}")
        a.imm("81c6", n.PLAYER_STRIDE)
    a.emit("83fd02")
    a.branch("0f82", "fail")
    a.emit("85ff")
    a.branch("0f84", "fail")
    a.ptr("891d", s["xl_participants"])
    a.result()


def _slot(a, s, extra=0):
    a.ptr("a1", s["xl_army_slot"])
    if extra:
        a.imm("05", extra)


def _unit(a, s, kind, seat, x, y, extra=0):
    a.imm("68", y)
    a.imm("b8", kind)
    a.imm("ba", seat)
    a.imm("b9", x)
    a.emit("31db")
    a.checked(0x40F510)
    _slot(a, s, extra)
    a.imm("663985", n.OCCUPANCY + 2 * (200 * x + y))
    a.branch("0f85", "fail")


def _group(a, s, units, seat, x, y, dx):
    _unit(a, s, units[0], seat, x, y)
    for kind in units[1:]:
        _unit(a, s, kind, seat, x + dx, y, 1)
        _slot(a, s)
        a.emit("89c2 40 31db")
        a.checked(0x422BE0)


def _units(a, units, seat, offset, count):
    for index in range(count):
        _eq(a, "66 81be", offset + 31 * index,
            units[index] if index < len(units) else -1, short=True)
        if index < len(units):
            _eq(a, "80be", offset + 31 * index + 2, seat, byte=True)


def _expected(a, s, x, y):
    a.ptr("66a3", s["xl_expected"] + 2 * (200 * x + y))


def _objects(a, s, seat):
    y, x = maps.STARTS[seat]
    _group(a, s, (17, 0), seat, x, y, 1)
    a.emit("6a01")
    a.ptr("68", 0x4FAC53)
    _slot(a, s)
    a.emit("89c3")
    a.imm("b8", x)
    a.imm("ba", y)
    a.emit("b902000000")
    a.checked(0x41D030)
    a.ptr("a1", s["xl_castle_slot"])
    a.imm("69f0", n.BUILDING_STRIDE)
    a.imm("8db42e", n.BUILDING_BASE)
    _eq(a, "81be", 0, x | y << 8 | seat << 16 | seat << 24)
    _eq(a, "80be", 4, 2, byte=True)
    _units(a, (17, 0), seat, 18, 12)
    a.emit("66c746100000")
    a.imm("c786", 438)
    a.u32(250)
    a.imm("66 81a6", 430)
    a.emit("00f0")
    a.imm("66 818e", 430)
    a.emit("6400 89f0")
    a.transfer(0x41E730)
    a.emit("89f0")
    a.transfer(0x41D930)
    a.ptr("a1", s["xl_castle_slot"])
    a.emit("0d00800000")
    for dx in (0, 1):
        for dy in (0, 1):
            _expected(a, s, x+dx, y+dy)
    for index, (dy, dx, units) in enumerate(g._FIELD_PACKAGE):
        _group(a, s, units, seat, x+dx, y+dy, -1 if index == 3 else 1)
        _slot(a, s)
        _expected(a, s, x+dx, y+dy)
        a.imm("69f0", n.ARMY_STRIDE)
        a.imm("8db42e", n.ARMY_BASE)
        _eq(a, "81be", 0, (x+dx) | (y+dy) << 16)
        _eq(a, "80be", 4, seat, byte=True)
        _units(a, units, seat, 6, 10)
        a.ptr("ff05", s["xl_army_slot"])
    a.ptr("ff05", s["xl_castle_slot"])


def _fog(a, s):
    """Compare every translated bit; closed players must have empty planes."""
    a.emit("60 fc")
    _set(a, s["xl_fog_seen"], 0)
    for seat, (y, x) in enumerate(maps.STARTS):
        a.imm("8db5", n.FOG + seat * 5000)
        a.imm("83bd", n.PLAYER_BASE + seat*n.PLAYER_STRIDE)
        a.emit("00")
        a.branch("0f85", f"active{seat}")
        a.emit("89f7 31c0 b9e2040000 f3af")
        a.branch("0f85", "fail")
        a.branch("e9", f"next{seat}")
        a.label(f"active{seat}")
        a.imm("b8", 200*x+y)
        a.emit("0fa306")
        a.branch("0f83", "fail")
        a.ptr("bf", s["xl_fog_work"])
        a.emit("31c0 b9e2040000 f3ab")
        a.ptr("bf", s["xl_fog_work"])
        a.imm("bb", 200*x)
        a.emit("31c9")
        a.label(f"x{seat}")
        a.imm("ba", y)
        a.emit("bdc8000000")
        a.label(f"y{seat}")
        a.emit("8d0413 0fa306")
        a.branch("0f83", f"dark{seat}")
        a.emit("0fab0f")
        a.label(f"dark{seat}")
        a.emit("42 81fac8000000")
        a.branch("0f82", f"nowrapy{seat}")
        a.emit("31d2")
        a.label(f"nowrapy{seat}")
        a.emit("41 4d")
        a.branch("0f85", f"y{seat}")
        a.emit("81c3c8000000 81fb409c0000")
        a.branch("0f82", f"nowrapx{seat}")
        a.emit("31db")
        a.label(f"nowrapx{seat}")
        a.emit("81f9409c0000")
        a.branch("0f82", f"x{seat}")
        a.ptr("be", s["xl_fog_work"])
        a.ptr("bf", s["xl_fog_reference"])
        a.ptr("833d", s["xl_fog_seen"])
        a.emit("00")
        a.branch("0f85", f"compare{seat}")
        a.copy(5000)
        _set(a, s["xl_fog_seen"], 1)
        a.branch("e9", f"reload{seat}")
        a.label(f"compare{seat}")
        a.emit("b9e2040000 f3a7")
        a.branch("0f85", "fail")
        a.label(f"reload{seat}")
        a.ptr("8b2d", n.GAME_DATA)
        a.label(f"next{seat}")
    a.result()


def _create(a, s):
    a.emit("60 fc 83f814")
    a.branch("0f82", "fail")
    a.emit("83f815")
    a.branch("0f87", "fail")
    a.ptr("833d", s["xl_mode"])
    a.emit("01")
    a.branch("0f85", "fail")
    a.ptr("8b2d", n.GAME_DATA)
    a.emit("85ed")
    a.branch("0f84", "fail")
    a.ptr("a3", s["xl_start_map"])
    a.checked(s["xl_validate_lobby"])
    _set(a, s["xl_seeding"], 1)
    _set(a, s["xl_army_slot"], 0)
    _set(a, s["xl_castle_slot"], 0)
    a.emit("89e8 31d2")
    a.imm("bb", n.GAME_BYTES)
    a.transfer(n.MEMSET)
    a.ptr("833d", s["xl_start_map"])
    a.emit("14")
    a.branch("0f85", "second")
    a.ptr("be", s["xl_terrain_20"])
    _set(a, s["xl_seed"], maps.CATALOG[0].seed)
    a.branch("e9", "terrain")
    a.label("second")
    a.ptr("be", s["xl_terrain_21"])
    _set(a, s["xl_seed"], maps.CATALOG[1].seed)
    a.label("terrain")
    a.imm("8dbd", n.TERRAIN)
    a.copy(560000)
    a.transfer(0x451E20)
    for field in (140000, 140004):
        a.imm("c785", field)
        a.u32(200)
    a.branch("e8", "tail")
    for field in (0x23ECF, 0x23ED3):
        a.imm("83bd", field)
        a.emit("01 760a")
        a.imm("c785", field)
        a.u32(0)
    a.ptr("a1", s["xl_participants"])
    a.imm("8985", n.ROUTES+n.ROUTE_BYTES-8)
    a.imm("c785", n.TAG_OFFSET)
    a.emit(b"W2X1".hex())
    a.ptr("bf", s["xl_expected"])
    a.emit("83c8ff b9204e0000 f3ab")
    for seat in range(5):
        base = n.PLAYER_BASE+seat*n.PLAYER_STRIDE
        a.imm("8d85", base)
        a.transfer(0x44AD60)
        a.ptr("be", s["xl_lobby"]+seat*n.PLAYER_STRIDE)
        a.imm("8dbd", base)
        a.copy(15)  # active and terminated native name only
        for field in (27, 31, 39):
            a.ptr("a1", s["xl_lobby"]+seat*n.PLAYER_STRIDE+field)
            a.imm("8985", base+field)
        a.imm("8b85", base+27)
        a.imm("2385", base)
        a.imm("8985", base+23)
    a.transfer(0x40D330)
    a.ptr("833d", MINIMAP)
    a.emit("00")
    a.branch("0f84", "fail")
    for seat in range(5):
        a.imm("83bd", n.PLAYER_BASE+seat*n.PLAYER_STRIDE)
        a.emit("00")
        a.branch("0f84", f"skip{seat}")
        _objects(a, s, seat)
        a.label(f"skip{seat}")
    a.ptr("be", s["xl_expected"])
    a.imm("8dbd", n.OCCUPANCY)
    a.emit("b9204e0000 f3a7")
    a.branch("0f85", "fail")
    a.checked(s["xl_check_start_fog"])
    a.transfer(0x451EC0)
    a.transfer(0x44C2A0)
    for seat, (y, x) in enumerate(maps.STARTS):
        base = n.PLAYER_BASE+seat*n.PLAYER_STRIDE
        a.imm("83bd", base)
        a.emit("00")
        a.branch("0f84", f"camera{seat}")
        _eq(a, "81bd", base+15, x-14)
        _eq(a, "81bd", base+19, y-8)
        a.label(f"camera{seat}")
    a.emit("61 b801000000")
    a.branch("e9", "finish")
    a.label("fail")
    a.emit("61 31c0")
    a.label("finish")
    _set(a, s["xl_seeding"], 0)
    a.emit("c3")
    a.label("tail")
    a.emit("53 51 52 56 57 55 83ec78")
    a.transfer(0x44B0F5, "e9")


def _minimap(a, s):
    # A null allocation otherwise reaches the virtual draw call at 40D3F7.
    a.emit("9c")
    a.ptr("833d", s["xl_mode"])
    a.emit("01")
    a.branch("0f85", "normal")
    a.emit("85c0")
    a.branch("0f85", "normal")
    a.ptr("a3", MINIMAP)
    a.ptr("a3", RENDER)
    a.emit("9d")
    a.transfer(0x40D40F, "e9")
    a.label("normal")
    a.emit("9d ba04000000")
    a.transfer(0x40D3C4, "e9")


def install(plan):
    s = plan.symbols
    if any(type(s.get(name)) is not int or not 0 < s[name] < 2**32 for name in REQUIRED):
        raise ValueError("XL start requires layout and save seed dependencies")
    for va, old in SITES.items():
        if plan.read(va, len(bytes.fromhex(old))) != bytes.fromhex(old):
            raise ValueError(f"unsupported XL constructor bytes at {va:08X}")
    for name in ("start_map", "seeding", "army_slot", "castle_slot", "participants", "fog_seen"):
        plan.data("xl_"+name, bytes(4))
    for name, size in (("lobby", 5*n.PLAYER_STRIDE), ("expected", 80000),
                       ("fog_work", 5000), ("fog_reference", 5000)):
        plan.scratch("xl_"+name, size)
    for item in maps.CATALOG:
        terrain = maps.generate_layout(item.map_id).to_world_buffers().terrain
        plan.data(f"xl_terrain_{item.map_id}", n.transpose_cells(terrain, 14))
    function(plan, "validate_lobby", lambda a: _lobby(a, s))
    function(plan, "check_start_fog", lambda a: _fog(a, s))
    function(plan, "create_game", lambda a: _create(a, s))
    n._hook(plan, 0x40D6D0, SITES[0x40D6D0], lambda a: n._dirty_minimap(a, s["xl_seeding"]),
            "Defer dirty minimap presentation during XL native construction")
    n._hook(plan, 0x40D3BF, SITES[0x40D3BF], lambda a: _minimap(a, s),
            "Return from an XL minimap allocation failure before dereferencing its surface")
    return s
