"""Issue the same adventure map shortcuts over either authenticated 1080p menu."""

from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

from . import hd_multires_repairs as generic, map_shortcuts as keys, pe_extension as pe

CODE, LIMIT = 0x5AD600, 0x5ADA00
PREVIOUS, STATE = 0x5ADC00, 0x64EB1C


@dataclass(frozen=True)
class ShortcutBuild:
    parent: ModuleType
    module: str
    stage: str
    revision: str
    candidate_sha256: str
    probe_sha256: str

    def source_hashes(self):
        paths = (Path(self.module), Path(__file__), Path(keys.__file__))
        return self.parent.source_hashes() | {
            "src/patcher/" + path.name: pe._sha(path.read_bytes()) for path in paths}

    def install(self, image):
        final, edits = keys.install(image, self.parent.CANDIDATE_SHA256, base=CODE, limit=LIMIT,
                                    previous=PREVIOUS, state=STATE, complete=True)
        pe._identity(final, self.candidate_sha256, "map shortcuts candidate")
        return final, edits

    def issue(self, original, image, ancestry, parent_probe):
        parent = self.parent
        pe._identity(original, parent.BASE_SHA256, "retail executable")
        pe._identity(parent_probe.encode("ascii"), parent.PROBE_SHA256, "keyboard predecessor probe")
        sources = self.source_hashes()
        expected = dict(stage=parent.STAGE, recipe_revision=parent.REVISION, profile="completehd",
                        resolution=parent.RESOLUTION, candidate_sha256=parent.CANDIDATE_SHA256,
                        probe_sha256=parent.PROBE_SHA256, source_hashes=parent.source_hashes())
        pe._require(all(ancestry.get(k) == v for k, v in expected.items()), "keyboard predecessor differs")
        final, edits = self.install(image)
        view = pe.inspect_pe(final)
        records = generic.records.byte_records(original, final, view)
        pe._require(generic.records.apply_records(original, records, expected_base_sha256=parent.BASE_SHA256,
                                                 view=view) == final, "map shortcuts replay differs")
        for record in records:
            record.update(candidate_stage=self.stage, group=keys.GROUP, rationale=keys.RATIONALE)
        meta = dict(ancestry, stage=self.stage, recipe_revision=self.revision, schema="clash95_map_keys_v1",
                    candidate_sha256=self.candidate_sha256, candidate_bytes=len(final), source_hashes=sources,
                    predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
                    patch_records=records,
                    stage_edits=[dict(e.metadata(), stage=self.stage, group=keys.GROUP) for e in edits],
                    validation_stage_only=True, runtime_verified=False, manual_input_proof=False, promotion_ready=False)
        reads = generic._inherited_reads(view, ancestry["probe_contract"])
        probe, contract = generic.parent.render_probe(final, meta, reads)
        old = contract["acceptance_marker"]
        suffix = " revision=" + generic.parent.REVISION
        pe._require(old.endswith(suffix) and probe.count(old) == 1, "unexpected keyboard probe marker")
        marker = old.removesuffix(suffix) + " revision=" + self.revision
        probe = probe.replace(old, marker)
        pe._identity(probe.encode("ascii"), self.probe_sha256, "map shortcuts probe")
        meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=self.probe_sha256)
        pe._require(sources == self.source_hashes(), "map shortcut sources changed during construction")
        return final, meta, probe

    def build_candidate(self, original, resolution):
        pe._identity(original, self.parent.BASE_SHA256, "retail executable")
        pe._require(resolution == self.parent.RESOLUTION, "Complete HD map shortcuts require 1920x1080")
        return self.issue(original, *self.parent.build_candidate(original, resolution))
