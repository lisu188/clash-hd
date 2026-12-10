"""Synthetic retained-frame geometry checks. No external files or native process are needed."""
from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import check_hd_multires_partial_tile_pixels as partial


class PartialCellTests(unittest.TestCase):
    def test_texture_resource_requires_supported_identity_before_decode(self):
        with TemporaryDirectory() as work:
            path = Path(work) / "normal.res"
            path.write_bytes(b"synthetic resource")
            with self.assertRaisesRegex(ValueError, "unsupported normal.res"):
                partial.read_texture(path)

    def test_rebased_failure_and_unused_case_stay_separate(self):
        runs = [dict(rebase_delta=0, case="terrain", passed=True),
                dict(rebase_delta=0x30000, case="terrain", passed=False, instruction_pointer=0x43D568),
                dict(rebase_delta=0x30000, case="outside", passed=True)]
        plain, moved = partial.summarize(runs)
        self.assertEqual(plain["passed_by_case"], {"terrain": 1})
        self.assertEqual(moved, dict(image_base=0x430000, passed_by_case={"outside": 1, "terrain": 0},
                                     cases=2, failure_pcs=[0x43D568]))

    def test_partial_shapes_are_disjoint_at_corner_and_absent_when_canvas_is_exact(self):
        layout = partial.FramedViewport(1366, 768)
        shapes = [layout.cell_rect(col, row) for col, row in partial.shape_examples(layout)]
        self.assertEqual([(r.width, r.height) for r in shapes], [(22, 64), (64, 32), (22, 32)])
        self.assertEqual(partial.shape_examples(partial.FramedViewport(2560, 1440)), ())
        self.assertEqual(len(partial.shape_examples(partial.FramedViewport(1280, 720))), 1)

    def test_retained_pixels_separate_controls_world_coordinates_and_blank_cells(self):
        layout = partial.FramedViewport(1366, 768)
        view = layout.world_view(100, 100, 10, 17)
        raw = bytearray([1]) * layout.surface.area
        raw[720 * layout.width + 32] = 9
        cells = partial.inspect_frame(bytes(raw), view)
        self.assertEqual(len(cells), 32)
        bottom = next(row for row in cells if row["screen_cell"] == [0, 11])
        self.assertEqual(bottom["world_cell"], [10, 28])
        self.assertEqual(bottom["pixels"], 2048)
        self.assertEqual(bottom["index_one_pixels"], 2047)
        self.assertEqual(bottom["palette_indices"], 2)
        self.assertEqual(bottom["excluded_controls"], [])
        corner = cells[-1]
        self.assertEqual(corner["excluded_controls"], ["action_bar"])
        self.assertEqual(corner["index_one_pixels"], 704)
        self.assertEqual(cells[0]["excluded_controls"], ["possible_minimap"])
        with self.assertRaisesRegex(ValueError, "incomplete indexed canvas"):
            partial.inspect_frame(b"\x01", view)

    def test_classic_and_other_revisions_cannot_borrow_framed_geometry(self):
        for profile, revision in (("classic", "hd_multires_v1"), ("framed", "unrelated")):
            with self.subTest(profile=profile, revision=revision), self.assertRaises(ValueError):
                partial.framed_layout(dict(profile=profile, recipe_revision=revision, resolution="1366x768"))


if __name__ == "__main__":
    unittest.main()
