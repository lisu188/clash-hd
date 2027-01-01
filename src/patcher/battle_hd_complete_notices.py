"""Go directly to the 1080p main menu with shaded map notices."""

from . import battle_hd_complete_wasd as parent
from . import complete_center_notices as notices
from .complete_main_menu import MenuBuild

pe, generic = parent.pe, parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION, RESOLUTIONS = parent.RESOLUTION, parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-validation") + "-ui-validation"
REVISION = "complete_hd_main_menu_1080_v1"
CANDIDATE_SHA256 = "2da0771154155fdcbbad0be08771460948a897462cb7aa79227a045e768041df"
PROBE_SHA256 = "215557c02f24de092dbea7196cddb0545fecbae36f8de0c16d58e2d286fc610d"

_build = MenuBuild(parent, __file__, STAGE, REVISION, CANDIDATE_SHA256, PROBE_SHA256, notices)
_install = _build.install
source_hashes, issue, build_candidate = _build.source_hashes, _build.issue, _build.build_candidate
