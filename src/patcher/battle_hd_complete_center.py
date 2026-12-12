"""Center Complete HD dialogs without changing the map or startup coordinate system."""

import struct
from pathlib import Path

from . import battle_hd_complete_save_return as parent
from . import complete_center_field, complete_center_footer, complete_center_lead
from . import complete_center_menu, complete_center_slots, complete_center_story

pe = parent.pe
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION = parent.RESOLUTION
RESOLUTIONS = (RESOLUTION,)
STAGE = parent.STAGE.removesuffix("-validation") + "-centered-validation"
REVISION = "complete_hd_tactical_centered_1080_v1"
GROUP = "complete-hd-centered-widgets"
RATIONALE = "Center floating widgets in the 1920x1080 window and keep their input and background copies aligned."
CANDIDATE_SHA256 = "871063821445a129482023288ac0239bf516cb987487898a300d3b122afac4b0"
PROBE_SHA256 = "11a60a68915f677fecc98d598fbacdf76369db7828920bf88322d35577de31ba"
COMPONENTS = (complete_center_lead, complete_center_slots, complete_center_story, complete_center_footer,
              complete_center_menu, complete_center_field)


def source_hashes():
    sources = [Path(__file__), *(Path(module.__file__) for module in COMPONENTS)]
    return parent.source_hashes() | {"src/patcher/" + path.name: pe._sha(path.read_bytes()) for path in sources}


def coordinate_edits():
    # The battle routines add a 32-pixel inset after halving the remaining
    # span. The result scroll instead uses a direct, already rebased origin.
    def mov(va, opcode, old, new, purpose):
        return va, struct.pack("<BI", opcode, old), struct.pack("<BI", opcode, new), purpose

    width = 1920
    span = width - 2 * 32
    return (
        mov(0x42D7E8, 0xB8, 1280, span, "center the turn announcement"),
        mov(0x42DB54, 0xB8, 1280, span, "center the retreat dialog and both choices"),
        mov(0x632456, 0xBF, 352, (width - 640) // 2, "center the tactical result and its backing"),
        # Return the cursor to the playable area rather than the window midpoint.
        mov(0x42DA32, 0xBB, 240, 540, "turn cursor Y"),
        mov(0x42DA37, 0xBA, 672, 896, "turn cursor X"),
        mov(0x42DE5A, 0xBB, 240, 540, "retreat cursor Y"),
        mov(0x42DE5F, 0xBA, 672, 896, "retreat cursor X"),
        mov(0x632524, 0xBA, 672, 896, "result cursor X"),
        mov(0x632529, 0xBB, 240, 540, "result cursor Y"),
        mov(0x42EC54, 0xBB, 467, 1067, "battle tooltip on the bottom border"),
        mov(0x42EC59, 0xBA, 889, 1116, "battle tooltip right"),
        mov(0x42EC5E, 0xB8, 576, 803, "battle tooltip left"),
        *(edit for module in COMPONENTS for edit in module.coordinate_edits()),
    )


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "Complete HD Save return predecessor")
    view = pe.inspect_pe(image)
    _, relocations = pe._old_relocations(image, view)
    result, changes = bytearray(image), []
    for va, old, new, purpose in coordinate_edits():
        rva = va - view.image_base
        at = view.file_offset(rva, len(old))
        pe._require(old and len(old) == len(new) and image[at:at+len(old)] == old
                    and all(at + len(old) <= e.offset or e.offset + len(e.old) <= at for e in changes)
                    and all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations),
                    f"widget preimage, overlap or loader operand differs at {va:#x}")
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
        "authenticated Save return predecessor required",
    )
    final, edits = _install(image)
    pe._identity(final, CANDIDATE_SHA256, "centered Complete HD candidate")
    view = pe.inspect_pe(final)
    generic = parent.panel.previous.mouse.repairs
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "centered candidate replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_centered_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=GROUP) for edit in edits],
        dialog_center=[960, 540], field_center=[896, 540], field_inclusive=[256, 316, 1535, 763],
    )
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    # Menu, movie and slot control descriptors are outside the executable sections.
    reads += "".join(f"\n{reader}({e.va + offset:08x})"
                     for e in edits if 0x510000 <= e.va < 0x520000
                     for reader, step in [("wo", 2) if len(e.new) == 2 else ("dwo", 4)]
                     for offset in range(0, len(e.new), step))
    probe, contract = generic.parent.render_probe(final, meta, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "generic probe marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    pe._identity(probe.encode("ascii"), PROBE_SHA256, "centered Complete HD probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "widget sources changed during construction")
    return final, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "centered tactical widgets require 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
