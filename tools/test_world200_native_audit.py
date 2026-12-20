#!/usr/bin/env python3
"""Synthetic audit checks. No retail executable is read by this suite."""

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.world200 import native_audit as audit


class InventoryTests(unittest.TestCase):
    def test_unknown_original_rejected_before_decoder(self):
        with patch.object(audit, "_decoder", side_effect=AssertionError("must not run")):
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                audit.audit_original(b"MZ unknown executable")
        for raw in (None, bytearray(), "MZ"):
            with self.assertRaises(ValueError):
                audit.authenticate_original(raw)

    def test_immediate_and_memory_candidates_keep_context(self):
        instruction = audit.Instruction(0x1000, 6, "cmp", (
            audit.Operand("memory", 100, "esp"),
            audit.Operand("immediate", 100),
        ))
        hits = audit.review_hits(instruction)
        self.assertEqual(len(hits), 2)
        self.assertEqual([operand.kind for _, operand in hits], ["memory", "immediate"])
        self.assertEqual(hits[0][1].base, "esp")
        self.assertEqual(hits[0][0], "native_axis_or_path_limit_100")

    def test_undecodable_data_is_not_operand_evidence(self):
        self.assertEqual(audit.review_hits(audit.Instruction(
            0x1000, 1, "", (audit.Operand("immediate", 100),), False)), ())

    def test_witness_requires_matching_address_opcode_kind_and_value(self):
        witness = audit.WITNESSES[0]
        correct = audit.Instruction(witness.va, 5, "mov", (
            audit.Operand("immediate", witness.value),))
        self.assertTrue(audit.verify_witness(correct, witness))
        for instruction in (
            audit.Instruction(witness.va + 1, 5, "mov", correct.operands),
            audit.Instruction(witness.va, 5, "add", correct.operands),
            audit.Instruction(witness.va, 5, "mov", (audit.Operand("memory", witness.value),)),
            audit.Instruction(witness.va, 5, "mov", (audit.Operand("immediate", witness.value + 1),)),
            audit.Instruction(witness.va, 5, "mov", correct.operands, False),
        ):
            self.assertFalse(audit.verify_witness(instruction, witness))

    def test_invalid_span_rejects_without_optional_decoder(self):
        with patch.object(audit, "_decoder", side_effect=AssertionError("must not run")):
            for raw, va in ((b"a", -1), (b"aa", 2**32 - 1), (b"", True), (bytearray(), 0)):
                with self.assertRaises(ValueError):
                    tuple(audit.decode_span(raw, va))

    def test_operand_validation(self):
        for args in (("register", 100), ("immediate", True), ("memory", 100, 4)):
            with self.assertRaises(ValueError):
                audit.Operand(*args)

    def test_inventory_option_is_not_truthy_coerced(self):
        with self.assertRaisesRegex(ValueError, "boolean"):
            audit.audit_original(b"", include_sites=1)

    def test_missing_optional_decoder_has_actionable_error(self):
        with patch.dict(sys.modules, {"capstone": None}):
            with self.assertRaisesRegex(RuntimeError, "task-local capstone==5.0.9"):
                audit._decoder()

    def test_requirement_and_decoder_pin_agree(self):
        requirements = (ROOT / "tools/requirements-world200-audit.txt").read_text(encoding="utf-8")
        self.assertIn(f"capstone=={audit.CAPSTONE_VERSION}", requirements.splitlines())

    def test_wheel_and_reported_binding_have_distinct_versions(self):
        location = ROOT / "synthetic"
        module = SimpleNamespace(__version__="5.0.7", __file__=str(location / "capstone/__init__.py"),
                                 CS_ARCH_X86=3, CS_MODE_32=4, Cs=lambda arch, mode: SimpleNamespace())
        package = SimpleNamespace(version="5.0.9", locate_file=location.joinpath)
        with patch.dict(sys.modules, {"capstone": module}), patch(
                "importlib.metadata.distribution", return_value=package):
            _, decoder = audit._decoder()
            self.assertTrue(decoder.detail and decoder.skipdata)
            for version, binding in (
                ("5.0.7", "5.0.7"), ("5.0.6", "5.0.6"), ("5.0.9", "5.0.5"),
            ):
                package.version, module.__version__ = version, binding
                with self.assertRaisesRegex(RuntimeError, "Expected capstone==5.0.9"):
                    audit._decoder()
            package.version, module.__version__ = "5.0.9", "5.0.7"
            module.__file__ = str(ROOT / "shadow/capstone/__init__.py")
            with self.assertRaisesRegex(RuntimeError, "different installations"):
                audit._decoder()


if __name__ == "__main__":
    unittest.main()
