"""Keep the HD map under both sides of the centered menu backup."""

import struct
from pathlib import Path

from . import battle_hd_complete_map_caption as parent
from . import complete_center_menu as menu
from . import hd_multires_repairs as generic
from .complete_center_battle_info import _branch

pe = parent.pe
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION = parent.RESOLUTION
RESOLUTIONS = parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-validation") + "-menubacking-validation"
REVISION = "complete_hd_tactical_menu_backing_1080_v1"
GROUP = "complete-hd-menu-backing"
RATIONALE = "Back up the centered menu at the same map X so closing it cannot copy terrain into distant fog."
CANDIDATE_SHA256 = "fc2f248ad4b5774f2ae4d2888dd367f5f63b10ca761555908ced659a76f60041"
PROBE_SHA256 = "a4d00012bbee7e5e0a57d6248784c3d827c1e6d80039715037a29ebd59ea0032"

CODE = 0x62F650
CAPTURE, DROPDOWN, RESTORE = 0x40E948, 0x40E3FE, 0x40EBD8
BLIT = 0x4024E0


def source_hashes():
    path = Path(__file__)
    return parent.source_hashes() | {"src/patcher/" + path.name: pe._sha(path.read_bytes())}


def coordinate_edits():
    # The backing at 005202E0 is the live map, not the 640-wide work
    # surface. A save from primary X=644 to backing X=0 overwrites map
    # tiles that are presented again after the menu is gone. Keep each
    # inclusive source rectangle and its destination in the same space.
    # The map-only branch at 0040E385 skips DROPDOWN in the castle.
    inherited = {va: new for va, _, new, _ in menu.coordinate_edits()}
    dx = struct.pack("<I", menu.SHIFT)
    code = (b"\x9c\x81\xc3" + dx             # PUSHFD, shift source left in EBX
            + bytes.fromhex("81442408") + dx  # source right
            + bytes.fromhex("81442410") + dx  # destination left
            + b"\x9d")
    code += _branch(CODE + len(code), BLIT, 0xE9)
    if menu.CODE + len(inherited[menu.CODE]) > CODE or CODE + len(code) > menu.LIMIT:
        raise ValueError("menu backing adapter must fit between the map and castle adapters")
    return (
        (CAPTURE, inherited[CAPTURE], _branch(CAPTURE, CODE), "Preserve the visible map under the menu."),
        (DROPDOWN, inherited[DROPDOWN], _branch(DROPDOWN, CODE), "Read the matching patch behind a dropdown."),
        (RESTORE, inherited[RESTORE], _branch(RESTORE, CODE), "Restore the same area on close or cancel."),
        (CODE, bytes(len(code)), code, "Align both sides of these three copies and preserve the original flags."),
    )


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "Complete HD map caption predecessor")
    view = pe.inspect_pe(image)
    _, relocations = pe._old_relocations(image, view)
    result, changes = bytearray(image), []
    for va, old, new, purpose in coordinate_edits():
        rva = va - view.image_base
        at = view.file_offset(rva, len(old))
        pe._require(old and old != new and len(old) == len(new) and image[at:at+len(old)] == old
                    and all(at + len(old) <= e.offset or e.offset + len(e.old) <= at for e in changes)
                    and all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations),
                    f"menu backing preimage, overlap or loader operand differs at {va:#x}")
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
        "authenticated map caption predecessor required",
    )
    final, edits = _install(image)
    pe._identity(final, CANDIDATE_SHA256, "menu backing candidate")
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "menu backing replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_menu_backing_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        menu_backing_shift=menu.SHIFT,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=GROUP) for edit in edits],
    )
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    probe, contract = generic.parent.render_probe(final, meta, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "generic probe marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    pe._identity(probe.encode("ascii"), PROBE_SHA256, "menu backing probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "menu backing sources changed during construction")
    return final, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "menu backing stage requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
