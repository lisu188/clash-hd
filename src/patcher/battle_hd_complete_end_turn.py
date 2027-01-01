"""Complete HD 1080p validation build with E for the adventure map's End Turn."""

from pathlib import Path

from . import battle_hd_complete_wasd as parent
from . import complete_center_choice as choice, map_end_turn as keys

pe, generic = parent.pe, parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION, RESOLUTIONS = parent.RESOLUTION, parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-wasd-validation") + "-endturn-validation"
REVISION = "complete_hd_tactical_end_turn_1080_v1"
CANDIDATE_SHA256 = "e02e8eba7e0c157fe35ea8b6063bdbead3559ae19224757a37085e76c93bfc00"
PROBE_SHA256 = "b13f882c197aadc12f1c9efd8da9c849b44fdf1595e057dadc9af985edd0d4c4"
# After the centered battle window, before the shaded encounter prompt.
CODE = choice.CODE - 512
STATE = choice.TOKEN + 4


def source_hashes():
    return parent.source_hashes() | {keys.SOURCE: pe._sha(Path(keys.__file__).read_bytes()),
                                     "src/patcher/" + Path(__file__).name: pe._sha(Path(__file__).read_bytes())}


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "adventure map predecessor")
    view = pe.inspect_pe(image)
    code, calls = keys.emit(CODE, STATE, complete=True)
    pe._require(choice.window.CODE + len(choice.window.emit()[0]) <= CODE
                and CODE + len(code) <= choice.CODE and STATE + 1 <= choice.window.trim.PAINT,
                "End Turn code or state overlaps the battle window")
    rva = CODE - view.image_base
    hooks = [pe.HookPatch(view.file_offset(rva, len(code)), rva, CODE, bytes(len(code)), code, keys.RATIONALE)]
    for va, old, target, purpose in calls:
        rva = va - view.image_base
        hooks.append(pe.HookPatch(view.file_offset(rva, len(old)), rva, va, old, choice.bg._branch(va, target),
                                  purpose, (pe.CodeRelocation(1, "rel32", target, purpose),)))
    _, fields = pe._old_relocations(image, view)
    edits, added, _, removed = pe._prepare_hooks(image, view, hooks, (), fields, CODE, len(code))
    pe._require(not added and not removed, "unexpected End Turn relocation")
    output = bytearray(image)
    for edit in edits:
        output[edit.offset:edit.offset + len(edit.old)] = edit.new
    final = bytes(output)
    pe._identity(final, CANDIDATE_SHA256, "End Turn candidate")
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
        "authenticated adventure map required",
    )
    final, edits = _install(image)
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "End Turn patch replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=keys.GROUP, rationale=keys.RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_end_turn_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        validation_stage_only=True, runtime_verified=False, manual_input_proof=False, promotion_ready=False,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=keys.GROUP) for edit in edits],
    )
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    script, contract = generic.parent.render_probe(final, meta, reads)
    marker = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(marker.endswith(suffix) and script.count(marker) == 1, "generic probe marker differs")
    revised = marker.removesuffix(suffix) + " revision=" + REVISION
    script = script.replace(marker, revised)
    pe._identity(script.encode("ascii"), PROBE_SHA256, "End Turn probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=revised), probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "End Turn sources changed during construction")
    return final, meta, script


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "Complete HD End Turn requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
