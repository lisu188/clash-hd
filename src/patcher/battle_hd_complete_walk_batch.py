"""Publish the map once during each native 1080p player movement animation call."""

from pathlib import Path
import struct

from . import battle_hd_complete_briefing_footer as parent
from . import complete_center_map_batch as player
from . import hd_multires_repairs as generic
from .complete_center_battle_info import _branch

pe = parent.pe
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION = parent.RESOLUTION
RESOLUTIONS = parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-validation") + "-walkbatch-validation"
REVISION = "complete_hd_tactical_walk_batch_1080_v1"
GROUP = "complete-hd-walk-batch"
RATIONALE = "Publish animated tiles together at each movement poll without changing step timing, visibility or game logic."
CANDIDATE_SHA256 = "cb0b96a3292cfb8ca28e683796e53df45daa31882836c57889fb6f97bd48088d"
PROBE_SHA256 = "41755a1b9a97ad7898c9820bd0a3c6c44116581ab9c0211191079085f24dbd11"

# Animation in the movement loop, then the short delay after reaching a tile.
CALLS = (0x410DF5, 0x410C96)
GATE, REJECT, CODE = 0x6316A1, 0x6316F5, 0x631280


def source_hashes():
    path = Path(__file__)
    return parent.source_hashes() | {"src/patcher/" + path.name: pe._sha(path.read_bytes())}


def coordinate_edits():
    # The inherited collector already saved EFLAGS and all registers. EDI
    # points at its relocated state. Only extend its return address check
    # on a miss. Keep the existing depth, player, map, camera, selected
    # army, minimap and primary surface guards, including at flush time.
    start, _, body, _ = player.coordinate_edits()[-1]
    old = b"\x0f\x85" + struct.pack("<i", REJECT - GATE - 6)
    if body[GATE-start:GATE-start+6] != old or start != player.CODE:
        raise ValueError("unexpected player animation guard")
    previous, _, restore, _ = parent.coordinate_edits()[-1]
    code = bytearray()
    for site in CALLS:
        code.extend(b"\x8d\x87" + struct.pack("<i", site + 5 - player.batch.STATE))
        code.extend(bytes.fromhex("39 44 24 24"))
        code.extend(b"\x0f\x84" + struct.pack("<i", GATE + 6 - (CODE + len(code) + 6)))
    code.extend(_branch(CODE + len(code), REJECT, 0xE9))
    if previous + len(restore) > CODE or CODE + len(code) > player.batch.CODE:
        raise ValueError("movement checks overlap a neighboring adapter")
    edits = [(site, _branch(site, player.batch.ANIMATE), _branch(site, player.CODE),
              "Use the guarded human animation collector for this movement poll.") for site in CALLS]
    return (*edits,
            (GATE, old, b"\x0f\x85" + struct.pack("<i", CODE - GATE - 6),
             "Check movement callers only when the ordinary map return address differs."),
            (CODE, bytes(len(code)), bytes(code), "Keep immediate drawing for unknown callers."))


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "Complete HD briefing footer predecessor")
    view = pe.inspect_pe(image)
    _, relocations = pe._old_relocations(image, view)
    result, changes = bytearray(image), []
    for va, old, new, purpose in coordinate_edits():
        rva = va - view.image_base
        at = view.file_offset(rva, len(old))
        pe._require(old and old != new and len(old) == len(new) and image[at:at+len(old)] == old
                    and all(at + len(old) <= e.offset or e.offset + len(e.old) <= at for e in changes)
                    and all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations),
                    f"movement animation preimage, overlap or loader operand differs at {va:#x}")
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
        "authenticated briefing footer predecessor required",
    )
    final, edits = _install(image)
    pe._identity(final, CANDIDATE_SHA256, "movement animation candidate")
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "movement animation replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_walk_batch_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        movement_polls=list(CALLS),
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=GROUP) for edit in edits],
    )
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    probe, contract = generic.parent.render_probe(final, meta, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "generic probe marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    pe._identity(probe.encode("ascii"), PROBE_SHA256, "movement animation probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "movement animation sources changed during construction")
    return final, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "movement animation stage requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
