"""World200 release boundary. Optional local fixture checks never launch a process."""
from __future__ import annotations

import argparse
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.world200 import candidate as recipe, publication
from src.patcher.pe_extension import _old_relocations, inspect_pe

ORIGINAL = PARENT = None


class SourceBoundary(unittest.TestCase):
    def test_exact_parent_recipe_sources(self):
        actual = recipe.source_hashes()
        self.assertTrue(all(f"src/world200/{n}.py" in actual for n in recipe.SOURCES))
        self.assertEqual(len(set(recipe.MODULES)), 7)
        with patch.object(recipe.parent, "source_hashes", return_value={"example": "0"*64}):
            with self.assertRaises(ValueError):
                recipe.source_hashes()

    def test_wrong_original_and_missing_contract_are_rejected(self):
        with self.assertRaises(ValueError):
            recipe.build_candidate(b"MZ", seed=3)
        for obj in ({}, None, {"stage": recipe.STAGE}):
            with self.assertRaises(ValueError):
                recipe._identity(b"MZ", obj)

    def test_output_must_be_isolated_and_reserved(self):
        for path in (Path("relative"), publication.OUTPUT, publication.OUTPUT / "dir/../saves",
                     publication.REPOSITORY / "run", Path("C:/Clash/world200")):
            with self.subTest(path=path), self.assertRaises(ValueError):
                publication.checked_directory(path)
        disk = type("Disk", (), dict(total=1000, free=115))()
        with patch.object(publication.shutil, "disk_usage", return_value=disk):
            publication.reserve(Path.cwd(), 14)
            with self.assertRaises(ValueError):
                publication.reserve(Path.cwd(), 15)


class LocalCandidate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if ORIGINAL is None:
            raise unittest.SkipTest("requires --original and --parent supplied by the owner")
        cls.original, cls.parent = ORIGINAL.read_bytes(), PARENT.read_bytes()
        cls.image, cls.meta = recipe.build_candidate(cls.original, seed=13, parent_image=cls.parent)
        cls.pe = inspect_pe(cls.image)

    def test_detached_and_embedded_selectors(self):
        self.assertEqual(self.meta["generator_revision"], recipe.landscape.REVISION)
        self.assertIn("src/world200/landscape.py", self.meta["source_hashes"])
        for k, bad in [("seed", 14), ("seed", True), ("world_size", [100, 100]),
                       ("recipe_revision", recipe.LEGACY_REVISION), ("generator_revision", recipe.GENERATOR_REVISION),
                       ("resume_slot", 0), ("validation_stage_only", 1), ("runtime_verified", True),
                       ("manual_input_proof", True), ("promotion_ready", True),
                       ("source_hashes", {}), ("stage", "stable"), ("probe_contract", {})]:
            with self.subTest(k=k), self.assertRaises(ValueError):
                recipe._identity(self.image, self.meta | {k: bad})
        resumed, metadata = recipe.build_candidate(
            self.original, seed=13, resume_slot=10, parent_image=self.parent)
        self.assertNotEqual(resumed, self.image)
        self.assertEqual(metadata["resume_slot"], 10)
        with self.assertRaises(ValueError):
            recipe._identity(resumed, metadata | {"resume_slot": None})
        with self.assertRaises(ValueError):
            recipe.build_candidate(self.original, seed=13, parent_image=self.parent[:-1])

    def test_v3_terrain_cannot_be_relabelled_as_an_older_seed_layout(self):
        sources = self.meta["source_hashes"].copy()
        del sources["src/world200/landscape.py"]
        forged = dict(self.meta, recipe_revision=recipe.LEGACY_REVISION, source_hashes=sources,
                      generator_revision=recipe.GENERATOR_REVISION)
        with self.assertRaisesRegex(ValueError, "terrain differs"):
            recipe._identity(self.image, forged)

    def test_manifest_binds_edits_and_both_appended_sections(self):
        edits = self.meta["stage_edits"]
        for key, bad in (("stage", ""), ("group", "other"), ("reason", ""), ("file_offset", 123),
                         ("rva", 0), ("va", 123), ("old_hex", "ab"*5), ("new_hex", "ff"*5)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                recipe._identity(self.image, self.meta |
                                 {"stage_edits": [edits[0] | {key: bad}, *edits[1:]]})
        for altered in (edits[1:], edits[:-1], [edits[0], *edits]):
            with self.assertRaises(ValueError):
                recipe._identity(self.image, self.meta | {"stage_edits": altered})

    def dumps(self, base):
        output = {}
        for row in self.meta["probe_contract"]["checked_ranges"]:
            rva, n = row["rva"], row["bytes"]
            pos = self.pe.file_offset(rva, n) if rva else 0
            output[rva] = bytearray(self.image[pos:pos+n])
        for rva in _old_relocations(self.image, self.pe)[1]:
            for start, section in output.items():
                if start <= rva <= start + len(section) - 4:
                    ptr, = struct.unpack_from("<I", section, rva - start)
                    struct.pack_into("<I", section, rva - start, ptr + base - self.pe.image_base)
                    break
        return {rva: bytes(data) for rva, data in output.items()}

    def test_verify_every_loaded_range_at_both_bases(self):
        for base in (self.pe.image_base, self.pe.image_base + 0x500000):
            dumps = self.dumps(base)
            result = recipe.verify_loaded(self.image, self.meta, base, dumps)
            self.assertEqual(result["verified_bytes"], sum(map(len, dumps.values())))
            self.assertIn(self.meta["candidate_sha256"], result["marker"])
            for start, content in dumps.items():
                damaged = content[:-1] + bytes([content[-1] ^ 1])
                with self.subTest(start=start, base=base), self.assertRaises(ValueError):
                    recipe.verify_loaded(self.image, self.meta, base, dumps | {start: damaged})
            for bad in (dumps | {0: b""}, dumps | {3: b""}, {}, {**dumps, 0: bytearray(dumps[0])}):
                with self.assertRaises(ValueError):
                    recipe.verify_loaded(self.image, self.meta, base, bad)
            with self.assertRaises(ValueError):
                recipe.verify_loaded(self.image, self.meta, base + 1, dumps)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--parent", type=Path)
    parser.add_argument("--original", type=Path)
    selected, rest = parser.parse_known_args()
    ORIGINAL, PARENT = selected.original, selected.parent
    if (ORIGINAL is None) != (PARENT is None):
        parser.error("supply both --original and --parent")
    unittest.main(argv=[sys.argv[0], *rest])
