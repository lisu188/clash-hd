"""1080p validation stage for native notices over a shaded adventure map."""

from pathlib import Path

from . import battle_hd_complete_choice as parent
from . import complete_center_notices as notices

pe, generic = parent.pe, parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION, RESOLUTIONS = parent.RESOLUTION, parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-choice-validation") + "-notices-validation"
REVISION = "complete_hd_notices_1080_v1"
CANDIDATE_SHA256 = "81c88be5ee453662ba0a86cbfbe07820340882deb7b7ffd0941c9fd3ac634999"
PROBE_SHA256 = "2fbbcf7b5c65c85b19a185e945526e63e491d07e880d998ef39095263b210985"
GROUP = "complete-hd-map-notices"
RATIONALE = "Dim the adventure map behind parchment notices and restore it on dismissal."


def source_hashes():
    sources = parent.source_hashes()
    for path in (Path(__file__), Path(notices.__file__)):
        sources["src/patcher/" + path.name] = pe._sha(path.read_bytes())
    return sources


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "battle choice predecessor")
    view = pe.inspect_pe(image)
    _, relocations = pe._old_relocations(image, view)
    hooks = []
    for va, old, new, purpose in notices.edits():
        rva = va - view.image_base
        hooks.append(pe.HookPatch(view.file_offset(rva, len(old)), rva, va, old, new, purpose))
    # These are relative calls inside existing executable space. Displacing
    # a loader operand or overlapping any other hook must fail before writing.
    edits, _, _, _ = pe._prepare_hooks(image, view, hooks, (), relocations, 0, 0)
    output = bytearray(image)
    for edit in edits:
        output[edit.offset:edit.offset + len(edit.old)] = edit.new
    final = bytes(output)
    pe._identity(final, CANDIDATE_SHA256, "map notice candidate")
    return final, edits


def issue(original, image, ancestry, parent_probe):
    pe._identity(original, BASE_SHA256, "retail executable")
    sources = source_hashes()
    pe._require(
        (ancestry.get("stage"), ancestry.get("recipe_revision"), ancestry.get("resolution"),
         ancestry.get("profile"), ancestry.get("candidate_sha256"), ancestry.get("probe_sha256"))
        == (parent.STAGE, parent.REVISION, RESOLUTION, "completehd", parent.CANDIDATE_SHA256, parent.PROBE_SHA256)
        and ancestry.get("source_hashes") == parent.source_hashes()
        and pe._sha(parent_probe.encode("ascii")) == parent.PROBE_SHA256,
        "authenticated battle choice required",
    )
    final, edits = _install(image)
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "map notice replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_map_notices_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        map_notices=dict(dialogs=len(notices.SITES), background="shaded-map", parchment_frame=False),
        validation_stage_only=True, runtime_verified=False, manual_input_proof=False, promotion_ready=False,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=GROUP) for edit in edits],
    )
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    script, contract = generic.parent.render_probe(final, meta, reads)
    marker = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(marker.endswith(suffix) and script.count(marker) == 1, "generic probe marker differs")
    revised = marker.removesuffix(suffix) + " revision=" + REVISION
    script = script.replace(marker, revised)
    pe._identity(script.encode("ascii"), PROBE_SHA256, "map notice probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=revised), probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "map notice sources changed during construction")
    return final, meta, script


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "map notices require 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
