"""CompleteHD 1920x1080 validation build with relative input and full map return."""

from pathlib import Path

from . import battle_hd_complete_entry_footer as parent
from . import complete_center_controls as controls
from . import hd_multires_repairs as generic

pe = parent.pe
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION = parent.RESOLUTION
RESOLUTIONS = parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-validation") + "-relative-return-validation"
REVISION = "complete_hd_tactical_controls_1080_v1"
CANDIDATE_SHA256 = "53e25676ed1489883048b5dd38d23e2d698765fe2b33e17059ff16efbe56e517"
PROBE_SHA256 = "91129edac11eaa28713b348ab8d46a15feb372272b333cb0b0236c760a9a502a"
GROUP = "complete-hd-controls"
RATIONALE = "Recover input, bound native picture reads and repaint after castle exit."


def source_hashes():
    sources = parent.source_hashes()
    for path in (Path(__file__), Path(controls.__file__)):
        sources["src/patcher/" + path.name] = pe._sha(path.read_bytes())
    return sources


def _check_layout(image, view):
    pe._require(view.image_base == controls.BASE, "wrong preferred base")
    expected = {
        b".hdcode": (0x280, 0x162000, 0x13960, 0x13A00, 0x60000020),
        b".hdbstat": (0x370, 0x24E000, 8, 512, 0xC0000040),
    }
    for name, spec in expected.items():
        matches = [(s.header_offset, s.rva, s.virtual_size, s.raw_size, s.characteristics)
                   for s in view.sections if s.name.rstrip(b"\0") == name]
        pe._require(matches == [spec], "unexpected section extent or permissions")
    # The single-byte branches depend on their enclosing dispatch and the
    # existing signed mouse packet guard. Also bind the intact icon tables.
    contexts = (
        (0x460A61, 38, "cb912c7431105bce08a6273abe8ae7f238aad05b994c4dbb7f23559f403b9601"),
        (0x62F500, 81, "8d38b19b5c2fcc18e3c187f009ee96e8f6587b9a17b92f2b61d3382ff50012a9"),
        (0x4E99C0, 54, "32094568ebfdf428ea66ecc5069f72242c4800a373f40ed695bd3def299bceea"),
        (0x643720, 46, "721c36add15a5d767ada3105e823c00e72b7599605cb3aa8a2a216360e6199b6"),
        (0x40AD83, 47, "d944ada7472063cae8cfd09a9a906fa419ee65fc1b247e0d6bd077e29835db3e"),
        (controls.RESOURCES, 160, "299360efe9ae92e8695958e996797f99a45412f1a69ad5a90aa28a0b306dac26"),
    )
    for va, size, digest in contexts:
        at = view.file_offset(va - view.image_base, size)
        pe._identity(image[at:at + size], digest, f"controls context {va:#x}")


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "entry footer predecessor")
    view = pe.inspect_pe(image)
    _check_layout(image, view)
    _, relocations = pe._old_relocations(image, view)
    edits = []
    for group, rows in controls.control_edits():
        for va, old, new, purpose in rows:
            rva = va - view.image_base
            if rva < view.headers_size:
                pe._require(va in (controls.CODE_HEADER, controls.STATE_HEADER) and len(old) == 4,
                            "unexpected controls header edit")
                offset = rva
            else:
                offset = view.file_offset(rva, len(old))
            end = offset + len(old)
            pe._require(old and len(old) == len(new) and old != new and image[offset:end] == old
                        and all(end <= e.offset or e.offset + len(e.old) <= offset for _, e in edits)
                        and all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations),
                        f"controls preimage, overlap or loader operand differs at {va:#x}")
            edits.append((group, pe.ByteEdit(offset, rva, va, old, new, purpose)))
    output = bytearray(image)
    for _, edit in edits:
        output[edit.offset:edit.offset + len(edit.old)] = edit.new
    final = bytes(output)
    pe._identity(final, CANDIDATE_SHA256, "controls candidate")
    return final, edits


def _probe(final, view, meta, inherited):
    # The normal probe checks headers and executable sections automatically.
    # Also authenticate the relocated icon directory, manifest and DPI text.
    ranges = list(inherited["checked_ranges"])
    for va, size in ((controls.RESOURCES, 160), (controls.RESOURCES + controls.TABLES, 88),
                     (controls.STATE + 16, len(controls.MANIFEST))):
        ranges.append(dict(rva=va - view.image_base, bytes=size))
    reads = generic._inherited_reads(view, dict(checked_ranges=ranges))
    script, contract = generic.parent.render_probe(final, meta, reads)
    marker = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(marker.endswith(suffix) and script.count(marker) == 1, "generic probe marker differs")
    revised = marker.removesuffix(suffix) + " revision=" + REVISION
    script = script.replace(marker, revised)
    pe._identity(script.encode("ascii"), PROBE_SHA256, "controls probe")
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
        "authenticated entry footer predecessor required",
    )
    final, edits = _install(image)
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "controls patch replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_controls_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        pointer_mode="native_relative", pointer_speed_scale=3, keyboard_clear_bytes=256,
        dpi_manifest_sha256=pe._sha(controls.MANIFEST), castle_return_repaint=controls.RESTORE,
        validation_stage_only=True, runtime_verified=False, manual_input_proof=False, promotion_ready=False,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=group) for group, edit in edits],
    )
    script, contract = _probe(final, view, meta, ancestry["probe_contract"])
    meta.update(probe_contract=contract, probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "controls sources changed during construction")
    return final, meta, script


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "relative controls require 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
