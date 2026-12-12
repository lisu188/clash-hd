"""Repaint the ordinary map frame and commands after the 1080p Save action."""

import struct
from pathlib import Path

from . import battle_hd_complete_castle_overlays as previous
from . import battle_hd_complete_castle_panel as panel
from . import battle_hd_complete_natural_exit as castle

pe = previous.pe
BASE_SHA256 = previous.BASE_SHA256
RESOLUTION = previous.RESOLUTION
RESOLUTIONS = panel.RESOLUTIONS
STAGE = previous.STAGE.removesuffix("-validation") + "-savereturn-validation"
REVISION = "complete_hd_tactical_save_return_1080_v1"
SOURCE = "src/patcher/battle_hd_complete_save_return.py"
GROUP = "complete-hd-save-map-return"
RATIONALE = "Recompose the frame and adventure commands after the in-game Save action finishes its viewport redraw."
CANDIDATE_SHA256 = "8ac61a8186693d1e72d05898c9826d83c9b1c092ea2e0531375ec0ea0515fb44"
PROBE_SHA256 = "a6d780566f5b1e0fdbf088673d3c517e9b32e3dfdfb9dc0d8c90e284112435e9"
SAVE_ACTION = 0x409CE0
REDRAW_TAIL = 0x409CF4
REDRAW = 0x418700
DISPATCH = 0x62DD80


def source_hashes():
    return previous.source_hashes() | {SOURCE: pe._sha(Path(__file__).read_bytes())}


def _branch(op, site, target):
    return bytes([op]) + struct.pack("<i", target - site - 5)


def coordinate_edits():
    # This is a tail jump. Return the native redraw result to the original
    # caller after the existing guarded map compositor has finished.
    code = (_branch(0xE8, DISPATCH, REDRAW) + bytes.fromhex("9c60")
            + _branch(0xE8, DISPATCH + 7, panel.RECOMPOSE) + bytes.fromhex("619dc3"))
    return (
        (REDRAW_TAIL, _branch(0xE9, REDRAW_TAIL, REDRAW), _branch(0xE9, REDRAW_TAIL, DISPATCH),
         "Route only the Save action's final viewport redraw through the guarded map return."),
        (DISPATCH, bytes(len(code)), code, "Preserve the original redraw flags, registers and caller stack."),
    )


def _install(original, parent, meta):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._identity(parent, previous.CANDIDATE_SHA256, "centered castle overlays predecessor")
    pe._require(
        (meta.get("stage"), meta.get("recipe_revision"), meta.get("resolution"), meta.get("profile"),
         meta.get("candidate_sha256"), meta.get("probe_sha256"))
        == (previous.STAGE, previous.REVISION, RESOLUTION, "completehd",
            previous.CANDIDATE_SHA256, previous.PROBE_SHA256),
        "castle overlay parent identity differs",
    )
    view = pe.inspect_pe(parent)
    slots = [section for section in view.sections if section.name.rstrip(b"\0") == b".hdslots"]
    edits = coordinate_edits()
    pe._require(len(slots) == 1 and slots[0].characteristics == pe.RX_CODE
                and view.image_base + slots[0].rva + slots[0].raw_size == castle.RX_END
                and castle.CODE + len(castle.emit()) <= DISPATCH
                and DISPATCH + len(edits[1][2]) <= castle.RX_END, "Save dispatch padding ownership differs")
    handler = bytes.fromhex("b801000000e866b00300e8a19e0100b801000000e907ea0000")
    at = view.file_offset(SAVE_ACTION - view.image_base, len(handler))
    pe._require(original[at:at + len(handler)] == parent[at:at + len(handler)] == handler,
                "native Save action no longer selects Save, refreshes the stack and redraws the viewport")
    target = view.file_offset(panel.RECOMPOSE - view.image_base, 227)
    pe._identity(parent[target:target + 227], panel.RECOMPOSE_SHA256, "guarded map presentation")
    _, relocations = pe._old_relocations(parent, view)
    result, changes = bytearray(parent), []
    for va, old, new, purpose in edits:
        rva = va - view.image_base
        at = view.file_offset(rva, len(old))
        pe._require(parent[at:at + len(old)] == old and len(new) == len(old)
                    and all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations),
                    f"Save return preimage or loader operand differs at {va:#x}")
        result[at:at + len(old)] = new
        changes.append(pe.ByteEdit(at, rva, va, old, new, purpose))
    image = bytes(result)
    pe._identity(image, CANDIDATE_SHA256, "Save return candidate")
    return image, changes


def issue(original, parent, ancestry, parent_probe):
    sources = source_hashes()
    pe._require(ancestry.get("source_hashes") == previous.source_hashes()
                and pe._sha(parent_probe.encode("ascii")) == previous.PROBE_SHA256,
                "authenticated predecessor sources and probe required")
    image, edits = _install(original, parent, ancestry)
    view = pe.inspect_pe(image)
    generic = panel.previous.mouse.repairs
    records = generic.records.byte_records(original, image, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256, view=view)
                == image, "Save return replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_save_return_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(image), source_hashes=sources,
        predecessor_candidate_sha256=previous.CANDIDATE_SHA256, predecessor_probe_sha256=previous.PROBE_SHA256,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=GROUP) for edit in edits],
        save_return=dict(action=SAVE_ACTION, redraw_tail=REDRAW_TAIL, redraw=REDRAW, dispatch=DISPATCH,
                         recompose=panel.RECOMPOSE),
    )
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    probe, contract = generic.parent.render_probe(image, meta, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "generic probe marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    pe._identity(probe.encode("ascii"), PROBE_SHA256, "canonical Save return probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "Save return sources changed during construction")
    return image, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "Save return repair requires 1920x1080")
    return issue(original, *previous.build_candidate(original, resolution))
