"""CompleteHD 1920x1080 validation build with whole top menus, the build menu and centred small windows."""

from pathlib import Path

from . import battle_hd_complete_keep_return as parent
from . import complete_center_map_menu as menu
from . import complete_center_window_places as places

pe = parent.pe
generic = parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION = parent.RESOLUTION
RESOLUTIONS = parent.RESOLUTIONS
# Like "-keep" before it, "-menu" names the newest repair only: the name may have 512 characters.
STAGE = parent.STAGE.removesuffix("-keep-validation") + "-menu-validation"
REVISION = "complete_hd_tactical_map_menu_1080_v1"
CANDIDATE_SHA256 = "a694dd9b56dcfbc5acd2a0958b03e09bb2f930cff664cc1a10d0edac614dec05"
PROBE_SHA256 = "68c6593dceabeb918be43dcf6c9b97e7b495b512bb9a0236d56c9c9ba925ef85"
GROUP = "complete-hd-map-menu"
RATIONALE = ("Keep the frame and the caption box behind the top menu, show the build menu, open the last "
             "small windows and the short films in the middle of the screen, and give a film without "
             "colours the room that the player reads.")


def source_hashes():
    sources = parent.source_hashes()
    for path in (Path(__file__), Path(menu.__file__), Path(places.__file__)):
        sources["src/patcher/" + path.name] = pe._sha(path.read_bytes())
    return sources


def _install(image):
    pe._identity(image, parent.CANDIDATE_SHA256, "keep return predecessor")
    view = pe.inspect_pe(image)
    _, relocations = pe._old_relocations(image, view)
    edits = []
    for group, rows in (*menu.menu_edits(), *places.place_edits()):
        for va, old, new, purpose in rows:
            rva = va - view.image_base
            offset = view.file_offset(rva, len(old))
            end = offset + len(old)
            pe._require(old and len(old) == len(new) and old != new and image[offset:end] == old
                        and all(end <= e.offset or e.offset + len(e.old) <= offset for _, e in edits)
                        and all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations),
                        f"map menu bytes, overlap or loader operand differ at {va:#x}")
            edits.append((group, pe.ByteEdit(offset, rva, va, old, new, purpose)))
    output = bytearray(image)
    for _, edit in edits:
        output[edit.offset:edit.offset + len(edit.old)] = edit.new
    final = bytes(output)
    pe._identity(final, CANDIDATE_SHA256, "map menu candidate")
    return final, edits


def _probe(final, view, meta, inherited):
    reads = generic._inherited_reads(view, inherited)
    script, contract = generic.parent.render_probe(final, meta, reads)
    marker = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(marker.endswith(suffix) and script.count(marker) == 1, "generic probe marker differs")
    revised = marker.removesuffix(suffix) + " revision=" + REVISION
    script = script.replace(marker, revised)
    pe._identity(script.encode("ascii"), PROBE_SHA256, "map menu probe")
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
        "authenticated keep return predecessor required",
    )
    final, edits = _install(image)
    view = pe.inspect_pe(final)
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "map menu patch replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(
        ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_map_menu_v1",
        candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
        map_menu=dict(filters=menu.FILTERS, code=menu.CODE, window_return=menu.AFTER,
                      build_menus=list(menu.GROUPS), build_menu_open=menu.STATE),
        window_places=dict(code=places.CODE, shift=[places.DX, places.DY], keep=list(places.KEEP),
                           harbour=list(places.HARBOUR), film=list(places.FILM)),
        validation_stage_only=True, runtime_verified=False, manual_input_proof=False, promotion_ready=False,
        patch_records=records, stage_edits=[dict(edit.metadata(), stage=STAGE, group=group) for group, edit in edits],
    )
    script, contract = _probe(final, view, meta, ancestry["probe_contract"])
    meta.update(probe_contract=contract, probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "map menu sources changed during construction")
    return final, meta, script


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "map menu repair requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
