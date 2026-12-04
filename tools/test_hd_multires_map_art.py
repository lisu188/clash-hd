"""Synthetic retained-map pixel and artifact-binding regressions."""
from pathlib import Path
import tempfile
import unittest

import hd_multires_map_art as audit
from test_minimap_viewport_audit import capture


class MapArtTests(unittest.TestCase):
    def test_shifted_missing_and_filled_minimap_edges(self):
        _, _, raw, geometry = capture(1366, 768)
        layout = audit.FramedViewport(1366, 768)

        def result(data, scroll=(10, 17)):
            return audit.minimap_outline(data, layout, (100, 100), scroll)

        self.assertTrue(result(raw)["matched"])
        self.assertFalse(result(raw, scroll=(11, 17))["matched"])
        left, top, right, bottom = geometry["rect"]
        raw[top * layout.width + left] = 0
        self.assertEqual(result(raw)["mismatches"], 1)
        for y in range(top, bottom + 1):
            raw[y * layout.width + left:y * layout.width + right + 1] = bytes([audit.minimap.COLOR]) * (right - left + 1)
        filled = result(raw)
        self.assertEqual(filled["mismatches"], 0)
        self.assertFalse(filled["matched"])

    def test_retained_pixels_require_matching_candidate_probe_and_frame(self):
        import json
        from hashlib import sha256

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            session = root / "session-20261103-110012-bfa8a6e3"
            session.mkdir()
            name, width, height = "framed", 1024, 768
            resolution = f"{width}x{height}"
            identity = dict(cell_id=name + "/" + resolution, profile=name, resolution=resolution,
                            stage=audit.recipe.stage(name), recipe_revision=audit.recipe.REVISION)
            for field, filename in (("candidate_sha256", "clash95_hd_session.exe"), ("probe_sha256", "candidate.cdb")):
                data = filename.encode()
                (session / filename).write_bytes(data)
                identity[field] = sha256(data).hexdigest()
            raw = bytes(width * height)
            frame = dict(path="map-frame-0002.indexed8", width=width, height=height, bytes=len(raw),
                         sha256=sha256(raw).hexdigest())
            report = dict(schema="hd_multires_hidden_session_v1", environment="hidden_cdb_host", route="map-idle",
                          input_or_callback_forced=True, map_route_completed=True, identity=identity, frames=[frame])
            (session / "session-report.json").write_text(json.dumps(report), encoding="utf-8")
            row = dict(identity, session=session.name, frames=[frame])
            (session / frame["path"]).write_bytes(raw[:-1] + b"X")
            with self.assertRaisesRegex(ValueError, "final frame bytes"):
                audit.audit_run(root, row, None, None)
            for filename in ("candidate.cdb", "clash95_hd_session.exe"):
                (session / filename).write_bytes(b"wrong")
                with self.assertRaisesRegex(ValueError, "differs from the inventoried"):
                    audit.audit_run(root, row, None, None)


if __name__ == "__main__":
    unittest.main()
