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
        self.assertEqual(len(set(recipe.MODULES)), 8)
        with patch.object(recipe.parent, "source_hashes", return_value={"example": "0"*64}):
            with self.assertRaises(ValueError):
                recipe.source_hashes()

    def test_older_receipts_keep_their_own_reviewed_parent(self):
        *older, current = recipe.RECIPES.values()
        self.assertEqual(list(recipe.RECIPES)[-1], recipe.REVISION)
        self.assertEqual((current.stage, current.parent.CANDIDATE_SHA256), (recipe.STAGE, recipe.PARENT_SHA256))
        self.assertEqual([old.parent.CANDIDATE_SHA256[:8] for old in older], [
            "543240de", "543240de", "d803d70d", "2735900f", "a694dd9b", "a694dd9b", "fe98e208",
            "cf7ccf40", "f8017e64", "fa27547b", "de31739e", "de31739e", "d5aaf685", "8e007a53"])
        self.assertEqual([r.human_name for r in (*older[-4:], current)], ["Player", "Red", "Red", "Red", "Red"])
        self.assertEqual(len({r.stage for r in recipe.RECIPES.values()}), len(recipe.RECIPES) - 1)  # v1 and v2 share one
        for old in older:
            self.assertNotEqual(old.stage, current.stage)
            self.assertEqual(recipe._digest(recipe._json(old.parent.source_hashes())), old.parent_closure)
            self.assertTrue(old.parent.source_hashes().items() <= current.parent.source_hashes().items())

    def test_wrong_original_and_missing_contract_are_rejected(self):
        with self.assertRaises(ValueError):
            recipe.build_candidate(b"MZ", seed=3)
        for obj in ({}, None, {"stage": recipe.STAGE}, {"recipe_revision": "world200_completehd_1080_v9"},
                    {"recipe_revision": [recipe.REVISION]}):
            with self.assertRaises(ValueError):
                recipe._identity(b"MZ", obj)

    def test_output_must_be_isolated_and_reserved(self):
        for path in (Path("relative"), publication.OUTPUT, publication.OUTPUT / "dir/../saves",
                     publication.REPOSITORY / "run", Path("C:/Clash/world200")):
            with self.subTest(path=path), self.assertRaises(ValueError):
                publication.checked_directory(path)
        # A large drive with 1 GiB and 14 bytes left. Its size does not matter.
        self.assertGreaterEqual(publication.RESERVE, 1024**3)
        disk = type("Disk", (), dict(total=1024**5, free=publication.RESERVE + 14))()
        with patch.object(publication.shutil, "disk_usage", return_value=disk):
            publication.reserve(Path.cwd(), 14)
            with self.assertRaisesRegex(ValueError, "Not enough free space"):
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
        self.assertEqual(self.meta["generator_revision"], recipe.landscape_v4.REVISION)
        self.assertIn("src/world200/landscape_v4.py", self.meta["source_hashes"])
        names = self.meta["symbols"]["world200_player_names"]
        start = self.pe.file_offset(names - self.pe.image_base, 11)
        self.assertEqual(self.image[start:start + 11], b"Red" + bytes(8))
        for invalid in (names + 11, float(names), None):
            shifted = self.meta["symbols"] | {"world200_player_names": invalid}
            with self.subTest(address=invalid), self.assertRaisesRegex(ValueError, "player name differs"):
                recipe._identity(self.image, self.meta | {"symbols": shifted})
        for k, bad in [("seed", 14), ("seed", True), ("world_size", [100, 100]),
                       *(("recipe_revision", name) for name in recipe.RECIPES if name != recipe.REVISION),
                       ("generator_revision", recipe.GENERATOR_REVISION),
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

    def test_image_cannot_carry_a_complete_older_receipt(self):
        own = {k: v for k, v in self.meta["source_hashes"].items() if k.startswith("src/world200/")}
        for name, old in list(recipe.RECIPES.items())[:-1]:
            kept = {f"src/world200/{n}.py" for n in old.sources}
            forged = dict(self.meta, recipe_revision=name, stage=old.stage, generator_revision=old.generator,
                          parent_sha256=old.parent.CANDIDATE_SHA256, parent_stage=old.parent.STAGE,
                          parent_probe_sha256=old.parent.PROBE_SHA256,
                          source_hashes=old.parent.source_hashes() | {k: v for k, v in own.items() if k in kept},
                          stage_edits=[edit | {"stage": old.stage} for edit in self.meta["stage_edits"]])
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "recover the authenticated parent"):
                recipe._identity(self.image, forged)

    def test_name_must_match_even_when_parent_and_map_match(self):
        older = recipe.RECIPES["world200_completehd_1080_v11"]
        other = recipe.RECIPES[recipe.REVISION]._replace(human_name=older.human_name)
        with patch.dict(recipe.RECIPES, {recipe.REVISION: other}):
            with self.assertRaisesRegex(ValueError, "player name differs"):
                recipe._identity(self.image, self.meta)

    def test_terrain_must_match_the_declared_generator(self):
        generator = recipe.GENERATOR_REVISION
        other = recipe.RECIPES[recipe.REVISION]._replace(generator=generator)
        with patch.dict(recipe.RECIPES, {recipe.REVISION: other}):
            with self.assertRaisesRegex(ValueError, "terrain differs"):
                recipe._identity(self.image, self.meta | {"generator_revision": generator})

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
