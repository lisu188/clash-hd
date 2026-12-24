#!/usr/bin/env python3
"""Synthetic consumer-review checks without retail files or CPU tooling."""

from contextlib import contextmanager, ExitStack
from dataclasses import replace
import hashlib
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import src.patcher as patcher
from src.world200 import consumer_audit as audit
from src.world200.native_audit import Instruction


def sha(data):
    return hashlib.sha256(data).hexdigest()


class ConsumerAuditTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name).resolve()
        self.root = self.scratch / "checkout"
        self.relative = "src/patcher/fixture.py"
        self.file = self.root / self.relative
        self.file.parent.mkdir(parents=True)
        self.body = (b"def decorate(function):\n    return function\n\n"
                     b"@decorate\nasync def emit(value):\n    return value\n\n")
        self.file.write_bytes(self.body)
        helper = self.root / "src/patcher/helper.py"
        helper.write_bytes(b"VALUE = 1\n")
        self.sources = {self.relative: sha(self.body), "src/patcher/helper.py": sha(helper.read_bytes())}
        self.source = audit.SourceConsumer("synthetic_source", ("terrain",), self.relative, "emit",
                                           "An authored source fixture.", "A separate adapter is still required.")
        self.code = b"\x90\x90\xc3"
        self.raw = bytes(128) + self.code
        self.native = audit.NativeConsumer("synthetic_native", ("terrain",), 0x401000, 0x401003,
                                           sha(self.code), "An authored native fixture.",
                                           "A separate adapter is still required.")
        self.section = SimpleNamespace(rva=0x1000, raw_offset=128, raw_size=3, characteristics=0x20000000)
        self.pe = SimpleNamespace(image_base=0x400000, sections=[self.section], file_offset=Mock(return_value=128))
        self.instructions = (Instruction(0x401000, 1, "nop", ()),
                             Instruction(0x401001, 1, "nop", ()),
                             Instruction(0x401002, 1, "ret", ()))

    @contextmanager
    def parent_snapshot(self, *, candidate=None, snapshots=None):
        parent = SimpleNamespace(CANDIDATE_SHA256=candidate or audit.PARENT_CANDIDATE_SHA256,
                                 source_hashes=Mock(side_effect=snapshots) if snapshots is not None
                                 else Mock(side_effect=lambda: dict(self.sources)))
        with ExitStack() as stack:
            stack.enter_context(patch.object(patcher, "battle_hd_complete_castle_build", parent, create=True))
            stack.enter_context(patch.object(audit, "ROOT", self.root))
            stack.enter_context(patch.object(audit, "SOURCE_CONSUMERS", (self.source,)))
            stack.enter_context(patch.object(audit, "PARENT_SOURCE_CLOSURE_SHA256",
                                            audit._closure_digest(self.sources)))
            yield parent

    def test_unknown_original_rejected_before_parent_pe_or_decoder(self):
        with patch.object(audit, "audit_parent_sources") as parent, \
                patch.object(audit, "inspect_pe") as pe, \
                patch.object(audit, "decode_span") as decoder, \
                patch.object(audit, "audit_original") as inventory:
            for raw in (b"MZ unknown executable", bytearray(b"MZ"), None):
                with self.subTest(type=type(raw).__name__):
                    with self.assertRaises(ValueError):
                        audit.audit_consumers(raw)
            for mocked in (parent, pe, decoder, inventory):
                mocked.assert_not_called()

    def test_include_sites_is_not_truthy_coerced(self):
        with patch.object(audit, "authenticate_original") as authenticate:
            for value in (1, 0, None, "false"):
                with self.subTest(value=value):
                    with self.assertRaisesRegex(ValueError, "boolean"):
                        audit.audit_consumers(b"", include_sites=value)
            authenticate.assert_not_called()

    def test_span_binds_exact_bytes_executable_mapping_and_offsets(self):
        with patch.object(audit, "decode_span", return_value=self.instructions) as decoder:
            row, = audit._verify_native_spans(self.raw, self.pe, (self.native,))
        decoder.assert_called_once_with(self.code, 0x401000)
        self.pe.file_offset.assert_called_once_with(0x1000, 3)
        self.assertEqual((row["start_va"], row["end_va_exclusive"], row["file_offset"], row["rva"]),
                         (0x401000, 0x401003, 128, 0x1000))
        self.assertEqual(row["original_span_sha256"], sha(self.code))
        self.assertEqual(row["decoded_instructions"], 3)
        self.assertIs(row["world200_adapted"], False)

    def test_changed_or_truncated_span_rejected_before_decoding(self):
        with patch.object(audit, "decode_span") as decoder:
            for raw in (self.raw[:-1] + b"\xcc", self.raw[:-1]):
                with self.subTest(size=len(raw)):
                    with self.assertRaisesRegex(ValueError, "span differs"):
                        audit._verify_native_spans(raw, self.pe, (self.native,))
            decoder.assert_not_called()

    def test_span_requires_unique_file_backed_executable_section(self):
        variants = ([SimpleNamespace(**(vars(self.section) | {"characteristics": 0}))],
                    [SimpleNamespace(**(vars(self.section) | {"raw_offset": 0}))],
                    [SimpleNamespace(**(vars(self.section) | {"raw_size": 2}))],
                    [self.section, self.section])
        with patch.object(audit, "decode_span") as decoder:
            for sections in variants:
                with self.subTest(sections=sections):
                    pe = SimpleNamespace(image_base=self.pe.image_base, sections=sections,
                                         file_offset=self.pe.file_offset)
                    with self.assertRaisesRegex(ValueError, "unique file-backed executable"):
                        audit._verify_native_spans(self.raw, pe, (self.native,))
            decoder.assert_not_called()
            self.pe.file_offset.assert_not_called()

    def test_incomplete_or_undecodable_span_is_rejected(self):
        variants = ((), self.instructions[:-1],
                    self.instructions[:-1] + (replace(self.instructions[-1], decoded=False),))
        for instructions in variants:
            with self.subTest(instructions=instructions):
                with patch.object(audit, "decode_span", return_value=instructions):
                    with self.assertRaisesRegex(ValueError, "not fully decoded"):
                        audit._verify_native_spans(self.raw, self.pe, (self.native,))
        with patch.object(audit, "decode_span", side_effect=ValueError("noncontiguous decoded span")):
            with self.assertRaisesRegex(ValueError, "noncontiguous"):
                audit._verify_native_spans(self.raw, self.pe, (self.native,))

    def test_duplicate_native_and_source_identities_are_rejected(self):
        with patch.object(audit, "decode_span") as decoder:
            with self.assertRaisesRegex(ValueError, "duplicate consumer identity"):
                audit._verify_native_spans(self.raw, self.pe, (self.native, self.native))
            decoder.assert_not_called()
        with self.assertRaisesRegex(ValueError, "duplicate consumer identity"):
            audit._source_records(self.root, self.sources, (self.source, self.source))

    def test_source_symbol_hash_includes_decorators_and_exact_bytes(self):
        row, = audit._source_records(self.root, self.sources, (self.source,))
        expected = b"@decorate\nasync def emit(value):\n    return value\n"
        self.assertEqual((row["first_line"], row["last_line"]), (4, 6))
        self.assertEqual(row["symbol_sha256"], sha(expected))
        self.assertEqual(row["source_sha256"], sha(self.body))
        self.assertIs(row["world200_adapted"], False)

    def test_source_changes_after_snapshot_are_rejected(self):
        self.file.write_bytes(self.body + b"EXTRA = 1\n")
        with self.assertRaisesRegex(ValueError, "source changed while reading"):
            audit._source_records(self.root, self.sources, (self.source,))

    def test_missing_source_and_consumer_outside_closure_are_rejected(self):
        outside = replace(self.source, path="src/patcher/outside.py")
        with self.assertRaisesRegex(ValueError, "outside the active parent closure"):
            audit._source_records(self.root, self.sources, (outside,))
        self.file.unlink()
        with self.assertRaisesRegex(ValueError, "missing or redirected"):
            audit._source_records(self.root, self.sources, (self.source,))

    def test_parent_source_paths_cannot_escape_or_use_noncanonical_aliases(self):
        for path in ("src/patcher/../../outside.py", "/src/patcher/fixture.py",
                     "src/patcher//fixture.py", "src\\patcher\\fixture.py"):
            with self.subTest(path=path):
                sources = {path: sha(self.body)}
                with self.assertRaises(ValueError):
                    audit._closure_digest(sources)
                with self.assertRaises(ValueError):
                    audit._source_records(self.root, sources, ())

    def test_symlink_to_identical_source_bytes_is_not_admitted(self):
        external = self.scratch / "outside.py"
        external.write_bytes(self.body)
        self.file.unlink()
        try:
            self.file.symlink_to(external)
        except OSError as error:
            self.skipTest("host cannot create an unprivileged symlink: " + str(error))
        with self.assertRaisesRegex(ValueError, "missing or redirected"):
            audit._source_records(self.root, self.sources, (self.source,))
        self.assertEqual(external.read_bytes(), self.body)

    def test_missing_duplicate_and_nested_only_symbols_are_rejected(self):
        variants = (b"def another():\n    return 1\n",
                    b"def emit():\n    return 1\ndef emit():\n    return 2\n",
                    b"def outer():\n    def emit():\n        return 1\n    return emit\n")
        for body in variants:
            with self.subTest(body=body):
                self.file.write_bytes(body)
                sources = self.sources | {self.relative: sha(body)}
                with self.assertRaisesRegex(ValueError, "absent or ambiguous"):
                    audit._source_records(self.root, sources, (self.source,))

    def test_parent_source_closure_is_deterministic_and_checked_twice(self):
        reversed_sources = dict(reversed(tuple(self.sources.items())))
        self.assertEqual(audit._closure_digest(self.sources), audit._closure_digest(reversed_sources))
        with self.parent_snapshot(snapshots=[dict(self.sources), reversed_sources]) as parent:
            result = audit.audit_parent_sources()
        self.assertEqual(parent.source_hashes.call_count, 2)
        self.assertEqual(result["source_count"], 2)
        self.assertEqual(result["source_hashes"], self.sources)
        self.assertEqual(result["source_closure_sha256"], audit._closure_digest(self.sources))
        self.assertIs(result["emitted_candidate_audited"], False)
        self.assertTrue(all(row["world200_adapted"] is False for row in result["reviewed_source_consumers"]))

    def test_stale_parent_candidate_fails_before_source_snapshot(self):
        with self.parent_snapshot(candidate="0" * 64) as parent:
            with self.assertRaisesRegex(ValueError, "parent candidate changed"):
                audit.audit_parent_sources()
        parent.source_hashes.assert_not_called()

    def test_stale_parent_source_hash_closure_is_rejected(self):
        changed = self.sources | {self.relative: "0" * 64}
        with self.parent_snapshot(snapshots=[changed]):
            with self.assertRaisesRegex(ValueError, "parent source closure changed"):
                audit.audit_parent_sources()

    def test_parent_source_change_during_review_is_rejected(self):
        changed = self.sources | {self.relative: "0" * 64}
        with self.parent_snapshot(snapshots=[dict(self.sources), changed]):
            with self.assertRaisesRegex(ValueError, "sources changed during consumer review"):
                audit.audit_parent_sources()

    def test_source_change_during_native_inventory_cannot_produce_a_report(self):
        def changed_inventory(*args, **kwargs):
            self.file.write_bytes(self.body + b"EXTRA = 1\n")
            return {"status": "inventory_only", "review_sites": []}

        with self.parent_snapshot(), ExitStack() as stack:
            stack.enter_context(patch.object(audit, "NATIVE_CONSUMERS", (self.native,)))
            stack.enter_context(patch.object(audit, "authenticate_original", return_value=sha(self.raw)))
            stack.enter_context(patch.object(audit, "inspect_pe", return_value=self.pe))
            stack.enter_context(patch.object(audit, "decode_span", return_value=self.instructions))
            stack.enter_context(patch.object(audit, "audit_original", side_effect=changed_inventory))
            with self.assertRaisesRegex(ValueError, "source changed while reading"):
                audit.audit_consumers(self.raw)

    def test_catalogue_membership_never_upgrades_completeness(self):
        inside = [{"va": 0x401000, "instruction_size": 1}, {"va": 0x401001, "instruction_size": 1}]
        straddling_and_after = [{"va": 0x401002, "instruction_size": 2},
                               {"va": 0x401003, "instruction_size": 1}]
        for extra, include_sites in (([], True), (straddling_and_after, True), ([], False)):
            with self.subTest(extra=extra, include_sites=include_sites), self.parent_snapshot():
                with ExitStack() as stack:
                    stack.enter_context(patch.object(audit, "NATIVE_CONSUMERS", (self.native,)))
                    stack.enter_context(patch.object(audit, "authenticate_original", return_value=sha(self.raw)))
                    stack.enter_context(patch.object(audit, "inspect_pe", return_value=self.pe))
                    stack.enter_context(patch.object(audit, "decode_span", return_value=self.instructions))
                    inventory = stack.enter_context(patch.object(audit, "audit_original", return_value={
                        "status": "inventory_only", "review_sites": [dict(site) for site in inside + extra]}))
                    result = audit.audit_consumers(self.raw, include_sites=include_sites)
                inventory.assert_called_once_with(self.raw, include_sites=True)
                self.assertEqual(result["coverage"]["sites_inside_catalog_spans"], 2)
                self.assertEqual(result["coverage"]["sites_outside_catalog_spans"], len(extra))
                self.assertEqual(result["coverage"]["status"], "incomplete")
                self.assertEqual(result["native_consumer_coverage"], "incomplete")
                for key in ("candidate_built", "game_runtime_executed", "expanded_world_safe", "promotion_ready"):
                    self.assertIs(result[key], False)
                for row in result["native_consumers"] + result["parent"]["reviewed_source_consumers"]:
                    self.assertIs(row["world200_adapted"], False)
                if include_sites:
                    self.assertEqual([site["catalog_spans"] for site in result["review_sites"]],
                                     [[self.native.name], [self.native.name]] + [[]] * len(extra))
                else:
                    self.assertNotIn("review_sites", result)
                self.assertNotIn("review_sites", result["inventory"])


if __name__ == "__main__":
    unittest.main()
