"""Restore the native map caption background and the selected army's AP meter."""

import struct
from pathlib import Path

from . import battle_hd_complete_center as parent
from . import hd_multires_repairs as generic
from .partial_tile_clip import MAP_SURFACE_GLOBAL as MAP_SURFACE, _Assembler

pe = parent.pe
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION = parent.RESOLUTION
RESOLUTIONS = parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-validation") + "-army-validation"
REVISION = "complete_hd_tactical_army_1080_v1"
GROUP = "complete-hd-army-footer"
RATIONALE = "Back map captions with the native frame and keep the AP meter beside the selected army name."
CANDIDATE_SHA256 = "543240dea89e2a85fe5ff280446f348369421ce2e2272739fc46079e53533065"
PROBE_SHA256 = "ca0dc00e00cbf228a163c8d77ec79df9f679bfcde3c1b443577f231ec169acaa"
CAPTURE = 0x422902
BLIT = 0x4024E0
DRAW_FRAME = 0x562C21
MAP_RETURNS = (0x40ADB2, 0x40B7AE, 0x41B1CB, 0x41BC3A)
CODE = 0x62EF00  # Unused executable padding after the centered tactical adapters.


def source_hashes():
    return parent.source_hashes() | {"src/patcher/" + Path(__file__).name: pe._sha(Path(__file__).read_bytes())}


def _transfer(site, target, opcode=0xE8):
    return struct.pack("<Bi", opcode, target - site - 5)


def emit():
    # The stock tooltip snapshots the primary surface before its first HD
    # presentation. Use the validated memory frame for this one read only.
    a = _Assembler(CODE)
    a.emit("9c60")  # PUSHFD/PUSHAD, 36 bytes below the original return PC.
    a.emit("85c0")  # Native primary source must be null.
    a.branch("0f85", "copy")
    a.emit("85d2")  # A non-null destination holds the saved background.
    a.branch("0f84", "copy")
    for opcode, value in (("81fb", 803), ("81f9", 1066),       # EBX, ECX
                          ("817c2428", 1116), ("817c242c", 1079),  # right, bottom
                          ("817c2430", 0), ("817c2434", 0)):       # destination x, y
        a.emit(opcode)
        a.u32(value)
        a.branch("0f85", "copy")

    # Read the caller of the tooltip initializer. Its local stack frame and
    # the blit's four arguments place that return PC at entry ESP + 40.
    a.emit("e800000000")
    anchor = CODE + len(a.code)
    a.emit("5e 8b7c244c 29f7")  # ESI = relocated PC, EDI = caller - PC.
    for ret in MAP_RETURNS:
        a.emit("81ff")
        a.u32(ret - anchor)
        a.branch("0f84", "frame")
    a.branch("e9", "copy")

    a.label("frame")
    # draw_frame validates the memory surface, sprite dimensions and vtable.
    # It refreshes the border pixels in memory and preserves ESI.
    a.code.extend(_transfer(CODE + len(a.code), DRAW_FRAME))
    a.emit("83f801")
    a.branch("0f85", "copy")
    a.emit("8b86")
    a.u32(MAP_SURFACE - anchor)
    a.emit("8944241c")  # Replace saved EAX (source), preserving the destination.
    a.label("copy")
    a.emit("619d")
    a.code.extend(_transfer(CODE + len(a.code), BLIT, 0xE9))
    return a.finish()


def coordinate_edits():
    # The original 324 x 15 footer starts at (155,465). The centered map
    # footer starts at (798,1065). Preserve the stock AP calculation and art.
    dx, dy = 798 - 155, 1065 - 465

    def move(va, opcode, value, delta, purpose):
        return va, struct.pack("<BI", opcode, value), struct.pack("<BI", opcode, value + delta), purpose

    code = emit()
    return (
        move(0x406A1F, 0xBA, 343, dx, "AP cursor guard left"),
        move(0x406A2C, 0xB9, 503, dx, "AP cursor guard right"),
        move(0x406A36, 0x68, 476, dy, "AP cursor guard bottom"),
        move(0x406A45, 0xBB, 468, dy, "AP cursor guard top"),
        move(0x406B7C, 0x68, 468, dy, "AP meter top"),
        move(0x406B81, 0x68, 363, dx, "AP meter left"),
        (CAPTURE, _transfer(CAPTURE, BLIT), _transfer(CAPTURE, CODE), "Capture the map footer before any caption."),
        (CODE, bytes(len(code)), code, "Keep castle, battle and unrecognized captures on the original path."),
    )


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "centered Complete HD predecessor")
    view = pe.inspect_pe(image)
    _, relocations = pe._old_relocations(image, view)
    field = parent.complete_center_field
    pe._require(field.CODE + len(field.emit()[0]) <= CODE and CODE + len(emit()) <= field.END,
                "army helper overlaps tactical code")
    result, changes = bytearray(image), []
    for va, old, new, purpose in coordinate_edits():
        rva = va - view.image_base
        at = view.file_offset(rva, len(old))
        pe._require(old and len(old) == len(new) and image[at:at+len(old)] == old
                    and all(at + len(old) <= e.offset or e.offset + len(e.old) <= at for e in changes)
                    and all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations),
                    f"army footer preimage, overlap or loader operand differs at {va:#x}")
        result[at:at+len(old)] = new
        changes.append(pe.ByteEdit(at, rva, va, old, new, purpose))
    return bytes(result), changes


def issue(original, image, ancestry, parent_probe):
    pe._identity(original, BASE_SHA256, "retail executable")
    sources = source_hashes()
    pe._require(
        (ancestry.get("stage"), ancestry.get("recipe_revision"), ancestry.get("resolution"),
         ancestry.get("profile"), ancestry.get("candidate_sha256"), ancestry.get("probe_sha256"))
        == (parent.STAGE, parent.REVISION, RESOLUTION, "completehd", parent.CANDIDATE_SHA256, parent.PROBE_SHA256)
        and ancestry.get("source_hashes") == parent.source_hashes()
        and pe._sha(parent_probe.encode("ascii")) == parent.PROBE_SHA256,
        "authenticated centered predecessor required",
    )
    final, edits = _install(image)
    pe._identity(final, CANDIDATE_SHA256, "army footer candidate")
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "army footer replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_army_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=GROUP) for edit in edits],
        map_footer_xywh=[798, 1065, 324, 15], army_ap_xywh=[1006, 1068, 100, 9],
    )
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    probe, contract = generic.parent.render_probe(final, meta, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "generic probe marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    pe._identity(probe.encode("ascii"), PROBE_SHA256, "army footer probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "army footer sources changed during construction")
    return final, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "army footer requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
