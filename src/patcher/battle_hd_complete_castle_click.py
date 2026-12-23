"""CompleteHD 1920x1080 validation build for castles that are opened with a click on the map."""

from pathlib import Path
import struct

from . import battle_hd_complete_trim as parent
from . import complete_center_castle_click as click
from . import ordinary_castle_entry_matrix as native

pe = parent.pe
generic = parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION = parent.RESOLUTION
RESOLUTIONS = parent.RESOLUTIONS
# The loaded-image check accepts at most 512 characters. This name has 511.
STAGE = parent.STAGE.removesuffix("-validation") + "-tap-validation"
REVISION = "complete_hd_tactical_castle_click_1080_v1"
CANDIDATE_SHA256 = "d803d70dc02787a7c15f9614af098c301b41633dcd570631b7aed2b9914b522a"
PROBE_SHA256 = "76bb35209cf985b47275afd9fcef4391fe5d0158f123ac5a43f6c309308eb153"
GROUP = "complete-hd-castle-click"
RATIONALE = "Keep the castle window and the last map row when a castle is opened from the map."


def source_hashes():
    sources = parent.source_hashes()
    for path in (Path(__file__), Path(click.__file__)):
        sources["src/patcher/" + path.name] = pe._sha(path.read_bytes())
    return sources


def _check_entry(image):
    """The check may only be moved while exactly the snapshot wrapper stands before it."""
    bg, entry = click.bg, click.entry
    pe._identity(native._read(image, entry.GATE, native.GATE_BYTES), entry.GATE_SHA256, "native castle caller check")
    for site, target in ((bg.ENTRY, bg.CODE), (bg.CODE, bg.ENTER_NATIVE)):
        call = b"\xe8" + struct.pack("<i", target - site - 5)
        pe._require(native._read(image, site, 5) == call, "castle entry bypasses the snapshot wrapper")
    helper = click.controls.map_adapter()
    pe._require(native._read(image, click.controls.MAP_CODE, len(helper)) == helper, "unexpected map return adapter")


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "framed castle predecessor")
    view = pe.inspect_pe(image)
    _check_entry(image)
    _, relocations = pe._old_relocations(image, view)
    edits = []
    for group, rows in click.click_edits():
        for va, old, new, purpose in rows:
            rva = va - view.image_base
            offset = view.file_offset(rva, len(old))
            end = offset + len(old)
            pe._require(old and len(old) == len(new) and old != new and image[offset:end] == old
                        and all(end <= e.offset or e.offset + len(e.old) <= offset for _, e in edits)
                        and all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations),
                        f"castle click bytes, overlap or loader operand differ at {va:#x}")
            edits.append((group, pe.ByteEdit(offset, rva, va, old, new, purpose)))
    output = bytearray(image)
    for _, edit in edits:
        output[edit.offset:edit.offset + len(edit.old)] = edit.new
    final = bytes(output)
    pe._identity(final, CANDIDATE_SHA256, "castle click candidate")
    return final, edits


def _probe(final, view, meta, inherited):
    reads = generic._inherited_reads(view, inherited)
    script, contract = generic.parent.render_probe(final, meta, reads)
    marker = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(marker.endswith(suffix) and script.count(marker) == 1, "generic probe marker differs")
    revised = marker.removesuffix(suffix) + " revision=" + REVISION
    script = script.replace(marker, revised)
    pe._identity(script.encode("ascii"), PROBE_SHA256, "castle click probe")
    return script, dict(contract, acceptance_marker=revised)


def issue(original, image, ancestry, parent_probe):
    pe._identity(original, BASE_SHA256, "retail executable")
    sources = source_hashes()
    pe._require(
        (ancestry.get("stage"), ancestry.get("recipe_revision"), ancestry.get("resolution"),
         ancestry.get("profile"), ancestry.get("candidate_sha256"), ancestry.get("probe_sha256"))
        == (parent.STAGE, parent.REVISION, RESOLUTION, "completehd", parent.CANDIDATE_SHA256, parent.PROBE_SHA256)
        and ancestry.get("source_hashes") == parent.source_hashes()
        and pe._sha(parent_probe.encode("ascii")) == parent.PROBE_SHA256,
        "authenticated framed castle predecessor required",
    )
    final, edits = _install(image)
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "castle click patch replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_castle_click_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        castle_click=dict(check=click.entry.GATE, wrapper=click.bg.CODE, caller=native.NATIVE_CALLER,
                          native_return=native.NATIVE_RETURN, map_return=click.CODE),
        validation_stage_only=True, runtime_verified=False, manual_input_proof=False, promotion_ready=False,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=group) for group, edit in edits],
    )
    script, contract = _probe(final, view, meta, ancestry["probe_contract"])
    meta.update(probe_contract=contract, probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "castle click sources changed during construction")
    return final, meta, script


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "castle click repair requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
