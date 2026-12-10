#!/usr/bin/env python3
"""Render a local battlefield's terrain through the experimental x86 field adapter.

The emulator owns the empty battle state, cursor, two memory surfaces and S32
descriptors. The emitted field loop calls the unmodified game's complete Tile
routine and transfers its output with the original rectangle copy. Every pixel
of both surfaces is compared to the independently decoded terrain.
"""
import argparse
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from hd_layout_asset_composition import RESOURCE_SHA256, decode_sprite
from modal_primary_surface_audit import resource_member
from src.patcher import framed_battle_field, pe_extension
from src.patcher.framed_battle_viewport import ARENA_ROWS, TacticalViewport
from test_battle_profile_native_line_original import ORIGINAL_SHA, require
from tools.build_framed_army_candidate import build_candidate

ARCHIVES = {"MAPS.RES": "02d8b33085bf945d99fedb15c5bcaf90bdbb81bcac794ca3e4db3a06a0b1ed1e",
            "NORMAL.RES": "cfee4443248ac36e2d19184f436dede9054d0761e50246677716d86b0bfe0f2e",
            "MINIMUM.RES": RESOURCE_SHA256}
MEMORY_VTABLE = 0x50EE24
FIELD, WORLD, CURSOR, TABLE, DESCRIPTORS, OPTIONS = (x << 16 for x in range(0x200, 0x206))
MEMBER, FIELD_PIXELS, PRIMARY_PIXELS = 0x2100000, 0x3000000, 0x4000000
CODE, ADMISSION, STOP, STACK, TEMP = 0x5000000, 0x5010000, 0x5020000, 0x5030000, 0x5040000


def sha(data):
    return hashlib.sha256(data).hexdigest()


def authenticated(path, digest):
    data = path.read_bytes()
    require(sha(data) == digest, f"unsupported input {path.name}")
    return data


def arena_columns(arena):
    require(len(arena) == 800, "expected a native twenty by twenty int16 MAB")
    values = struct.unpack("<400h", arena)
    return next((c for c in range(20) if values[20*c] == -1), 20)


def load_inputs(root, arena_name, theme):
    original = authenticated(root / "clash95.exe", ORIGINAL_SHA)
    requests = (("MAPS.RES", (arena_name.upper(),)),
                ("NORMAL.RES", ("GFX", "BATTLE", f"BAT_BKG{theme}.S32")),
                ("MINIMUM.RES", ("GFX", "MAP.PAL")))
    arena, member, palette = (resource_member(authenticated(root / "DATA" / name, ARCHIVES[name]), path)
                              for name, path in requests)
    require(len(palette) == 776 and struct.unpack_from("<I", palette)[0] == 776, "invalid palette")
    return original, arena, member, palette[8:]


def expected_pixels(view, arena, member, scroll):
    pixels = bytearray(view.width * view.height)
    decoded = {}
    calls = []
    for column in range(scroll, scroll + view.visible_columns):
        for row in range(ARENA_ROWS):
            index = struct.unpack_from("<h", arena, 40*column + 2*row)[0]
            rect = view.world_cell_rect(column, row, scroll_x=scroll)
            if index not in decoded:
                decoded[index] = decode_sprite(member, index)
            sprite = decoded[index]
            require(sprite.width <= 64 and sprite.height <= 64, "terrain leaves its cell")
            for y in range(sprite.height):
                start = (rect.top+y)*view.width + rect.left
                for x, color in enumerate(sprite.pixels[y*sprite.width:(y+1)*sprite.width]):
                    if color is not None:
                        pixels[start+x] = color
            calls.append((column, row, index, rect.left, rect.top))
    return bytes(pixels), calls


@lru_cache(maxsize=3)
def field_bundle(original, width, height):
    candidate, _, _ = build_candidate(original, f"{width}x{height}", minimap_viewport=True)
    return framed_battle_field.emit_battle_field(original, candidate, base_va=CODE, width=width,
                                                height=height, admission_va=ADMISSION)


