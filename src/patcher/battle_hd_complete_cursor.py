"""Refresh pointer backing and align secondary click targets on the 1080p overlay build."""

from pathlib import Path

from . import battle_hd_complete_polish as parent
from . import hd_multires_repairs as generic
from . import complete_center_context, complete_center_cursor_restore

pe = parent.pe
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION = parent.RESOLUTION
RESOLUTIONS = parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-validation") + "-cursor-validation"
REVISION = "complete_hd_tactical_cursor_1080_v1"
GROUP = "complete-hd-cursor-restore"
RATIONALE = "Reacquire the map under the cursor after Options and align right-click help and unit grid edges."
CANDIDATE_SHA256 = "aff253172aa03165ee193bb45b51cf6857a3bc567bfbdff0b926502513dc2e78"
PROBE_SHA256 = "07e360ccb805ec6e1ae4155bfdc8470057533390f16a88343ba3593e06513240"
COMPONENTS = (complete_center_context, complete_center_cursor_restore)


def source_hashes():
    sources = [Path(__file__), *(Path(module.__file__) for module in COMPONENTS)]
    return parent.source_hashes() | {"src/patcher/" + path.name: pe._sha(path.read_bytes()) for path in sources}


def coordinate_edits():
    return tuple(edit for module in COMPONENTS for edit in module.coordinate_edits())


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "Complete HD overlay predecessor")
    view = pe.inspect_pe(image)
    _, relocations = pe._old_relocations(image, view)
    result, changes = bytearray(image), []
    for va, old, new, purpose in coordinate_edits():
        rva = va - view.image_base
        at = view.file_offset(rva, len(old))
        pe._require(old and old != new and len(old) == len(new) and image[at:at+len(old)] == old
                    and all(at + len(old) <= e.offset or e.offset + len(e.old) <= at for e in changes)
                    and all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations),
                    f"overlay preimage, overlap or loader operand differs at {va:#x}")
        result[at:at+len(old)] = new
        changes.append(pe.ByteEdit(at, rva, va, old, new, purpose))
    return bytes(result), changes


def issue(original, image, ancestry, parent_probe):
    pe._identity(original, BASE_SHA256, "retail executable")
    sources = source_hashes()
    pe._require(
        (ancestry.get("stage"), ancestry.get("recipe_revision"), ancestry.get("resolution"),
         ancestry.get("profile"), ancestry.get("candidate_sha256"), ancestry.get("probe_sha256"))
        == (parent.STAGE, parent.REVISION, RESOLUTION, "completehd", parent.CANDIDATE_SHA256, parent.PROBE_SHA256)
        and ancestry.get("source_hashes") == parent.source_hashes()
        and pe._sha(parent_probe.encode("ascii")) == parent.PROBE_SHA256,
        "authenticated overlay predecessor required",
    )
    final, edits = _install(image)
    pe._identity(final, CANDIDATE_SHA256, "cursor candidate")
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "cursor replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_cursor_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=GROUP) for edit in edits],
        cursor_components=[module.__name__.split('.')[-1] for module in COMPONENTS],
    )
    reads = parent._probe_reads(view, ancestry, edits)
    probe, contract = generic.parent.render_probe(final, meta, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "generic probe marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    pe._identity(probe.encode("ascii"), PROBE_SHA256, "cursor probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "cursor sources changed during construction")
    return final, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "cursor stage requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
