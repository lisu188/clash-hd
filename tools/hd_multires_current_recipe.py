"""Rebuild launcher map repairs and automatic Framed presets from source."""
from __future__ import annotations

import hashlib
from pathlib import Path

from src import display_plan

ROOT = Path(__file__).resolve().parents[1]
MODULES = {
    display_plan.MINIMAP_BOUNDS_REVISION: "hd_multires_minimap_bounds",
    display_plan.MODAL_WIDGETS_REPAIR_REVISION: "hd_multires_modal_widgets_v2",
}


def is_latest_identity(profile, resolution, stage, revision):
    if (type(revision) is not str or revision not in MODULES
            or type(profile) is not str or profile not in display_plan.RECIPE_REVISION
            or resolution not in display_plan.HD_MULTIRES_RESOLUTIONS):
        return False
    expected = display_plan.latest_repair_stage(profile)
    return stage == expected and revision == display_plan.multires_revision(profile, expected)


def preset_stage(profile, resolution):
    """Select a registered Framed preset with a release matrix cell."""
    from src.launcher import presets
    if (type(profile) is str and profile == "modalwidgets" and type(resolution) is str
            and resolution in display_plan.HD_MULTIRES_RESOLUTIONS and resolution in display_plan.CASTLE_PRESETS):
        renderer, stage = presets.hd_recipe(resolution)
        if renderer == profile and type(stage) is str and stage in display_plan.framed_presets():
            return stage
    raise ValueError("unregistered Framed preset")


def is_preset_identity(profile, resolution, stage, revision):
    if type(stage) is not str or type(revision) is not str:
        return False
    try:
        return (stage == preset_stage(profile, resolution)
                and revision == display_plan.multires_revision(profile, stage))
    except ValueError:
        return False


def rebuild_preset(original, resolution, *, profile):
    stage = preset_stage(profile, resolution)
    name, revision = display_plan.framed_presets()[stage]
    return _issue(original, resolution, profile, stage, revision, name, preset=True)


def rebuild(original, resolution, *, profile):
    """Reissue image, exact launcher metadata and canonical native probe from the source file."""
    if type(profile) is not str or profile not in display_plan.RECIPE_REVISION:
        raise ValueError("unknown launcher map profile")
    stage = display_plan.latest_repair_stage(profile)
    revision = display_plan.multires_revision(profile, stage)
    if not is_latest_identity(profile, resolution, stage, revision):
        raise ValueError("unregistered latest map recipe")
    return _issue(original, resolution, profile, stage, revision, MODULES[revision])


def _issue(original, resolution, profile, stage, revision, name, *, preset=False):
    relative = f"src/patcher/{name}.py"
    path = ROOT / relative
    from hd_multires_qualification import read_file
    source = read_file(path, 4 * 1024 * 1024)
    # The release check reconstructs from disk independently of the launcher's public builder.
    module = dict(__file__=str(path), __name__=f"src.patcher._qualification_{name}", __package__="src.patcher")
    exec(compile(source, str(path), "exec"), module)
    if preset:
        if module["PRESET_REVISION"] != revision or module["PRESETS"] != display_plan.CASTLE_PRESETS:
            raise ValueError("Framed preset inventory differs from the launcher")
        image, metadata, probe = module["build_preset"](original, resolution)
        matches = is_preset_identity
    else:
        if module["REVISION"] != revision or module["stage"](profile) != stage:
            raise ValueError("source issuer differs from the explicit launcher stage")
        image, metadata, probe = module["build_candidate"](original, resolution, profile=profile)
        matches = is_latest_identity
    if (metadata.get("profile") != profile or metadata.get("resolution") != resolution
            or not matches(profile, resolution, metadata.get("stage"), metadata.get("recipe_revision"))
            or metadata.get("candidate_sha256") != hashlib.sha256(image).hexdigest()
            or metadata.get("probe_sha256") != hashlib.sha256(probe.encode()).hexdigest()
            or metadata.get("source_hashes", {}).get(relative) != hashlib.sha256(source).hexdigest()
            or read_file(path, 4 * 1024 * 1024) != source):
        raise ValueError("reconstructed launcher recipe identity differs")
    # The launcher stores the preset builder's metadata without adding fields.
    return image, metadata if preset else dict(metadata, launcher_registered=True), probe
