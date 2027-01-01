"""A common, reversible startup edit for the two Complete HD validation builds."""

from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

from . import hd_multires_repairs as generic, menu_start, pe_extension as pe

GROUP = "complete-hd-main-menu"


@dataclass(frozen=True)
class MenuBuild:
    parent: ModuleType
    module: str
    stage: str
    revision: str
    candidate_sha256: str
    probe_sha256: str
    notices: ModuleType | None = None

    def install(self, image):
        pe._identity(image, self.parent.CANDIDATE_SHA256, "menu predecessor")
        view = pe.inspect_pe(image)
        _, relocations = pe._old_relocations(image, view)
        rows = list(menu_start.STARTUP)
        if self.notices:
            rows.extend(self.notices.edits())
        hooks = []
        for va, old, new, purpose in rows:
            rva = va - view.image_base
            hooks.append(pe.HookPatch(view.file_offset(rva, len(old)), rva, va, old, new, purpose))
        edits, added, _, removed = pe._prepare_hooks(image, view, hooks, (), relocations, 0, 0)
        pe._require(not added and not removed, "unexpected menu relocation")
        output = bytearray(image)
        for edit in edits:
            output[edit.offset:edit.offset + len(edit.old)] = edit.new
        final = bytes(output)
        pe._identity(final, self.candidate_sha256, "main menu candidate")
        return final, edits

    def source_hashes(self):
        paths = [Path(self.module), Path(__file__), Path(menu_start.__file__)]
        if self.notices:
            paths.append(Path(self.notices.__file__))
        return self.parent.source_hashes() | {
            "src/patcher/" + path.name: pe._sha(path.read_bytes()) for path in paths}

    def issue(self, original, image, ancestry, parent_probe):
        parent = self.parent
        pe._identity(original, parent.BASE_SHA256, "retail executable")
        pe._identity(parent_probe.encode("ascii"), parent.PROBE_SHA256, "menu predecessor probe")
        sources = self.source_hashes()
        expected = dict(stage=parent.STAGE, recipe_revision=parent.REVISION, profile="completehd",
                        resolution=parent.RESOLUTION, candidate_sha256=parent.CANDIDATE_SHA256,
                        probe_sha256=parent.PROBE_SHA256, source_hashes=parent.source_hashes())
        pe._require(all(ancestry.get(k) == v for k, v in expected.items()), "menu predecessor differs")
        final, edits = self.install(image)
        view = pe.inspect_pe(final)
        records = generic.records.byte_records(original, final, view)
        pe._require(generic.records.apply_records(original, records, expected_base_sha256=parent.BASE_SHA256,
                                                 view=view) == final, "main menu replay differs")
        reason = "Open directly on the indexed menu and retain playback later."
        if self.notices:
            reason += " Shade the map behind notices."
        for record in records:
            record.update(candidate_stage=self.stage, group=GROUP, rationale=reason)
        meta = dict(ancestry, stage=self.stage, recipe_revision=self.revision, schema="clash95_main_menu_v1",
                    candidate_sha256=self.candidate_sha256, candidate_bytes=len(final), source_hashes=sources,
                    predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
                    patch_records=records,
                    stage_edits=[dict(e.metadata(), stage=self.stage, group=GROUP) for e in edits],
                    validation_stage_only=True, runtime_verified=False, manual_input_proof=False, promotion_ready=False)
        if self.notices:
            meta["map_notices"] = dict(dialogs=len(self.notices.SITES), background="shaded-map", parchment_frame=False)
        reads = generic._inherited_reads(view, ancestry["probe_contract"])
        probe, contract = generic.parent.render_probe(final, meta, reads)
        old = contract["acceptance_marker"]
        suffix = " revision=" + generic.parent.REVISION
        pe._require(old.endswith(suffix) and probe.count(old) == 1, "unexpected menu probe marker")
        marker = old.removesuffix(suffix) + " revision=" + self.revision
        probe = probe.replace(old, marker)
        pe._identity(probe.encode("ascii"), self.probe_sha256, "main menu probe")
        meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=self.probe_sha256)
        pe._require(sources == self.source_hashes(), "menu sources changed during construction")
        return final, meta, probe

    def build_candidate(self, original, resolution):
        pe._identity(original, self.parent.BASE_SHA256, "retail executable")
        pe._require(resolution == self.parent.RESOLUTION, "Complete HD main menu requires 1920x1080")
        return self.issue(original, *self.parent.build_candidate(original, resolution))
