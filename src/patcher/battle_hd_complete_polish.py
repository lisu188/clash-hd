"""Center castle and Options controls and align temporary game overlays at 1080p."""

from pathlib import Path

from . import battle_hd_complete_army as parent
from . import hd_multires_repairs as generic
from . import complete_center_options
from . import complete_center_dialogs
from . import complete_center_castle_menu
from . import complete_center_court
from . import complete_center_barracks
from . import complete_center_building_info
from . import complete_center_recruit
from . import complete_center_battle_info

pe = parent.pe
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION = parent.RESOLUTION
RESOLUTIONS = parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-validation") + "-polish-validation"
REVISION = "complete_hd_tactical_polish_1080_v1"
GROUP = "complete-hd-overlay-placement"
RATIONALE = "Align the drawing, backing and input of castle panels, Options, prompts and context help at 1080p."
CANDIDATE_SHA256 = "d965928b64b941e8e3e2d8211fd31efd338fd6378a593f4cc14e521b1a37a660"
PROBE_SHA256 = "b29087807896d749ec8dcf9675763903381931f035b3d111f730f2566c6cf6e8"
COMPONENTS = (
    complete_center_options,
    complete_center_dialogs,
    complete_center_castle_menu,
    complete_center_court,
    complete_center_barracks,
    complete_center_building_info,
    complete_center_recruit,
    complete_center_battle_info,
)


def source_hashes():
    sources = [Path(__file__), *(Path(module.__file__) for module in COMPONENTS)]
    return parent.source_hashes() | {"src/patcher/" + path.name: pe._sha(path.read_bytes()) for path in sources}


def coordinate_edits():
    return tuple(edit for module in COMPONENTS for edit in module.coordinate_edits())


def _probe_reads(view, ancestry, edits):
    # Include every descriptor outside the automatic executable-section
    # coverage. Some tables end in unaligned words or single bytes.
    extra = [{"rva": e.rva, "bytes": len(e.new)} for e in edits]
    return generic._inherited_reads(view, {"checked_ranges": ancestry["probe_contract"]["checked_ranges"] + extra})


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "Complete HD army predecessor")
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
        "authenticated army predecessor required",
    )
    final, edits = _install(image)
    pe._identity(final, CANDIDATE_SHA256, "overlay candidate")
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "overlay replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_polish_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=GROUP) for edit in edits],
        overlay_components=[module.__name__.split('.')[-1] for module in COMPONENTS],
    )
    reads = _probe_reads(view, ancestry, edits)
    probe, contract = generic.parent.render_probe(final, meta, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "generic probe marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    pe._identity(probe.encode("ascii"), PROBE_SHA256, "overlay probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "overlay sources changed during construction")
    return final, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "overlay requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
