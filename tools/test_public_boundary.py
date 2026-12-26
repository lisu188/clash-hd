"""Synthetic tests for the source-only Git publication check."""

from __future__ import annotations

import importlib.util
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    "public_boundary", Path(__file__).with_name("check-public-boundary.py")
)
boundary = importlib.util.module_from_spec(spec)
spec.loader.exec_module(boundary)
PRIVATE_REPOSITORY = b"lisu188/" + b"clash-assets"


class ContentTests(unittest.TestCase):
    def examine(self, content: bytes, path: str = "code.py"):
        stream = io.BytesIO(content + b"next")
        result = boundary.inspect(stream, len(content), path)
        self.assertEqual(stream.read(), b"next")
        return result

    def test_blocked_paths(self):
        for name in (
            "CaPTUrEs/image.txt", "RUNTIME/file", "CLOUD/FIXTURES/manifest.md",
            r"retail\archive", "../test", "C:/file.py", "image.InDeXeD8",
            "art.png", "new.DLL", "ghidra-out/result.md", "movie.WebM",
            "world/slot.CHDSAV", "local/game.pml", "local/demo.cue", "tools/demo.obj",
            "dev/CLASH95.asm", "raw/Clash95.c", "local/selected_decompilation/log.py",
            "local/runtime/readme.md", "sub/cloud/fixtures/game.md", "local/a.gzf",
            "local/old-ghidra-out/foo.txt", "source/slot.fac.", "local/file.zip ", "./source.py",
        ):
            with self.subTest(path=name):
                self.assertIsNotNone(boundary.blocked_path(name))
        self.assertIsNone(boundary.blocked_path("tools/runtime_guard.py"))

    def test_utf8_split_across_chunks(self):
        split = b" " * (boundary.CHUNK - 1) + "\u00d7".encode()
        self.assertIsNone(self.examine(split))
        self.assertIsNone(self.examine(b"\xef\xbb\xbf# Source\n"))
        self.assertIsNone(self.examine(b""))
        self.assertIsNone(self.examine(b"a" * 2_500_000))

    def test_payloads_in_renamed_source_files(self):
        for payload in (
            b"PK\x03\x04", b"MZdemo", b"RIFFsound", b"GIF89a", b"\x7fELF",
            b"version https://git-lfs.github.com/spec/v1\noid sha256:0000\nsize 1\n",
            b"probable image\x00", b"\x89PNG", b"incomplete utf-8: \xe2\x82",
        ):
            with self.subTest(header=payload[:8]):
                self.assertIsNotNone(self.examine(payload + b"A" * (boundary.CHUNK + 1)))
        self.assertIsNotNone(self.examine(b"a" * 2_000_001 + b"\x00"))
        self.assertIsNotNone(self.examine(b"a" * 2_000_001 + b"\xc3"))

    def test_runtime_dependencies_at_large_offsets_and_block_edges(self):
        padding = b"." * (33 * boundary.CHUNK - 6)
        for marker in (
            b"repository: " + PRIVATE_REPOSITORY,
            b"git lfs pull --include='runtime/" + b"gog-32003",
        ):
            with self.subTest(marker=marker[:6]):
                self.assertIsNotNone(self.examine(padding + marker.upper(), "guide.md"))
        self.assertIsNotNone(self.examine(padding + PRIVATE_REPOSITORY, "download.yml"))
        self.assertIsNone(self.examine(b"Historic reference to " + PRIVATE_REPOSITORY, "record.md"))

    def test_disguised_assets_crossing_chunk_edges(self):
        for payload in (b"iVBORw0KGgo" + b"A" * 100, b"4d5a" + b"a" * 100, b"TVqQ" + b"A" * 100):
            with self.subTest(header=payload[:4]):
                padding = b"." * (boundary.CHUNK - 2)
                self.assertIsNotNone(self.examine(padding + payload))
        self.assertIsNotNone(self.examine(b"%PDF-1.6"))

    def test_short_reads_fail(self):
        with self.assertRaises(OSError):
            boundary.inspect(io.BytesIO(b"abc"), 4, "incomplete.txt")


class GitTests(unittest.TestCase):
    def setUp(self):
        # A caller may be a hook or a linked worktree with its own index.
        clean_env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        clean_env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        self.enterContext(patch.dict(os.environ, clean_env, clear=True))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.git("init", "--quiet")
        self.git("config", "core.autocrlf", "false")
        self.source = self.root / "sample file.txt"

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.root), *args]).decode().strip()

    def stage(self, content):
        self.source.write_bytes(content)
        self.git("add", "--", self.source.name)

    def test_staged_file_masked_by_unstaged_text_or_deletion(self):
        self.stage(b"MZ" + b"x" * (boundary.CHUNK + 1))
        self.source.write_bytes(b"ordinary text")
        self.assertEqual(boundary.check(self.root), ["index: binary file header: sample file.txt"])
        self.source.unlink()
        self.assertEqual(boundary.check(self.root), ["index: binary file header: sample file.txt"])

    def test_clean_index_with_unstaged_payload(self):
        self.stage(b"regular source")
        self.assertEqual(boundary.check(self.root), [])
        self.source.write_bytes(b"uncommitted\x00binary")
        self.assertEqual(boundary.check(self.root), ["working tree: binary data: sample file.txt"])

    def test_multiple_blobs_stay_aligned(self):
        self.stage(b"\x00" + b"A" * (2 * boundary.CHUNK))
        other = self.root / "second.py"
        other.write_bytes(b"\xff")
        self.git("add", "--", other.name)
        self.assertEqual(boundary.check(self.root), [
            "index: binary data: sample file.txt",
            "index: source is not UTF-8: second.py",
        ])

    def test_staged_symlink_without_platform_privileges(self):
        self.stage(b"target")
        oid = self.git("rev-parse", ":" + self.source.name)
        self.git("update-index", "--add", "--cacheinfo", "120000", oid, "link")
        self.assertEqual(boundary.check(self.root), ["expected a resolved regular source file: link"])


if __name__ == "__main__":
    unittest.main()
