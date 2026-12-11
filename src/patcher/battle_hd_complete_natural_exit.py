"""Repaint the 1080p map after Building_GetInto restores its real render owner."""

import struct
from pathlib import Path

from . import battle_hd_complete_castle_entry as parent
from . import framed_modal_canvas as canvas
from .partial_tile_clip import _Assembler

pe = parent.pe
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION = parent.RESOLUTION
STAGE = parent.STAGE.removesuffix("-validation") + "-naturalexit-validation"
REVISION = "complete_hd_tactical_natural_castle_exit_1080_v1"
SOURCE = "src/patcher/battle_hd_complete_natural_exit.py"
GROUP = "natural-castle-map-return"
RATIONALE = "Repaint the native map frame and commands after the castle caller restores its resource and render owner."
CALL_SITE = 0x41ED8E
RESTORE_RESOURCE = 0x404A40
CODE = 0x62DD00
RX_END = 0x62DE00
STATE = 0x596000
MAP_HOOK = 0x40AD40
RECOMPOSE = parent.previous.RECOMPOSE
CANDIDATE_SHA256 = "729e8e4879bc56862ddc886a86fd8eac25122cd346d03afe3606f6970b4acb4b"
PROBE_SHA256 = "868d918d5f0d3f8123e34a0716e0dd35a0f12f3a96d3a7b0cda716388a7fc5bf"


def source_hashes():
    return parent.source_hashes() | {SOURCE: pe._sha(Path(__file__).read_bytes())}


def _call(site, target):
    return b"\xe8" + struct.pack("<i", target - site - 5)


def emit():
    asm = _Assembler(CODE)
    # Execute the displaced native register-argument call first. Preserve its
    # actual return registers and flags around every added check and drawing call.
    asm.code.extend(_call(CODE, RESTORE_RESOURCE))
    asm.emit("9c60e800000000")
    anchor = CODE + len(asm.code)
    asm.emit("5f")  # EDI = image-relative anchor at either loader base.

    def relative(address):
        asm.code.extend(struct.pack("<i", address - anchor))

    asm.emit("8d87")
    relative(MAP_HOOK)
    asm.emit("39c3")  # EBX is the hook saved by this native castle caller.
    asm.branch("0f85", "done")
    asm.emit("3987")
    relative(canvas.HOOK_OWNER)
    asm.branch("0f85", "done")
    for field in ("leave_status", "phase", "fault", "native", "owner_tid"):
        asm.emit("83bf")
        relative(STATE + canvas.STATE[field])
        asm.code.append(int(field == "leave_status"))
        asm.branch("0f85", "done")

    # The existing routine also checks battle state, physical map ownership and
    # native resources before publishing the four frame bands and six commands.
    asm.code.extend(_call(CODE + len(asm.code), RECOMPOSE))
    asm.label("done")
    asm.emit("619dc3")
    return asm.finish()


def coordinate_edits():
    code = emit()
    return (
        (CALL_SITE, _call(CALL_SITE, RESTORE_RESOURCE), _call(CALL_SITE, CODE),
         "Restore the original resource and repaint through the ordinary map renderer."),
        (CODE, bytes(len(code)), code, "Preserve the Watcom caller result and admit only the released castle canvas."),
    )


def _install(original, image, ancestry):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._identity(image, parent.CANDIDATE_SHA256, "native castle entry predecessor")
    pe._require(
        (ancestry["stage"], ancestry["recipe_revision"], ancestry["resolution"], ancestry["modal_state_va"])
        == (parent.STAGE, parent.REVISION, RESOLUTION, STATE), "natural castle entry contract differs"
    )
    view = pe.inspect_pe(image)
    slots = [section for section in view.sections if section.name.rstrip(b"\0") == b".hdslots"]
    pe._require(len(slots) == 1 and slots[0].characteristics == pe.RX_CODE
                and view.image_base + slots[0].rva + slots[0].raw_size == RX_END
                and CODE + len(emit()) <= RX_END, "reserved castle presentation padding differs")
    at = view.file_offset(0x41ED83 - view.image_base, 22)
    caller = bytes.fromhex("b8c0d45100891dd8995100e8ad5cfeff5e5f5d5a595b")
    pe._require(image[at:at + len(caller)] == original[at:at + len(caller)] == caller,
                "native hook restoration or caller epilogue differs")
    target = view.file_offset(RECOMPOSE - view.image_base, 227)
    pe._identity(image[target:target + 227], parent.previous.RECOMPOSE_SHA256, "map presentation target")
    _, relocations = pe._old_relocations(image, view)
    output = bytearray(image)
    edits = []
    for va, old, new, purpose in coordinate_edits():
        rva = va - view.image_base
        at = view.file_offset(rva, len(old))
        pe._require(image[at:at + len(old)] == old and
                    all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations),
                    f"castle exit preimage or loader operand differs at {va:#x}")
        output[at:at + len(old)] = new
        edits.append(pe.ByteEdit(at, rva, va, old, new, purpose))
    result = bytes(output)
    pe._identity(result, CANDIDATE_SHA256, "authenticated natural castle return")
    return result, edits


def issue(original, image, ancestry, parent_probe):
    sources = source_hashes()
    pe._require(
        ancestry["source_hashes"] == parent.source_hashes()
        and ancestry["candidate_sha256"] == parent.CANDIDATE_SHA256
        and ancestry["probe_sha256"] == pe._sha(parent_probe.encode("ascii")) == parent.PROBE_SHA256,
        "source-issued natural castle entry required",
    )
    result, edits = _install(original, image, ancestry)
    view = pe.inspect_pe(result)
    generic = parent.previous.previous.mouse.repairs
    rows = generic.records.byte_records(original, result, view)
    pe._require(generic.records.apply_records(original, rows, expected_base_sha256=BASE_SHA256, view=view) == result,
                "natural castle return replay differs")
    for row in rows:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_natural_castle_exit_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(result), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        patch_records=rows, stage_edits=[dict(edit.metadata(), stage=STAGE, group=GROUP) for edit in edits],
        natural_castle_exit=dict(call_site=CALL_SITE, original_resource_restore=RESTORE_RESOURCE,
                                 released_canvas_state=STATE, dispatch=CODE, recompose=RECOMPOSE),
    )
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    probe, contract = generic.parent.render_probe(result, meta, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "generic probe marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    pe._identity(probe.encode("ascii"), PROBE_SHA256, "canonical natural castle exit probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=marker),
                probe_sha256=PROBE_SHA256)
    pe._require(source_hashes() == sources, "castle return sources changed during construction")
    return result, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "natural castle return requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
