"""Combine the verified 1080p tactical code with Complete HD's repaired castle facilities."""

import struct
from . import battle_hd_complete_v2 as physical
from . import hd_multires_complete_peasants as facilities

tactical = physical.parent
pe = tactical.pe
RESOLUTION = physical.RESOLUTION
RESOLUTIONS = physical.RESOLUTIONS
BASE_SHA256 = pe.ORIGINAL_SHA256
STAGE = facilities.STAGE.removesuffix("-validation") + "-tactical-nativepresent-validation"
REVISION = "complete_hd_facilities_tactical_1080_v1"
SOURCE = "src/patcher/battle_hd_complete_facilities.py"
FACILITY_PROBE = "86f3ff727aae3131320e7c09bc00bacf65a4e9b8a5c007d7a30a80a9984c9001"
CANDIDATE_SHA256 = "e2cf1e8ca649e1686656c057df2df5d0744d190ed5da7a22cfc6b3daa732ee20"


def source_hashes():
    root = tactical.framed.previous.tactical.edge.ROOT
    return (
        physical.source_hashes()
        | facilities.source_hashes()
        | {SOURCE: pe._sha((root / SOURCE).read_bytes())}
    )


def assemble_tactical(original, donor, parent, meta):
    """Retain the authenticated Complete HD geometry while installing the physical tactical callers."""
    view = pe.inspect_pe(parent)
    code, operands, edits, observers = tactical.tactical_geometry(original, donor, parent, meta)
    for va, opcode, centered, native, reason in physical.SITES:
        rva = va - view.image_base
        at = view.file_offset(rva, 5)
        old = bytes([opcode]) + struct.pack("<i", centered - va - 5)
        new = b"\xe8" + struct.pack("<i", native - va - 5)
        pe._require(
            parent[at : at + 5] == old and original[at : at + 5] == donor[at : at + 5] == new,
            "tactical dispatch changed",
        )
        edits.append(pe.ByteEdit(at, rva, va, old, new, reason))
    image, edits, allocation = tactical.install.install(parent, code, operands, edits)
    return image, edits, allocation, observers


def _assemble(original, donor, parent, meta):
    pe._identity(
        parent, tactical.install.FACILITY_PARENT_SHA256, "Complete HD with primary and peasants repairs"
    )
    pe._require(
        meta["stage"] == facilities.STAGE
        and meta["recipe_revision"] == facilities.REVISION
        and meta["candidate_sha256"] == tactical.install.FACILITY_PARENT_SHA256
        and meta["probe_sha256"] == FACILITY_PROBE
        and meta["resolution"] == RESOLUTION,
        "repaired Complete HD parent metadata differs",
    )
    image, edits, allocation, observers = assemble_tactical(original, donor, parent, meta)
    view = pe.inspect_pe(parent)
    pe._identity(image, CANDIDATE_SHA256, "physical tactical and repaired Complete HD facilities")
    old_primary = meta["predecessor"]["castle_primary"]
    facility_hooks = []
    for module in (old_primary, meta["peasants"]):
        for row in module["patch_records"]:
            at = row["offset"]
            if not view.headers_size <= at < len(original):
                continue
            expected = bytes.fromhex(row["new_hex"])
            pe._require(
                expected and image[at : at + len(expected)] == parent[at : at + len(expected)] == expected,
                "tactical installation changed a castle facility hook",
            )
            facility_hooks.append(row["va"])
    pe._require(
        len(set(facility_hooks)) == len(facility_hooks) == 20,
        "unexpected Complete HD facility-hook inventory",
    )
    return image, edits, allocation, observers, old_primary["state_va"], facility_hooks


def issue(original, donor, parent, ancestry):
    inputs = source_hashes()
    image, edits, allocation, observers, state, facility_hooks = _assemble(original, donor, parent, ancestry)
    result = make_receipt(
        original,
        image,
        edits,
        allocation,
        observers,
        state,
        facility_hooks,
        ancestry,
        stage=STAGE,
        revision=REVISION,
        inputs=inputs,
    )
    pe._require(inputs == source_hashes(), "combined constructor sources changed")
    return result


def make_receipt(
    original, image, edits, allocation, observers, state, facility_hooks, ancestry, *, stage, revision, inputs
):
    final = pe.inspect_pe(image)
    records = tactical.framed.records.byte_records(original, image, final)
    pe._require(
        tactical.framed.records.apply_records(original, records, expected_base_sha256=BASE_SHA256, view=final)
        == image,
        "combined tactical and facilities image replay failed",
    )
    for row in records:
        row.update(
            candidate_stage=stage,
            group="complete-hd-facilities-tactical",
            rationale="Preserve the repaired castle and map while installing physical tactical drawing and input.",
        )
    meta = dict(
        schema="clash95_complete_hd_facilities_tactical_v1",
        profile="completehd",
        stage=stage,
        recipe_revision=revision,
        resolution=RESOLUTION,
        base_sha256=BASE_SHA256,
        original_sha256=BASE_SHA256,
        candidate_sha256=pe._sha(image),
        candidate_bytes=len(image),
        predecessor_candidate_sha256=ancestry["candidate_sha256"],
        predecessor_probe_sha256=ancestry["probe_sha256"],
        battle_donor_sha256=tactical.framed.CANDIDATE_SHA256,
        physical_tactical_reference_sha256=physical.CANDIDATE_SHA256,
        source_hashes=inputs,
        patch_records=records,
        stage_edits=[dict(e.metadata(), stage=stage, group="complete-hd-facilities-tactical") for e in edits],
        allocation=allocation,
        return_observers=observers,
        battle_capacity=[20, 7],
        field_inclusive=[32, 16, 1311, 463],
        facility_hook_vas=facility_hooks,
        modal_state_va=state,
        map_entries=tactical.MAP_ENTRIES,
        expanded_battle_installed=True,
        bounded_small_world_integrated=True,
        validation_stage_only=True,
        runtime_verified=False,
        manual_input_proof=False,
        promotion_ready=False,
    )
    generic = tactical.bounds.predecessor.parent
    reads = tactical.bounds.predecessor._inherited_reads(final, ancestry["probe_contract"])
    probe, contract = generic.render_probe(image, meta, reads)
    marker = contract["acceptance_marker"]
    suffix = " revision=" + generic.REVISION
    pe._require(marker.endswith(suffix) and probe.count(marker) == 1, "combined probe marker differs")
    marker2 = marker.removesuffix(suffix) + " revision=" + revision
    probe = probe.replace(marker, marker2)
    meta.update(
        probe_contract=dict(contract, acceptance_marker=marker2), probe_sha256=pe._sha(probe.encode())
    )
    return image, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(
        resolution == RESOLUTION, "Complete HD facilities and tactical combination requires 1920x1080"
    )
    inputs = source_hashes()
    donor, _, _ = tactical.framed.build_candidate(original, resolution)
    parent, meta, probe = facilities.build_candidate(original, resolution, profile="completehd")
    pe._identity(probe.encode(), FACILITY_PROBE, "source-issued castle-primary and peasants probe")
    result = issue(original, donor, parent, meta)
    pe._require(result[1]["source_hashes"] == inputs, "complete source closure changed")
    return result
