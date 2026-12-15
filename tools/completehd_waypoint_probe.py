"""Read-only local x86 check for the observed two-step move and one-step return.

Use --images RETAIL BEFORE_HD AFTER_HD with local files. The default board is
synthetic. Use --saves START FIRST_OLD FIRST_NEW SECOND for the measured route.
All inputs are read as bytes. Only the authenticated images run in Unicorn.
The check writes no files and starts no game or input session.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
from src.patcher import battle_hd_complete_walk_batch as recipe
from world200_native_init_cpu import _load_image

GD, STACK, HEAP, STOP = 0x2800000, 0x15E0000, 0x1900000, 0x7100000
# First army in the native game-data block. The DAT adds a 16-byte header.
# Its signed path length precedes 100 four-byte waypoints.
ARMY = GD + 147174
QUEUE = ARMY + 316
QUEUE_SIZE = 404
RECORD = 16 + ARMY - GD
BASES = (0x400000, 0x10400000)
FILLS = (0x00, 0xA5, 0x5A)
IMAGES = (recipe.BASE_SHA256, recipe.parent.CANDIDATE_SHA256, recipe.CANDIDATE_SHA256)
OBSERVED = (
    "df36f8d4df5760a40b480384b2a9701b77624dba97d3422dc71b91e72d3d5ab3",
    "2e6bfed9b606de654fa11c0bc2970c1a70ec096bbd34b0a3ab3fd917b91e5d26",
    "61ff19cc699804841115b62318daf7c300e4aa6a05f510f1d3a46647d3e4c78e",
    "d78f81a56dd9deba88bf6d5d71ae7786585e2bee1fc8ecbd0b90208a21a559db",
)
# Compare only these two observed orders. Tuples are in the native storage
# order, with the next step last and cumulative action costs.
SOUTH = ((65, 34, 9), (65, 33, 5))
NORTH = ((65, 33, 4),)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def army_state(data):
    require(len(data) == 586414, "expected a full native DAT")
    xy = struct.unpack_from("<hh", data, RECORD)
    count, = struct.unpack_from("<i", data, RECORD + 316)
    require(count == 0, "observed saves must have empty queues")
    return xy, data[RECORD + 14:RECORD + 14 + 31*4:31]


def verify_saves(start, older, newer, north):
    require(army_state(start) == ((66, 32), bytes((15, 15, 19, 21))), "unexpected starting army")
    require(army_state(older) == army_state(newer) == ((65, 34), bytes((6, 6, 10, 12))),
            "unexpected moved army")
    require(army_state(north) == ((65, 33), bytes((2, 2, 6, 8))), "unexpected returning army")
    changes = [i for i in range(316, 720) if older[RECORD+i] != newer[RECORD+i]]
    require(changes and min(changes) >= 332, "saved prefix or count changed")
    return changes


def synthetic():
    """Model the two orders on an empty board with one blocked neighbor."""
    def board(x, y, ap, prefix, alternate=False):
        blob = bytearray(586414)
        blob[16:140016] = struct.pack("<HHH8x", 0, 0xFFFF, 0xFFFF) * 10000
        struct.pack_into("<ii", blob, 140016, 100, 100)
        offset = 16 + 0x87D56
        blob[offset:offset+20000] = b"\xff"*20000
        struct.pack_into("<H", blob, offset + 2*(66*100+33), 0x8001)
        struct.pack_into("<H", blob, offset + 2*(x*100+y), 0)
        struct.pack_into("<hh", blob, RECORD, x, y)
        for i, unit in enumerate((2, 1, 9, 17, -1)):
            struct.pack_into("<h", blob, RECORD + 6 + 31*i, unit)
            if i < 4:
                blob[RECORD + 14 + 31*i] = ap[i]
        for j, step in enumerate(prefix):
            struct.pack_into("<BBH", blob, RECORD + 320 + 4*j, *step)
        if prefix:
            # Expected footprint for the synthetic four-unit stack. Radius
            # three has an exclusive upper bound in both native loops.
            for cx, cy, _ in SOUTH:
                for dx in range(-3, 3):
                    for dy in range(-3, 3):
                        if dx*dx + dy*dy <= 10:
                            ix, iy = cx + dx, cy + dy
                            blob[16 + 0x22331 + ix*13 + iy//8] |= 1 << (iy % 8)
        if alternate:
            blob[RECORD+332:RECORD+720] = bytes([0xC3])*388
        return bytes(blob)

    return (board(66, 32, (15, 15, 19, 21), ()),
            board(65, 34, (6, 6, 10, 12), SOUTH + ((66, 32, 0),)),
            board(65, 34, (6, 6, 10, 12), SOUTH + ((66, 32, 0),), True),
            board(65, 33, (2, 2, 6, 8), NORTH + ((65, 34, 0),)))


def explored(mask):
    """Expand native columns to a row-major byte per cell for image checks."""
    require(len(mask) == 1300, "expected the full exploration mask")
    return bytes((mask[13*x + y//8] >> (y % 8)) & 1 for y in range(100) for x in range(100))


def reveal(cpu, delta, function, data, result, route):
    """Feed each checked position to the native reveal routine and record tile draws."""
    import unicorn as uc
    from unicorn import x86_const as x

    draws = []

    def draw(machine, pc, size, _):
        sp = machine.reg_read(x.UC_X86_REG_ESP)
        draws.append(tuple(machine.reg_read(k) for k in (x.UC_X86_REG_EAX, x.UC_X86_REG_EDX, x.UC_X86_REG_EBX)))
        machine.reg_write(x.UC_X86_REG_ESP, sp + 4)
        machine.reg_write(x.UC_X86_REG_EIP, struct.unpack("<I", machine.mem_read(sp, 4))[0])

    # Reset game data after the cost test. Seed a different active player
    # to check temporary selection and restoration of the army owner.
    original = bytearray(data[16:])
    cpu.mem_write(GD, bytes(original))
    active = 0x5202EC + delta
    cpu.mem_write(active, struct.pack("<I", 2))
    cpu.hook_add(uc.UC_HOOK_CODE, draw, begin=0x40D890 + delta, end=0x40D890 + delta)
    mask = slice(0x22331, 0x22331 + 1300)
    previous = explored(original[mask])
    sequence = [(sum(previous), digest(previous))]
    for px, py, _ in reversed(route):
        draws.clear()
        cpu.mem_write(ARMY, struct.pack("<hh", px, py))
        struct.pack_into("<hh", original, ARMY - GD, px, py)
        cpu.reg_write(x.UC_X86_REG_EAX, 0)
        changed = function(0x40F900)
        require(cpu.mem_read(active, 4) == struct.pack("<I", 2), "player not restored")
        after = cpu.mem_read(GD, len(original))
        require(all(a & b == a for a, b in zip(original[mask], after[mask])), "lost exploration")
        original[mask] = after[mask]
        require(original == after, "unexpected game-data change during reveal")
        cells = explored(after[mask])
        added = [(i % 100, i // 100, 0) for i in range(10000) if cells[i] != previous[i]]
        require(sorted(added) == sorted(draws) and changed == bool(added), "tile callbacks differ")
        sequence.append((sum(cells), digest(cells)))
        previous = cells
    require(original[mask] == result[16 + mask.start:16 + mask.stop], "exploration differs from destination")
    return tuple(sequence)


def trial(mapped, base, data, result, route, fill):
    import unicorn as uc
    from unicorn import x86_const as x

    cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
    delta = base - BASES[0]
    cpu.mem_map(base, len(mapped))
    cpu.mem_write(base, mapped)
    cpu.mem_protect(base + 0x1000, 0xE9000, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
    for address, size in ((GD, 0x90000), (STACK-0x10000, 0x20000), (HEAP, 0x40000), (STOP, 0x1000)):
        cpu.mem_map(address, size, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
    cpu.mem_write(GD, data[16:])

    def put(address, value):
        cpu.mem_write(address, struct.pack("<I", value))

    def word(address):
        return struct.unpack("<I", cpu.mem_read(address, 4))[0]

    def execute(start, end):
        cpu.emu_start(start + delta, end, timeout=10_000_000, count=4_000_000)
        require(cpu.reg_read(x.UC_X86_REG_EIP) == end, "native region did not reach its exit")

    def function(address):
        put(STACK, STOP)
        cpu.reg_write(x.UC_X86_REG_ESP, STACK)
        execute(address, STOP)
        require(cpu.reg_read(x.UC_X86_REG_ESP) == STACK + 4, "unbalanced return")
        return cpu.reg_read(x.UC_X86_REG_EAX)

    put(0x5202E4 + delta, GD)
    put(0x511B58 + delta, 0)
    function(0x413B10)  # Build the original terrain-to-movement cost table.

    allocated, released, pumps = [], [], []

    def external(machine, pc, size, _):
        pc -= delta
        arg = machine.reg_read(x.UC_X86_REG_EAX)
        sp = machine.reg_read(x.UC_X86_REG_ESP)
        if pc == 0x473FF0:
            require(0 < arg <= 0x10000 and len(allocated) < 4, "unexpected heap request")
            block = HEAP + len(allocated) * 0x10000
            allocated.append(arg)
            machine.mem_write(block, bytes([fill]) * arg)
            machine.reg_write(x.UC_X86_REG_EAX, block)
        elif pc == 0x4740DD:
            released.append(arg - HEAP)
        else:
            pumps.append(pc)
        machine.reg_write(x.UC_X86_REG_ESP, sp + 4)
        machine.reg_write(x.UC_X86_REG_EIP, word(sp))

    for pc in (0x473FF0, 0x4740DD, 0x4605D0, 0x40AE80):
        cpu.hook_add(uc.UC_HOOK_CODE, external, begin=pc + delta, end=pc + delta)

    events = []

    def record(machine, access, addr, size, value, _):
        pc = machine.reg_read(x.UC_X86_REG_EIP) - delta
        events.append((access, pc, addr, size))

    scratch = HEAP + 0x20000
    for addr in (QUEUE, scratch, HEAP + 0x30000):
        cpu.hook_add(uc.UC_HOOK_MEM_READ | uc.UC_HOOK_MEM_WRITE, record,
                     begin=addr, end=addr + QUEUE_SIZE - 1)

    rd, wr = uc.UC_MEM_READ, uc.UC_MEM_WRITE

    def check_reads(expected):
        require(events == [(op, pc, QUEUE + offset, 4) for op, pc, offset in expected],
                "unexpected waypoint access")
        events.clear()

    def permission(count, allowed):
        cpu.reg_write(x.UC_X86_REG_EAX, 0)
        require(function(0x411F60) == allowed, "unexpected movement eligibility")
        check_reads([(rd, 0x411F90, 0)] + ([(rd, 0x411FAA, count * 4)] if count else []))

    def empty():
        permission(0, 0)
        cpu.reg_write(x.UC_X86_REG_ECX, 0)
        cpu.reg_write(x.UC_X86_REG_ESP, STACK)
        execute(0x410360, 0x41060B + delta)
        check_reads([(rd, 0x41038F, 0)])

    empty()

    # Start on the ordinary empty-target branch. No mouse or window is involved.
    target_x, target_y, _ = route[0]
    cpu.reg_write(x.UC_X86_REG_ESP, STACK)
    cpu.reg_write(x.UC_X86_REG_EBP, target_x)
    cpu.reg_write(x.UC_X86_REG_EAX, 0)
    put(STACK + 0x54, target_y)
    execute(0x4099E3, 0x409ABA + delta)
    require(allocated == [20000, 65536, 404, 404] and released == [0, 65536, 196608, 131072],
            "unexpected path allocation or release")
    require(pumps == [0x4605D0, 0x40AE80] * (len(route) + 1), "unexpected pump sequence")
    copies = [(op, addr, width) for op, pc, addr, width in events if pc == 0x409AB3]
    require(copies == [item for offset in range(0, QUEUE_SIZE, 4)
                       for item in ((rd, scratch+offset, 4), (wr, QUEUE+offset, 4))],
            "native copy must transfer all 101 DWORDs in sequence")
    # The search appends the starting cell before shortening the logical path.
    tail = 4 + 4*(len(route) + 1)
    for op, pc, addr, width in events:
        if pc == 0x409AB3:
            continue
        if QUEUE <= addr < QUEUE + QUEUE_SIZE:
            require((op, pc, addr, width) == (rd, 0x409A1D, QUEUE, 4), "prior node consulted")
        else:
            require(addr % 65536 + width <= tail, "planner touched the unused tail")
    events.clear()

    start = army_state(data)[0]
    nodes = b"".join(struct.pack("<BBH", *step) for step in (*route, (*start, 0)))
    copied = bytes(cpu.mem_read(QUEUE, QUEUE_SIZE))
    require(copied == struct.pack("<I", len(route)) + nodes + bytes([fill])*(QUEUE_SIZE-tail),
            "waypoint allocation fill was not preserved")
    require(result[RECORD+320:RECORD+320+len(nodes)] == nodes, "saved path prefix differs")

    # A deliberately unaffordable active step must change the decision.
    last = QUEUE + len(route)*4
    next_step = word(last)
    put(last, next_step | 0xFFFF0000)
    permission(len(route), 0)
    put(last, next_step)
    permission(len(route), 1)
    put(STACK + 0x98, 0)
    put(STACK + 0xA8, QUEUE)
    # Only the cost and pop region runs here. A separate reveal pass
    # supplies the positions after we have checked the popped nodes.
    initial_ap = army_state(data)[1]
    for count in range(len(route), 0, -1):
        cpu.reg_write(x.UC_X86_REG_ESP, STACK)
        cpu.reg_write(x.UC_X86_REG_ESI, ARMY)
        execute(0x410676, 0x41076B + delta)
        check_reads([(rd, 0x41067D, 0), (rd, 0x410690, 4*count),
                     (rd, 0x41073B, 0), (wr, 0x410745, 0), (rd, 0x410750, 4*count)])
        require(word(QUEUE) == count-1 and word(STACK + 0xAC) == word(QUEUE + count*4)
                and word(STACK + 0x98) == route[count-1][2], "step or accumulated cost differs")
        expected_ap = bytes(ap - route[count-1][2] for ap in initial_ap)
        require(bytes(cpu.mem_read(ARMY + 14, 4*31)[::31]) == expected_ap, "step action points differ")
    empty()
    require(cpu.mem_read(QUEUE + 4, 400) == copied[4:], "consuming the route rewrote nodes")
    require(bytes(cpu.mem_read(ARMY + 14, 4*31)[::31]) == army_state(result)[1],
            "action points differ from saved army")
    return tail, reveal(cpu, delta, function, data, result, route)


def audit(images, saves=None):
    require(tuple(map(digest, images)) == IMAGES, "unrecognized or out-of-order game images")
    board = "synthetic" if saves is None else "observed"
    if saves is None:
        saves = synthetic()
    else:
        require(tuple(map(digest, saves)) == OBSERVED, "unrecognized or out-of-order DAT inputs")
    changes = verify_saves(*saves)
    start, older, newer, north = saves
    # Replacing every inactive byte of the empty starting queue must not
    # affect the computed route. Keep this control separate from saved data.
    first = RECORD + 320
    altered = start[:first] + bytes(b ^ 255 for b in start[first:first+400]) + start[first+400:]
    cases = ((start, older, SOUTH), (altered, newer, SOUTH),
             (older, north, NORTH), (newer, north, NORTH))
    sequences = {SOUTH: set(), NORTH: set()}
    sizes = set()
    trials = 0
    for raw in images:
        view = recipe.pe.inspect_pe(raw)
        relocations = recipe.pe._old_relocations(raw, view)[1]
        for base in BASES:
            mapped = bytes(_load_image(raw, view, relocations, base))
            for before, after, route in cases:
                for fill in FILLS:
                    tail, seen = trial(mapped, base, before, after, route, fill)
                    require(all(316 + tail <= i < 720 for i in changes), "change outside untouched region")
                    sequences[route].add(seen)
                    sizes.add(QUEUE_SIZE - tail)
                    trials += 1
    require(all(len(s) == 1 for s in sequences.values()), "different exploration across trials")
    south, northward = (next(iter(sequences[key])) for key in (SOUTH, NORTH))
    require(south[-1] == northward[0] == northward[-1], "retrace changed exploration")
    masks = south + northward[1:]
    return dict(schema="clash_hd_1080_waypoint_cpu_v1", board=board, images_sha256=IMAGES,
                dat_sha256=list(map(digest, saves)), image_bases=BASES, allocation_fills=FILLS,
                orders=[SOUTH, NORTH], checked_cases=trials, altered_start_controls=trials//4,
                native_copy_bytes=QUEUE_SIZE,
                untouched_suffix_sizes=sorted(sizes), varying_queue_bytes=len(changes),
                changed_army_offsets_inclusive=[min(changes), max(changes)],
                empty_queue_node_reads=0, active_cost_control_rejected=True,
                step_action_points_match=True, saved_action_points_match=True,
                explored=[v[0] for v in masks], row_major_cell_sha256=[v[1] for v in masks],
                models=["heap allocation with specified fill", "heap release", "message pump",
                        "animation poll", "army position at each pop", "tile drawing"],
                limits="Isolated x86 regions only. No full movement loop, save codec, whole-DAT equivalence or input proof.",
                runtime_verified=False, promotion_ready=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, nargs=3, required=True)
    parser.add_argument("--saves", type=Path, nargs=4)
    args = parser.parse_args()
    paths = args.images + (args.saves or [])
    raw = []
    for path in paths:
        with path.open("rb") as stream:
            raw.append(stream.read((4 << 20) + 1))
    result = audit(raw[:3], raw[3:] or None)
    for path, initial in zip(paths, raw):
        with path.open("rb") as stream:
            require(stream.read(len(initial) + 1) == initial, "input changed during audit")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
