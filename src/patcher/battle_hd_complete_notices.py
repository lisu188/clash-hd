"""Go directly to the 1080p main menu with shaded map notices."""

from . import battle_hd_complete_end_turn as parent
from . import complete_center_notices as notices
from .complete_main_menu import MenuBuild

pe, generic = parent.pe, parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION, RESOLUTIONS = parent.RESOLUTION, parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-endturn-validation") + "-start-validation"
REVISION = "complete_hd_main_menu_1080_v1"
CANDIDATE_SHA256 = "4cda6c8a0970bbb21c66fdd7775e1ab5465311d77cde648d65eab11765d53025"
PROBE_SHA256 = "c4aed4d5de106511017ff8823c7f944d902c5d99054d0d4938c52b849b1cc2bb"

_build = MenuBuild(parent, __file__, STAGE, REVISION, CANDIDATE_SHA256, PROBE_SHA256, notices)
_install = _build.install
source_hashes, issue, build_candidate = _build.source_hashes, _build.issue, _build.build_candidate
