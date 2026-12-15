import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_world200_transition_callers as audit


class TransitionCallerTests(unittest.TestCase):
    def test_only_direct_calls_to_known_transitions_are_recorded(self):
        disassembly = "\n".join((
            "  00401319:\te8 82 fe ff ff        call   0x4011a0",
            "  0040bac0:\te8 cb 89 03 00        call   0x444490",
            "  0044ae25:\te8 36 ff ff ff        call   0x44ad60",
            "  0044bbed:\tff 51 14             call   DWORD PTR [ecx+0x14]",
            "  0044c285:\te8 06 ec ff ff        call   0x44ae90",
            "  0044c434:\te8 27 e9 ff ff        call   0x44ad60",
        ))
        result = audit.parse_disassembly(disassembly)
        self.assertEqual(len(result["game_init"]), 1)
        self.assertEqual(len(result["native_load_reconstruction"]), 1)
        self.assertEqual(len(result["player_visibility_initialization"]), 2)
        self.assertEqual(len(result["map_reset_request"]), 1)
        self.assertEqual(result["map_layers_without_full_reset"], [])

    def test_mismatched_relative_target_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "target encoding mismatch"):
            audit.parse_disassembly("  00401319:\te8 82 fe ff ff        call   0x444490")

    def test_non_call_and_indirect_call_are_not_mistaken_for_direct_calls(self):
        disassembly = "\n".join((
            "  00401319:\te8 82 fe ff ff        jmp    0x4011a0",
            "  0040131e:\tff 15 e4 02 52 00     call   DWORD PTR ds:0x5202e4",
        ))
        result = audit.parse_disassembly(disassembly)
        self.assertTrue(all(not rows for rows in result.values()))

    def test_duplicate_call_site_is_rejected(self):
        line = "  00401319:\te8 82 fe ff ff        call   0x4011a0"
        with self.assertRaisesRegex(ValueError, "duplicate CALL site"):
            audit.parse_disassembly(line + "\n" + line)

    def test_retained_report_authenticates_every_relative_call_target(self):
        path = ROOT / "reports/world200-transition-callers-20261214.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(report["schema"], audit.SCHEMA)
        self.assertEqual(report["status"], "direct_call_inventory_only")
        self.assertEqual(report["original_sha256"], audit.ORIGINAL_SHA256)
        self.assertEqual(set(report["targets"]), set(audit.TARGETS))
        for name, target in audit.TARGETS.items():
            row = report["targets"][name]
            self.assertEqual(row["target_va"], f"0x{target:08x}")
            self.assertEqual(row["direct_call_count"], len(row["direct_callers"]))
            for caller in row["direct_callers"]:
                site = int(caller["site_va"], 16)
                raw = bytes.fromhex(caller["instruction_hex"])
                self.assertEqual(caller["target_va"], f"0x{target:08x}")
                self.assertEqual(len(raw), 5)
                self.assertEqual(raw[0], 0xE8)
                actual = (site + 5 + int.from_bytes(raw[1:], "little", signed=True)) & 0xFFFFFFFF
                self.assertEqual(actual, target)
        self.assertEqual(report["targets"]["map_layers_without_full_reset"]["direct_call_count"], 0)
        self.assertTrue(any("indirect calls" in item for item in report["limitations"]))
        self.assertTrue(any("hook safety" in item for item in report["limitations"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
