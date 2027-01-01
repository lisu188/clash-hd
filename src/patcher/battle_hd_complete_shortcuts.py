"""Adventure map shortcuts with the centered main menu and shaded notices."""

from . import battle_hd_complete_notices as parent
from .complete_map_shortcuts import ShortcutBuild

pe, generic = parent.pe, parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION, RESOLUTIONS = parent.RESOLUTION, parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-start-validation") + "-hotkeys-validation"
REVISION = "complete_hd_map_hotkeys_1080_v1"
CANDIDATE_SHA256 = "81804ba80e41eff45c5cb6ff0f6607306b1bddbf0494d85c3a45c27d2c2ce2ef"
PROBE_SHA256 = "018d1a72b314b74829c19a2aeda58fddc21942461b54befafd76977541f2b320"

_build = ShortcutBuild(parent, __file__, STAGE, REVISION, CANDIDATE_SHA256, PROBE_SHA256)
_install = _build.install
source_hashes, issue, build_candidate = _build.source_hashes, _build.issue, _build.build_candidate
