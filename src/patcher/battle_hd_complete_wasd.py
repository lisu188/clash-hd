"""Complete HD 1080p validation build with WASD on the adventure map."""

from pathlib import Path

from . import battle_hd_complete_choice as parent
from . import map_wasd as wasd

pe, generic = parent.pe, parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION, RESOLUTIONS = parent.RESOLUTION, parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-choice-validation") + "-wasd-validation"
REVISION = "complete_hd_tactical_wasd_1080_v1"
CANDIDATE_SHA256 = "8e007a53eac45a97885bc684eb9174988edf775531f04bd575c4e8bbec349688"
PROBE_SHA256 = "d9af9672aeeb49fdb1c194bfc755a6fd3de36b12879ef6c77e00e609dfcdfc26"
# The shaded prompt uses the first 430 bytes of its 512-byte reservation.
LIMIT = parent.choice.window.LIMIT
CODE = LIMIT - 80


def source_hashes():
    sources = parent.source_hashes()
    for path in (Path(__file__), Path(wasd.__file__)):
        sources["src/patcher/" + path.name] = pe._sha(path.read_bytes())
    return sources


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "shaded battle choice")
    pe._require(parent.choice.CODE + len(parent.choice.emit()[0]) <= CODE, "WASD overlaps battle choice")
    final, edits = wasd.install(image, CODE, LIMIT)
    pe._identity(final, CANDIDATE_SHA256, "WASD candidate")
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
        "authenticated battle choice required",
    )
    final, edits = _install(image)
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "WASD patch replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=wasd.GROUP, rationale=wasd.RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_wasd_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        validation_stage_only=True, runtime_verified=False, manual_input_proof=False, promotion_ready=False,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=wasd.GROUP) for edit in edits],
    )
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    script, contract = generic.parent.render_probe(final, meta, reads)
    marker = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(marker.endswith(suffix) and script.count(marker) == 1, "generic probe marker differs")
    revised = marker.removesuffix(suffix) + " revision=" + REVISION
    script = script.replace(marker, revised)
    pe._identity(script.encode("ascii"), PROBE_SHA256, "WASD probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=revised), probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "WASD sources changed during construction")
    return final, meta, script


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "Complete HD WASD requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
