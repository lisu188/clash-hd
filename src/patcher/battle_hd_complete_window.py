"""CompleteHD 1920x1080 validation build with a compact battlefield and an adjacent command panel."""

import struct
from pathlib import Path

from . import battle_hd_complete_unit_table as parent
from . import complete_center_window as window

pe = parent.pe
generic = parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION = parent.RESOLUTION
RESOLUTIONS = parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-unit-validation") + "-box-validation"
REVISION = "complete_hd_tactical_window_1080_v1"
CANDIDATE_SHA256 = "de31739e682d732c93d863a338d3e34e998f6e65667777b7d8efe272323831ad"
PROBE_SHA256 = "3257c682243ad7f5e0d9ff47c83c71d22ad31729af1c108e7e72e0f4a821232d"
GROUP = "complete-hd-battle-window"
RATIONALE = "Frame each battle over the dimmed adventure map."


def source_hashes():
    sources = parent.source_hashes()
    for path in (Path(__file__), Path(window.__file__), Path(window.rail.__file__)):
        sources["src/patcher/" + path.name] = pe._sha(path.read_bytes())
    return sources


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "unit table predecessor")
    view = pe.inspect_pe(image)
    bg = window.bg
    pe._require(view.image_base == bg.BASE and view.image_size == ((bg.END + 4095) & ~4095) - bg.BASE,
                "unexpected layout of the tactical image")
    # The window code lives in an existing executable section. Only the
    # zero-filled tail of the private writable section holds new state.
    storage = view.sections[-1]
    pe._require((storage.rva, storage.virtual_size, storage.raw_size, storage.characteristics)
                == (bg.STATE - bg.BASE, bg.END - bg.STATE, 512, 0xC0000040),
                "unexpected shared backdrop storage")
    for va, size, expected, _ in window.rail.tables():
        offset = view.file_offset(va - bg.BASE, 2 * size)
        fmt = "<HH" if size == 2 else "<II"
        pe._require(struct.unpack_from(fmt, image, offset) == expected, f"unexpected tactical table at {va:#x}")
    _, relocations = pe._old_relocations(image, view)
    edits = []
    for va, old, new, purpose in window.edits():
        rva = va - view.image_base
        offset = view.file_offset(rva, len(old))
        end = offset + len(old)
        pe._require(old and len(old) == len(new) and old != new and image[offset:end] == old
                    and all(end <= e.offset or e.offset + len(e.old) <= offset for e in edits)
                    and all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations),
                    f"window preimage, overlap or loader operand differs at {va:#x}")
        edits.append(pe.ByteEdit(offset, rva, va, old, new, purpose))
    output = bytearray(image)
    for edit in edits:
        output[edit.offset:edit.offset + len(edit.old)] = edit.new
    final = bytes(output)
    pe._identity(final, CANDIDATE_SHA256, "compact battle candidate")
    return final, edits


def _probe(final, view, meta, inherited):
    reads = generic._inherited_reads(view, inherited)
    script, contract = generic.parent.render_probe(final, meta, reads)
    marker = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(marker.endswith(suffix) and script.count(marker) == 1, "generic probe marker differs")
    revised = marker.removesuffix(suffix) + " revision=" + REVISION
    script = script.replace(marker, revised)
    pe._identity(script.encode("ascii"), PROBE_SHA256, "battle window probe")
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
        "authenticated unit table predecessor required",
    )
    final, edits = _install(image)
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "battle window patch replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_window_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        battle_window=dict(center=[960, 540], tile=64, rows=7, maximum_columns=20,
                           height=480, left_rail=32, sidebar=160, background="adventure_map",
                           side_x="896 + max(6, columns) * 32", help=list(window.rail.HELP)),
        validation_stage_only=True, runtime_verified=False, manual_input_proof=False, promotion_ready=False,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=GROUP) for edit in edits],
    )
    script, contract = _probe(final, view, meta, ancestry["probe_contract"])
    meta.update(probe_contract=contract, probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "battle window sources changed during construction")
    return final, meta, script


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "compact battle requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
