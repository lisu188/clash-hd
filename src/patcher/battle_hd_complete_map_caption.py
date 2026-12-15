"""Refresh terrain captions after a pan and show briefings over a fully drawn map."""

import struct
from pathlib import Path

from . import battle_hd_complete_map_batch as parent
from . import hd_multires_repairs as generic
from . import complete_center_mission as mission
from .complete_center_battle_info import _branch
from .complete_center_map_focus import CODE as LIMIT, REDRAW

pe = parent.pe
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION = parent.RESOLUTION
RESOLUTIONS = parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-validation") + "-mapcaption-validation"
REVISION = "complete_hd_tactical_map_caption_1080_v1"
GROUP = "complete-hd-map-caption"
RATIONALE = "Refresh the hover after a minimap move and defer the briefing until the initial map paint."
CANDIDATE_SHA256 = "2e7aec91b0b6cb6f9032f4aeb57200ecdd232ca1c18d718cc7ff5c9e25c1c06a"
PROBE_SHA256 = "8c7e771e532a2a089fa9e62d7125a85b10620df92b2e05987a534064812da1bd"

# Free tail after the player animation collector. No new writable storage.
CODE, LAST_HOVER_X = 0x6317E0, 0x5202A8


def source_hashes():
    sources = (Path(__file__), Path(mission.__file__))
    return parent.source_hashes() | {"src/patcher/" + p.name: pe._sha(p.read_bytes()) for p in sources}


def coordinate_edits():
    # The focus adapter reaches REDRAW only after a validated camera change.
    # The original hover path compares screen X/Y before querying the world.
    # No valid map X can be -1. On the next hover the game will clear the old
    # caption, restart its timer and apply its own fog and selection rules.
    old = bytes.fromhex("b8 01 00 00 00")
    code = bytearray.fromhex("e8 00 00 00 00 58 c7 80")  # get the relocated PC in EAX
    code.extend(struct.pack("<ii", LAST_HOVER_X - (CODE + 5), -1))
    code.extend(old)  # displaced MOV EAX,1. No flag changes throughout.
    code.extend(_branch(CODE + len(code), REDRAW + len(old), 0xE9))
    if CODE + len(code) > LIMIT:
        raise ValueError("map caption adapter overlaps minimap focus")
    return (
        (REDRAW, old, _branch(REDRAW, CODE, 0xE9), "Invalidate cached hover X on a minimap move."),
        (CODE, bytes(len(code)), bytes(code), "Keep the original redraw call and hover delay."),
    ) + mission.coordinate_edits()


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "Complete HD map animation predecessor")
    view = pe.inspect_pe(image)
    _, relocations = pe._old_relocations(image, view)
    scratch = mission.verify_scratch(pe, view, image, relocations)
    result, changes = bytearray(image), []
    for va, old, new, purpose in coordinate_edits():
        rva = va - view.image_base
        at = view.file_offset(rva, len(old))
        pe._require(old and old != new and len(old) == len(new) and image[at:at+len(old)] == old
                    and (at + len(old) <= scratch or scratch + mission.SIZE <= at)
                    and all(at + len(old) <= e.offset or e.offset + len(e.old) <= at for e in changes)
                    and all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations),
                    f"map caption preimage, overlap or loader operand differs at {va:#x}")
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
        "authenticated map animation predecessor required",
    )
    final, edits = _install(image)
    pe._identity(final, CANDIDATE_SHA256, "map caption candidate")
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "map caption replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_map_caption_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        mission_scratch=dict(va=mission.STATE, size=mission.SIZE, initial_value=0),
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=GROUP) for edit in edits],
    )
    # The inherited probe also covers all zeroed request bytes at startup.
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    probe, contract = generic.parent.render_probe(final, meta, reads)
    start = mission.STATE - view.image_base
    spans = contract["checked_ranges"]
    pe._require(all(any(item["rva"] <= i < item["rva"] + item["bytes"] for item in spans)
                    for i in range(start, start + mission.SIZE)), "missing mission state probe")
    old = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "generic probe marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    pe._identity(probe.encode("ascii"), PROBE_SHA256, "map caption probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "map caption sources changed during construction")
    return final, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "map caption stage requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
