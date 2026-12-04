"""Recompose native adventure command sprites when the physical map returns from castle."""

import struct
from pathlib import Path
from . import battle_hd_complete_mouse as previous

pe = previous.pe
RESOLUTION = previous.RESOLUTION
RESOLUTIONS = previous.RESOLUTIONS
BASE_SHA256 = previous.BASE_SHA256
STAGE = previous.STAGE.removesuffix("-validation") + "-castlepanel-validation"
REVISION = "complete_hd_tactical_castle_panel_1080_v1"
SOURCE = "src/patcher/battle_hd_complete_castle_panel.py"
GROUP = "complete-hd-castle-return-panel"
RELEASE_CALL = 0x5C81A3
FRAME_PRESENTER = 0x56480D
RECOMPOSE = 0x6329A1
RECOMPOSE_SHA256 = "e12781fa0233eaf16b74c0eb5517945a591212cdc6bf03da44f92bee3cacb333"
CANDIDATE_SHA256 = "31e2078dfc548e5057f092cf7a5a03aa164906cf59b82a92f2829cd95828be62"
PARENT_SHA256 = previous.CANDIDATE_SHA256
PROBE_SHA256 = "bbf0a33e5dd55258e6c964f3b9da31feac3e2c72b66e9dfa222ab363876b1338"


def source_hashes():
    return previous.source_hashes() | {SOURCE: pe._sha(Path(__file__).read_bytes())}


def _branch(op, site, target):
    return bytes([op]) + struct.pack("<i", target - site - 5)


def _install(original, parent, meta):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._identity(parent, previous.CANDIDATE_SHA256, "mouse-repaired Complete HD tactical parent")
    pe._require(
        meta["stage"] == previous.STAGE
        and meta["recipe_revision"] == previous.REVISION
        and meta["resolution"] == RESOLUTION
        and meta["candidate_sha256"] == previous.CANDIDATE_SHA256
        and meta["probe_sha256"] == previous.PROBE_SHA256
        and meta["return_observers"]["recompose"] == RECOMPOSE
        and meta["return_observers"]["done"] == RECOMPOSE + 226,
        "tactical map owners differ",
    )
    view = pe.inspect_pe(parent)
    map_rva = RECOMPOSE - view.image_base
    at = view.file_offset(map_rva, 227)
    pe._identity(
        parent[at : at + 227],
        RECOMPOSE_SHA256,
        "ordinary-map composition guard, native panel and presentation",
    )
    rx, state = view.sections[-2:]
    mouse_va = meta["input_packet"]["guard_va"]
    mouse = previous.mouse.emit(mouse_va)
    mouse_at = view.file_offset(mouse_va - view.image_base, len(mouse.code))
    pe._require(
        parent[mouse_at : mouse_at + len(mouse.code)] == mouse.code
        and rx.name.rstrip(b"\0") == b".hdbtl"
        and rx.characteristics == pe.RX_CODE
        and state.name.rstrip(b"\0") == b".hdbstat"
        and view.relocation_rva + view.relocation_size <= mouse_va - view.image_base,
        "tactical padding owner differs",
    )
    thunk = pe._align(mouse_va + len(mouse.code), 16)
    code = _branch(0xE8, thunk, RECOMPOSE) + _branch(0xE9, thunk + 5, FRAME_PRESENTER)
    rva = thunk - view.image_base
    at = view.file_offset(rva, len(code))
    pe._require(
        at >= mouse_at + len(mouse.code)
        and at + len(code) <= rx.raw_offset + rx.raw_size
        and parent[at : at + len(code)] == bytes(len(code)),
        "owned post-mouse alignment padding differs",
    )
    site_rva = RELEASE_CALL - view.image_base
    site_at = view.file_offset(site_rva, 5)
    old = _branch(0xE8, RELEASE_CALL, FRAME_PRESENTER)
    pe._require(
        parent[site_at : site_at + 5] == old, "castle release no longer calls its original frame presenter"
    )
    edits = (
        pe.ByteEdit(site_at, site_rva, RELEASE_CALL, old, _branch(0xE8, RELEASE_CALL, thunk), GROUP),
        pe.ByteEdit(at, rva, thunk, bytes(len(code)), code, GROUP),
    )
    _, relocations = pe._old_relocations(parent, view)
    result = bytearray(parent)
    for edit in edits:
        pe._require(
            not any(edit.rva < loc + 4 and loc < edit.rva + len(edit.old) for loc in relocations),
            "relative-only dispatch overlaps a loader relocation",
        )
        result[edit.offset : edit.offset + len(edit.old)] = edit.new
    return bytes(result), edits


def issue(original, parent, ancestry, parent_probe):
    inputs = source_hashes()
    pe._require(
        ancestry["source_hashes"] == previous.source_hashes()
        and pe._sha(parent_probe.encode("ascii")) == previous.PROBE_SHA256,
        "source-issued parent required",
    )
    image, edits = _install(original, parent, ancestry)
    pe._identity(image, CANDIDATE_SHA256, "Complete HD with the castle command-panel repaint")
    view = pe.inspect_pe(image)
    records_api = previous.mouse.repairs.records
    records = records_api.byte_records(original, image, view)
    pe._require(
        records_api.apply_records(original, records, expected_base_sha256=BASE_SHA256, view=view) == image,
        "original-to-final replay differs",
    )
    for row in records:
        row.update(
            candidate_stage=STAGE,
            group=GROUP,
            rationale="Restore native command sprites after releasing the castle canvas.",
        )
    meta = dict(
        ancestry,
        stage=STAGE,
        recipe_revision=REVISION,
        schema="clash95_complete_hd_castle_panel_v1",
        candidate_sha256=pe._sha(image),
        candidate_bytes=len(image),
        source_hashes=inputs,
        predecessor_candidate_sha256=previous.CANDIDATE_SHA256,
        predecessor_probe_sha256=previous.PROBE_SHA256,
        patch_records=records,
        stage_edits=[dict(edit.metadata(), stage=STAGE, group=GROUP) for edit in edits],
        castle_return_panel=dict(
            release_call=RELEASE_CALL,
            recompose=RECOMPOSE,
            original_frame_presentation=FRAME_PRESENTER,
            dispatch=edits[1].va,
        ),
    )
    generic = previous.mouse.repairs
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    probe, contract = generic.parent.render_probe(image, meta, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "combined probe marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    pe._identity(probe.encode("ascii"), PROBE_SHA256, "canonical castle panel return probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=pe._sha(probe.encode()))
    pe._require(inputs == source_hashes(), "castle return sources changed during construction")
    return image, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "Complete HD castle command-panel return requires 1920x1080")
    return issue(original, *previous.build_candidate(original, resolution))
