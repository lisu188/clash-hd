#!/usr/bin/env python3
"""Source-only checks, with optional original-bound per-preset byte verification."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import struct
import sys
import unittest
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.patcher import hd_multires_complete_slots as slots
from src.patcher import pe_extension as pe
from test_pe_extension import independent_image, rebase


class SourceTests(unittest.TestCase):
    def test_exact_input_and_versioned_stage(self):
        self.assertNotEqual(slots.STAGE, slots.multires.stage("completehd"))
        self.assertTrue(slots.STAGE.endswith("-validation"))
        self.assertEqual(len(slots.RESOLUTIONS), 8)
        for resolution in ("800x600", "", None):
            with self.assertRaisesRegex(ValueError, "resolution"):
                slots.build_candidate(b"", resolution)
        with self.assertRaisesRegex(ValueError, "original executable"):
            slots.build_candidate(b"unknown", "1920x1080")

    def test_sources_include_slot_emitter_allocator_and_parent(self):
        sources = slots.source_hashes()
        for name in (slots.SOURCE, "src/patcher/framed_modal_slots.py",
                     "src/patcher/owned_modal_all_presets_emit.py",
                     "src/patcher/pe_modal_slots_extension.py", slots.multires.SOURCE):
            self.assertEqual(sources[name], hashlib.sha256((ROOT / name).read_bytes()).hexdigest())

    def test_probe_preserves_nonexecuting_descriptor_ranges(self):
        class Section:
            rva, raw_size, characteristics = 0x1000, 0x200, pe.RX_CODE

        class View:
            image_base, headers_size, sections = 0x400000, 0x400, (Section(),)
            def file_offset(self, rva, count):
                if (rva, count) != (0x2200, 7):
                    raise ValueError("unexpected read")
                return 0x1600

        reads = slots._descriptor_reads(View(), [dict(rva=0, bytes=20), dict(rva=0x1000, bytes=4),
                                                  dict(rva=0x2200, bytes=7)])
        self.assertEqual(reads.splitlines(), ["dwo(00402200)", "wo(00402204)", "by(00402206)"])

    def test_return_preserves_native_comparison_and_uses_four_disjoint_bands(self):
        from src.patcher import framed_modal_canvas as canvas
        from src.patcher import hd_multires_return_frame as repaint
        from src.patcher import partial_tile_clip as clip
        from src.patcher.framed_viewport import FramedViewport

        bundle = SimpleNamespace(base_va=0x5C8000, code=b"\xc3", relocations=())
        entries = {"draw_frame": 0x560100, "frame_presentation.present_frame_bands": 0x560200}
        owner = dict(state_va=0x596000, modal_state_offsets=canvas.STATE, base_candidate={"entry_vas": entries})
        layout = FramedViewport(1920, 1080)
        code, relocations, contract = repaint.emit(bundle, owner, pe, clip, canvas, layout)
        self.assertEqual(code[0], 0xC3)
        self.assertEqual(contract["entry_va"], bundle.base_va + 1)
        self.assertEqual(struct.unpack_from("<I", code, len(code)-4)[0], contract["entry_va"])
        self.assertIn(repaint.NATIVE_COMPARE, code)
        self.assertEqual([r.target for r in relocations if r.kind == "rel32"],
                         [entries["draw_frame"], entries["frame_presentation.present_frame_bands"], repaint.RETURN_SITE + 7])
        self.assertEqual(contract["frame_bands_inclusive"], [list(rect.as_tuple()) for rect in layout.frame_bands])


def original_check(original, resolution):
    case = unittest.TestCase()
    image, metadata, probe = slots.build_candidate(original, resolution)
    parent = metadata["predecessor"]
    ext = metadata["slot_extension"]
    case.assertEqual(parent["profile"], "completehd")
    case.assertEqual(metadata["predecessor_candidate_sha256"], ext["input_sha256"])
    case.assertEqual(ext["output_sha256"], hashlib.sha256(image).hexdigest())
    case.assertEqual(metadata["probe_sha256"], hashlib.sha256(probe.encode()).hexdigest())
    case.assertEqual(ext["removed_highlow"], [])
    case.assertEqual(metadata["bounded_world"], parent["bounded_world"])
    case.assertTrue(metadata["bounded_small_world_integrated"])
    case.assertTrue(all(not metadata[k] for k in ("runtime_verified", "manual_input_proof", "promotion_ready")))
    view = pe.inspect_pe(image)
    case.assertEqual(len(view.sections), 12)
    case.assertEqual(view.sections[-1].name.rstrip(b"\0"), b".hdslots")
    offset = view.file_offset(slots.SLOT_SITE - view.image_base, 5)
    case.assertEqual(image[offset], 0xE8)
    target = slots.SLOT_SITE + 5 + struct.unpack_from("<i", image, offset + 1)[0]
    case.assertEqual(target, metadata["slot_entries"]["slot_blit"])
    case.assertEqual([int(h["va"]) for h in ext["hooks"]], [slots.SLOT_SITE])
    case.assertEqual(bytes.fromhex(ext["hooks"][0]["old_hex"]), bytes.fromhex("e8d0f8fcff"))
    contract = metadata["probe_contract"]
    case.assertEqual(probe.count(contract["acceptance_marker"]), 1)
    case.assertIn("revision=" + slots.REVISION, contract["acceptance_marker"])
    case.assertTrue(set((r["rva"], r["bytes"]) for r in parent["probe_contract"]["checked_ranges"])
                    <= set((r["rva"], r["bytes"]) for r in contract["checked_ranges"]))
    print(f"{resolution} {metadata['candidate_sha256']} {metadata['probe_sha256']}", flush=True)


def check_return_cpu(mapped, metadata, delta):
    import unicorn
    from unicorn import x86_const as x86
    from src.patcher import hd_multires_return_frame as repaint
    from src.patcher import framed_modal_canvas as canvas
    from src.patcher import partial_tile_clip as clip

    case = unittest.TestCase()
    contract = metadata["return_frame"]
    registers = [x86.UC_X86_REG_EAX, x86.UC_X86_REG_EBX, x86.UC_X86_REG_ECX,
                 x86.UC_X86_REG_EDX, x86.UC_X86_REG_ESI, x86.UC_X86_REG_EDI, x86.UC_X86_REG_EBP]
    for leave, fault, painter_result, flag, expected in ((1, 0, 1, 0, ["draw", "present"]),
            (1, 0, 0, 1, ["draw"]), (1, 1, 1, 0, []), (0, 0, 1, 1, [])):
        base, stack = 0x400000 + delta, 0x20000000
        cpu = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
        cpu.mem_map(base, len(mapped))
        cpu.mem_write(base, bytes(mapped))
        cpu.mem_map(stack, 0x2000)
        def word(address, value):
            cpu.mem_write(address + delta, struct.pack("<I", value))
        state = metadata["modal_state_va"]
        word(state + canvas.STATE["leave_status"], leave)
        word(state + canvas.STATE["fault"], fault)
        word(clip.RENDER_HOOK_GLOBAL, repaint.MAP_REDRAW + delta)
        word(repaint.NATIVE_FLAG, flag)
        initial = [0x10000 + index * 0x311 for index in range(len(registers))]
        for reg, value in zip(registers, initial):
            cpu.reg_write(reg, value)
        cpu.reg_write(x86.UC_X86_REG_ESP, stack + 0x1000)
        seen = []
        def call_fixture(uc, address, size, user_data):
            if address in (contract["draw_frame_va"] + delta, contract["present_bands_va"] + delta):
                kind = "draw" if address == contract["draw_frame_va"] + delta else "present"
                if kind == "present":
                    case.assertEqual(uc.reg_read(x86.UC_X86_REG_EAX), 1)
                seen.append(kind)
                esp = uc.reg_read(x86.UC_X86_REG_ESP)
                ret = struct.unpack("<I", uc.mem_read(esp, 4))[0]
                for reg in registers:
                    uc.reg_write(reg, 0xFEED)
                uc.reg_write(x86.UC_X86_REG_EAX, painter_result if kind == "draw" else 1)
                uc.reg_write(x86.UC_X86_REG_ESP, esp + 4)
                uc.reg_write(x86.UC_X86_REG_EIP, ret)
        cpu.hook_add(unicorn.UC_HOOK_CODE, call_fixture)
        stop = repaint.RETURN_SITE + len(repaint.NATIVE_COMPARE) + delta
        cpu.emu_start(repaint.RETURN_SITE + delta, stop, count=256)
        case.assertEqual((cpu.reg_read(x86.UC_X86_REG_EIP), cpu.reg_read(x86.UC_X86_REG_ESP)), (stop, stack+0x1000))
        case.assertEqual([cpu.reg_read(reg) for reg in registers], initial)
        case.assertEqual(bool(cpu.reg_read(x86.UC_X86_REG_EFLAGS) & 0x40), flag == 0)
        case.assertEqual(seen, expected)


def combined_check(original, resolution, cpu):
    from src.patcher import hd_multires_minimap_relocation as minimap

    case = unittest.TestCase()
    stage = slots.multires.STABLE_STAGE + "-completehd-combined-test-validation"
    image, metadata, inherited = slots.build_relocated_layers(original, resolution, stage=stage)
    parent = metadata["predecessor"]
    case.assertEqual(metadata["minimap_relocation"]["predecessor_candidate_sha256"], parent["candidate_sha256"])
    case.assertEqual(metadata["slot_extension"]["input_sha256"], metadata["minimap_relocation"]["candidate_sha256"])
    case.assertEqual(metadata["slot_extension"]["output_sha256"], metadata["return_frame"]["input_sha256"])
    case.assertEqual(metadata["return_frame"]["output_sha256"], hashlib.sha256(image).hexdigest())
    case.assertEqual(hashlib.sha256(inherited.encode()).hexdigest(), parent["probe_sha256"])
    case.assertTrue(metadata["initial_probe_pending"])
    case.assertNotIn("probe_sha256", metadata)
    memory, _, fixups, _ = independent_image(image)
    case.assertNotIn(minimap.DISPLACED, fixups)
    case.assertTrue(set(minimap.ABSOLUTE_FIELDS) <= set(fixups))
    for delta in (0, 0x30000):
        mapped = rebase(memory, fixups, delta)
        for field in minimap.ABSOLUTE_FIELDS:
            case.assertEqual(struct.unpack_from("<I", mapped, field)[0], struct.unpack_from("<I", memory, field)[0] + delta)
        slot = slots.SLOT_SITE - 0x400000
        case.assertEqual(mapped[slot], 0xE8)
        case.assertEqual(slots.SLOT_SITE + 5 + struct.unpack_from("<i", mapped, slot + 1)[0] + delta,
                         metadata["slot_entries"]["slot_blit"] + delta)
        if cpu:
            check_return_cpu(mapped, metadata, delta)
    print(f"{resolution} combined {metadata['candidate_sha256']}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path)
    parser.add_argument("--resolution", choices=slots.RESOLUTIONS, action="append")
    parser.add_argument("--combined", action="store_true", help="also check the relocated composite at two load bases")
    parser.add_argument("--cpu", action="store_true", help="execute the installed map-return code with Unicorn")
    args = parser.parse_args()
    if (args.resolution or args.combined) and not args.original:
        parser.error("--resolution and --combined require --original")
    if args.cpu and not args.combined:
        parser.error("--cpu requires --combined")
    outcome = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(SourceTests))
    if not outcome.wasSuccessful():
        raise SystemExit(1)
    if args.original:
        original = args.original.read_bytes()
        for selected in args.resolution or slots.RESOLUTIONS:
            original_check(original, selected)
            if args.combined:
                combined_check(original, selected, args.cpu)
