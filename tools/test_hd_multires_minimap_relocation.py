"""Synthetic PE32 regressions; --index-root additionally executes 32 original-derived candidates in RAM."""
from __future__ import annotations

import hashlib
import argparse
import json
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.patcher import hd_multires_minimap_relocation as repair
from test_pe_extension import independent_image, rebase, synthetic_pe

INDEX_ROOT = None


def fixture(slack):
    """Two sparse synthetic sections at the detour RVAs, with a final HIGHLOW table."""
    data = bytearray(synthetic_pe()[:0x400]) + bytearray(0x1800)
    pe, opt = 0x70, 0x88
    data[pe + 6:pe + 8] = (2).to_bytes(2, "little")
    struct.pack_into("<I", data, opt + 4, 0x1800)
    struct.pack_into("<I", data, opt + 56, 0xEA000)
    for index, (name, rva, size, offset) in enumerate(((b".text", 0xD000, 0x800, 0x400),
                                                        (b".fixture", 0xE9000, 0x1000, 0xC00))):
        struct.pack_into("<8sIIIIIIHHI", data, opt + 224 + index * 40, name, size, rva, size, offset,
                         0, 0, 0, 0, repair.pe.RX_CODE)
    old_table = struct.pack("<IIHH", 0xD000, 12, 0x3504, 0x3564)
    end = len(data) - slack
    data[end - len(old_table):end] = old_table
    struct.pack_into("<II", data, opt + 136, 0xE9000 + end - len(old_table) - 0xC00, len(old_table))
    data[0x960:0x968] = repair.clip.MINIMAP_CLIP_HOOK
    data[0x1580:0x15C0] = repair.clip.MINIMAP_CLIP_CAVE
    return bytes(data)


class MinimapRelocationTests(unittest.TestCase):
    def test_padding_and_full_final_section_rebase_all_three_operands(self):
        for slack, growth in ((64, 0), (0, 512)):
            with self.subTest(slack=slack):
                image = fixture(slack)
                result, records = repair._relocate_table(image, "synthetic-validation")
                self.assertEqual(len(result) - len(image), growth)
                old_memory, _, old_fixups, _ = independent_image(image)
                new_memory, _, new_fixups, _ = independent_image(result)
                self.assertEqual(set(old_fixups) - set(new_fixups), {0xD564})
                self.assertEqual(set(new_fixups) - set(old_fixups), {0xE9984, 0xE998B, 0xE9992})
                for delta in (0x30000, 0x1000000):
                    loaded = rebase(new_memory, new_fixups, delta)
                    self.assertEqual(loaded[0xD560:0xD568], old_memory[0xD560:0xD568])
                    for field, value in ((0xE9984, 0x5202E4), (0xE998B, 0x523344), (0xE9992, 0x523348)):
                        self.assertEqual(struct.unpack_from("<I", loaded, field)[0], value + delta)
                replay = bytearray(image)
                for record in records:
                    old, new = bytes.fromhex(record["old_hex"]), bytes.fromhex(record["new_hex"])
                    at = record["offset"]
                    self.assertEqual(replay[at:at + len(old)], old)
                    replay[at:at + len(old)] = new
                self.assertEqual(replay, result)

    def test_old_code_relocation_and_padding_drift_fail(self):
        for offset in (0x960, 0x1582, -69, -1):
            image = bytearray(fixture(64))
            image[offset] ^= 1
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                repair._relocate_table(bytes(image), "synthetic-validation")

    def test_published_parent_hashes_match_and_an_unrelated_image_is_rejected(self):
        rows = json.loads((ROOT / "reports/hd-multires-standalone-restart-20261103.json").read_bytes())["cells"]
        self.assertEqual(repair.PARENT_SHA256, {row["cell_id"]: row["candidate_sha256"] for row in rows})
        image = fixture(64)
        fake = dict(profile="framed", resolution="1280x720", candidate_sha256=hashlib.sha256(image).hexdigest(),
                    stage=repair.multires.stage("framed"), recipe_revision="hd_multires_v1",
                    base_sha256=repair.clip.ORIGINAL_SHA256, original_sha256=repair.clip.ORIGINAL_SHA256)
        with self.assertRaisesRegex(ValueError, "exact v1 predecessor"):
            repair.repair_authenticated(image, fake, stage=fake["stage"].replace("-validation", "-v2-validation"))

    def test_native_minimap_tail_at_both_image_bases_in_all_successor_candidates(self):
        if INDEX_ROOT is None:
            self.skipTest("local-only: supply --index-root with retained original-derived candidates")
        for cell, expected_sha in repair.PARENT_SHA256.items():
            folder = INDEX_ROOT / cell
            image = (folder / "candidate.exe").read_bytes()
            self.assertEqual(hashlib.sha256(image).hexdigest(), expected_sha)
            metadata = json.loads((folder / "candidate.json").read_bytes())
            stage = metadata["stage"].removesuffix("-validation") + "-minimap-reloc-validation"
            fixed, _ = repair.repair_authenticated(image, metadata, stage=stage)
            memory, _, fixups, _ = independent_image(fixed)
            for delta in (0, 0x30000):
                with self.subTest(cell=cell, delta=delta):
                    self.check_minimap_native_return(rebase(memory, fixups, delta), delta)

    def check_minimap_native_return(self, image, delta):
        import unicorn
        from unicorn import x86_const as x86

        base, gd, stack, stop = 0x400000 + delta, 0x10000000, 0x20000000, 0x30000000
        cpu = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
        cpu.mem_map(base, len(image))
        cpu.mem_write(base, bytes(image))
        for addr, size in ((gd, 0x30000), (stack, 0x2000), (stop, 0x1000)):
            cpu.mem_map(addr, size)
        # A non-null synthetic game data block, player 0 and disabled minimap.
        # Exercise all three cave operands before returning through native code.
        cpu.mem_write(0x5202E4 + delta, struct.pack("<I", gd))
        cpu.mem_write(0x523344 + delta, struct.pack("<H", 700))
        cpu.mem_write(0x523348 + delta, struct.pack("<H", 214))
        esp = stack + 0x1000
        cpu.mem_write(esp, struct.pack("<I", stop))
        cpu.reg_write(x86.UC_X86_REG_ESP, esp)
        cpu.reg_write(x86.UC_X86_REG_ESI, 0x12345678)
        cpu.reg_write(x86.UC_X86_REG_EBP, 0x89ABCDEF)
        cpu.reg_write(x86.UC_X86_REG_EAX, 32)
        cpu.reg_write(x86.UC_X86_REG_EBX, 95)
        reads = set()

        def remember_read(cpu, access, addr, size, value, user_data):
            reads.add((addr, size))

        cpu.hook_add(unicorn.UC_HOOK_MEM_READ, remember_read)
        cpu.emu_start(base + repair.HOOK_RVA, stop, count=5000)
        self.assertEqual(cpu.reg_read(x86.UC_X86_REG_EIP), stop)
        self.assertEqual(cpu.reg_read(x86.UC_X86_REG_ESP), esp + 4)
        self.assertEqual(cpu.reg_read(x86.UC_X86_REG_ESI), 0x12345678)
        self.assertEqual(cpu.reg_read(x86.UC_X86_REG_EBP), 0x89ABCDEF)
        self.assertTrue({(0x5202E4 + delta, 4), (0x523344 + delta, 2), (0x523348 + delta, 2),
                         (gd + 0x23EC7, 4)}.issubset(reads))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--index-root", type=Path)
    args, rest = parser.parse_known_args()
    INDEX_ROOT = args.index_root
    unittest.main(argv=[sys.argv[0], *rest])
