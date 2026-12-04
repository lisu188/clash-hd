"""Original-backed 1080p tactical successor retaining Complete HD castle and map ownership."""

from dataclasses import replace
import struct
from . import battle_hd_1080 as framed
from . import battle_hd_complete_install as install
from . import battle_hd_complete_rebase as rebased
from . import hd_multires_minimap_bounds as bounds
from . import pe_extension as pe

RESOLUTION = "1920x1080"
RESOLUTIONS = (RESOLUTION,)
REVISION = "complete_hd_tactical_1080_v1"
STAGE = bounds.stage("completehd").removesuffix("-validation") + "-tactical-1080-validation"
BASE_SHA256 = pe.ORIGINAL_SHA256
CANDIDATE_SHA256 = "2c76b62bb230e2572d1d484a9e6f591c222082408b94df8890c01a373f391ac1"
FILES = (
    "src/patcher/battle_hd_complete.py",
    "src/patcher/battle_hd_complete_install.py",
    "src/patcher/battle_hd_complete_rebase.py",
)
MAP_ENTRIES = {
    "composition_guard": 0x5633C5,
    "draw_frame": 0x562C21,
    "compose_panel": 0x5637CC,
    "present_map_rect": 0x5638D0,
}


def source_hashes():
    root = framed.previous.tactical.edge.ROOT
    files = (bounds.SOURCE, *FILES)
    return (
        framed.source_hashes()
        | bounds.predecessor.source_hashes("completehd")
        | {key: pe._sha((root / key).read_bytes()) for key in files}
    )


def _map(meta):
    seen = []

    def walk(node):
        if not isinstance(node, dict):
            return
        entries = node.get("entry_vas", {})
        if all(key in entries for key in MAP_ENTRIES):
            seen.append({key: entries[key] for key in MAP_ENTRIES})
        for key in ("predecessor", "base_candidate"):
            walk(node.get(key))

    walk(meta)
    pe._require(seen == [MAP_ENTRIES], "unexpected Complete HD map composition ownership")
    return seen[0]


def _frame(base, code_va):
    frame = framed.hud.emit_frame(base)
    data = bytearray(frame.code)
    rerecorded = []
    for row in frame.relocations:
        if row.target == 0x566000:
            pe._require(
                row.kind == "rel32"
                and struct.unpack_from("<i", data, row.offset)[0] == row.target - base - row.offset - 4,
                "native frame constructor target differs",
            )
            row = replace(row, target=code_va + 0x566000 - rebased.OLD_BASE)
            struct.pack_into("<i", data, row.offset, row.target - base - row.offset - 4)
        rerecorded.append(row)
    pe._require(
        sum(r.target == code_va + 0x4000 for r in rerecorded) == 2, "two frame scratch constructors required"
    )
    return replace(frame, code=bytes(data), relocations=tuple(rerecorded))


def tactical_geometry(original, donor, parent, meta):
    """Emit the tactical operands and checked native edits for an authenticated Complete HD parent."""
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._identity(donor, framed.CANDIDATE_SHA256, "verified 1080p battle")
    view = pe.inspect_pe(parent)
    base = view.image_base + view.image_size
    begin = pe._align(rebased.CODE_BYTES, 16)
    frame = _frame(base + begin, base)
    finish = framed._return(frame.base_va + len(frame.code), _map(meta))
    dview = pe.inspect_pe(donor)
    sec = next(s for s in dview.sections if s.name.rstrip(b"\0") == b".btlhd")
    data = donor[sec.raw_offset : sec.raw_offset + sec.raw_size]
    legacy, operands = rebased.relocate(
        data,
        base=base,
        state=base + install.RX_RESERVATION,
        frame=frame.entries["frame"],
        stats=frame.entries["stats"],
    )
    code = legacy.ljust(begin, b"\0")
    operands = list(operands)
    for bundle in (frame, finish):
        pe._require(bundle.base_va == base + len(code), "discontinuous tactical code")
        operands.extend(replace(row, offset=row.offset + len(code)) for row in bundle.relocations)
        code += bundle.code
    edits = install.native_edits(original, parent, donor, view, base)
    for name, va, stack, _ in framed.previous.RETURN_SITES:
        rva = va - view.image_base
        offset = view.file_offset(rva, 6)
        old = b"\x81\xc4" + struct.pack("<I", stack)
        pe._require(
            parent[offset : offset + 6] == old == original[offset : offset + 6],
            "native result epilogue changed",
        )
        hook = b"\xe9" + struct.pack("<i", finish.entries[name] - va - 5) + b"\x90"
        edits.append(
            pe.ByteEdit(offset, rva, va, old, hook, "restore Complete HD ordinary-map frame after battle")
        )
    return code, operands, edits, finish.entries


