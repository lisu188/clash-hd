"""Restore the native caption when entering a 1080p map without a briefing."""

from pathlib import Path
import struct

from . import battle_hd_complete_briefing_footer as briefing
from . import battle_hd_complete_walk_batch as parent
from . import complete_center_mission as mission
from . import hd_multires_repairs as generic
from .complete_center_battle_info import _branch
from .partial_tile_clip import TOOLTIP_BOUNDS, TOOLTIP_SURFACE_GLOBAL, _Assembler

pe = parent.pe
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION = parent.RESOLUTION
RESOLUTIONS = parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-validation") + "-entryfooter-validation"
REVISION = "complete_hd_tactical_entry_footer_1080_v1"
GROUP = "complete-hd-entry-footer"
RATIONALE = "Restore the cached map caption before the first hover when there is no queued briefing."
CANDIDATE_SHA256 = "402832165b99b67caa7af0dc1cdd1790ce696fa35076a78922b9676ddbfc49c2"
PROBE_SHA256 = "6d5ac9ba1bdd1ae228ada832ac5418136c2c9d8d79bf8dbe043adf3f83aec99a"

# Empty request branch in the initial map handoff. The queued briefing has
# a separate guard and restores its own background immediately before display.
EMPTY, RESUME, CODE = 0x63117D, 0x6311C3, 0x631300
HOOK, MAP, PRIMARY = 0x5199D8, 0x40AD40, 0x51D4C0
CAPTION, RESTORE = briefing.CAPTION, briefing.RESTORE


def source_hashes():
    path = Path(__file__)
    return parent.source_hashes() | {"src/patcher/" + path.name: pe._sha(path.read_bytes())}


def coordinate_edits():
    def jump_zero(target):
        return b"\x0f\x84" + struct.pack("<i", target - EMPTY - 6)

    base, _, body, _ = mission.coordinate_edits()[-1]
    old = jump_zero(RESUME)
    if (body[EMPTY-base-2:EMPTY-base+6] != b"\x85\xc0" + old
            or body[RESUME-base:] != b"\x61\x9d" + _branch(RESUME + 2, mission.RESUME, 0xE9)):
        raise ValueError("unexpected empty mission request path")
    previous, _, walk, _ = parent.coordinate_edits()[-1]
    a = _Assembler(CODE)

    # The mission adapter has saved registers and flags and relocated EDI
    # to its state. A skipped paint or a different scene may also arrive here.
    def require_pointer(address):
        a.emit("83bf")
        a.u32(address - mission.STATE)
        a.emit("00")
        a.branch("0f84", "resume")

    require_pointer(mission.GAME)
    a.emit("8d87")
    a.u32(MAP - mission.STATE)
    a.emit("3987")
    a.u32(HOOK - mission.STATE)
    a.branch("0f85", "resume")
    # Both native surfaces store their width and height in the first
    # pair of words. The copy calls through each descriptor's method table.
    a.emit("81bf")
    a.u32(PRIMARY - mission.STATE)
    a.u32(1920 | (1080 << 16))
    a.branch("0f85", "resume")
    require_pointer(PRIMARY + 0xB8)
    a.emit("8b87")
    a.u32(TOOLTIP_SURFACE_GLOBAL - mission.STATE)
    a.emit("85c0")
    a.branch("0f84", "resume")
    a.emit("8138")
    a.u32(314 | (14 << 16))
    a.branch("0f85", "resume")
    a.emit("83b8 b8000000 00")
    a.branch("0f84", "resume")
    for slot, expected in zip(TOOLTIP_BOUNDS, CAPTION, strict=True):
        a.emit("81bf")
        a.u32(slot - mission.STATE)
        a.u32(expected)
        a.branch("0f85", "resume")

    # Use the native cursor-aware restore once. Later hovers and player
    # turns never pass through the initial map handoff.
    a.code.extend(_branch(CODE + len(a.code), RESTORE))
    a.label("resume")
    a.code.extend(_branch(CODE + len(a.code), RESUME, 0xE9))
    code = a.finish()
    if previous + len(walk) > CODE or CODE + len(code) > mission.LIMIT:
        raise ValueError("entry footer overlaps an adjacent adapter")
    return (
        (EMPTY, old, jump_zero(CODE), "Check the caption only on entry with no pending briefing."),
        (CODE, bytes(len(code)), code, "Restore the exact saved caption while the map owns the display."),
    )


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "Complete HD walk batch predecessor")
    view = pe.inspect_pe(image)
    _, relocations = pe._old_relocations(image, view)
    result, changes = bytearray(image), []
    for va, old, new, purpose in coordinate_edits():
        rva = va - view.image_base
        at = view.file_offset(rva, len(old))
        pe._require(old and old != new and len(old) == len(new) and image[at:at+len(old)] == old
                    and all(at + len(old) <= e.offset or e.offset + len(e.old) <= at for e in changes)
                    and all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations),
                    f"entry footer preimage, overlap or loader operand differs at {va:#x}")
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
        "authenticated walk batch predecessor required",
    )
    final, edits = _install(image)
    pe._identity(final, CANDIDATE_SHA256, "entry footer candidate")
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "entry footer replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_entry_footer_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        entry_caption_inclusive=list(CAPTION),
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=GROUP) for edit in edits],
    )
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    probe, contract = generic.parent.render_probe(final, meta, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "generic probe marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    pe._identity(probe.encode("ascii"), PROBE_SHA256, "entry footer probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "entry footer sources changed during construction")
    return final, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "entry footer stage requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
