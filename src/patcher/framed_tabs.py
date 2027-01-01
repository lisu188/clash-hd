"""Anchor the native map menu over the Framed main-menu builds."""

from pathlib import Path
import struct

from src.display_plan import tabs_preset_stage

from . import framed_pages, framed_shortcuts as parent, map_tabs as tabs, pe_extension as pe

PRESETS = parent.PRESETS
PRESET_REVISION = parent.PRESET_REVISION.removesuffix("_v15") + "_tabs_v16"
REVISION = parent.REVISION.removesuffix("_v19") + "_tabs_v20"
SUFFIX = parent.SUFFIX.removesuffix("-validation") + "-tabs-validation"


def extra_sources():
    paths = (Path(__file__), Path(tabs.__file__))
    return parent.extra_sources() | {"src/patcher/" + path.name: pe._sha(path.read_bytes()) for path in paths}


def _emit(start, g, image, info):
    state = info["storage_va"]
    pe._require(info["menu_picture_va"] == g.menu_picture and g.menu_picture + 4 <= state + tabs.CACHE
                and tabs.DAY + 4 <= 0xC00, "map menu cache overlaps another picture")
    # The Framed adapter moves with the viewport. Recover its base from
    # the sprite call, then verify every affected operand before writing.
    view = pe.inspect_pe(image)
    call = 0x40EA53
    at = view.file_offset(call - view.image_base, 5)
    origin = call + 5 + struct.unpack_from("<i", image, at + 1)[0] - 0x24
    pe._require(view.image_base <= origin < start - 0x67 and image[at] == 0xE8, "missing map menu adapter")
    code, rows = tabs.emit(start, state, g.width, origin)
    info.update(tab_controls=len(rows), tab_cache_va=state + tabs.CACHE)
    return code, rows


_build = framed_pages.FramedExtension(parent, SUFFIX, REVISION, PRESET_REVISION, tabs_preset_stage,
                                extra_sources, tabs.GROUP, _emit)
build_candidate, build_preset = _build.build_candidate, _build.build_preset
