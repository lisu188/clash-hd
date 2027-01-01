"""Immediate single-player turns on top of the optional standard-map fixes."""

from pathlib import Path

from . import retail_fixes as parent, solo_turns as solo

pe, generic = parent.pe, parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION, RESOLUTIONS = parent.RESOLUTION, parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-fix4-validation") + "-fix5-validation"
REVISION = "complete_hd_retail_fixes_1080_v5"
CANDIDATE_SHA256 = "6dfa1afae19bb5d3f5716f604bfb858f10b04395e372aa31b13c64784d759af8"
PROBE_SHA256 = "40261de64825fa468c0b14152fd1d471fa8775458b7a8fda1d26018e52e6174b"
# Reserve the 512 bytes immediately before the installed End Turn code.
WINDOW = parent.parent.window
CODE = parent.END_TURN_CODE - 512


def source_hashes():
    paths = (Path(__file__), Path(solo.__file__))
    return parent.source_hashes() | {"src/patcher/" + path.name: pe._sha(path.read_bytes()) for path in paths}


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "gameplay fixes predecessor")
    pe._require(WINDOW.CODE + len(WINDOW.emit()[0]) <= CODE, "turns overlap battle window")
    final, edits = solo.install(image, CODE, parent.END_TURN_CODE)
    pe._identity(final, CANDIDATE_SHA256, "gameplay fixes with immediate turns")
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
        "authenticated gameplay fixes predecessor required",
    )
    final, edits = _install(image)
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "gameplay fixes replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=parent.GROUP,
                   rationale="Complete HD with WASD, E, gameplay and save fixes, and immediate single-player turns")
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_retail_fixes_v5",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        validation_stage_only=True, runtime_verified=False, manual_input_proof=False, promotion_ready=False,
        patch_records=records, stage_edits=[*ancestry["stage_edits"],
            *(dict(edit.metadata(), stage=STAGE, group=solo.GROUP) for edit in edits)],
    )
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    script, contract = generic.parent.render_probe(final, meta, reads)
    marker = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(marker.endswith(suffix) and script.count(marker) == 1, "generic probe marker differs")
    revised = marker.removesuffix(suffix) + " revision=" + REVISION
    script = script.replace(marker, revised)
    pe._identity(script.encode("ascii"), PROBE_SHA256, "gameplay fixes probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=revised), probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "gameplay fix sources changed during construction")
    return final, meta, script


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "gameplay fixes require Complete HD at 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
