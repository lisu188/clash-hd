"""Verify the native 1080p turn copy of an army without starting Clash.

Use --images ORIGINAL HD for a synthetic roster. Optionally supply paired
100x100 DATs from an unchanged roster with --saves ORIGINAL_BEFORE HD_BEFORE
ORIGINAL_AFTER HD_AFTER. No saves are rewritten or declared equivalent.
"""

import argparse
import json
from pathlib import Path
import struct

import completehd_fog_entry as fog
from completehd_fog_entry import require
from world200_native_init_cpu import _load_image

ARMY, SIZE, SLOTS = 147174, 725, 500
FIRST, UNIT, COUNT = 6, 31, 10
FACT = 721
FILLS = (0, 0x55, 0xAA, 0xFF)
# Unit offsets in the copying constructor at 00412DA0. A zero bit stays
# as it was in the destination until the whole temporary is copied back.
UNIT_MASK = bytes([255]*12 + [127, 15, 0, 0, 0, 7] + [255]*4 + [1] + [255]*8)
MASK = bytes([255])*FIRST + UNIT_MASK*COUNT + bytes([255])*(SIZE-FIRST-UNIT*COUNT)


def synthetic(n):
    require(type(n) is int and 1 <= n <= COUNT, "expected one to ten active units")
    record = bytearray((i*37 + n) & 255 for i in range(SIZE))
    record[4] = n % 5
    for i in range(COUNT):
        j = FIRST + UNIT*i
        struct.pack_into("<h", record, j, i if i < n else -1)
        record[j+11] = 6 if i < n else 0
    return bytes(record)


def check_record(record):
    require(len(record) == SIZE and record[4] < 5, "invalid army")
    for j in range(FIRST, FIRST + COUNT*UNIT, UNIT):
        if record[j:j+2] == b"\xff\xff":
            require(j != FIRST, "inactive army")
            break
        # The zero case can enter a random event and change gameplay.
        require(record[j+11] != 0, "army can take the random event branch")


def copied(record, fill):
    check_record(record)
    require(fill in FILLS, "invalid stack fill")
    return bytes((a & mask) | (fill & ~mask) for a, mask in zip(record, MASK, strict=True))


def slots(save):
    fog.validate(save)
    for i in range(SLOTS):
        at = fog.HEADER + ARMY + SIZE*i
        yield save[at:at+SIZE]


def differences(a, b):
    """Report every changed byte, including mixed idle phase and stack bits."""
    require(len(a) == len(b) == SIZE, "truncated army")
    result = dict(temporary_only=0, idle_phase=0, mixed_phase=0, idle_tick=0, fact_bytes=0)
    dragon = a[FIRST:FIRST+2] == b"\x1e\x00"
    for j, (u, v) in enumerate(zip(a, b)):
        d = u ^ v
        if not d:
            continue
        if j >= FACT:
            field = "fact_bytes"
        elif not (d & MASK[j]):
            field = "temporary_only"
        elif dragon and j == FIRST+17:
            field = "mixed_phase" if d & 248 else "idle_phase"
        elif dragon and FIRST+18 <= j < FIRST+22:
            field = "idle_tick"
        else:
            raise ValueError(f"unexplained copied field at army byte {j}")
        result[field] += 1
    return result


def compare(saves):
    require(len(saves) == 4, "expected original and HD pairs before and after")
    original, hd, original_after, hd_after = saves
    flags = fog.validate(original)
    banks = fog.banks(original)
    for value in saves[1:]:
        require(fog.validate(value) == flags and fog.banks(value) == banks, "controller or fog changed")
    records, totals = [], {}
    for roster in zip(*(slots(data) for data in saves), strict=True):
        a, b, c, d = roster
        if a[FIRST:FIRST+2] == b"\xff\xff":
            require(a == b == c == d, "inactive army changed")
            continue
        check_record(a)
        require(a[:FACT] == b[:FACT], "rosters differ at entry")
        for before, after in ((a, c), (b, d)):
            fields = differences(before, after)
            require(not fields["fact_bytes"], "fact handle changed within a turn")
        for field, n in differences(c, d).items():
            totals[field] = totals.get(field, 0) + n
        records.append(a)
    require(records, "empty roster")
    changed = sum(a != b for a, b in zip(original_after, hd_after, strict=True))
    return records, dict(dat_sha256=list(map(fog.digest, saves)), active=len(records),
                         after_dat_identical=original_after == hd_after, changed_bytes=changed,
                         army_bytes=totals, outside_armies=changed-sum(totals.values()))


def replay(mapped, base, records):
    """Run 004115E0 including both native array copies and the full writeback."""
    import unicorn as uc
    from unicorn import x86_const as x

    cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
    cpu.mem_map(base, len(mapped))
    cpu.mem_write(base, mapped)
    cpu.mem_protect(base, len(mapped), uc.UC_PROT_READ | uc.UC_PROT_EXEC)
    rw = uc.UC_PROT_READ | uc.UC_PROT_WRITE
    cpu.mem_map(fog.STACK-4096, 4096, rw)
    cpu.mem_map(fog.GD, 4096, rw)
    pre, post = bytes([0xA7])*65, bytes([0xC3])*(4096-65-SIZE)
    regs = (x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
            x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP)
    end = base + 0x1000
    for record in records:
        for fill in FILLS:
            expected = copied(record, fill)
            cpu.mem_write(fog.GD, pre + record + post)
            cpu.mem_write(fog.STACK-4096, bytes([fill])*4092 + struct.pack("<I", end))
            cpu.reg_write(x.UC_X86_REG_EAX, fog.GD+len(pre))
            cpu.reg_write(x.UC_X86_REG_ESP, fog.STACK-4)
            for reg in regs:
                cpu.reg_write(reg, 0x11880000+reg)
            cpu.emu_start(base+0x115E0, end, count=6000)
            require(cpu.reg_read(x.UC_X86_REG_EIP) == end
                    and cpu.reg_read(x.UC_X86_REG_ESP) == fog.STACK
                    and all(cpu.reg_read(reg) == 0x11880000+reg for reg in regs),
                    "turn copy did not return cleanly")
            require(cpu.mem_read(fog.GD, 4096) == pre + expected + post,
                    "army or adjacent bytes differ from expected field copy")
    return len(records)*len(FILLS)


def audit(images, saves=None):
    images = tuple(images)
    require(tuple(map(fog.digest, images)) == fog.IMAGES, "expected pinned original and HD images")
    records = [synthetic(i) for i in range(1, COUNT+1)]
    observed = None
    if saves is not None:
        measured, observed = compare(saves)
        records.extend(measured)
    cases = 0
    for raw in images:
        view = fog.recipe.pe.inspect_pe(raw)
        relocations = fog.recipe.pe._old_relocations(raw, view)[1]
        for base in fog.BASES:
            cases += replay(bytes(_load_image(raw, view, relocations, base)), base, records)
    return dict(schema="clash_hd_1080_turn_copy_v1", images_sha256=fog.IMAGES, bases=fog.BASES,
                stack_fills=FILLS, synthetic_armies=COUNT, cases=cases, observed=observed,
                limits="Isolated non-event copy only. Different saved bytes remain different. "
                       "The audit counts differences outside armies without explaining them.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, nargs=2, required=True)
    parser.add_argument("--saves", type=Path, nargs=4)
    args = parser.parse_args()
    saves = [p.read_bytes() for p in args.saves] if args.saves else None
    print(json.dumps(audit([p.read_bytes() for p in args.images], saves), indent=2))


if __name__ == "__main__":
    main()
