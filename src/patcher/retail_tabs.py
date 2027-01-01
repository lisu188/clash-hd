"""Original map corners with the optional 1080p gameplay and save repairs."""

from . import retail_shortcuts as parent
from .complete_map_tabs import TabBuild

pe, generic = parent.pe, parent.generic
BASE_SHA256 = parent.BASE_SHA256
RESOLUTION, RESOLUTIONS = parent.RESOLUTION, parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-fix5-kb-validation") + "-f5tabs-validation"
REVISION = "complete_hd_retail_tabs_1080_v1"
CANDIDATE_SHA256 = "80224398b083e503371d3b809268de29cf9c1e001734c39a5a751a6e742ea2a4"
PROBE_SHA256 = "7136d0a2dd8c75116659dfba2a12743a70d91890b3db939f840c9d33cf9d856c"

_build = TabBuild(parent, __file__, STAGE, REVISION, CANDIDATE_SHA256, PROBE_SHA256)
_install = _build.install
source_hashes, issue, build_candidate = _build.source_hashes, _build.issue, _build.build_candidate
