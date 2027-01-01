"""Adventure map shortcuts with optional gameplay and save repairs."""

from . import retail_main_menu as parent
from .complete_map_shortcuts import ShortcutBuild

pe, generic = parent.pe, parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION, RESOLUTIONS = parent.RESOLUTION, parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-fix5-ui-validation") + "-fix5-kb-validation"
REVISION = "complete_hd_retail_hotkeys_1080_v1"
CANDIDATE_SHA256 = "8b815acb6b22e4c596d68926f43445d694be07d3d0bbec7be28315ecc521dd8b"
PROBE_SHA256 = "fc580f9e9bc0cdbbcecf43593adfeeee870b55b29eb45a92b9a1a0c04fc58c9e"

_build = ShortcutBuild(parent, __file__, STAGE, REVISION, CANDIDATE_SHA256, PROBE_SHA256)
_install = _build.install
source_hashes, issue, build_candidate = _build.source_hashes, _build.issue, _build.build_candidate
