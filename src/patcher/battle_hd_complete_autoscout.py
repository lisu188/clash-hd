"""Optional Complete HD 1080p recipe for the Shift action bar and Autoscout."""

from pathlib import Path

from . import battle_hd_complete_shortcuts as parent, map_autoscout as scout

pe, generic = parent.pe, parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION, RESOLUTIONS = parent.RESOLUTION, parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-hotkeys-validation") + "-scout-validation"
REVISION = "complete_hd_autoscout_1080_v3"
CANDIDATE_SHA256 = "c23d81cb38c98414ac2f9db21227c0466b4ab2bbb7dfad4d5d73e87612f2e934"
PROBE_SHA256 = "58faed409ac86379f92edc46f7c0ca3e25506b376e0e46ade0ef582b135fbe62"


def source_hashes():
    paths = (Path(__file__), Path(scout.__file__), Path(scout.bar.__file__), Path(scout.native.__file__))
    return parent.source_hashes() | {"src/patcher/" + path.name: pe._sha(path.read_bytes()) for path in paths}


def _probe(final, meta):
    view = pe.inspect_pe(final)
    reads = generic._inherited_reads(view, meta["probe_contract"])
    art = view.sections[-1]
    reads += "".join(f"\ndwo({view.image_base + art.rva + offset:08x})"
                     for offset in range(0, art.raw_size, 4))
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
        "authenticated map shortcuts predecessor required",
    )
    plan = scout.Overlay(image)
    scout.install(plan)
    final, edits = plan.build()
    pe._identity(final, CANDIDATE_SHA256, "Autoscout candidate")
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "Autoscout patch replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=scout.GROUP, rationale=scout.RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_autoscout_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        validation_stage_only=True, runtime_verified=False, manual_input_proof=False, promotion_ready=False,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=scout.GROUP) for edit in edits],
        autoscout_symbols=plan.symbols,
    )
    script, contract = _probe(final, meta)
    pe._identity(script.encode("ascii"), PROBE_SHA256, "Autoscout probe")
    meta.update(probe_contract=contract, probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "Autoscout sources changed during construction")
    return final, meta, script


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "Complete HD Autoscout requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
