"""Reconstruct an explicit launcher tactical-battle stage as a release candidate with the canonical probe.

The launcher's battle selections (src/display_plan.py BATTLE_RECIPES) build their image
with their own initial-byte contract probe. A matrix-cell release candidate and the hidden
session producer instead use the canonical HD initial-image protocol: the PEB base in $t19,
chunk counter $t18 and one HDMULTI_LOADED_BYTES_OK acceptance marker. This adapter
privately re-executes the battle constructor from its source file, checks the exact
launcher identity and the pinned candidate SHA-256, and renders the canonical probe for that
image with tools' shared generator (src/patcher/hd_multires_candidate.py render_probe). Every
literal read of the battle constructor's own probe is kept in the canonical probe's scope.

It issues construction only: no runtime, input, endurance, expanded-battle or release
acceptance is established here.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from src import display_plan

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "tools/hd_multires_battle_recipe.py"
PROBE_SOURCE = "src/patcher/hd_multires_candidate.py"
# Battle revisions admitted as matrix-cell release candidates, by constructor module. Only
# Framed 1920x1080 is admitted so far; the 1280x720 options stay launcher-only selections.
MODULES = {display_plan.BATTLE_FRAMED_1080_REVISION: "battle_hd_1080"}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_battle_identity(profile, resolution, stage, revision) -> bool:
    """True only for an admitted (profile, resolution) battle recipe with its exact launcher stage."""
    if type(profile) is not str or type(resolution) is not str or type(revision) is not str:
        return False
    recipe = display_plan.BATTLE_RECIPES.get((profile, resolution))
    if recipe is None or recipe[1] != revision or revision not in MODULES:
        return False
    return stage == display_plan.battle_stage(profile, resolution)


def _load(path: Path, name: str) -> tuple[dict, bytes]:
    from hd_multires_qualification import read_file
    source = read_file(path, 4 * 1024 * 1024)
    # Executed from the source file, never through the launcher's public builder aliases.
    module = dict(__file__=str(path), __name__=f"src.patcher._battle_release_{name}", __package__="src.patcher")
    exec(compile(source, str(path), "exec"), module)
    return module, source


def rebuild(original, resolution, *, profile):
    """Reissue image, release metadata with the canonical probe contract, and that probe."""
    recipe = display_plan.BATTLE_RECIPES.get((profile, resolution)) if type(profile) is str else None
    if recipe is None or recipe[1] not in MODULES:
        raise ValueError("unregistered expanded-battle release recipe")
    stage, revision = display_plan.battle_stage(profile, resolution), recipe[1]
    if not is_battle_identity(profile, resolution, stage, revision):
        raise ValueError("unregistered expanded-battle release recipe")
    name = MODULES[revision]
    relative = f"src/patcher/{name}.py"
    module, source = _load(ROOT / relative, name)
    if (module["REVISION"] != revision or module["STAGE"] != stage
            or tuple(module["RESOLUTIONS"]) != (resolution,)):
        raise ValueError("battle constructor differs from the explicit launcher stage")
    image, metadata, battle_probe = module["build_candidate"](original, resolution)
    battle_probe = battle_probe.decode("ascii") if isinstance(battle_probe, bytes) else battle_probe
    candidate = _sha(image)
    if (metadata.get("profile") != profile or metadata.get("resolution") != resolution
            or metadata.get("stage") != stage or metadata.get("recipe_revision") != revision
            or metadata.get("expanded_battle_installed") is not True
            or metadata.get("candidate_sha256") != candidate or candidate != module["CANDIDATE_SHA256"]
            or metadata.get("probe_sha256") != _sha(battle_probe.encode())
            or metadata.get("source_hashes", {}).get(relative) != _sha(source)):
        raise ValueError("reconstructed battle candidate identity differs from its pinned constructor")
    generator, generator_source = _load(ROOT / PROBE_SOURCE, "hd_multires_candidate")
    probe, contract = generator["render_probe"](image, metadata, battle_probe)
    old = contract["acceptance_marker"]
    suffix = " revision=" + generator["REVISION"]
    if not old.endswith(suffix) or probe.count(old) != 1:
        raise ValueError("canonical probe marker differs from its generator")
    marker = old[:-len(suffix)] + " revision=" + revision
    probe = probe.replace(old, marker)
    adapter = (ROOT / SOURCE).read_bytes()
    from hd_multires_qualification import read_file
    if read_file(ROOT / relative, 4 * 1024 * 1024) != source or read_file(ROOT / PROBE_SOURCE, 4 * 1024 * 1024) != generator_source:
        raise ValueError("battle release sources changed during reconstruction")
    release = dict(metadata, launcher_registered=True, probe_contract=dict(contract, acceptance_marker=marker),
                   probe_sha256=_sha(probe.encode("ascii")), constructor_probe_sha256=metadata["probe_sha256"],
                   source_hashes=dict(metadata["source_hashes"], **{PROBE_SOURCE: _sha(generator_source),
                                                                    SOURCE: _sha(adapter)}))
    return image, release, probe
