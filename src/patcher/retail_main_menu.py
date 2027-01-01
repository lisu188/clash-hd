"""Go directly to the 1080p main menu with opt-in gameplay and save repairs."""

from . import retail_fixes as parent
from .complete_main_menu import MenuBuild

pe, generic = parent.pe, parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION, RESOLUTIONS = parent.RESOLUTION, parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-box-fix2-validation") + "-fix2-ui-validation"
REVISION = "complete_hd_retail_menu_1080_v1"
CANDIDATE_SHA256 = "5c27687bde3c611c5073c1f7b4b182f0d1783b1c7135d92ba8231908bdb2ebcc"
PROBE_SHA256 = "473d29ca423d5bc668feb345b0893a29c26a9f19885dd2e60204807e98bae977"

_build = MenuBuild(parent, __file__, STAGE, REVISION, CANDIDATE_SHA256, PROBE_SHA256)
_install = _build.install
source_hashes, issue, build_candidate = _build.source_hashes, _build.issue, _build.build_candidate
