"""Restore the native 1080p caption once, just before a queued mission briefing."""

from pathlib import Path

from . import battle_hd_complete_menu_backing as parent
from . import complete_center_mission as mission
from . import hd_multires_repairs as generic
from .complete_center_battle_info import _branch
from .partial_tile_clip import TOOLTIP_BOUNDS, TOOLTIP_SURFACE_GLOBAL, _Assembler

pe = parent.pe
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION = parent.RESOLUTION
RESOLUTIONS = parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-validation") + "-briefingfooter-validation"
REVISION = "complete_hd_tactical_briefing_footer_1080_v1"
GROUP = "complete-hd-briefing-footer"
RATIONALE = "Restore the caption from its native cache before the first briefing protects it from map redraws."
CANDIDATE_SHA256 = "398e633f5f8a97002d096823b3de37e684dd56a3c6d2454ac093abd34722088f"
PROBE_SHA256 = "f25e2d2e71edfec9251a50e90a8237a73ee26e744e2b975bbec83862ddd354e1"

# Tail of the first-day adapter, after the queued message's direct call.
DELIVER, CODE, RESTORE = 0x6311BE, 0x631200, 0x422AC0
CAPTION = (803, 1066, 1116, 1079)


def source_hashes():
    path = Path(__file__)
    return parent.source_hashes() | {"src/patcher/" + path.name: pe._sha(path.read_bytes())}


def coordinate_edits():
    # The presenter deliberately skips the active caption. At startup it
    # already has a saved background, but there has been no hover to paint it.
    # Only the one-shot delayed message may restore that background. The
    # rest of the map and all later hovers retain their usual presentation.
    base, _, body, _ = mission.coordinate_edits()[-1]
    old = _branch(DELIVER, mission.PROMPT)
    if body[DELIVER-base:DELIVER-base+5] != old or base + len(body) > CODE:
        raise ValueError("unexpected first-day delivery site")
    a = _Assembler(CODE)
    a.emit("9c 60 e800000000")  # preserve flags and registers, then get relocated PC
    anchor = CODE + len(a.code)
    a.emit("58 83b8")
    a.u32(TOOLTIP_SURFACE_GLOBAL - anchor)
    a.emit("00")
    a.branch("0f84", "prompt")
    for slot, expected in zip(TOOLTIP_BOUNDS, CAPTION, strict=True):
        a.emit("81b8")
        a.u32(slot - anchor)
        a.u32(expected)
        a.branch("0f85", "prompt")

    # Native clear handles the cursor and the inclusive saved rectangle.
    a.code.extend(_branch(CODE + len(a.code), RESTORE))
    a.label("prompt")
    a.emit("61 9d")
    a.code.extend(_branch(CODE + len(a.code), mission.PROMPT, 0xE9))
    code = a.finish()
    if CODE + len(code) > mission.LIMIT:
        raise ValueError("briefing footer overlaps the map animation collector")
    return (
        (DELIVER, old, _branch(DELIVER, CODE), "Initialize just the pending briefing's protected strip."),
        (CODE, bytes(len(code)), code, "Restore an exact map cache only, then enter the native prompt."),
    )


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "Complete HD menu backing predecessor")
    view = pe.inspect_pe(image)
    _, relocations = pe._old_relocations(image, view)
    result, changes = bytearray(image), []
    for va, old, new, purpose in coordinate_edits():
        rva = va - view.image_base
        at = view.file_offset(rva, len(old))
        pe._require(old and old != new and len(old) == len(new) and image[at:at+len(old)] == old
                    and all(at + len(old) <= e.offset or e.offset + len(e.old) <= at for e in changes)
                    and all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations),
                    f"briefing footer preimage, overlap or loader operand differs at {va:#x}")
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
        "authenticated menu backing predecessor required",
    )
    final, edits = _install(image)
    pe._identity(final, CANDIDATE_SHA256, "briefing footer candidate")
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "briefing footer replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_briefing_footer_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        briefing_caption_inclusive=list(CAPTION),
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=GROUP) for edit in edits],
    )
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    probe, contract = generic.parent.render_probe(final, meta, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "generic probe marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    pe._identity(probe.encode("ascii"), PROBE_SHA256, "briefing footer probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "briefing footer sources changed during construction")
    return final, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "briefing footer stage requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
