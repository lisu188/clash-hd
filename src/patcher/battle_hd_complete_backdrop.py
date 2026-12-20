"""CompleteHD 1920x1080 validation build with a shaded adventure map behind smaller windows."""

from pathlib import Path

from . import battle_hd_complete_controls as parent
from . import complete_center_backdrop as backdrop
from . import hd_multires_repairs as generic

pe = parent.pe
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION = parent.RESOLUTION
RESOLUTIONS = parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-validation") + "-haze-validation"
REVISION = "complete_hd_tactical_backdrop_1080_v1"
CANDIDATE_SHA256 = "3d94bb0925d30eebc40170cede79d0726c63915de346578bce7fa289f4f399f7"
PROBE_SHA256 = "8a90a7b0aa754102cba958b638a7c85d64356463d79a883b32bd016f46ea46a8"
GROUP = "complete-hd-backdrop"
RATIONALE = "Shade the previous map behind castle, Save, Load and Options windows."


def source_hashes():
    sources = parent.source_hashes()
    for path in (Path(__file__), Path(backdrop.__file__)):
        sources["src/patcher/" + path.name] = pe._sha(path.read_bytes())
    return sources


def _check_layout(image, view):
    pe._require(view.image_base == backdrop.BASE, "wrong preferred base")
    expected = {
        b".hdarmy": (0x2F8, 0x197000, 0x31000, 0x30E00, 0x60000020),
        b".hdbstat": (0x370, 0x24E000, 0x17E, 512, 0xC0000040),
    }
    for name, spec in expected.items():
        matches = [(s.header_offset, s.rva, s.virtual_size, s.raw_size, s.characteristics)
                   for s in view.sections if s.name.rstrip(b"\0") == name]
        pe._require(matches == [spec], "unexpected section extent or permissions")
    pe._require(view.sections[-1].header_offset == 0x370 and view.image_size == 0x24F000,
                "only the final writable section may grow")
    # Bind the complete borrowed canvas lifecycle, palette conversion, blitter
    # and menu dispatch as well as each displaced instruction.
    contexts = (
        (0x62DD80, 78, "b47b75e724e31e4d5dd4a13d458118aa40f529e0d1ba423fe6c995119e715e75"),
        (0x6329A1, 227, "e12781fa0233eaf16b74c0eb5517945a591212cdc6bf03da44f92bee3cacb333"),
        (0x5638D0, 377, "562ed2b8417f27ac304da39904d8ac38421d144169fcfbf89af1204c3db4fd04"),
        (0x576000, 2161, "96d4b5319b30a694e1ca0ae570f4a895a038b560195cb133f483bc8834fb8aeb"),
        (0x405020, 196, "ae5908e0482641d2d32795bea89ebd8ef67513dfc5e2ad18fd8a06c6c8d67cbf"),
        (0x40EC1F, 66, "510cc44a2ce271d96afbeddc9f0610b24850eef6d07e06ff992dad67dcb31093"),
        (0x4024E0, 875, "1dbbe9cf3406a0550f555f567c3ddb173c9e8b61eeaf64e3eb7004b303f8b8fc"),
        (0x422020, 216, "849d73a92735719bbfa9af05bfdc2c84246d35a0b1e3f1aec3292493d5de91ab"),
        (0x4E9920, 87, "8e6cd48fe4b9e696a4342ef251a40e02820596026adba3773f7031c709c32547"),
    )
    for va, size, digest in contexts:
        at = view.file_offset(va - view.image_base, size)
        pe._identity(image[at:at + size], digest, f"backdrop context {va:#x}")


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "controls predecessor")
    view = pe.inspect_pe(image)
    _check_layout(image, view)
    _, relocations = pe._old_relocations(image, view)
    edits = []
    for group, rows in backdrop.backdrop_edits():
        for va, old, new, purpose in rows:
            rva = va - view.image_base
            if rva < view.headers_size:
                pe._require(va in (backdrop.SIZE_HEADER, backdrop.STATE_HEADER) and len(old) == 4,
                            "unexpected backdrop header edit")
                offset = rva
            else:
                offset = view.file_offset(rva, len(old))
            end = offset + len(old)
            pe._require(old and len(old) == len(new) and old != new and image[offset:end] == old
                        and all(end <= e.offset or e.offset + len(e.old) <= offset for _, e in edits)
                        and all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations),
                        f"backdrop preimage, overlap or loader operand differs at {va:#x}")
            edits.append((group, pe.ByteEdit(offset, rva, va, old, new, purpose)))
    output = bytearray(image)
    for _, edit in edits:
        output[edit.offset:edit.offset + len(edit.old)] = edit.new
    final = bytes(output)
    pe._identity(final, CANDIDATE_SHA256, "backdrop candidate")
    return final, edits


def _probe(final, view, meta, inherited):
    reads = generic._inherited_reads(view, inherited)
    script, contract = generic.parent.render_probe(final, meta, reads)
    marker = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(marker.endswith(suffix) and script.count(marker) == 1, "generic probe marker differs")
    revised = marker.removesuffix(suffix) + " revision=" + REVISION
    script = script.replace(marker, revised)
    pe._identity(script.encode("ascii"), PROBE_SHA256, "backdrop probe")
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
        "authenticated controls predecessor required",
    )
    final, edits = _install(image)
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "backdrop patch replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_backdrop_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        map_backdrop=dict(snapshot_bytes=backdrop.PIXELS, palette="runtime",
                          exterior=[list(rect) for rect in backdrop.EXTERIOR],
                          menu_callbacks=list(backdrop.ACTIONS), menu_terrain=list(backdrop.MENU_TERRAIN)),
        validation_stage_only=True, runtime_verified=False, manual_input_proof=False, promotion_ready=False,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=group) for group, edit in edits],
    )
    script, contract = _probe(final, view, meta, ancestry["probe_contract"])
    meta.update(probe_contract=contract, probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "backdrop sources changed during construction")
    return final, meta, script


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "shaded map requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
