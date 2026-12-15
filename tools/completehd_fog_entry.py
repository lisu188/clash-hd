"""Replay the 100x100 map-entry reveal in the original and Complete HD 1080p.

Pass --images ORIGINAL HD to check all 32 human/computer selections. Optional
--saves INPUT ORIGINAL_RESULT HD_RESULT also compares the five packed fog maps
after loading and immediately saving. No game starts and no files are written.
"""

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
from src.patcher import battle_hd_complete_walk_batch as recipe
from world200_native_init_cpu import _load_image

IMAGES = (recipe.BASE_SHA256, recipe.CANDIDATE_SHA256)
BASES = (0x400000, 0x10400000)
GD, STACK = 0x2800000, 0x15E0000
HEADER, LENGTH = 16, 586398
CONTROL, FOG, STRIDE = 140051, 140081, 1423
COLUMNS, ROWS, PLAYERS = 100, 100, 5
# Twelve full bytes and the low nibble of the last one per column.
REVEAL = (bytes([255])*12 + b"\x0f") * COLUMNS


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def validate(save):
    require(len(save) == HEADER + LENGTH and
            struct.unpack_from("<II", save, HEADER + 140000) == (COLUMNS, ROWS),
            "expected one native 100x100 DAT")
    return [struct.unpack_from("<I", save, HEADER + CONTROL + i*STRIDE)[0] for i in range(PLAYERS)]


def banks(save):
    validate(save)
    return [save[start:start + len(REVEAL)]
            for start in (HEADER + FOG + i*STRIDE for i in range(PLAYERS))]


def counts(save):
    return [sum((byte & mask).bit_count() for byte, mask in zip(bank, REVEAL))
            for bank in banks(save)]


def expected(save):
    """Preserve every nonzero controller's bytes and all padding bits."""
    out = bytearray(save)
    for i, flag in enumerate(validate(save)):
        if flag == 0:
            start = HEADER + FOG + i*STRIDE
            for j, mask in enumerate(REVEAL):
                out[start+j] |= mask
    return bytes(out)


def synthetic(humans):
    require(type(humans) is int and 0 <= humans < 1 << PLAYERS, "invalid player mask")
    out = bytearray(HEADER + LENGTH)
    struct.pack_into("<II", out, HEADER + 140000, COLUMNS, ROWS)
    for i in range(PLAYERS):
        struct.pack_into("<I", out, HEADER + CONTROL + i*STRIDE, (humans >> i) & 1)
        start = HEADER + FOG + i*STRIDE
        # Different sparse/dense columns and nonzero padding in every bank.
        out[start:start+len(REVEAL)] = bytes((n*17 + i*43) & 255 for n in range(len(REVEAL)))
    return bytes(out)


def compare_saves(before, original, hd):
    flags = validate(before)
    wanted = banks(expected(before))
    for name, result in (("original", original), ("HD", hd)):
        require(validate(result) == flags, name + " changed a controller")
        for i, bank in enumerate(banks(result)):
            require(bank == wanted[i], f"{name} fog differs for player {i+1}")
    return dict(dat_sha256=list(map(digest, (before, original, hd))), controller_flags=flags,
                initial_explored=counts(before), final_explored=counts(hd),
                matching_fog_bytes=sum(map(len, wanted)))


def replay(mapped, base, save):
    """Enter the five-player loop with the player and record offset at zero."""
    import unicorn as uc
    from unicorn import x86_const as x

    flags = validate(save)
    delta = base - BASES[0]
    cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
    cpu.mem_map(base, len(mapped))
    cpu.mem_write(base, mapped)
    cpu.mem_write(0x5202E4 + delta, struct.pack("<I", GD))
    cpu.mem_protect(base, len(mapped), uc.UC_PROT_READ | uc.UC_PROT_EXEC)
    rw = uc.UC_PROT_READ | uc.UC_PROT_WRITE
    cpu.mem_map(STACK - 4096, 4096, rw)
    cpu.mem_map(GD, 0x90000, rw)
    cpu.mem_write(GD, save[HEADER:])
    cpu.reg_write(x.UC_X86_REG_ESP, STACK)
    cpu.reg_write(x.UC_X86_REG_ECX, 0)
    cpu.reg_write(x.UC_X86_REG_EDX, 0)
    reveals, refreshes = [], []

    def enter(machine, _address, _size, _context):
        reveals.append(machine.reg_read(x.UC_X86_REG_EAX))

    def refresh(machine, _address, _size, _context):
        # The original fill has completed. Return from its presentation call
        # without touching the map. This test makes no rendering claim.
        sp = machine.reg_read(x.UC_X86_REG_ESP)
        pc, = struct.unpack("<I", machine.mem_read(sp, 4))
        require(pc == 0x40EDD8 + delta, "unexpected caller of the redraw")
        refreshes.append(len(reveals))
        machine.reg_write(x.UC_X86_REG_ESP, sp + 4)
        machine.reg_write(x.UC_X86_REG_EIP, pc)

    for va, hook in ((0x40ED70, enter), (0x40D850, refresh)):
        cpu.hook_add(uc.UC_HOOK_CODE, hook, begin=va + delta, end=va + delta)
    end = 0x40B69F + delta
    cpu.emu_start(0x40B680 + delta, end, timeout=10_000_000, count=2_000_000)
    require(cpu.reg_read(x.UC_X86_REG_EIP) == end and cpu.reg_read(x.UC_X86_REG_ESP) == STACK,
            "map-entry loop did not exit cleanly")
    require(reveals == [i for i, flag in enumerate(flags) if not flag]
            and refreshes == list(range(1, len(reveals)+1)), "unexpected player or redraw order")
    require(cpu.mem_read(GD, LENGTH) == expected(save)[HEADER:], "unexpected game-data change")
    return len(reveals)


def audit(images, saves=None):
    images = tuple(images)
    require(tuple(map(digest, images)) == IMAGES, "expected the pinned original and Complete HD images")
    selection = [synthetic(i) for i in range(1 << PLAYERS)]
    observed = None
    if saves is not None:
        require(len(saves) == 3, "expected input and both result saves")
        observed = compare_saves(*saves)
        selection.append(saves[0])
    cases = fills = 0
    for raw in images:
        view = recipe.pe.inspect_pe(raw)
        relocations = recipe.pe._old_relocations(raw, view)[1]
        for base in BASES:
            mapped = bytes(_load_image(raw, view, relocations, base))
            for data in selection:
                fills += replay(mapped, base, data)
                cases += 1
    return dict(schema="clash_hd_1080_entry_fog_v1", images_sha256=IMAGES, image_bases=BASES,
                player_masks=1 << PLAYERS, cases=cases, reveal_calls=fills, observed=observed,
                limits="Isolated map-entry loop with a modeled redraw. Only controllers and fog are compared between saves.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, nargs=2, required=True)
    parser.add_argument("--saves", type=Path, nargs=3)
    args = parser.parse_args()
    saves = [p.read_bytes() for p in args.saves] if args.saves else None
    print(json.dumps(audit([p.read_bytes() for p in args.images], saves), indent=2))


if __name__ == "__main__":
    main()
