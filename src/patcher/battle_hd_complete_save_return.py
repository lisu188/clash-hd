"""Repaint the ordinary map frame and commands after the 1080p Save action."""

import struct
from pathlib import Path

from . import battle_hd_complete_castle_overlays as previous
from . import battle_hd_complete_castle_panel as panel
from . import battle_hd_complete_natural_exit as castle
from .partial_tile_clip import _Assembler

pe = previous.pe
BASE_SHA256 = previous.BASE_SHA256
RESOLUTION = previous.RESOLUTION
RESOLUTIONS = panel.RESOLUTIONS
STAGE = previous.STAGE.removesuffix("-validation") + "-savereturn-validation"
REVISION = "complete_hd_tactical_save_return_1080_v1"
SOURCE = "src/patcher/battle_hd_complete_save_return.py"
GROUP = "complete-hd-save-map-return"
RATIONALE = "Recompose the frame and commands once the top menu restores the map after Save or a canceled Load."
CANDIDATE_SHA256 = "0a61fbbd0a03ba8e6a976c95955a2bf0d3a43937b5db9fdaa5a54e76bc733a5a"
PROBE_SHA256 = "e22f560c3c93966272b0b6e2da350206d60229852da55ec0bd457b5d7566eddd"
SAVE_ACTION = 0x409CE0
LOAD_ACTION = 0x409D00
PENDING_SLOT = 0x511B64
RESOURCE_CALL = 0x40EC5C
DISPATCH = 0x62DD80


def source_hashes():
    return previous.source_hashes() | {SOURCE: pe._sha(Path(__file__).read_bytes())}


def _call(site, target):
    return b"\xe8" + struct.pack("<i", target - site - 5)


def emit():
    # Save and Load run under Render_DefaultRH. Only the enclosing top menu
    # restores the map render hook and then the original resource handle.
    asm = _Assembler(DISPATCH)
    asm.code.extend(_call(DISPATCH, castle.RESTORE_RESOURCE))
    asm.emit("9c60e800000000")
    anchor = DISPATCH + len(asm.code)
    asm.emit("5f")  # Relocated EIP in EDI.

    def relative(address):
        asm.code.extend(struct.pack("<i", address - anchor))

    # Caller [ESP+8] holds the callback. Account for the return PC, flags
    # and eight saved registers. Do not disturb a pending successful load.
    asm.emit("8b5424308d87")
    relative(SAVE_ACTION)
    asm.emit("39c2")
    asm.branch("0f84", "repaint")
    asm.emit("8d87")
    relative(LOAD_ACTION)
    asm.emit("39c2")
    asm.branch("0f85", "done")
    asm.emit("83bf")
    relative(PENDING_SLOT)
    asm.emit("ff")
    asm.branch("0f85", "done")
    asm.label("repaint")
    # This routine admits only a live ordinary map with valid command artwork.
    asm.code.extend(_call(DISPATCH + len(asm.code), panel.RECOMPOSE))
    asm.label("done")
    asm.emit("619dc3")
    return asm.finish()


def coordinate_edits():
    code = emit()
    return (
        (RESOURCE_CALL, _call(RESOURCE_CALL, castle.RESTORE_RESOURCE), _call(RESOURCE_CALL, DISPATCH),
         "Restore the original resource before presenting the ordinary map frame and commands."),
        (DISPATCH, bytes(len(code)), code, "Filter Save and canceled Load while preserving native registers and flags."),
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
    for va, expected in (
        (0x40EC33, "837c2408007404ff542408"),
        (0x40EC51, "b8c0d45100890dd8995100e8df5dffff"),
        (SAVE_ACTION, "b801000000e866b00300e8a19e0100b801000000e907ea0000"),
        (LOAD_ACTION, "31c0e849b00300a3641b510083f8ff740b"),
        (0x51207A, "e09c4000"),
        (0x5120A2, "009d4000"),
    ):
        native = bytes.fromhex(expected)
        at = view.file_offset(va - view.image_base, len(native))
        pe._require(original[at:at + len(native)] == parent[at:at + len(native)] == native,
                    f"native top-menu action or restored owner differs at {va:#x}")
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
        save_return=dict(save=SAVE_ACTION, load=LOAD_ACTION, pending_slot=PENDING_SLOT, dispatch=DISPATCH,
                         resource_call=RESOURCE_CALL, restore=castle.RESTORE_RESOURCE, recompose=panel.RECOMPOSE),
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
