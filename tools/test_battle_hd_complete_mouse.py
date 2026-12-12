"""Verify that the 1080p input repair preserves the clipped tactical executable."""
import os
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_mouse as repair


class TacticalMouseTests(unittest.TestCase):
    def test_bad_preimages_and_unknown_stage_fail(self):
        with self.assertRaises(ValueError):
            repair.build_candidate(b"unknown", repair.RESOLUTION)
        self.assertNotEqual(repair.STAGE, repair.tactical.STAGE)
        self.assertEqual(repair.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(repair.PARENT_SHA256, repair.tactical.CANDIDATE_SHA256)

    def test_input_helper_fits_reserved_tail_and_needs_no_relocations(self):
        helper = repair.mouse.emit(0x643720)
        self.assertEqual(len(helper.code), 46)
        self.assertFalse(repair.mouse.clip.absolute_relocation_offsets(helper))

    @unittest.skipUnless(os.environ.get("CLASH_HD_MOUSE_POLL_ORIGINAL"), "explicit local original required")
    def test_combined_game_from_original(self):
        original = Path(os.environ["CLASH_HD_MOUSE_POLL_ORIGINAL"]).read_bytes()
        parent, ancestry, parent_probe = repair.tactical.build_candidate(original, repair.RESOLUTION)
        image, metadata, probe = repair.issue(original, parent, ancestry, parent_probe)
        self.assertEqual(repair.pe._sha(image), repair.CANDIDATE_SHA256)
        self.assertEqual(repair.pe._sha(probe.encode("ascii")), repair.PROBE_SHA256)
        self.assertEqual(metadata["guarded_map_presentation_calls"], ancestry["guarded_map_presentation_calls"])
        self.assertEqual(len(image), len(parent))
        view = repair.pe.inspect_pe(image)
        self.assertEqual(view, repair.pe.inspect_pe(parent))
        hook, helper = metadata["stage_edits"]
        displacement, = struct.unpack("<i", bytes.fromhex(hook["new_hex"])[1:])
        self.assertEqual(hook["va"] + 5 + displacement, helper["va"])
        self.assertEqual(helper["new_hex"], repair.mouse.emit(helper["va"]).code.hex())
        self.assertLessEqual(helper["offset"] + len(bytes.fromhex(helper["new_hex"])), view.sections[-1].raw_offset)
        undo = bytearray(image)
        for edit in (hook, helper):
            old, new = (bytes.fromhex(edit[key]) for key in ("old_hex", "new_hex"))
            start = view.file_offset(edit["rva"], len(new))
            self.assertEqual(start, edit["offset"])
            self.assertEqual(image[start:start + len(new)], new)
            self.assertEqual(parent[start:start + len(old)], old)
            undo[start:start + len(new)] = old
        self.assertEqual(undo, parent)
        self.assertFalse(any(metadata[key] for key in ("runtime_verified", "manual_input_proof", "promotion_ready")))
        with self.assertRaises(ValueError):
            repair.build_candidate(original, "1280x720")
        with self.assertRaises(ValueError):
            repair._install(original, image)


if __name__ == "__main__":
    unittest.main()
