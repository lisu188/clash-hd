"""Complete HD with immediate single-player turns on the map and battlefield."""

from pathlib import Path

from . import battle_hd_complete_wasd as parent
from . import complete_center_choice as choice, solo_turns as solo

pe, generic = parent.pe, parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION, RESOLUTIONS = parent.RESOLUTION, parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-wasd-validation") + "-solo-validation"
REVISION = "complete_hd_tactical_solo_1080_v1"
CANDIDATE_SHA256 = "bd62a7954d61457b37c3ed8427146869a44dd32cfd850cfd9d19e433f90f0da7"
PROBE_SHA256 = "bc529f4682f43a834db74127b2bf5858e883a3351d6873804e3455bf9f36617a"
# A dedicated 512-byte range between the tactical window and the prompt adapters.
CODE, LIMIT = choice.CODE - 1024, choice.CODE - 512


def source_hashes():
    sources = parent.source_hashes()
    for path in (Path(__file__), Path(solo.__file__)):
        sources["src/patcher/" + path.name] = pe._sha(path.read_bytes())
    return sources


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "Complete HD parent")
    pe._require(choice.window.CODE + len(choice.window.emit()[0]) <= CODE, "turns overlap battle window")
    final, edits = solo.install(image, CODE, LIMIT)
    pe._identity(final, CANDIDATE_SHA256, "single-player turns")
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
        "authenticated Complete HD predecessor required",
    )
    final, edits = _install(image)
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "single-player patch replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=solo.GROUP, rationale=solo.RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_solo_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        validation_stage_only=True, runtime_verified=False, manual_input_proof=False, promotion_ready=False,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=solo.GROUP) for edit in edits],
    )
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    script, contract = generic.parent.render_probe(final, meta, reads)
    marker = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(marker.endswith(suffix) and script.count(marker) == 1, "generic probe marker differs")
    revised = marker.removesuffix(suffix) + " revision=" + REVISION
    script = script.replace(marker, revised)
    pe._identity(script.encode("ascii"), PROBE_SHA256, "single-player probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=revised), probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "turn sources changed during construction")
    return final, meta, script


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "Complete HD solo turns require 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
