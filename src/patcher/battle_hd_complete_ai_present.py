"""Batch final terrain copies during AI pathfinding on the Complete HD map."""

from pathlib import Path

from . import battle_hd_complete_cursor as parent
from . import hd_multires_repairs as generic
from . import complete_center_ai_present

pe = parent.pe
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION = parent.RESOLUTION
RESOLUTIONS = parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-validation") + "-aipresent-validation"
REVISION = "complete_hd_tactical_ai_present_1080_v1"
GROUP = "complete-hd-ai-present"
RATIONALE = "Publish updated map tiles together during AI pathfinding while preserving per-tile simulation."
CANDIDATE_SHA256 = "117b7e08f70cb4d956c971f64b99a9652ea12b9e56ef395e63457f00ca75fbd2"
PROBE_SHA256 = "ffa9bab97642a1a556ba9d13a11e94c4da923254d212e9763f3341c11652f2f5"
COMPONENTS = (complete_center_ai_present,)


def source_hashes():
    sources = [Path(__file__), *(Path(module.__file__) for module in COMPONENTS)]
    return parent.source_hashes() | {"src/patcher/" + path.name: pe._sha(path.read_bytes()) for path in sources}


def coordinate_edits():
    return tuple(edit for module in COMPONENTS for edit in module.coordinate_edits())


STATE = complete_center_ai_present.STATE
STATE_SIZE = complete_center_ai_present.STATE_SIZE


def _scratch(view, image, relocations):
    rva = STATE - view.image_base
    at = view.file_offset(rva, STATE_SIZE)
    sections = [s for s in view.sections if s.name.rstrip(b"\0") == b".hdstate"]
    pe._require(len(sections) == 1 and sections[0].characteristics == 0xC0000040
                and sections[0].rva <= rva and rva + STATE_SIZE <= sections[0].rva + sections[0].virtual_size
                and image[at:at+STATE_SIZE] == bytes(STATE_SIZE)
                and all(rva + STATE_SIZE <= loc or loc + 4 <= rva for loc in relocations),
                "AI scratch requires unused zeroed RW data")
    return at


def _probe_reads(view, ancestry, edits):
    extra = [{"rva": e.rva, "bytes": len(e.new)} for e in edits]
    extra.append({"rva": STATE - view.image_base, "bytes": STATE_SIZE})
    return generic._inherited_reads(view, {"checked_ranges": ancestry["probe_contract"]["checked_ranges"] + extra})


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "Complete HD cursor predecessor")
    view = pe.inspect_pe(image)
    _, relocations = pe._old_relocations(image, view)
    scratch = _scratch(view, image, relocations)
    result, changes = bytearray(image), []
    for va, old, new, purpose in coordinate_edits():
        rva = va - view.image_base
        at = view.file_offset(rva, len(old))
        pe._require(old and old != new and len(old) == len(new) and image[at:at+len(old)] == old
                    and (at + len(old) <= scratch or scratch + STATE_SIZE <= at)
                    and all(at + len(old) <= e.offset or e.offset + len(e.old) <= at for e in changes)
                    and all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations),
                    f"AI presentation preimage, overlap or loader operand differs at {va:#x}")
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
        "authenticated cursor predecessor required",
    )
    final, edits = _install(image)
    pe._identity(final, CANDIDATE_SHA256, "AI presentation candidate")
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "AI presentation replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_ai_present_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=GROUP) for edit in edits],
        ai_present_scratch=dict(va=STATE, size=STATE_SIZE, initial_value=0),
    )
    reads = _probe_reads(view, ancestry, edits)
    probe, contract = generic.parent.render_probe(final, meta, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "generic probe marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    pe._identity(probe.encode("ascii"), PROBE_SHA256, "AI presentation probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "AI presentation sources changed during construction")
    return final, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "AI presentation stage requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
