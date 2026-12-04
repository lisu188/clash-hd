"""Admit the original Building_GetInto call into the owned 1080p castle canvas."""
from dataclasses import asdict
from pathlib import Path
import struct

from . import battle_hd_complete_castle_panel as previous
from . import ordinary_castle_entry_matrix as native

pe = previous.pe
BASE_SHA256 = previous.BASE_SHA256
RESOLUTION = previous.RESOLUTION
RESOLUTIONS = previous.RESOLUTIONS
STAGE = previous.STAGE.removesuffix("-validation") + "-castleentry-validation"
REVISION = "complete_hd_tactical_castle_entry_1080_v1"
SOURCE = "src/patcher/battle_hd_complete_castle_entry.py"
GROUP = "natural-castle-entry"
CANDIDATE_SHA256 = "943a576a9bcd139124efc3a274149150a67f1210721f91f639cc18a782a02fe9"
PROBE_SHA256 = "1c954f5893a7a033ea521e2d101c5a52069b6552698322b2694c2a26014a80df"
GATE = 0x6437A0
GATE_SHA256 = "f55ba892f0d3bdc2cfe560c9d72b9c652c3e51fc0c946e6ff2b9d4cb36cd4024"


def source_hashes():
    return previous.source_hashes() | {
        native.SOURCE: pe._sha(Path(native.__file__).read_bytes()),
        SOURCE: pe._sha(Path(__file__).read_bytes()),
    }


def _admission(original, parent, meta):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._identity(parent, previous.CANDIDATE_SHA256, "1080p tactical castle-panel predecessor")
    pe._require(
        (meta.get("stage"), meta.get("recipe_revision"), meta.get("resolution"), meta.get("profile"),
         meta.get("candidate_sha256"), meta.get("probe_sha256"), meta.get("modal_state_va"))
        == (previous.STAGE, previous.REVISION, RESOLUTION, "completehd",
            previous.CANDIDATE_SHA256, previous.PROBE_SHA256, 0x596000),
        "castle-panel metadata differs",
    )
    entry = 0x576000
    root = 0x422185 + struct.unpack("<i", native._read(parent, 0x422181, 4))[0]
    return native.derive_admission(original, parent, {
        "modal_entry_vas": {"try_enter": entry, "root_entry": root},
        "code_va": entry, "state_va": meta["modal_state_va"],
    })


def _install(original, parent, meta):
    admission = _admission(original, parent, meta)
    view = pe.inspect_pe(parent)
    rx = view.sections[-2]
    pe._require(
        rx.name.rstrip(b"\0") == b".hdbtl" and rx.characteristics == pe.RX_CODE
        and view.image_base + rx.rva + rx.raw_size == GATE + native.GATE_BYTES
        and view.image_base + view.relocation_rva + view.relocation_size <= GATE,
        "reserved final tactical RX extent differs",
    )
    gate, _ = native.emit_gate(GATE, admission)
    pe._identity(gate, GATE_SHA256, "authenticated native castle caller guard")
    jcc = b"\x0f\x85" + struct.pack("<i", admission.reject - admission.hook - 6)
    jmp = b"\xe9" + struct.pack("<i", GATE - admission.hook - 5) + b"\x90"
    _, relocations = pe._old_relocations(parent, view)
    image = bytearray(parent)
    edits = []
    for va, old, new in ((admission.hook, jcc, jmp), (GATE, bytes(len(gate)), gate)):
        rva = va - view.image_base
        at = view.file_offset(rva, len(old))
        pe._require(parent[at:at+len(old)] == old and
                    not any(rva < field+4 and field < rva+len(old) for field in relocations),
                    "castle dispatch old bytes or relocations differ")
        image[at:at+len(old)] = new
        edits.append(pe.ByteEdit(at, rva, va, old, new, GROUP))
    result = bytes(image)
    pe._identity(result, CANDIDATE_SHA256, "1080p tactical natural castle entry")
    return result, tuple(edits)


def issue(original, parent, ancestry, parent_probe):
    sources = source_hashes()
    pe._require(ancestry.get("source_hashes") == previous.source_hashes() and
                pe._sha(parent_probe.encode("ascii")) == previous.PROBE_SHA256,
                "canonical castle-panel source and probe required")
    image, edits = _install(original, parent, ancestry)
    view = pe.inspect_pe(image)
    generic = previous.previous.mouse.repairs
    records = generic.records.byte_records(original, image, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                               view=view) == image, "castle record replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP,
                   rationale="Admit the authenticated retail castle caller to the native 640x480 canvas.")
    meta = dict(ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_castle_entry_v1",
                candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(image), source_hashes=sources,
                predecessor_candidate_sha256=previous.CANDIDATE_SHA256,
                predecessor_probe_sha256=previous.PROBE_SHA256, patch_records=records,
                stage_edits=[dict(edit.metadata(), stage=STAGE, group=GROUP) for edit in edits],
                castle_entry=dict(admission=asdict(_admission(original, parent, ancestry)), guard=GATE,
                                  guard_sha256=GATE_SHA256, caller=native.NATIVE_CALLER,
                                  native_return=native.NATIVE_RETURN, centered_origin=[640, 300]))
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    probe, contract = generic.parent.render_probe(image, meta, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "inherited probe marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    pe._identity(probe.encode("ascii"), PROBE_SHA256, "canonical natural castle entry probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=pe._sha(probe.encode()))
    pe._require(sources == source_hashes(), "castle-entry sources changed during construction")
    return image, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "natural castle entry requires Complete HD 1920x1080")
    return issue(original, *previous.build_candidate(original, resolution))
