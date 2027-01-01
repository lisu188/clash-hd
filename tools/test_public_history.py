"""Synthetic repositories only. No network, installed game or personal Git config."""
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location("public_history", Path(__file__).with_name("check-public-history.py"))
history = importlib.util.module_from_spec(spec)
spec.loader.exec_module(history)


class HistoryChecks(unittest.TestCase):
    def setUp(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        self.enterContext(patch.dict(os.environ, env, clear=True))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.git("init", "--quiet", "-b", "main")
        self.git("config", "user.name", "Local fixture")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "core.autocrlf", "false")
        (self.root / "source.txt").write_bytes(b"fixture\n")
        self.commit()

    def git(self, *args, data=None):
        return subprocess.check_output(["git", "-C", str(self.root), *args], input=data).decode().strip()

    def commit(self):
        self.git("add", "--all", "--", ".")
        self.git("commit", "--quiet", "-m", "Synthetic source")

    def violations(self):
        return "\n".join(history.check(self.root)[1])

    def test_clean_history_and_annotated_tag(self):
        self.git("tag", "-a", "sample", "-m", "Synthetic annotated tag")
        counts, problems = history.check(self.root)
        self.assertEqual(problems, set())
        self.assertEqual((counts["tag"], counts["commit"], counts["blob"]), (1, 1, 1))

    def test_old_binary_removed_at_tip(self):
        renamed = self.root / "ordinary.txt"
        renamed.write_bytes(b"MZ" + bytes(100))
        self.commit()
        renamed.unlink()
        self.commit()
        self.assertEqual(self.git("status", "--short"), "")
        self.assertIn("binary content", self.violations())

    def test_branch_only_payload_and_duplicate_blob_alias(self):
        self.git("switch", "--quiet", "-c", "experiment")
        (self.root / "copy.EXE").write_bytes(b"fixture\n")
        self.commit()
        self.git("switch", "--quiet", "main")
        self.assertFalse((self.root / "copy.EXE").exists())
        self.assertIn("restricted file 'copy.exe'", self.violations())

    def test_annotated_tag_only_and_lfs_pointer(self):
        self.git("switch", "--quiet", "--detach")
        (self.root / "f.md").write_bytes(b"version https://git-lfs.github.com/spec/v1\noid sha256:0000\nsize 9\n")
        self.commit()
        self.git("tag", "-a", "evidence", "-m", "Local fixture")
        self.git("switch", "--quiet", "main")
        self.assertIn("Git LFS pointer", self.violations())

    def test_dangling_binary_is_scanned_too(self):
        self.git("hash-object", "-w", "--stdin", data=b"image\x00")
        self.assertIn("binary content", self.violations())

    def test_index_only_names_and_staged_binary(self):
        overlay = self.root / "Fixture.SAV"
        overlay.write_bytes(b"fixture\n")
        masked = self.root / "description.md"
        masked.write_bytes(b"binary\x00")
        self.git("add", "--", overlay.name, masked.name)
        overlay.unlink()
        masked.write_bytes(b"text\n")
        problems = self.violations()
        self.assertIn("restricted file 'fixture.sav'", problems)
        self.assertIn("binary content", problems)

    def test_nested_alias_and_export_directory(self):
        for relative in ("cloud/fixtures", "gHiDrA-oUt"):
            folder = self.root / relative
            folder.mkdir(parents=True)
            (folder / "description.md").write_bytes(b"fixture\n")
        self.commit()
        why = self.violations()
        self.assertIn("cloud/fixtures", why)
        self.assertIn("ghidra-out", why)

    def test_shallow_history_is_rejected(self):
        path = self.root / ".git" / "shallow"
        path.write_text(self.git("rev-parse", "HEAD") + "\n", encoding="ascii")
        with self.assertRaisesRegex(ValueError, "full local repository"):
            history.check(self.root)
        self.assertEqual(history.check(self.root, allow_shallow=True)[1], set())

    @staticmethod
    def gallery():
        return history.gallery.render(
            "# Clash95 HD\n\n<!-- hd-cover:start -->\n<!-- hd-cover:end -->\n\n"
            "## In the game\n\n<!-- hd-gallery:start -->\n<!-- hd-gallery:end -->\n"
        )

    def test_only_the_two_readme_sections_are_allowed(self):
        page = self.root / "README.md"
        page.write_text(self.gallery(), encoding="utf-8")
        self.git("add", "README.md")
        self.assertEqual(self.violations(), "")
        self.git("write-tree")
        self.assertEqual(self.violations(), "")
        self.commit()
        self.assertEqual(self.violations(), "")
        page.write_text("# Updated instructions\n", encoding="utf-8")
        self.commit()
        self.assertEqual(self.violations(), "")
        self.git("tag", "-a", "preview", "-m", history.gallery.PREVIEW + history.gallery.VIEWS[0][2])
        self.assertIn(history.EXTERNAL, self.violations())

    def test_copied_readme_does_not_authorize_another_path(self):
        data = self.gallery().encode()
        (self.root / "README.md").write_bytes(data)
        self.commit()
        (self.root / "copy.md").write_bytes(data)
        self.git("add", "copy.md")
        self.assertIn("outside the root README", self.violations())
        self.commit()
        (self.root / "copy.md").unlink()
        self.commit()
        self.assertIn("outside the root README", self.violations())

    def test_nested_alias_of_a_whole_approved_tree_is_blocked(self):
        (self.root / "README.md").write_text(self.gallery(), encoding="utf-8")
        self.commit()
        self.git("read-tree", "--prefix=nested/", "HEAD")
        self.git("commit", "-m", "Nested root")
        self.assertIn("outside the root README", self.violations())

    def test_links_outside_the_gallery_and_unapproved_destinations_stay_blocked(self):
        page = self.gallery()
        url = history.gallery.PREVIEW + history.gallery.VIEWS[0][2]
        raw = page.encode()
        self.assertIn(history.EXTERNAL, history.inspect_blob(io.BytesIO(raw), len(raw)))
        for broken in (page + url, page + "\n" + url + "?v=1", page.replace(url, url + "/extra"),
                       page.replace(url, url + "#fragment"), page.replace(url, url.upper(), 1),
                       page.replace(url, history.gallery.PREVIEW + "other.png"),
                       page.replace(url, history.gallery.PREVIEW + next(iter(history.gallery.ARCHIVE))),
                       page.replace("<!-- hd-cover:start -->", ""), page + page,
                       page + "\nhttps://github.com/" + "user-attachments/assets/other"):
            with self.subTest(end=broken[-28:]):
                clean = history.gallery.review_copy(broken.encode())
                self.assertIn(history.EXTERNAL, history.inspect_blob(io.BytesIO(clean), len(clean)))
        (self.root / "README.md").write_text(page + url, encoding="utf-8")
        self.commit()
        self.assertIn(history.EXTERNAL, self.violations())

    def test_unrelated_data_is_scanned_after_the_approved_images(self):
        raw = self.gallery().encode()
        page = self.root / "README.md"
        page.write_bytes(raw + b"iVBORw0KGgo" + b"z" * 100)
        self.commit()
        self.assertIn("possible encoded PE or PNG", self.violations())

    def test_exact_gallery_requires_a_real_root_entry(self):
        self.git("hash-object", "-w", "--stdin", data=self.gallery().encode())
        self.assertIn("outside the root README", self.violations())

    def test_preview_pair_is_complete_and_the_old_layout_is_still_scanned(self):
        gallery = history.gallery
        current = self.gallery()
        for asset in ("launcher-windows-3544b25a.png", "battle-1366x768-74ec3b77.png"):
            self.assertEqual(current.count(gallery.PREVIEW + asset), 2)
            altered = current.replace(asset, "another-11111111.png", 1).encode()
            self.assertEqual(gallery.review_copy(altered), altered)
        old, sep, _ = current.partition("\n\n### After RC1\n\n")
        self.assertTrue(sep)
        old += "\n\n<!-- hd-gallery:end -->\n"
        self.assertEqual(old.count(gallery.PREVIEW), 16)
        self.assertEqual(gallery.render(old), current)
        self.assertNotIn(gallery.PREVIEW.encode(), gallery.review_copy(old.encode()))
        for extra in (gallery.PREVIEW + gallery.VIEWS[-1][2], gallery.panel(gallery.VIEWS[-1])):
            self.assertIn(extra.encode(), gallery.review_copy((old + extra).encode()))

    def test_receipts_and_readme_refresh(self):
        gallery = history.gallery
        self.assertEqual((gallery.RELEASE_ID, len(gallery.VIEWS), len(gallery.APPROVED)), (489974355, 10, 15))
        self.assertEqual(len(set(gallery.APPROVED.values())), 15)
        self.assertEqual(len(gallery.EARLIER_READMES), 2)
        self.assertEqual(set(gallery.ARCHIVE).intersection(v[2] for v in gallery.VIEWS), set())
        page = self.gallery()
        for width in (14, 16):
            name = f"battle-{width}x7-de31739e.png"
            self.assertEqual(page.count(gallery.PREVIEW + name), 2)
            altered = page.replace(name, "tactical-field-40283216.png")
            self.assertEqual(gallery.review_copy(altered.encode()), altered.encode())
        self.assertNotIn("tactical-field-40283216.png", page)
        for name, digest in gallery.APPROVED.items():
            self.assertRegex(name, r"^[a-z][a-z0-9-]+-[0-9a-f]{8}\.png$")
            self.assertRegex(digest, r"^[0-9a-f]{64}$")
        title, alt, name, sha = gallery.VIEWS[0]
        with self.assertRaises(ValueError):
            gallery.panel((title, alt, name, "0" * 64))
        with self.assertRaises(ValueError):
            gallery.panel((title, alt, "../" + name, sha))
        expected = self.gallery().replace("\n", "\r\n").encode()
        page = self.root / "README.md"
        page.write_bytes(expected.replace(name.encode(), b"removed.png"))
        self.assertEqual(gallery.update(page, check=False), 0)
        self.assertEqual(page.read_bytes(), expected)
        self.assertEqual(gallery.update(page, check=True), 0)
        with self.assertRaises(ValueError):
            gallery.render("<!-- hd-cover:start -->")


