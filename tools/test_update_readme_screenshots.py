"""Source-only checks for the external screenshot gallery."""
from contextlib import redirect_stderr
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import update_readme_screenshots as gallery


class PreviewLinks(unittest.TestCase):
    def setUp(self):
        self.text = (gallery.ROOT / "README.md").read_text(encoding="utf-8")

    def test_links_are_current_and_versioned(self):
        self.assertEqual(self.text, gallery.render(self.text))
        for _, alt, asset, _ in gallery.VIEWS:
            link = gallery.PREVIEW + asset
            self.assertEqual(self.text.count(f"[![{alt}]({link})]({link})"), 1)

    def test_wide_map_and_gallery_pairs(self):
        cover = self.text.split("<!-- hd-cover:start -->")[1].split("<!-- hd-cover:end -->")[0].strip()
        self.assertEqual(cover, gallery.panel(gallery.VIEWS[0]))
        self.assertEqual(self.text.count("[!["), len(gallery.VIEWS))
        for i in range(1, len(gallery.VIEWS), 2):
            self.assertIn(gallery.pair(*gallery.VIEWS[i:i+2]), self.text)
        with patch.object(gallery, "VIEWS", gallery.VIEWS[:-1]), self.assertRaises(ValueError):
            gallery.render(self.text)

    def test_refresh_is_local_and_repeatable(self):
        old = self.text.replace(gallery.PREVIEW, "bad/", 1)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "README.md"
            path.write_bytes(old.replace("\n", "\r\n").encode())
            before = path.read_bytes()
            with redirect_stderr(io.StringIO()):
                self.assertEqual(gallery.update(path, check=True), 1)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(gallery.update(path, check=False), 0)
            self.assertEqual(gallery.update(path, check=True), 0)
            self.assertEqual(path.read_bytes(), self.text.replace("\n", "\r\n").encode())
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_invalid_inputs_are_rejected(self):
        for label in ("cover", "gallery"):
            marker = f"<!-- hd-{label}:start -->"
            for bad in (self.text.replace(marker, ""), marker + self.text, self.text.replace(marker, "") + marker):
                with self.assertRaises(ValueError):
                    gallery.render(bad)
        for asset, digest in (("../local-12345678.png", "a" * 64), ("shot-12345678.png", "missing")):
            with self.assertRaises(ValueError):
                gallery.panel(("Title", "Alt", asset, digest))
        with patch.object(gallery, "VIEWS", gallery.VIEWS * 2), self.assertRaises(ValueError):
            gallery.render(self.text)


if __name__ == "__main__":
    unittest.main()
