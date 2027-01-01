"""Go directly to the 1080p main menu with opt-in gameplay and save repairs."""

from . import retail_fixes as parent
from .complete_main_menu import MenuBuild

pe, generic = parent.pe, parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION, RESOLUTIONS = parent.RESOLUTION, parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-box-fix3-validation") + "-fix3-ui-validation"
REVISION = "complete_hd_retail_menu_1080_v1"
CANDIDATE_SHA256 = "3925fdb601f104fd230a1e892f418e30ca7d8072ba138fcbcf4452eac783cea7"
PROBE_SHA256 = "10b61a9258ab3ea44269a2d41ea300b70fc3dc07c96d16604ca5c734ce4c4b2b"

_build = MenuBuild(parent, __file__, STAGE, REVISION, CANDIDATE_SHA256, PROBE_SHA256)
_install = _build.install
source_hashes, issue, build_candidate = _build.source_hashes, _build.issue, _build.build_candidate
