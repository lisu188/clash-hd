"""Original map corners with the centered 1080p menu."""

from . import battle_hd_complete_shortcuts as parent
from .complete_map_tabs import TabBuild

pe, generic = parent.pe, parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION, RESOLUTIONS = parent.RESOLUTION, parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-hotkeys-validation") + "-tabs-validation"
REVISION = "complete_hd_map_tabs_1080_v1"
CANDIDATE_SHA256 = "5dee95ea8c73c1ba323952c3b68708d0cd515a443770f825dd36dd21f55b8313"
PROBE_SHA256 = "86c1b0e44556f23e9dc16e0abbaef4f77f135f00e5a1bf2a9b2f53753608f102"

_build = TabBuild(parent, __file__, STAGE, REVISION, CANDIDATE_SHA256, PROBE_SHA256)
_install = _build.install
source_hashes, issue, build_candidate = _build.source_hashes, _build.issue, _build.build_candidate
