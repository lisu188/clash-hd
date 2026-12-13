"""Center the native player view in a bounded 1920x1080 map."""

from pathlib import Path

from . import battle_hd_complete_slot_cursor as parent
from . import hd_multires_repairs as generic
from . import complete_center_camera

pe = parent.pe
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION = parent.RESOLUTION
RESOLUTIONS = parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-validation") + "-camera-validation"
REVISION = "complete_hd_tactical_camera_1080_v1"
GROUP = "complete-hd-map-camera"
RATIONALE = "Preserve the native focal tile on map entry and player changes and dock the turn flag away from the restored map."
CANDIDATE_SHA256 = "d0f466f26a80695ade4f1f1b391a170bf8dec8be2930071f0c84348b97f6ed26"
PROBE_SHA256 = "bd9464e7667e545186f491818de5db5c751a9ba264cf5618e4fe5bf4af69f14a"
COMPONENTS = (complete_center_camera,)


def source_hashes():
    sources = [Path(__file__), *(Path(module.__file__) for module in COMPONENTS)]
    return parent.source_hashes() | {"src/patcher/" + path.name: pe._sha(path.read_bytes()) for path in sources}


def coordinate_edits():
    return complete_center_camera.coordinate_edits() + complete_center_camera.banner_edits()


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "Complete HD slot cursor predecessor")
    view = pe.inspect_pe(image)
    _, relocations = pe._old_relocations(image, view)
    result, changes = bytearray(image), []
    for va, old, new, purpose in coordinate_edits():
        rva = va - view.image_base
        at = view.file_offset(rva, len(old))
        pe._require(old and old != new and len(old) == len(new) and image[at:at+len(old)] == old
                    and all(at + len(old) <= e.offset or e.offset + len(e.old) <= at for e in changes)
                    and all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations),
                    f"slot cursor preimage, overlap or loader operand differs at {va:#x}")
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
        "authenticated slot cursor predecessor required",
    )
    final, edits = _install(image)
    pe._identity(final, CANDIDATE_SHA256, "map camera candidate")
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "map camera replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_camera_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=GROUP) for edit in edits],
        camera_shift_tiles=list(complete_center_camera.SHIFT),
        native_view_tiles=list(complete_center_camera.NATIVE),
        expanded_view_tiles=list(complete_center_camera.EXPANDED),
    )
    # The hooks, banner operands and adapter are in executable sections, which the
    # probe always verifies in full. Retain the additional data reads too.
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    probe, contract = generic.parent.render_probe(final, meta, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "generic probe marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    pe._identity(probe.encode("ascii"), PROBE_SHA256, "map camera probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "map camera sources changed during construction")
    return final, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "map camera stage requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