def native_pixels(original, arena, member, view, scroll, expected_calls, initial_field):
    import unicorn as uc
    from unicorn import x86_const as x86

    cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
    def region(address, length):
        cpu.mem_map(address, (length + 4095) & ~4095)
    def put(address, value):
        cpu.mem_write(address, struct.pack("<I", value & 0xFFFFFFFF))
    def word(address):
        return struct.unpack("<I", cpu.mem_read(address, 4))[0]
    def reg(name):
        return cpu.reg_read(getattr(x86, "UC_X86_REG_" + name))
    def event(address, fn):
        cpu.hook_add(uc.UC_HOOK_CODE, lambda *_: fn(), begin=address, end=address)

    pe = pe_extension.inspect_pe(original)
    region(pe.image_base, pe.image_size)
    for section in pe.sections:
        if section.raw_size and section.raw_offset:
            cpu.mem_write(pe.image_base + section.rva, original[section.raw_offset:section.raw_offset+section.raw_size])
    bundle = field_bundle(original, view.width, view.height)
    size = view.width * view.height
    for address, length in ((FIELD, 188), (WORLD, 0x1000), (OPTIONS, 0x24000), (CURSOR, 32),
                            (TABLE, 0x1010), (DESCRIPTORS, 32*1024), (MEMBER, len(member)),
                            (FIELD_PIXELS, size), (PRIMARY_PIXELS, size), (CODE, len(bundle.code)),
                            (ADMISSION, 1), (STOP, 1), (STACK, 0x4000), (TEMP, 4096)):
        region(address, length)
    cpu.mem_write(CODE, bundle.code)
    # Admission and the zeroed overlay states below belong solely to this
    # isolated renderer. They cannot establish admission in a running battle.
    cpu.mem_write(ADMISSION, bytes.fromhex("b801000000c3"))
    cpu.mem_write(WORLD, arena)
    put(0x532048, WORLD)
    cpu.emu_start(0x42ee32, 0x42ee99, count=1000)
    require(reg("EIP") == 0x42ee99 and
            tuple(word(WORLD+off) for off in (800,804,808,812)) == (7,view.world_columns,0,0),
            "native map dimension/scroll initializer differs")
    put(WORLD+808, scroll)
    put(WORLD+0x33c, -1)
    cpu.mem_write(WORLD+0x5fe, b"\xff"*800)  # Unit index grid.
    cpu.mem_write(WORLD+0x91e, b"\xff"*800)  # Terrain overlay grid.
    for addr, value in ((0x532048, WORLD), (0x53204c, TABLE), (0x5202e4, OPTIONS),
                        (0x5202e0, FIELD), (0x5199d8, 0x42e8b0), (0x511230, 0x51d4c0),
                        (0x51d4b8, 0x50ef24), (0x512360, -1), (0x514e54, -1),
                        (0x544d14, CURSOR), (CURSOR+12, 16), (CURSOR+16, 16),
                        (0x544cfc, view.width), (0x544d00, view.height)):
        put(addr, value)
    for surface, pixels in ((FIELD, FIELD_PIXELS), (0x51d4c0, PRIMARY_PIXELS)):
        cpu.mem_write(surface, struct.pack("<HHI", view.width, view.height, pixels))
        put(surface+184, MEMORY_VTABLE)
    cpu.mem_write(FIELD_PIXELS, initial_field)
    offsets = struct.unpack_from("<1024I", member)
    count = next((i for i, offset in enumerate(offsets) if not offset), 1024)
    require(count and offsets[0] == 4096 and not any(offsets[count:]), "invalid terrain table")
    cpu.mem_write(MEMBER, member)
    for i, start in enumerate(offsets[:count]):
        end = offsets[i+1] if i+1 < count else len(member)
        require(4096 <= start <= end-10 <= len(member)-10, "invalid terrain descriptor")
        desc = DESCRIPTORS+32*i
        put(TABLE+i*4, desc)
        cpu.mem_write(desc, member[start:start+10] + struct.pack("<III", MEMBER+start+10, end-start, 0))
    for offset, value in ((0x1000, MEMBER+4096), (0x1004, count), (0x1008, len(member))):
        put(TABLE+offset, value)
    live = {}
    def allocate():
        length = reg("EAX")
        require(length in (12, 24), "unexpected iterator allocation")
        address = next(a for a in range(TEMP, TEMP+4096, 32) if a not in live)
        live[address] = length
        cpu.reg_write(x86.UC_X86_REG_EAX, address)
        service_return()
    def service_return():
        sp = reg("ESP")
        cpu.reg_write(x86.UC_X86_REG_EIP, word(sp))
        cpu.reg_write(x86.UC_X86_REG_ESP, sp+4)
    def release():
        require(reg("EAX") in live, "unowned iterator release")
        del live[reg("EAX")]
        service_return()
    event(0x461c00, allocate)
    event(0x461c70, release)

    cells, sprites, copies = [], [], []
    event(0x42ffb0, lambda: cells.append((reg("EAX"), reg("EDX"))))
    def sprite():
        sp = reg("ESP")
        require(word(sp) == 0x430038 and reg("EAX") == FIELD, "unexpected native sprite site/destination")
        require(tuple(word(sp+4+i*4) for i in range(7)) == (0xffffffff,)*4+(1,0,0), "unexpected native clip")
        desc = reg("EDX")-DESCRIPTORS
        require(0 <= desc < 32*count and not desc % 32, "invalid native descriptor")
        sprites.append((desc//32, reg("EBX"), reg("ECX")))
    event(0x402e80, sprite)
    def copy():
        sp = reg("ESP")
        copies.append((reg("EAX"), reg("EDX"), reg("EBX"), reg("ECX"), *(word(sp+4+i*4) for i in range(4))))
    event(0x4024e0, copy)
    sp = STACK+0x3000
    put(sp, STOP)
    cpu.reg_write(x86.UC_X86_REG_ESP, sp)
    try:
        cpu.emu_start(bundle.entries["draw_full"], STOP, count=100_000_000)
    except Exception as exc:
        raise RuntimeError(f"native renderer stopped at {reg('EIP'):#x}; cells={len(cells)}, draws={len(sprites)}") from exc
    require(reg("EIP") == STOP and reg("ESP") == sp+4 and reg("EAX") == 1 and not live and
            word(0x511230) == 0x51d4c0, "field adapter did not complete and restore owner/stack/iterators")
    require(cells == [e[:2] for e in expected_calls] and sprites == [e[2:] for e in expected_calls],
            "native Tile coordinates/descriptor differ from native-size viewport")
    require(copies == [(FIELD, 0, 32, 16, view.arena.right, 463, 32, 16)], "native field copy differs")
    return bytes(cpu.mem_read(FIELD_PIXELS, size)), bytes(cpu.mem_read(PRIMARY_PIXELS, size))


def render(original, arena, member, width, height, scroll):
    view = TacticalViewport(width, height, arena_columns(arena))
    require(width*height <= PRIMARY_PIXELS-FIELD_PIXELS, "viewport exceeds dedicated emulator surfaces")
    require(0 <= scroll <= view.max_scroll_x, "scroll exceeds available arena")
    expected, calls = expected_pixels(view, arena, member, scroll)
    # Keep distinguishable source/destination padding around the copy. A
    # leaking full-width or full-height copy must fail even on black terrain.
    initial = bytearray([0xb7]) * len(expected)
    for row in range(view.arena.top, view.arena.bottom+1):
        begin = row*width+view.arena.left
        initial[begin:begin+view.arena.width] = bytes(view.arena.width)
    field, primary = native_pixels(original, arena, member, view, scroll, calls, bytes(initial))
    for row in range(view.arena.top, view.arena.bottom+1):
        begin = row*width+view.arena.left
        initial[begin:begin+view.arena.width] = expected[begin:begin+view.arena.width]
    require(field == initial and primary == expected, "native field/primary pixels differ from S32 oracle")
    return primary, dict(canvas=[width,height], world_columns=view.world_columns, visible_columns=view.visible_columns,
                         scroll_x=scroll, full_tile_calls=len(calls), field_rect=[32,16,view.arena.right,463],
                         indexed_sha256=sha(primary))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-dir", required=True, type=Path)
    parser.add_argument("--arena", default="FAJNE3.MAB")
    parser.add_argument("--theme", type=int, choices=(1,2,3), default=1)
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--scroll-x", type=int, default=0)
    parser.add_argument("--png", type=Path, help="new local PNG outside the repository and game installation")
    args = parser.parse_args()
    original, arena, member, palette = load_inputs(args.game_dir, args.arena, args.theme)
    pixels, report = render(original, arena, member, args.width, args.height, args.scroll_x)
    if args.png:
        from PIL import Image
        output = args.png.resolve()
        require(output.suffix.lower() == ".png" and not any(output.is_relative_to(root) for root in
                (ROOT, args.game_dir.resolve())), "use a dedicated external PNG path")
        img = Image.frombytes("P", (args.width, args.height), pixels)
        img.putpalette(palette)
        with output.open("xb") as stream:
            img.save(stream, format="PNG")
    print(json.dumps(dict(stage="battle-terrain-viewport-validation", arena=args.arena.upper(), theme=args.theme,
                          preview_palette="GFX/MAP.PAL", attached_runtime_palette_verified=False,
                          arena_sha256=sha(arena), member_sha256=sha(member), **report), indent=2))


if __name__ == "__main__":
    main()
