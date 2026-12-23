"""CompleteHD 1920x1080 validation build that keeps the frame and the buttons after a Keep."""

from pathlib import Path

from . import battle_hd_complete_castle_click as parent
from . import complete_center_keep_return as keep

pe = parent.pe
generic = parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION = parent.RESOLUTION
RESOLUTIONS = parent.RESOLUTIONS
# The loaded-image check accepts at most 512 characters. "-trim-tap-keep" would need 516.
STAGE = parent.STAGE.removesuffix("-trim-tap-validation") + "-keep-validation"
REVISION = "complete_hd_tactical_keep_return_1080_v1"
CANDIDATE_SHA256 = "2735900fe991a6953c479ff5986d89889906bc8103759555ea11f05a68e19880"
PROBE_SHA256 = "b16e5c2f007525c6b2620ca63859872cc54c1d2dadfe29f963c354e0cae6fa6b"
GROUP = "complete-hd-keep-return"
RATIONALE = "Keep the map frame and all six action buttons when the player leaves a Keep."


def source_hashes():
    sources = parent.source_hashes()
    for path in (Path(__file__), Path(keep.__file__)):
        sources["src/patcher/" + path.name] = pe._sha(path.read_bytes())
    return sources


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "castle click predecessor")
    view = pe.inspect_pe(image)
    _, relocations = pe._old_relocations(image, view)
    edits = []
    for group, rows in keep.return_edits():
        for va, old, new, purpose in rows:
            rva = va - view.image_base
            offset = view.file_offset(rva, len(old))
            end = offset + len(old)
            pe._require(old and len(old) == len(new) and old != new and image[offset:end] == old
                        and all(end <= e.offset or e.offset + len(e.old) <= offset for _, e in edits)
                        and all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations),
                        f"keep return bytes, overlap or loader operand differ at {va:#x}")
            edits.append((group, pe.ByteEdit(offset, rva, va, old, new, purpose)))
    output = bytearray(image)
    for _, edit in edits:
        output[edit.offset:edit.offset + len(edit.old)] = edit.new
    final = bytes(output)
    pe._identity(final, CANDIDATE_SHA256, "keep return candidate")
    return final, edits


def _probe(final, view, meta, inherited):
    reads = generic._inherited_reads(view, inherited)
    script, contract = generic.parent.render_probe(final, meta, reads)
    marker = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(marker.endswith(suffix) and script.count(marker) == 1, "generic probe marker differs")
    revised = marker.removesuffix(suffix) + " revision=" + REVISION
    script = script.replace(marker, revised)
    pe._identity(script.encode("ascii"), PROBE_SHA256, "keep return probe")
    return script, dict(contract, acceptance_marker=revised)


def issue(original, image, ancestry, parent_probe):
    pe._identity(original, BASE_SHA256, "retail executable")
    sources = source_hashes()
    pe._require(
        (ancestry.get("stage"), ancestry.get("recipe_revision"), ancestry.get("resolution"),
         ancestry.get("profile"), ancestry.get("candidate_sha256"), ancestry.get("probe_sha256"))
        == (parent.STAGE, parent.REVISION, RESOLUTION, "completehd", parent.CANDIDATE_SHA256, parent.PROBE_SHA256)
        and ancestry.get("source_hashes") == parent.source_hashes()
        and pe._sha(parent_probe.encode("ascii")) == parent.PROBE_SHA256,
        "authenticated castle click predecessor required",
    )
    final, edits = _install(image)
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "keep return patch replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_keep_return_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        keep_return=dict(leave=keep.LEAVE, claim=keep.CLAIM, castle=keep.CASTLE),
        validation_stage_only=True, runtime_verified=False, manual_input_proof=False, promotion_ready=False,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=group) for group, edit in edits],
    )
    script, contract = _probe(final, view, meta, ancestry["probe_contract"])
    meta.update(probe_contract=contract, probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "keep return sources changed during construction")
    return final, meta, script


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "keep return repair requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