def _compose(original, donor, parent, meta):
    pe._identity(parent, install.PARENT_SHA256, "verified 1080p Complete HD facilities")
    pe._require(
        meta["stage"] == bounds.stage("completehd")
        and meta["recipe_revision"] == bounds.REVISION
        and meta["candidate_sha256"] == install.PARENT_SHA256
        and meta["resolution"] == RESOLUTION,
        "Complete HD parent metadata differs",
    )
    code, operands, edits, observers = tactical_geometry(original, donor, parent, meta)
    result, edits, allocation = install.install(parent, code, operands, edits)
    pe._identity(result, CANDIDATE_SHA256, "Complete HD 1080p tactical stage")
    return result, edits, allocation, observers


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "Complete HD tactical supports canonical 1920x1080 only")
    inputs = source_hashes()
    parent, ancestry, prior_probe = bounds.build_candidate(original, resolution, profile="completehd")
    pe._require(ancestry["probe_sha256"] == pe._sha(prior_probe.encode()), "Complete HD parent probe differs")
    donor, proof, _ = framed.build_candidate(original, resolution)
    result, edits, allocation, observers = _compose(original, donor, parent, ancestry)
    final = pe.inspect_pe(result)
    records = framed.records.byte_records(original, result, final)
    pe._require(
        framed.records.apply_records(original, records, expected_base_sha256=BASE_SHA256, view=final) == result,
        "original-to-final tactical replay differs",
    )
    for row in records:
        row["candidate_stage"] = STAGE
        row["group"] = "complete-hd-tactical-1080"
        row["rationale"] = "Retain the complete facility/map profile and install the verified native battle."
    meta = dict(
        schema="clash95_complete_hd_tactical_1080_v1",
        profile="completehd",
        stage=STAGE,
        recipe_revision=REVISION,
        resolution=resolution,
        base_sha256=BASE_SHA256,
        original_sha256=BASE_SHA256,
        candidate_sha256=pe._sha(result),
        candidate_bytes=len(result),
        predecessor_candidate_sha256=ancestry["candidate_sha256"],
        predecessor_probe_sha256=ancestry["probe_sha256"],
        battle_donor_sha256=proof["candidate_sha256"],
        source_hashes=inputs,
        patch_records=records,
        stage_edits=[dict(e.metadata(), stage=STAGE, group="complete-hd-tactical-1080") for e in edits],
        allocation=allocation,
        return_observers=observers,
        battle_capacity=[20, 7],
        field_inclusive=[32, 16, 1311, 463],
        modal_state_va=ancestry["predecessor"]["modal_state_va"],
        map_entries=MAP_ENTRIES,
        expanded_battle_installed=True,
        bounded_small_world_integrated=True,
        validation_stage_only=True,
        runtime_verified=False,
        manual_input_proof=False,
        promotion_ready=False,
    )
    generic = bounds.predecessor.parent
    inherited = bounds.predecessor._inherited_reads(final, ancestry["probe_contract"])
    probe, contract = generic.render_probe(result, meta, inherited)
    marker = contract["acceptance_marker"]
    suffix = " revision=" + generic.REVISION
    pe._require(marker.endswith(suffix) and probe.count(marker) == 1, "unexpected tactical probe marker")
    replacement = marker.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(marker, replacement)
    meta.update(
        probe_contract=dict(contract, acceptance_marker=replacement), probe_sha256=pe._sha(probe.encode())
    )
    pe._require(inputs == source_hashes(), "tactical sources changed during construction")
    return result, meta, probe