class StreamTests(unittest.TestCase):
    def test_index_path_components_and_conflicts(self):
        problems = set()
        entries = b"100644 abc 0\tpath/Cloud/FIXTURES/asset.txt\0" + b"120000 abc 0\tlink\0"
        history.inspect_index(entries, set(), problems)
        self.assertIn("restricted directory 'cloud/fixtures'", problems)
        self.assertIn("non-regular or unsafe entry 'link'", problems)
        with self.assertRaisesRegex(ValueError, "Unmerged"):
            history.inspect_index(b"100644 abc 2\tfile\0", set(), set())

    def test_chunk_boundary_and_disguised_files(self):
        prefix = b"." * (history.CHUNK - 2)
        for payload in (b"iVBORw0KGgo" + b"A" * 100, b"4d5a" + b"a" * 100,
                        b"TVqQ" + b"A" * 100, b"\xff", b"\x00",
                        b"/releases/download/" + b"hd-1080p-preview-images/frame.png"):
            data = prefix + payload + bytes(history.CHUNK)
            stream = io.BytesIO(data + b"next")
            self.assertIsNotNone(history.inspect_blob(stream, len(data)))
            self.assertEqual(stream.read(), b"next")
            shorter = prefix + payload
            self.assertIsNotNone(history.inspect_blob(io.BytesIO(shorter), len(shorter)))

    def test_text_split_across_chunks(self):
        data = b"." * (history.CHUNK - 1) + "\u00d7".encode("utf-8")
        self.assertIsNone(history.inspect_blob(io.BytesIO(data), len(data)))
        with self.assertRaisesRegex(OSError, "Truncated"):
            history.inspect_blob(io.BytesIO(data), len(data) + 1)


if __name__ == "__main__":
    unittest.main()
