"""Synthetic camera logs and indexed canvases for the versioned moving minimap check."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import matrix_pan_geometry as geo
import matrix_release_evidence as release
from test_matrix_soak_lanes import write


class PanGeometryTests(unittest.TestCase):
    def setUp(self):
        self.layout = geo.art.FramedViewport(1024, 768)
        self.cycle = [(10, 17), (11, 17), (11, 18), (10, 18)]
        events = [{"TickDelta": 640 * (i + 1), "X": self.cycle[i % 4][0], "Y": self.cycle[i % 4][1]}
                  for i in range(59)]
        self.rows = {"RouteStarts": [{"ScrollX": 10, "ScrollY": 17}], "PanEvents": events,
                     "RouteEnds": [{"ScrollX": 11, "ScrollY": 18, "TickDelta": 38401}]}
        self.frames, self.data = [], {}
        self.points = [self.cycle[0], *[self.cycle[(6 * i - 1) % 4] for i in range(1, 10)], self.cycle[2]]
        for i, point in enumerate(self.points):
            name = f"map-frame-{i:04d}.indexed8"
            pixels = self.surface(point)
            self.data[name] = pixels
            self.frames.append(dict(path=name, sha256=hashlib.sha256(pixels).hexdigest(), elapsed_sec=i * 60))

    def surface(self, coords):
        # A 100x100 native map at 2x on a 1024x768 framed canvas; independently draw the four inclusive edges.
        left, top = 784 + 2 * coords[0], 22 + 2 * coords[1]
        right, bottom = left + 31, top + 24
        data = bytearray([3]) * (1024 * 768)
        for x in range(left, right + 1):
            data[top * 1024 + x] = data[bottom * 1024 + x] = geo.minimap.COLOR
        for y in range(top, bottom + 1):
            data[y * 1024 + left] = data[y * 1024 + right] = geo.minimap.COLOR
        return data

    def check(self):
        return geo.measure(self.frames, 600, self.rows, [100, 100], self.layout,
                           lambda frame: self.data[frame["path"]])

    def test_all_timed_frames_match_only_the_logged_position(self):
        finding = self.check()
        self.assertTrue(finding["passed"])
        self.assertEqual([tuple(f["scroll"]) for f in finding["frames"]], self.points)
        surfaces = list(self.data.values())
        changed = sum(a != b for left, right in zip(surfaces, surfaces[1:]) for a, b in zip(left, right))
        self.assertGreater(changed, 0)
        self.assertEqual(finding["changed_pixels_checked"], changed)
        self.assertEqual(finding["stale_old_pixels"], 0)
        self.assertEqual(finding["preexisting_new_pixels"], 0)

    def test_swapped_frames_and_uniform_minimap_are_rejected(self):
        one, two = self.frames[1]["path"], self.frames[2]["path"]
        self.data[one], self.data[two] = self.data[two], self.data[one]
        with self.assertRaisesRegex(ValueError, "recorded camera"):
            self.check()
        for color in (0, geo.minimap.COLOR):
            self.data[one] = bytes([color]) * (1024 * 768)
            with self.assertRaisesRegex(ValueError, "recorded camera"):
                self.check()

    def test_a_single_stale_outline_pixel_is_rejected(self):
        first, second = [self.data[f["path"]] for f in self.frames[:2]]
        stale = next(i for i, v in enumerate(first) if v == geo.minimap.COLOR and second[i] != geo.minimap.COLOR)
        second[stale] = geo.minimap.COLOR
        with self.assertRaisesRegex(ValueError, "1 stale"):
            self.check()

    def test_time_and_frame_sequence_are_not_inferred_from_matching_pixels(self):
        self.rows["PanEvents"][5]["TickDelta"] += 128
        with self.assertRaisesRegex(ValueError, "recorded camera"):
            self.check()
        self.frames[1]["elapsed_sec"] = float("nan")
        with self.assertRaisesRegex(ValueError, "capture schedule"):
            self.check()
        self.frames.pop()
        with self.assertRaisesRegex(ValueError, "complete one-minute"):
            self.check()

    def test_official_entry_keeps_idle_results_when_pan_evidence_is_missing(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            identity = {"features": {"minimap_viewport": True}}
            seed = dict(schema=release.LANE_SCHEMA, lane="geometry", identity=identity)
            seed_ref = write(root / "geometry-idle.json", json.dumps(seed).encode())
            item = dict(schema=release.LANE_SCHEMA, lane="geometry", identity=identity,
                        evidence_class=geo.EVIDENCE_CLASS, idle_geometry=seed_ref, pan_step={},
                        stable_stage_should_change=False)
            row = write(root / "geometry-pan.json", json.dumps(item).encode())
            parent = {key: {"passed": key in ("loaded_candidate_contract", "frame_and_footer"),
                            "failures": []} for key in geo.evidence.LANES["geometry"][1]}
            with mock.patch.object(geo.idle, "replay", return_value=parent):
                result = release._lane("geometry", row, root, {"identity": identity}, {}, {}, [])
                self.assertFalse(result["passed"])
                self.assertTrue(result["checks"]["frame_and_footer"]["passed"])
                self.assertFalse(result["checks"]["minimap_viewport"]["passed"])
                self.assertEqual(len(result["checks"]), 8)
                item["identity"] = dict(identity, candidate_sha256="b" * 64)
                row = write(root / "geometry-pan.json", json.dumps(item).encode())
                refused = release._lane("geometry", row, root, {"identity": identity}, {}, {}, [])
                self.assertFalse(refused["checks"])


if __name__ == "__main__":
    unittest.main()
