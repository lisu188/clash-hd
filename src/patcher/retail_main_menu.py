"""Go directly to the 1080p main menu with opt-in gameplay and save repairs."""

from . import retail_fixes as parent
from .complete_main_menu import MenuBuild

pe, generic = parent.pe, parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION, RESOLUTIONS = parent.RESOLUTION, parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-box-fix4-validation") + "-fix4-ui-validation"
REVISION = "complete_hd_retail_menu_1080_v1"
CANDIDATE_SHA256 = "25815fbf89b15e000c605e5caac19212ac47208dd63f19b538b29fa1d7d5734a"
PROBE_SHA256 = "09f0a2695b6ec0ad6fd904ecb1c39ff396bd48b3d3e5fb18a9090f0714beae7c"

_build = MenuBuild(parent, __file__, STAGE, REVISION, CANDIDATE_SHA256, PROBE_SHA256)
_install = _build.install
source_hashes, issue, build_candidate = _build.source_hashes, _build.issue, _build.build_candidate
