"""Verify the integrated menu, two landscapes and native restore result in RAM."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.launcher.package_resources import SOURCE_FILES
from src.patcher.pe_extension import inspect_pe
from src.world200 import candidate, native_start, xl_candidate as xl, xl_generator as maps
from src.world200.xl_start import MINIMAP
from tools.test_xl_pairs import DELTAS, Session, published, word

ORIGINAL = PARENT = None


class Contract(unittest.TestCase):
    def test_inventory_and_separate_validation_identity(self):
        sources = xl.source_hashes()
        self.assertIn("src/world200/xl_candidate.py", sources)
        self.assertFalse(set(sources).difference(SOURCE_FILES))
        self.assertTrue(xl.STAGE.endswith("-validation"))
        self.assertNotEqual(xl.STAGE, candidate.STAGE)
        self.assertEqual(xl.PARENT_SHA256, candidate.parent.CANDIDATE_SHA256)
        self.assertRegex(xl.CANDIDATE_SHA256, r"^[a-f0-9]{64}$")

    def test_wrong_retail_image_never_reaches_a_constructor(self):
        with self.assertRaisesRegex(ValueError, "original executable"):
            xl.build_candidate(b"MZ", b"MZ")


class Restore(Session):
    """Model the final minimap allocation, leaving LoadGame in the image."""

    minimap = 0

    def callback(self, cpu, address, length, user):
        if address == 0x40D330 + self.delta:
            self.write(MINIMAP + self.delta, word(self.minimap))
        super().callback(cpu, address, length, user)


class Integrated(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if ORIGINAL is None:
            raise unittest.SkipTest("local --original and --parent required")
        cls.original, cls.parent = ORIGINAL.read_bytes(), PARENT.read_bytes()
        build = xl.build_candidate(cls.original, cls.parent)
        cls.plan, cls.image = build.plan, build.image

    def test_exact_replay_and_startup(self):
        plan = self.plan
        rows = plan.records(self.image)
        self.assertTrue(all(r["stage"] == xl.STAGE and r["reason"] for r in rows))
        self.assertTrue(all(r["va"] == r["rva"] + plan.pe.image_base for r in rows))
        candidate._replay(self.original, self.parent, self.image, rows)
        reverse = bytearray(self.image)
        for r in reversed(rows):
            at = r["file_offset"]
            after = bytes.fromhex(r["new_hex"])
            self.assertEqual(reverse[at:at+len(after)], after)
            reverse[at:at+len(after)] = bytes.fromhex(r["old_hex"])
        self.assertEqual(reverse, self.parent)
        self.assertEqual(hashlib.sha256(self.image).hexdigest(), xl.CANDIDATE_SHA256)
        self.assertLessEqual(len(self.image), 4 * 1024 * 1024)
        self.assertEqual(self.image[:2], b"MZ")
        offset = plan.pe.file_offset(0x13E7, 0x1B3)
        self.assertEqual(self.image[offset:offset+0x1B3], self.parent[offset:offset+0x1B3])
        self.assertEqual(len(plan.edits), len({e.va for e in plan.edits}))

    def test_both_embedded_landscapes_and_working_memory(self):
        view = inspect_pe(self.image)
        code, data = view.sections[-2:]
        self.assertLessEqual(code.raw_size, 0x40000)
        self.assertLess(data.raw_size, 0x400000)
        self.assertLess(data.raw_size, data.virtual_size)
        self.assertEqual(code.characteristics & 0xA0000000, 0x20000000)
        self.assertEqual(data.characteristics & 0xA0000000, 0x80000000)
        symbols = self.plan.symbols
        for entry in maps.CATALOG:
            rva = symbols[f"xl_terrain_{entry.map_id}"] - view.image_base
            start = view.file_offset(rva, 560000)
            world = maps.generate_layout(entry.map_id).to_world_buffers()
            self.assertEqual(self.image[start:start+560000], native_start.transpose_cells(world.terrain, 14))
        for symbol in ("xl_binary", "xl_facts", "xl_expected", "xl_lobby"):
            rva = symbols[symbol] - view.image_base
            self.assertGreaterEqual(rva, data.rva + data.raw_size)
            self.assertTrue(view.contains_memory(rva))

    def test_changed_parent_or_image_rejected(self):
        with self.assertRaisesRegex(ValueError, "parent SHA"):
            xl.build_candidate(self.original, self.parent[:-1] + bytes([self.parent[-1] ^ 1]))
        changed = bytearray(self.image)
        changed[-513] ^= 1
        with patch.object(xl, "_assemble", return_value=self.plan), \
                patch.object(self.plan, "build", return_value=bytes(changed)):
            with self.assertRaisesRegex(ValueError, "integrated XL image"):
                xl.build_candidate(self.original, self.parent)

    def test_minimap_failure_cannot_enter_play_then_same_row_retries(self):
        for delta in DELTAS:
            m = Restore(self.plan, delta, self.image)
            m.files.update(published(0))
            m.files.update(published(1))
            self.assertEqual(m.dword(m.sym["xl_last_map"]), 20)
            for mode, surface, success in ((0, 0, 1), (1, 0, 0), (1, 1, 1), (0, 0, 1)):
                self.assertEqual(m.call("freeze", 3, mode), 1)
                m.minimap = surface
                self.assertEqual(m.load(mode), success)
                self.assertEqual(m.dword(m.sym["xl_frozen_valid"]), 0)
                self.assertEqual(m.dword(m.sym["xl_last_map"]), 20)
                self.assertFalse(m.handles)
            self.assertEqual(m.presented, 4)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--original", type=Path)
    parser.add_argument("--parent", type=Path)
    args, rest = parser.parse_known_args()
    if bool(args.parent) != bool(args.original):
        parser.error("--original and --parent are required together")
    ORIGINAL, PARENT = args.original, args.parent
    unittest.main(argv=[sys.argv[0], *rest])
