"""Exercise the actual physical tactical poll calls and source-bound command geometry on x86."""

import argparse
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_v2 as native_present
from src.patcher import battle_hd_complete_facilities as combined
from src.patcher import battle_hd_complete_facilities_list as combined_list
from hd_layout_asset_composition import decode_sprite
from modal_primary_surface_audit import resource_member
import action_bar_surface_audit as buttons


def check(image, archive, stage=native_present):
    import unicorn as uc
    from unicorn import x86_const as x

    pe = stage.pe
    pe._identity(image, stage.CANDIDATE_SHA256, "physical tactical executable")
    pe._identity(archive, buttons.RESOURCE_SHA256, "native command artwork")
    graphics = resource_member(archive, ("GFX", "BATTLE", "BUTTONS.S32"))
    view = pe.inspect_pe(image)
    m = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
    m.mem_map(view.image_base, view.image_size)
    m.mem_write(view.image_base, image[: view.headers_size])
    for section in view.sections:
        if section.raw_size:
            m.mem_write(
                view.image_base + section.rva,
                image[section.raw_offset : section.raw_offset + section.raw_size],
            )
    m.mem_map(0x700000, 0x14000)

    def put(at, value):
        m.mem_write(at, struct.pack("<I", value))

    put(0x532048, 0x700000)
    put(0x532050, 0x702000)
    put(0x526A24, 1)
    m.mem_write(0x54512C, b"\x06")
    for i in range(13):
        sprite = decode_sprite(graphics, i)
        at = 0x703000 + i * 16
        put(0x702000 + 4 * i, at)
        m.mem_write(at, struct.pack("<HH", sprite.width, sprite.height))
    marks = []

    def watch(cpu, pc, size, context):
        if pc in (0x419C28, 0x419DF5, 0x42CBC1, 0x42CBB8, 0x460EA0):
            marks.append(
                (
                    pc,
                    cpu.reg_read(x.UC_X86_REG_EBX),
                    cpu.reg_read(x.UC_X86_REG_ESI),
                    cpu.reg_read(x.UC_X86_REG_EDI),
                )
            )
            cpu.emu_stop()

    m.hook_add(uc.UC_HOOK_CODE, watch)

    def start(at, px, py):
        marks.clear()
        put(0x544CFC, px << 6)
        put(0x544D00, py << 6)
        m.reg_write(x.UC_X86_REG_EAX, 0x514B78)
        m.reg_write(x.UC_X86_REG_ESP, 0x712000)
        m.emu_start(at, 0x713000, count=10000)
        pe._require(len(marks) == 1, "native tactical poll did not reach a verified decision")
        return marks[0]

    pe._require(start(0x42F2F5, 0, 0)[0] == 0x460EA0, "battle present was recentered")
    grid_trials = 0
    for width in (14, 16, 20):
        put(0x700000 + 804, width)
        put(0x700000 + 800, 7)
        right = 32 + 64 * width
        for px, py, expected in (
            (32, 16, (0, 0)),
            (right - 1, 463, (width - 1, 6)),
            (31, 16, None),
            (32, 15, None),
            (right, 463, None),
            (32, 464, None),
            (1760, 900, None),
        ):
            pc, _, cx, cy = start(0x42E4ED, px, py)
            pe._require(
                (cx, cy) == expected if pc == 0x42CBC1 else pc == 0x42CBB8 and expected is None,
                "tactical grid bounds differ",
            )
            grid_trials += 1
    offsets = []
    for index in range(6):
        table = 0x514B78 + index * 53
        ox, oy = struct.unpack("<ii", m.mem_read(table, 8))
        sprite = decode_sprite(graphics, struct.unpack("<I", m.mem_read(table + 20, 4))[0])
        px, py = ox + sprite.width // 2, oy + sprite.height // 2
        pc, descriptor, _, _ = start(0x42E501, px, py)
        pe._require(pc == 0x419C28 and descriptor == table, "native command poll selected another descriptor")
        offsets.append(dict(index=index, anchor=[ox, oy], interior=[px, py], native_descriptor_va=hex(table)))
    pe._require(start(0x42E501, 960, 700)[0] == 0x419DF5, "inert physical canvas admitted a command")
    return dict(
        candidate_sha256=stage.CANDIDATE_SHA256,
        stage=stage.STAGE,
        grid_boundary_trials=grid_trials,
        physical_commands=offsets,
        unused_canvas_rejected=True,
        native_present_reached=True,
        evidence="original-backed Unicorn CPU at the real three native call sites; stops before command side effects",
        live_clicks=False,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--original", required=True, type=Path)
    issued = cli.add_mutually_exclusive_group(required=True)
    issued.add_argument("--initial-candidate", type=Path)
    issued.add_argument("--combined-candidate", type=Path)
    cli.add_argument("--art-archive", required=True, type=Path)
    args = cli.parse_args()
    original = args.original.read_bytes()
    native_present.pe._identity(original, native_present.pe.ORIGINAL_SHA256, "retail executable")
    if args.combined_candidate:
        image = args.combined_candidate.read_bytes()
        stage = combined_list if combined_list.pe._sha(image) == combined_list.CANDIDATE_SHA256 else combined
    else:
        image, _ = native_present.restore_native(original, args.initial_candidate.read_bytes())
        stage = native_present
    print(json.dumps(check(image, args.art_archive.read_bytes(), stage), indent=2))
