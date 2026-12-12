"""Preserve native DirectInput failure handling on the repaired 1080p tactical game."""

import struct
from pathlib import Path

from . import battle_hd_complete_present_bounds as tactical
from . import hd_multires_mouse_poll as mouse

pe = mouse.pe
RESOLUTION = tactical.RESOLUTION
RESOLUTIONS = tactical.RESOLUTIONS
BASE_SHA256 = tactical.BASE_SHA256
STAGE = tactical.STAGE.removesuffix("-validation") + "-mousepoll-validation"
REVISION = "complete_hd_tactical_present_bounds_mouse_1080_v1"
SOURCE = "src/patcher/battle_hd_complete_mouse.py"
PARENT_SHA256 = "cdacb1c2dc78b07d157be1331eb41402c046ff2aac82a2bbcc1c57a4dcadc304"
PARENT_PROBE = "3c9a0fc38bf52ef49488fcc01173545f84535e59702b9b83c24073a0e099c96d"
CANDIDATE_SHA256 = "7b2cd0993cafb949d20e13af1e7df16a5d37f598d48fd5aa195dea9902aa0903"
PROBE_SHA256 = "a2b7a13ddf0677ca243ce2e51b0b6a5150d0c17c1e6bb98d0de4d13a89cc621a"


def source_hashes():
    return tactical.source_hashes() | {
        mouse.SOURCE: pe._sha(Path(mouse.__file__).read_bytes()),
        SOURCE: pe._sha(Path(__file__).read_bytes()),
    }


def _install(original, parent):
    pe._identity(original, BASE_SHA256, "supported original game")
    pe._identity(parent, PARENT_SHA256, "tactical game with the five clipped presentation calls")
    for data in (original, parent):
        layout = pe.inspect_pe(data)
        offset = layout.file_offset(mouse.POLL_VA - layout.image_base, 154)
        pe._identity(data[offset:offset + 154], mouse.POLL_SHA, "original mouse polling function")
    view = pe.inspect_pe(parent)
    rva = mouse.RESULT_VA - view.image_base
    before = mouse.INPUT_LOST_COMPARE
    at = view.file_offset(rva, len(before))
    pe._require(parent[at:at + len(before)] == before, "native mouse result comparison differs")
    # The tactical installer owns this RX section and aligns its relocation
    # table to a file boundary with zero padding. Its following RW section
    # holds live battle state. Keep both section headers and all relocations.
    rx, state = view.sections[-2:]
    table_end = view.relocation_rva + view.relocation_size
    guard_rva = pe._align(table_end, 16)
    code = mouse.emit(view.image_base + guard_rva)
    pe._require(rx.name.rstrip(b"\0") == b".hdbtl" and rx.characteristics == pe.RX_CODE
                and state.name.rstrip(b"\0") == b".hdbstat"
                and rx.rva < view.relocation_rva < table_end <= guard_rva
                and guard_rva + len(code.code) <= rx.rva + rx.raw_size
                and rx.raw_offset + rx.raw_size == state.raw_offset,
                "tactical section has no owned post-relocation padding for the input repair")
    guard_at = view.file_offset(guard_rva, len(code.code))
    pad_at = rx.raw_offset + table_end - rx.rva
    pe._require(parent[pad_at:state.raw_offset] == bytes(state.raw_offset - pad_at),
                "tactical file alignment padding differs")
    _, relocations = pe._old_relocations(parent, view)
    pe._require(not mouse.clip.absolute_relocation_offsets(code) and
                not any(start < loc + 4 and loc < end for loc in relocations
                        for start, end in ((rva, rva + len(before)), (guard_rva, guard_rva + len(code.code)))),
                "mouse code or hook intersects an absolute relocation")
    jump = b"\xe9" + struct.pack("<i", code.base_va - mouse.RESULT_VA - 5)
    edits = (pe.ByteEdit(at, rva, mouse.RESULT_VA, before, jump, mouse.GROUP),
             pe.ByteEdit(guard_at, guard_rva, code.base_va, bytes(len(code.code)), code.code, mouse.GROUP))
    image = bytearray(parent)
    for edit in edits:
        pe._require(image[edit.offset:edit.offset + len(edit.old)] == edit.old, "mouse edit preimage differs")
        image[edit.offset:edit.offset + len(edit.old)] = edit.new
    return bytes(image), edits, code


def issue(original, parent, ancestry, parent_probe):
    inputs = source_hashes()
    pe._require(ancestry["stage"] == tactical.STAGE and ancestry["recipe_revision"] == tactical.REVISION
                and ancestry["resolution"] == RESOLUTION and ancestry["candidate_sha256"] == PARENT_SHA256
                and ancestry["probe_sha256"] == pe._sha(parent_probe.encode("ascii")) == PARENT_PROBE
                and ancestry["source_hashes"] == tactical.source_hashes(), "tactical provenance differs")
    image, edits, code = _install(original, parent)
    pe._identity(image, CANDIDATE_SHA256, "complete tactical game with mouse repair")
    final = pe.inspect_pe(image)
    records = mouse.repairs.records.byte_records(original, image, final)
    pe._require(mouse.repairs.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                                    view=final) == image, "full tactical mouse byte replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group="complete-hd-tactical-mouse",
                   rationale="Preserve the repaired tactical and castle game and clear invalid native mouse reads.")
    meta = dict(ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_complete_hd_tactical_mouse_v1",
                candidate_sha256=pe._sha(image), candidate_bytes=len(image), source_hashes=inputs,
                predecessor_candidate_sha256=PARENT_SHA256, predecessor_probe_sha256=PARENT_PROBE,
                patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=mouse.GROUP)
                                                  for edit in edits],
                input_packet=dict(native_poll_sha256=mouse.POLL_SHA, native_result_va=mouse.RESULT_VA,
                                  guard_va=code.base_va, packet_bytes=16, failure_test="signed negative HRESULT",
                                  rationale="Discard all four undefined words on a failed native DirectInput read."))
    reads = mouse.repairs._inherited_reads(final, ancestry["probe_contract"])
    probe, contract = mouse.repairs.parent.render_probe(image, meta, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + mouse.repairs.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "unexpected combined probe marker")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    pe._identity(probe.encode(), PROBE_SHA256, "canonical tactical mouse probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=pe._sha(probe.encode()))
    pe._require(source_hashes() == inputs, "combined mouse source changed during construction")
    return image, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "supported original game")
    pe._require(resolution == RESOLUTION, "Complete HD tactical mouse stage requires 1920x1080")
    return issue(original, *tactical.build_candidate(original, resolution))
