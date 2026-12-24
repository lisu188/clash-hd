"""CompleteHD 1920x1080 validation build with working castle walls and new buildings in the window."""

from pathlib import Path

from . import battle_hd_complete_pages as parent
from . import complete_center_castle_build as castle

pe = parent.pe
generic = parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION = parent.RESOLUTION
RESOLUTIONS = parent.RESOLUTIONS
# Like "-page" before it, "-wall" names the newest repair only: the name may have 512 characters.
STAGE = parent.STAGE.removesuffix("-page-validation") + "-wall-validation"
REVISION = "complete_hd_tactical_castle_build_1080_v1"
CANDIDATE_SHA256 = "f8017e6426e5b70e9153212c19371ad7381c1b1ba5b0785262cff2296f0075d8"
PROBE_SHA256 = "223326dc8720f1ee723dc70f36335514b704726088c50c1ebcc67ef5a8b33849"
GROUP = "complete-hd-castle-build"
RATIONALE = "Upgrade castle walls without a crash and show a new building and the money inside the castle window."


def source_hashes():
    sources = parent.source_hashes()
    for path in (Path(__file__), Path(castle.__file__)):
        sources["src/patcher/" + path.name] = pe._sha(path.read_bytes())
    return sources


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "page predecessor")
    view = pe.inspect_pe(image)
    _, relocations = pe._old_relocations(image, view)
    edits = []
    for group, rows in castle.castle_edits():
        for va, old, new, purpose in rows:
            rva = va - view.image_base
            offset = view.file_offset(rva, len(old))
            end = offset + len(old)
            pe._require(old and len(old) == len(new) and old != new and image[offset:end] == old
                        and all(end <= e.offset or e.offset + len(e.old) <= offset for _, e in edits)
                        and (group == castle.RESTORED or all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations)),
                        f"castle bytes, overlap or loader operand differ at {va:#x}")
            edits.append((group, pe.ByteEdit(offset, rva, va, old, new, purpose)))
    output = bytearray(image)
    for _, edit in edits:
        output[edit.offset:edit.offset + len(edit.old)] = edit.new
    final = bytes(output)
    pe._identity(final, CANDIDATE_SHA256, "castle candidate")
    return final, edits


def _probe(final, view, meta, inherited):
    reads = generic._inherited_reads(view, inherited)
    script, contract = generic.parent.render_probe(final, meta, reads)
    marker = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(marker.endswith(suffix) and script.count(marker) == 1, "generic probe marker differs")
    revised = marker.removesuffix(suffix) + " revision=" + REVISION
    script = script.replace(marker, revised)
    pe._identity(script.encode("ascii"), PROBE_SHA256, "castle probe")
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
        "authenticated page predecessor required",
    )
    final, edits = _install(image)
    pe._require(all(original[edit.offset:edit.offset + len(edit.new)] == edit.new
                    for group, edit in edits if group == castle.RESTORED), "restored bytes are not the original's")
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "castle patch replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_castle_build_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        castle_steps=dict(castle.STEP), money_bar=list(castle.BAR_AREA),
        validation_stage_only=True, runtime_verified=False, manual_input_proof=False, promotion_ready=False,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=group) for group, edit in edits],
    )
    script, contract = _probe(final, view, meta, ancestry["probe_contract"])
    meta.update(probe_contract=contract, probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "castle sources changed during construction")
    return final, meta, script


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "castle repair requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
