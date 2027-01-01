"""Go directly to the 1080p main menu with opt-in gameplay and save repairs."""

from . import retail_fixes_solo as parent
from .complete_main_menu import MenuBuild

pe, generic = parent.pe, parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION, RESOLUTIONS = parent.RESOLUTION, parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-box-fix5-validation") + "-fix5-ui-validation"
REVISION = "complete_hd_retail_menu_1080_v1"
CANDIDATE_SHA256 = "b5854e10d53c116744a5dcb2827885d74ce1dcf9d8e1f52d7bb24d2bfd33c6f9"
PROBE_SHA256 = "c743cd45ed715e7b1c97ec5d328ddefe9ab4c45c8f8875d1609ef545aac5604b"

_build = MenuBuild(parent, __file__, STAGE, REVISION, CANDIDATE_SHA256, PROBE_SHA256)
_install = _build.install
source_hashes, issue, build_candidate = _build.source_hashes, _build.issue, _build.build_candidate
