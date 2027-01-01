"""Shade the map behind adventure notices on all Framed canvases."""

from pathlib import Path

from src.display_plan import NOTICES_PRESET_REVISION, notices_preset_stage

from . import complete_center_notices as notices, framed_backdrop as backdrop, framed_pages
from . import framed_system_menu, framed_tabs as parent, pe_extension as pe

PRESETS = parent.PRESETS
PRESET_REVISION = NOTICES_PRESET_REVISION
REVISION = parent.REVISION.removesuffix("_v20") + "_notices_v21"
SUFFIX = parent.SUFFIX.removesuffix("-validation") + "-notices-validation"
GROUP = "framed-adventure-notices"


def extra_sources():
    paths = (Path(__file__), Path(notices.__file__))
    return parent.extra_sources() | {"src/patcher/" + path.name: pe._sha(path.read_bytes()) for path in paths}


def _padding(records, info):
    # The single-player adapter already occupies the start of this alignment
    # gap. Reserve the last 192 bytes only if no intervening edit touches it.
    append, = (r for r in records if r.get("group") == "framed-castle-backdrop" and r["old_hex"] == "")
    limit = info["code_va"]
    start = limit - 192
    gap = limit - append["va"]
    offset = append["offset"] + gap
    pe._require(192 <= gap < 4096 and limit % 4096 == 0
                and bytes.fromhex(append["new_hex"])[:gap] == bytes(gap)
                and all(r is append or r["offset"] >= offset or r["offset"] + len(r["new_hex"]) // 2 <= offset - 192
                        for r in records), "missing Framed notice padding")
    return start, limit


def emit(start, g, entries):
    # Keep the 1080p and World200 source receipts intact. Use their native
    # call table with the Framed encounter's addresses and snapshot owner.
    a = notices.bg._Code(start)
    for show, _, saved in notices.SITES:
        # Framed reads the renderer at caller ESP+0xe4. Account for CALL
        # and preserve flags with LEA on both sides of the nested call.
        pad = 0xE4 - 4 - saved
        pe._require(0 < pad < 256 and not pad % 4, "unexpected Framed notice stack")
        a.label(f"show_{show:x}")
        a.emit("8da424")
        a.u32(-pad & 0xFFFFFFFF)
        a.branch("e8", "open_notice")
        a.emit("8da424")
        a.u32(pad)
        a.emit("c3")

    for action, cursor in (("open_notice", notices.cursor.HIDE), ("close_notice", notices.cursor.SHOW)):
        a.label(action)
        a.save()
        if action == "open_notice":
            a.check(g.encounter, 0, "nested")
            target, skip = "show_encounter", "nested"
        else:
            a.ref("8d85", notices.bg.MAP_OWNER)
            a.ref("3985", notices.bg.RENDERER)
            a.branch("0f85", "resume")
            target, skip = "close_encounter", "resume"
        a.emit("619d")
        a.native(entries[target], 0xE9)
        a.label(skip)
        a.emit("619d")
        a.native(cursor, 0xE9)

    code = a.finish()
    pe._require(not a.relocations, "unexpected Framed notice relocation")
    labels = {name: a.address(name) for name in a.labels}
    install, *calls = framed_pages.maps._at(notices.edits, CODE=start, emit=lambda: (code, labels))()
    pe._require(install[:3] == (start, bytes(len(code)), code), "unexpected notice code record")
    return code, calls


def _emit(start, layout, image, info):
    view = pe.inspect_pe(image)
    entries = info["entries"]
    for name, va, _ in framed_system_menu.ENCOUNTER_CALLS:
        at = view.file_offset(va - view.image_base, 5)
        pe._require(info["code_va"] <= entries[name] < info["storage_va"]
                    and image[at:at + 5] == notices.bg._branch(va, entries[name]),
                    "unexpected Framed encounter call")
    g = backdrop.geometry(layout, 0, info["storage_va"])
    code, rows = emit(start, g, entries)
    info.update(notice_controls=len(rows), notice_backdrop="shaded-map", notice_frame=False)
    return code, rows


_build = framed_pages.FramedExtension(parent, SUFFIX, REVISION, PRESET_REVISION, notices_preset_stage,
                                      extra_sources, GROUP, _emit, _padding)
build_candidate, build_preset = _build.build_candidate, _build.build_preset
