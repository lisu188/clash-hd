"""Offline CPU checks for the optional 1080p fixes. Requires Unicorn 2.1.4.
All Win32 file operations, dialog rendering and input are simulated in RAM.
"""

import argparse
import heapq
import random
import struct
import sys
from pathlib import Path

import unicorn as uc
from unicorn.x86_const import (
    UC_X86_REG_EAX as AX, UC_X86_REG_EBX as BX, UC_X86_REG_ECX as CX,
    UC_X86_REG_EDX as DX, UC_X86_REG_EDI as DI, UC_X86_REG_ESP as SP,
    UC_X86_REG_EBP as BP,
    UC_X86_REG_EIP as IP, UC_X86_REG_GDTR, UC_X86_REG_DS,
    UC_X86_REG_ES, UC_X86_REG_SS, UC_X86_REG_CS,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import retail_shortcuts as fixes

# The parent maps two 1080p backdrops through 0xA44000. Keep every
# simulated game object, Win32 stub and the stack outside the image.
SCRATCH = 0x1000000
GAME, STACK, END = SCRATCH + 0x100000, SCRATCH + 0xff000, SCRATCH + 0xffff0
BATTLE = SCRATCH + 0x200000
UNIT, CASTLE = GAME + 147174, GAME + 509674


class Fixture:
    def __init__(self, src):
        self.m = m = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        view = fixes.pe.inspect_pe(src)
        assert view.image_base + view.image_size <= SCRATCH
        m.mem_map(view.image_base, view.image_size)
        m.mem_map(SCRATCH, 0x300000)
        for section in view.sections:
            if section.raw_offset and section.raw_size:  # Watcom BSS has a size but no file offset
                raw = section.raw_offset
                m.mem_write(view.image_base + section.rva, src[raw:raw + section.raw_size])
        # The Watcom string routines reload segment registers.
        m.mem_write(SCRATCH + 0x30000, struct.pack('<QQQ', 0, 0xcf9b000000ffff, 0xcf93000000ffff))
        m.reg_write(UC_X86_REG_GDTR, (0, SCRATCH + 0x30000, 23, 0))
        for reg in (UC_X86_REG_DS, UC_X86_REG_SS, UC_X86_REG_ES):
            m.reg_write(reg, 16)
        m.reg_write(UC_X86_REG_CS, 8)
        self.put(0x5202e4, GAME)

    def put(self, addr, value, n=4):
        self.m.mem_write(addr, (value % (1 << (8*n))).to_bytes(n, 'little'))

    def get(self, addr, n=4):
        return int.from_bytes(self.m.mem_read(addr, n), 'little')

    def string(self, addr):
        return bytes(self.m.mem_read(addr, 256)).split(b'\0', 1)[0].decode('latin1')

    def hook(self, addr, func):
        self.m.hook_add(uc.UC_HOOK_CODE, func, begin=addr, end=addr)

    def stub(self, addr, fn=None):
        # Simulate the callee returning. Preserve EAX for void functions.
        def callback(m, address, size, data):
            sp = m.reg_read(SP)
            if fn:
                val = fn()
                if val is not None:
                    m.reg_write(AX, val & 0xffffffff)
            m.reg_write(SP, sp+4)
            m.reg_write(IP, self.get(sp))
        self.hook(addr, callback)

    def run(self, start, stop=END, *, ax=0, dx=0, bx=0, cx=0, di=0, arg=0):
        m = self.m
        self.put(STACK, END)
        self.put(STACK+4, arg)
        for reg, val in [(SP, STACK), (AX, ax), (DX, dx), (BX, bx), (CX, cx), (DI, di)]:
            m.reg_write(reg, val)
        try:
            m.emu_start(start, stop, count=30000000)
        except uc.UcError as ex:
            raise RuntimeError(f'{start:#x} failed at {m.reg_read(IP):#x}') from ex
        if m.reg_read(IP) != stop:
            raise RuntimeError(f'{start:#x} stopped at {m.reg_read(IP):#x}, expected {stop:#x}')
        return m.reg_read(AX)


def fatigue(f):
    # One Peasant, full health, morale 10. Execute the gift dispatcher and
    # original fatigue and morale code. Skip rule synchronization and redraw.
    f.stub(0x455070)
    assert f.get(0x515ea0) == 14 and 'Book of Plagues' in f.string(f.get(0x515ea0+16))
    f.put(UNIT+37, -1, 2)
    print('Book of Plagues, all 101 starting fatigue values')
    for start in range(101):
        f.m.mem_write(UNIT+15, bytes([100, start, 10]))
        f.run(0x440250, 0x4405b3, ax=14, dx=UNIT)
        end, morale = f.m.mem_read(UNIT+16, 2)
        assert end == min(100, start+50)
        assert morale == 9
        if start in (77, 78, 90, 100):
            print(' ', start, '->', end, 'morale', morale)


def economy(f):
    f.put(GAME+140051, 1)
    f.stub(0x4207b0, lambda: 102)

    def init(pop, sat, delta=0):
        f.m.mem_write(CASTLE, bytes(467))
        f.put(0x525578, 0)
        f.put(CASTLE+4, 2, 1)
        f.put(CASTLE+430, pop, 2)
        f.put(CASTLE+432, delta & 4095, 2)
        f.put(CASTLE+434, sat, 1)
        f.put(CASTLE+436, 5, 1)
        f.put(CASTLE+444, 1, 1)

    def state():
        return (f.get(CASTLE+430, 2) & 4095, f.get(CASTLE+432, 2) & 4095,
                f.get(CASTLE+434, 1), f.get(CASTLE+442, 2))

    def update(stop=0x41ec2c):
        # The tax-only control stops at an earlier instruction in the same block.
        f.m.ctl_flush_tb()
        f.run(0x41eb10, stop)
        return state()

    print('Castle economy as (population, change, satisfaction, income)')
    for growth, result in [(83, 100), (84, 100), (213, 100)]:
        init(924, 100, growth)
        f.run(0x43eed0, 0x43ef28, ax=CASTLE)
        assert state()[2] == result
    init(840, 100)
    first, second = update(), update()
    print(' ', first, '->', second)
    assert (first, second) == ((924, 84, 100, 10), (1016, 92, 100, 11))
    income = update(0x41ec1e)[3]
    f.put(CASTLE+434, 0, 1)
    control = update(0x41ec1e)[3]
    print('  next tax', income, 'with zero satisfaction', control)
    assert (income, control) == (12, 6)
    init(100, 50)
    for i in range(1, 45):
        row = update()
        if i >= 42:
            print('  growth cycle', i, row)
        if i == 43:
            assert row[:3] == (851, 84, 100)
    assert row[:3] == (927, 76, 100)


def garrison(f):
    # No exits on the synthetic map. -1 means the exit check was reached,
    # 0 means no candidate. The presence query needs no map or stubs.
    f.put(CASTLE+4, 2, 1)
    found = []
    for slot in range(12):
        for j in range(12):
            f.put(CASTLE+18+31*j, 17 if j == slot else 1, 2)
            f.put(CASTLE+27+31*j, 100 if j == slot else 80, 1)
        assert f.run(0x43eb50, ax=CASTLE) == 12
        present = f.run(0x455f20, dx=17)
        by_type = f.run(0x455bd0, dx=17)
        by_health = f.run(0x4558d0, dx=17)
        found.append(present)
        assert present == 1
        assert by_type == by_health == 0xffffffff
    print('AI presence query for one matching unit in slots 1 through 12', found)


def siege(f):
    def wall(tier, hp):
        f.m.mem_write(CASTLE+421, bytes([tier, *hp]))
        return f.run(0x41c410, ax=CASTLE)

    def score(types, power):
        for j, kind in enumerate(types):
            p = UNIT+6+j*31
            f.put(p, kind, 2)
            f.m.mem_write(p+9, bytes([100, 0, 10, 0]))
        v = f.run(0x41c100, ax=UNIT+6, dx=len(types), bx=power)
        return v if v < 2**31 else v - 2**32

    for tier, scale in enumerate((427, 341, 256)):
        for j in range(7):
            for value in range(101):
                hp = [100]*7
                hp[j] = value
                assert wall(tier, hp) == ((value+100)//2)*scale//256
    one = wall(2, [20]+[100]*6)
    two = wall(2, [20]*2+[100]*5)
    print('Siege wall scores, one and two damaged sections', one, two, '(2121 single-section cases)')
    assert (one, two) == (60, 20)
    assert (score([1], one), score([1], two)) == (14, 21)
    full = wall(0, [100]*7)
    results = [score([10]+[18]*i, full) for i in range(3)]
    print('  full wall', full, 'Crossbower plus 0, 1 or 2 Worms', results)
    assert full == 166 and results == [23, 23, 23] and score([18, 10], full) == 23


def particles(f):
    # Begin where Y has already passed its upper-bound check. A high roll
    # takes the correction branch. A random step of zero leaves Y untouched.
    def roll():
        assert (f.m.reg_read(AX), f.m.reg_read(DX)) in [(0, 10), (0xffffffff, 1)]
        return 10 if f.m.reg_read(DX) == 10 else 0
    f.stub(0x415df0, roll)
    results = []
    for x, y in [(0, -20), (-20, 0), (-20, -20), (0, 0)]:
        f.m.reg_write(BP, 0xffffffff)
        f.m.mem_write(0x5269b8, struct.pack('bb', x, y))
        f.run(0x4165ce, 0x4164d1, bx=10)
        results.append(struct.unpack('b', f.m.mem_read(0x5269b9, 1))[0])
    print('Vertical correction for (0,-20), (-20,0), (-20,-20), (0,0)', results)
    assert results == [-19, 0, -19, 0]


def routes(f):
    # Keep terrain initialization, cost lookup, relaxation, backtracking and
    # the final waypoint transformation. Replace allocation and UI pumping.
    blocks = iter(range(SCRATCH + 0x40000, SCRATCH + 0xf0000, 0x11000))
    small = iter(range(SCRATCH + 0x10000, SCRATCH + 0x20000, 0x200))

    def allocate():
        return next(blocks) if f.m.reg_read(AX) > 404 else next(small)

    for addr in [0x473ff0, 0x461c00]:
        f.stub(addr, allocate)
    for addr in [0x4740dd, 0x461c70, 0x4605d0, 0x40ae80]:
        f.stub(addr)
    f.run(0x413b10)
    f.put(GAME+140000, 7)
    f.put(GAME+140004, 5)
    f.m.mem_write(GAME+556374, b'\xff'*20000)
    f.put(UNIT+6, 0, 2)
    f.put(UNIT+15, 100, 1)
    f.put(UNIT+37, -1, 2)
    for x in range(7):
        for y in range(5):
            tile = GAME + x*1400 + y*14
            f.put(tile, 20 if y == 2 and 2 <= x <= 4 else 0, 2)
            f.put(tile+2, -1, 2)
            f.put(tile+4, -1, 2)

    def leg(x, y, tx, ty):
        f.put(UNIT, x, 2)
        f.put(UNIT+2, y, 2)
        occ = GAME+556374+200*x+2*y
        f.put(occ, 0, 2)
        p = f.run(0x4147a0, ax=0, dx=x, bx=y, cx=tx, arg=ty)
        assert f.get(occ, 2) == 0
        f.put(occ, -1, 2)
        assert p and 0 < f.get(p) <= 100
        points = [struct.unpack('<BBH', f.m.mem_read(p+4*i, 4))
                  for i in range(f.get(p), 0, -1)]
        assert points[-1][:2] == (tx, ty)
        print('  path from', (x, y), 'to', (tx, ty), 'as (x, y, cumulative cost)', points)
        return points[-1][2]

    print('Route choice on a 7 by 5 map')
    direct = leg(1, 2, 5, 2)
    via = leg(1, 2, 3, 1) + leg(3, 1, 5, 2)
    allowance = f.run(0x40fdb0, ax=UNIT+6)
    print('  single order', direct, 'two orders', via, 'Peasant allowance', allowance)
    assert (direct, via, allowance) == (18, 18, 24)


def temple(f):
    # Keep the actual range generator. A zero clock and chosen initial state
    # make its dividend exactly the requested integer for each separate draw.
    f.stub(0x4207b0, lambda: 0)
    print('Temple outcomes by table, counting each possible draw once')
    for base in (0x515d50, 0x515ee8, 0x516050, 0x5161b8):
        weights = []
        p = base
        while f.get(p) != 0xffffffff:
            weights.append(f.get(p+4))
            p += 24
        assert set(weights) == {10}
        counts = [0]*len(weights)
        for draw in range(sum(weights)):
            f.put(0x525578, draw ^ 0x34523471)
            chosen = f.run(0x4401a0, ax=base)
            assert f.get(0x525578) == draw
            assert base <= chosen < p and (chosen-base) % 24 == 0
            counts[(chosen-base)//24] += 1
        print(' ', hex(base), counts)
        assert counts == weights


def _step(cost, dx, dy):
    # Movement is charged on entry. Diagonals round down on each step.
    return cost * 23 // 16 if dx and dy else cost


def _dijkstra(costs, start, goal):
    best = {start: 0}
    queue = [(0, start)]
    while queue:
        total, here = heapq.heappop(queue)
        if total != best[here]:
            continue
        if here == goal:
            return total
        x, y = here
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                nxt = x + dx, y + dy
                if nxt == here or nxt not in costs:
                    continue
                candidate = total + _step(costs[nxt], dx, dy)
                if nxt not in best or candidate < best[nxt]:
                    best[nxt] = candidate
                    heapq.heappush(queue, (candidate, nxt))
    return None


def _cases():
    # The first route is cheaper outside the start-to-end rectangle.
    yield [".......", ".......", "..+++..", ".......", "......."], (1, 2), (5, 2)
    yield ["..+..", "..#..", "+.##."], (4, 2), (0, 0)
    yield ["..#..", "..#..", "....."], (0, 0), (4, 0)
    yield ["..#..", "..#..", "..#.."], (0, 1), (4, 1)
    yield ["..", ".#"], (0, 0), (1, 1)
    yield ["...", ".+.", "..."], (1, 1), (1, 1)
    yield [".+..+"], (4, 0), (0, 0)
    yield [".", "+", ".", "."], (0, 0), (0, 3)
    yield [".#."]*30 + ["..."], (0, 0), (2, 0)
    yield ["."*100], (99, 0), (3, 0)
    rng = random.Random(0x4147A0)
    for _ in range(48):
        w, h = rng.randint(2, 9), rng.randint(2, 9)
        rows = [rng.choices(".+#", weights=(5, 3, 2), k=w) for _ in range(h)]
        a, b = rng.sample(range(w * h), 2)
        for i in (a, b):
            rows[i // w][i % w] = rng.choice(".+")
        yield ["".join(row) for row in rows], (a % w, a // w), (b % w, b // w)


def route_matrix(f):
    game = f.get(0x5202E4)
    unit, occ = game + 147174, game + 556374
    # Each call gets its own arena. Even the largest native cost buffer
    # (256 bytes per column) fits in a single 64 KiB block.
    for addr in (0x473FF0, 0x461C00):
        f.stub(addr, lambda: next(blocks))
    for addr in (0x4740DD, 0x461C70, 0x4605D0, 0x40AE80):
        f.stub(addr)
    f.run(0x413B10)
    f.put(unit + 6, 0, 2)
    f.put(unit + 15, 100, 1)
    f.put(unit + 37, -1, 2)

    for case, (rows, start, goal) in enumerate(_cases(), 1):
        context = case, rows, start, goal
        blocks = iter(range(SCRATCH + 0x200000, SCRATCH + 0x280000, 0x10000))
        f.put(game + 140000, len(rows[0]))
        f.put(game + 140004, len(rows))
        costs = {}
        occupancy = bytearray(b"\xff" * 20000)
        for y, row in enumerate(rows):
            for x, tile in enumerate(row):
                cell = 100 * x + y
                terrain = 20 if tile == "+" else 0
                f.m.mem_write(game + 14 * cell, struct.pack("<Hhh", terrain, -1, -1))
                if tile == "#":
                    struct.pack_into("<H", occupancy, 2 * cell, 0x8000)
                else:
                    costs[x, y] = 7 if tile == "+" else 4
        x, y = start
        f.put(unit, x, 2)
        f.put(unit + 2, y, 2)
        struct.pack_into("<H", occupancy, 200 * x + 2 * y, 0)
        f.m.mem_write(occ, bytes(occupancy))
        expected = _dijkstra(costs, start, goal)
        p = f.run(0x4147A0, ax=0, dx=x, bx=y, cx=goal[0], arg=goal[1])
        assert f.m.mem_read(occ, len(occupancy)) == occupancy, context
        if expected is None or start == goal:  # no movement order for the source tile
            assert p == 0, context
            continue
        assert p and 0 < f.get(p) <= 97, context
        total = 0
        for i in range(f.get(p), 0, -1):
            u, v, recorded = struct.unpack("<BBH", f.m.mem_read(p + 4 * i, 4))
            dx, dy = u - x, v - y
            assert max(abs(dx), abs(dy)) == 1 and (u, v) in costs, (context, i, u, v)
            total += _step(costs[u, v], dx, dy)
            assert recorded == total, (context, i, recorded, total)
            x, y = u, v
        assert (x, y) == goal and total == expected, (context, (x, y), total, expected)
    print(f"Verified {case} native routes against Dijkstra.")

    # Road diagonals can expand into two steps after native backtracking.
    # If expansion overflows, the original 94-step path must remain usable.
    f.put(game + 140000, 95)
    f.put(game + 140004, 6)
    f.put(unit, 0)
    occupancy = b"\0\0" + b"\xff" * 19998
    f.m.mem_write(occ, occupancy)
    for terrain, expected in ((0, 375), (20, 654)):
        blocks = iter(range(SCRATCH + 0x200000, SCRATCH + 0x280000, 0x10000))
        for x in range(95):
            d = min(x, 94-x, 5)
            for y in range(6):
                if terrain == 0:
                    road = y == d or ((x < 5 or x > 89) and y == d+1)
                else:  # U-shaped road exceeds capacity even before expansion.
                    road = x in (0, 94) or y == 5
                tile = game + (100*x+y)*14
                f.m.mem_write(tile, struct.pack("<Hhh", terrain, -1, 0 if road else -1))
        p = f.run(0x4147A0, cx=94)
        assert p and f.get(p) == 94 and f.get(p+6, 2) == expected
        assert f.m.mem_read(occ, len(occupancy)) == occupancy
    print("Verified both native capacity fallbacks.")


def saves(f):
    m, run, put, get, string = f.m, f.run, f.put, f.get, f.string
    slot, mode, cursor, title = 0x543d18, 0x543d1c, 0x543d24, 0x543d28
    device, done = 0x544cd8, 0x543d14
    put(0x5202e4, SCRATCH + 0x200000)
    messages, writes, opened, played = [], [], [], []
    files, handles, folders = {}, {}, set()
    fault, last, now = '', 0, 1000
    dat, fac = r'save\1.dat', r'save\1.fac'
    folder = r'save\1.tmp'
    previous = {dat: 'previous DAT', fac: 'previous FAC'}

    def native(iat, args, action):
        addr = SCRATCH + 0x2b0000 + (iat - 0x4ea000)
        put(iat, addr)
        def wrapper(cpu, pc, size, data):
            sp = cpu.reg_read(SP)
            result = action(*(get(sp + 4*i + 4) for i in range(args)))
            cpu.reg_write(AX, result & 0xffffffff)
            cpu.reg_write(CX, 0xcccccccc)
            cpu.reg_write(DX, 0xdddddddd)
            cpu.reg_write(SP, sp+4+args*4)
            cpu.reg_write(IP, get(sp))
        f.hook(addr, wrapper)

    def exists(ptr):
        nonlocal last
        last = 2
        if string(ptr) not in files:
            return -1
        return 1 if fault == 'readonly' else 32

    def mkdir(ptr, attr):
        if string(ptr) in folders or fault == 'mkdir':
            return 0
        folders.add(string(ptr))
        return 1

    def rmdir(ptr):
        name = string(ptr)
        if any(s.startswith(name+'\\') for s in files):
            return 0
        folders.remove(name)
        return 1

    def move(src, dst):
        nonlocal last
        old, new = string(src), string(dst)
        if old not in files:
            last = 2
            return 0
        last = 5
        if new in files or (fault == 'backup' and old == fac):
            return 0
        if old.endswith('new.dat') and fault == 'install_dat':
            return 0
        if old.endswith('new.fac') and fault in ('install_fac', 'restore'):
            return 0
        if old.endswith('old.dat') and fault == 'restore':
            return 0
        files[new] = files.pop(old)
        return 1

    native(0x4ea418, 4, lambda _, msg, cap, flags: messages.append(string(msg)) or 1)
    native(0x4ea478, 2, mkdir)
    native(0x4ea490, 1, lambda p: int(files.pop(string(p), None) is not None))
    native(0x4ea500, 1, exists)
    native(0x4ea50c, 0, lambda: last)
    native(0x4ea564, 2, move)
    native(0x4ea588, 1, rmdir)

    def fmt():
        sp = m.reg_read(SP)
        target, template, i = (get(sp+offset) for offset in (4,8,12))
        name = (string(template) % i).encode('ascii')
        m.mem_write(target, name+b'\0')
        return len(name)

    def start():
        name, op = string(m.reg_read(AX)), string(m.reg_read(DX))
        opened.append((name, op))
        if (op.startswith('r') and name not in files) or fault == 'open_'+name[-3:]:
            return 0
        if op.startswith('w'):
            files[name] = 'new '+name[-3:].upper()
        handle = SCRATCH + 0x2a0000 if name.endswith('.dat') else SCRATCH + 0x2a0100
        assert handle not in handles
        handles[handle] = name
        put(handle+12, 0x20 if fault == 'error_'+name[-3:] else 0)
        return handle

    def close():
        name = handles.pop(m.reg_read(AX))
        return -1 if fault == 'close_'+name[-3:] else 0

    def write():
        assert handles[m.reg_read(CX)].endswith('new.dat') and m.reg_read(BX) == 1
        size = m.reg_read(DX)
        writes.append(size)
        return int(fault != 'write_'+str(size))

    def collect():
        put(m.reg_read(BX), 0)
        put(m.reg_read(CX), int(fault == 'collect'))
        return 0

    f.stub(0x4761ce, fmt)
    f.stub(0x475cc8, start)
    f.stub(0x475dc3, close)
    f.stub(0x475f8a, write)
    f.stub(0x4764b5, lambda: int(fault != 'short'))
    f.stub(0x47ba86, lambda: -1 if fault == 'seek' else 0)
    f.stub(0x47b670, collect)
    f.stub(0x4207b0, lambda: now)
    f.stub(0x40b660, lambda: played.append(True))
    released = []
    f.stub(0x40b020, lambda: released.append(True))
    # Stub the rule engine and post-load refresh, retaining its original I/O.
    for va in (0x486290, 0x491520, 0x47a9c0, 0x4818c0, 0x486280, 0x47b930,
               0x493000, 0x40c5e0, 0x418fe0, 0x40d330, 0x451e20, 0x40f6e0, 0x4552d0):
        f.stub(va, lambda: 0)
    put(0x51a964, 0)
    put(mode, 1)
    put(device+0x24, 940)
    put(0x54512c, 0, 1)
    for i in range(10):
        put(slot, i)
        run(0x444780, 0x444807, ax=i)
        assert m.reg_read(BX) == 137 + 22*i
        assert get(m.reg_read(SP)) == 157 + 22*i
    assert get(0x444857) == 437 and get(0x44a1db) == 455
    for top, start_va, destination, stop, outside in [
        (437, 0x444f71, slot, 0x444fd2, 0x445036),
        (455, 0x448a70, 0x5441e0, 0x448ac3, 0x448aee)]:
        for i in range(10):
            for dy in range(21):
                put(destination, -1)
                put(device+0x28, top + i*22 + dy)
                run(start_va, stop)
                assert get(destination) == i
        for y in (top-21, top-1, top+220, *(top+22*i+21 for i in range(10))):
            put(destination, -1)
            put(device+0x28, y)
            run(start_va, outside)
            assert get(destination) == 0xffffffff

    put(slot, -1)
    put(device+0x28, 470)
    run(0x444f71, 0x44501c)
    assert (get(slot), get(cursor), string(title)) == (1, 0, '')
    key = 0x5451cc + 0xd3
    for begin, skipped, changed in [(0x445157,0x4451a8,0x4451a3), (0x444b4e,0x444b9f,0x444b9a)]:
        for data, at, expected in [(b'\0--\0',0,''), (b'AB\0X\0',2,'AB'), (b'ABC\0',1,'AC')]:
            put(key, 0x80, 1)
            put(cursor, at)
            m.mem_write(title, data)
            run(begin, changed if data[at] else skipped)
            assert string(title) == expected

    def reset():
        assert not handles
        messages.clear()
        writes.clear()
        opened.clear()
        folders.clear()
        files.clear()
        files.update(previous)
        put(done, 0)
        put(slot, 1)

    for fault in ('mkdir','readonly','open_dat','write_16','write_586398','close_dat',
                  'error_dat','open_fac','collect','error_fac','close_fac','backup',
                  'install_dat','install_fac', 'restore', 'leftover', 'new', ''):
        reset()
        if fault == 'new':
            files.clear()
        if fault == 'leftover':
            folders.add(folder)
            files[folder+r'\old.dat'] = 'kept'
        result = run(0x444950)
        assert not handles, fault
        if fault in ('', 'new'):
            assert result == 1 and get(done) == 1 and not messages
            assert writes == [16, 586398] and files == {dat: 'new DAT', fac: 'new FAC'}
            assert not folders
        else:
            assert not result and get(done) == 0 and messages, (fault, result, files)
            if fault == 'restore':
                assert files == {folder+r'\old.dat': previous[dat], fac: previous[fac]}
            elif fault == 'leftover':
                assert files == {**previous, folder+r'\old.dat': 'kept'}
            else:
                assert files == previous and not folders, (fault, files)

    for fault in ('open_dat', 'seek', 'short', 'close_dat', 'open_fac', 'close_fac',
                  'error_fac', 'error_dat', ''):
        reset()
        if fault not in ('error_fac', 'error_dat'):
            assert run(0x444750, ax=1) == int(not fault), fault
        result = run(0x444490, ax=1)
        assert result == int(not fault) and not handles, (fault, result)
    for addr in [0x40bac5, 0x448b74, 0x44a4ff, 0x40155f]:
        played.clear()
        released.clear()
        put(0x5202f4, 1)
        messages.clear()
        run(addr, addr+5, ax=0)
        assert not played and messages and released == [True] and not get(0x5202f4)
        run(addr, addr+5, ax=1)
        assert played == [True] and released == [True]

    f.stub(0x444780)
    f.stub(0x4446e0, lambda: m.mem_write(m.reg_read(DX), b'Second\0'))
    m.ctl_flush_tb()
    for y in (459, 461, 464, 457):
        reset()
        put(slot, -1)
        put(mode, 1)
        for offset, value in [(0x24, 940), (0x28, y), (0x2c, 1), (0x44, 0),
                              (0x450, 300), (0x45c, 5)]:
            put(device+offset, value)
        now = 1000
        run(0x444f5f, 0x445036)
        assert get(slot) == (0 if y == 457 else 1) and not writes
        put(device+0x44, now)
        put(device+0x48, 940)
        put(device+0x4c, y)
        now += 100
        if y == 457:
            put(device+0x28, 459)
            run(0x444f5f, 0x445036)
            assert get(slot) == 1 and not writes and not get(done)
            put(device+0x44, now)
            put(device+0x4c, 459)
            now += 100
        run(0x444f5f, 0x445036)
        assert files == {dat: 'new DAT', fac: 'new FAC'} and get(done) == 1
    print('Save checks passed: centered rows, Delete, staged pair replacement, rollback, load and simulated double-clicks')

def recruitment(f):
    """Use the game’s licence filter, including its scan of the unused slots."""
    f.put(0x532218, CASTLE)
    lists = []
    for mode in (1, 2):
        for tech in (1, 2, 3):
            for addons in (0, 4, 16, 20):
                f.put(CASTLE+4, mode, 1)
                f.put(CASTLE+444, tech, 1)
                f.put(CASTLE+416, 11 | addons, 1)
                f.run(0x4359B0)
                ids = struct.unpack('<41i', f.m.mem_read(0x532224, 41*4))
                assert -1 in ids
                assert all(i == -1 or 0 <= i < 31 for i in ids), (mode, tech, addons, ids)
                lists.append(ids)
    assert len(set(lists)) > 1
    return lists


def tactical_walls(f):
    """Strike gates at all strengths, then return a damaged wall to the castle."""
    put, get, run = f.put, f.get, f.run
    # Skip logging, indicators, animation, wall paint and tactical redraw.
    for va in (0x419120, 0x42D290, 0x4272A0, 0x430B20, 0x430F80, 0x430C20):
        f.m.mem_write(va, b'\xc3')
    f.m.mem_write(0x428880, b'\xc2\x04\x00')
    put(0x532048, BATTLE)
    put(BATTLE+800, 7)
    put(BATTLE+804, 10)
    cell = BATTLE + 3134 + 20*6 + 2
    gate_row, gate_state = BATTLE+828, BATTLE+832

    def place(slot, kind, x, y, level=0):
        addr = BATTLE + 852 + 31*slot
        f.m.mem_write(addr, bytes(31))
        run(0x40F440, ax=addr, dx=kind, bx=0)
        put(addr+4, x, 2)
        put(addr+6, y, 2)
        put(addr+12, level, 1)
        put(BATTLE+1534+40*x+2*y, slot, 2)
        return addr

    f.m.mem_write(BATTLE+1534, b'\xff'*800)
    for level in range(4):
        for tier, factor in enumerate((427, 341, 256)):
            put(BATTLE+820, tier)
            damage = (82 + level)*factor // 256
            for start in range(1, 101):
                ram = place(0, 13, 5, 2, level)
                put(cell, start, 1)
                put(gate_row, 2)
                put(gate_state, 1)
                assert run(0x4298E0, dx=6, bx=2) == 1
                expected = max(0, start - damage)
                assert get(cell, 1) == expected, (level, tier, start, get(cell, 1))
                assert get(gate_state) == int(expected > 0)
                assert get(ram+8, 1) == 15
    put(cell, 5, 1)
    put(ram+8, 4, 1)
    assert run(0x4298E0, dx=6, bx=2) == 0
    assert (get(cell, 1), get(ram+8, 1)) == (5, 4)

    # Real section transfer and write-back with two Cannons, Wizard and ram.
    f.m.mem_write(BATTLE+1534, b'\xff'*800)
    for y in range(7):
        put(BATTLE+40*6+2*y, 388, 2)
    put(BATTLE+840, 1)
    f.m.mem_write(CASTLE+422, bytes([100]*7))
    put(CASTLE+421, 0, 1)
    run(0x42BF00, ax=CASTLE)
    sequence = [get(cell, 1)]
    for slot, kind, x, y in ((0, 14, 3, 2), (2, 14, 3, 3), (4, 24, 2, 2), (6, 13, 5, 2)):
        place(slot, kind, x, y)
        assert run(0x4298E0 if kind == 13 else 0x429BD0, ax=slot, dx=6, bx=2) == 1
        sequence.append(get(cell, 1))
    run(0x42C060, ax=CASTLE)
    assert sequence == [100, 65, 30, 5, 0], sequence
    assert get(CASTLE+424, 1) == 0
    print("1,200 gate strikes and castle wall write-back", sequence)


def army_sight(f):
    """Compare complete visibility planes, including gap filling and clipping."""
    f.stub(0x40D890)  # skip redraw only
    for width, height in ((40, 40), (20, 18), (100, 100)):
        f.put(GAME+140000, width)
        f.put(GAME+140004, height)
        for x, y in ((width//2, height//2), (0, 0), (0, height-1),
                     (width-1, 0), (width-1, height-1)):
            f.put(UNIT, x, 2)
            f.put(UNIT+2, y, 2)
            for first, second, radius in ((0, -1, 3), (26, -1, 5), (30, -1, 5),
                                          (2, 26, 5), (26, 2, 5)):
                f.put(UNIT+6, first, 2)
                f.put(UNIT+37, second, 2)
                f.put(UNIT+68, -1, 2)
                f.put(0x5202EC, 1)
                plane = GAME+140081
                f.m.mem_write(plane, bytes(1300))
                # Half-heights by absolute X for the original distance test
                # plus its own four gap fills at (+/-4, +/-4) for sight 5.
                half = (3, 3, 2, 1) if radius == 3 else (5, 5, 5, 5, 4, 3)
                expected = bytearray(1300)
                for col in range(max(0, x-radius), min(width, x+radius+1)):
                    dy = half[abs(col-x)]
                    for row in range(max(0, y-dy), min(height, y+dy+1)):
                        expected[13*col + row//8] |= 1 << (row % 8)
                for changed in (1, 0):
                    assert f.run(0x40F900) == changed
                    assert f.get(0x5202EC) == 1
                    assert f.m.mem_read(plane, 1300) == expected, (width, height, x, y, first, second)
    print("75 first reveals and 75 repeated scans, including mixed armies and all corners")


def verify(image, original):
    if not __debug__:
        raise RuntimeError("Run these checks without -O.")
    assert recruitment(Fixture(image)) == recruitment(Fixture(original))
    print("PASS 24 recruitment lists match the original")
    for case in (tactical_walls, army_sight, fatigue, economy, garrison, siege, particles, temple,
                 routes, route_matrix, saves):
        case(Fixture(image))
        print("PASS", case.__name__)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", required=True, type=Path)
    parser.add_argument("--candidate", type=Path, help="verify an existing current keyboard build")
    args = parser.parse_args()
    original = args.original.read_bytes()
    if args.candidate:
        fixes.pe._identity(original, fixes.BASE_SHA256, "retail executable")
        candidate = args.candidate.read_bytes()
        fixes.pe._identity(candidate, fixes.CANDIDATE_SHA256, "retail fixes candidate")
        print(fixes.CANDIDATE_SHA256)
    else:
        candidate, metadata, probe = fixes.build_candidate(original, fixes.RESOLUTION)
        print(metadata["candidate_sha256"], metadata["probe_sha256"])
    verify(candidate, original)
