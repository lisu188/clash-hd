"""Complete HD 1080p validation successor with an English Campaign label."""

from pathlib import Path

from . import battle_hd_complete_wasd as parent
from . import campaign_label as label

pe, generic = parent.pe, parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION, RESOLUTIONS = parent.RESOLUTION, parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-wasd-validation") + "-campaign-validation"
REVISION = "complete_hd_campaign_label_1080_v1"
CANDIDATE_SHA256 = "e0d549372e0e6386e25318ac5fabb9cd1f7ad8e70f736839db42e5c7fac48373"
PROBE_SHA256 = "47fb15b637c6c228fba356da91878fefb4e9a4c54b805cdd6fb7f237f5dedf81"
CODE = 0x5ABC00


def source_hashes():
    paths = (Path(__file__), Path(label.__file__))
    return parent.source_hashes() | {"src/patcher/" + path.name: pe._sha(path.read_bytes()) for path in paths}


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "WASD predecessor")
    view = pe.inspect_pe(image)
    _, relocations = pe._old_relocations(image, view)
    choice = parent.parent.choice
    window = choice.window
    code = label.emit(CODE)
    pe._require(window.CODE + len(window.emit()[0]) <= CODE and CODE + len(code) <= choice.CODE,
                "Campaign label overlaps battle adapters")
    site, old_call, target, purpose = label.hook(CODE)
    edits = []
    for va, old, new in ((CODE, bytes(len(code)), code), (site, old_call, label.bg._branch(site, target))):
        rva = va - view.image_base
        offset = view.file_offset(rva, len(old))
        pe._require(old and len(old) == len(new) and old != new and image[offset:offset + len(old)] == old
                    and all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations)
                    and all(va + len(old) <= e.va or e.va + len(e.old) <= va for e in edits),
                    f"Campaign label preimage, relocation or overlap at {va:#x}")
        edits.append(pe.ByteEdit(offset, rva, va, old, new, purpose))
    output = bytearray(image)
    for edit in edits:
        output[edit.offset:edit.offset + len(edit.old)] = edit.new
    return bytes(output), edits


def _probe(final, view, meta, inherited):
    reads = generic._inherited_reads(view, inherited)
    script, contract = generic.parent.render_probe(final, meta, reads)
    marker = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(marker.endswith(suffix) and script.count(marker) == 1, "generic probe marker differs")
    revised = marker.removesuffix(suffix) + " revision=" + REVISION
    return script.replace(marker, revised), dict(contract, acceptance_marker=revised)


def issue(original, image, ancestry, parent_probe):
    pe._identity(original, BASE_SHA256, "retail executable")
    sources = source_hashes()
    pe._require(
        (ancestry.get("stage"), ancestry.get("recipe_revision"), ancestry.get("resolution"),
         ancestry.get("profile"), ancestry.get("candidate_sha256"), ancestry.get("probe_sha256"))
        == (parent.STAGE, parent.REVISION, RESOLUTION, "completehd", parent.CANDIDATE_SHA256, parent.PROBE_SHA256)
        and ancestry.get("source_hashes") == parent.source_hashes()
        and pe._sha(parent_probe.encode("ascii")) == parent.PROBE_SHA256,
        "authenticated WASD build required",
    )
    final, edits = _install(image)
    pe._identity(final, CANDIDATE_SHA256, "Campaign label candidate")
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "Campaign label patch replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=label.GROUP, rationale=label.PURPOSE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_campaign_label_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        validation_stage_only=True, runtime_verified=False, manual_input_proof=False, promotion_ready=False,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=label.GROUP) for edit in edits],
    )
    script, contract = _probe(final, view, meta, ancestry["probe_contract"])
    pe._identity(script.encode("ascii"), PROBE_SHA256, "Campaign label probe")
    meta.update(probe_contract=contract, probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "Campaign label sources changed during construction")
    return final, meta, script


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "Campaign label recipe requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
