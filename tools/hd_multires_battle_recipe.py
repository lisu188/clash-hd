"""Reconstruct the launcher's explicit Complete HD 1920x1080 tactical stage as a release candidate.

The launcher's battle selections (src/display_plan.py BATTLE_RECIPES) name one constructor
revision per cell. The Complete HD tactical constructors already issue the canonical HD
initial-image probe that the hidden session producer reads: the PEB base in $t19, chunk
counter $t18 and one HDMULTI_LOADED_BYTES_OK acceptance marker that ends in their own
revision. This adapter privately re-executes the selected constructor from its source file,
finds that file only by the exact module-level REVISION literal it declares, checks the
launcher stage, the constructor's pinned candidate and probe SHA-256 and the canonical marker,
and binds its own source into the candidate's source closure.

Only completehd/1920x1080 is admitted: it is the cell chosen for the first fully completed
resolution. Every other launcher battle option stays a launcher selection. This issues
construction only: no runtime, input, endurance, expanded-battle or release acceptance is
established here.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path

from src import display_plan

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "tools/hd_multires_battle_recipe.py"
# The (profile, resolution) battle cells admitted as matrix-cell release candidates.
ADMITTED = (("completehd", "1920x1080"),)
CONSTRUCTORS = "battle_hd_complete*.py"
MAX_SOURCE_BYTES = 4 * 1024 * 1024


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read(path: Path) -> bytes:
    from hd_multires_qualification import read_file
    return read_file(path, MAX_SOURCE_BYTES)


def selected(profile, resolution):
    """The launcher's exact (stage, revision) for an admitted cell, otherwise None."""
    if type(profile) is not str or type(resolution) is not str or (profile, resolution) not in ADMITTED:
        return None
    recipe = display_plan.BATTLE_RECIPES.get((profile, resolution))
    if recipe is None:
        return None
    return display_plan.battle_stage(profile, resolution), recipe[1]


def is_battle_identity(profile, resolution, stage, revision) -> bool:
    """True only for an admitted cell with the launcher's exact battle stage and revision."""
    if type(stage) is not str or type(revision) is not str:
        return False
    if type(profile) is not str or type(resolution) is not str or (profile, resolution) not in ADMITTED:
        return False
    # The revision is compared first, so an unknown recipe never resolves a launcher stage.
    recipe = display_plan.BATTLE_RECIPES.get((profile, resolution))
    return recipe is not None and recipe[1] == revision and stage == display_plan.battle_stage(profile, resolution)


def constructor(revision: str) -> str:
    """The one src/patcher constructor whose module-level REVISION literal equals revision."""
    matches = []
    for path in sorted((ROOT / "src" / "patcher").glob(CONSTRUCTORS)):
        tree = ast.parse(_read(path), str(path))
        if any(isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
               and node.targets[0].id == "REVISION" and isinstance(node.value, ast.Constant)
               and node.value.value == revision for node in tree.body):
            matches.append(path.stem)
    if len(matches) != 1:
        raise ValueError("the launcher battle revision has no unique constructor")
    return matches[0]


def _load(path: Path, name: str) -> tuple[dict, bytes]:
    source = _read(path)
    # Executed from the source file, never through the launcher's public builder aliases.
    module = dict(__file__=str(path), __name__=f"src.patcher._battle_release_{name}", __package__="src.patcher")
    exec(compile(source, str(path), "exec"), module)
    return module, source


def rebuild(original, resolution, *, profile):
    """Reissue the image, its release metadata and its canonical probe."""
    choice = selected(profile, resolution)
    if choice is None:
        raise ValueError("unregistered expanded-battle release recipe")
    stage, revision = choice
    name = constructor(revision)
    relative = f"src/patcher/{name}.py"
    module, source = _load(ROOT / relative, name)
    resolutions = module.get("RESOLUTIONS") or (module.get("RESOLUTION"),)
    if module.get("REVISION") != revision or module.get("STAGE") != stage or tuple(resolutions) != (resolution,):
        raise ValueError("battle constructor differs from the explicit launcher stage")
    image, metadata, probe = module["build_candidate"](original, resolution)
    probe = probe.decode("ascii") if isinstance(probe, bytes) else probe
    candidate, probe_sha = _sha(image), _sha(probe.encode("ascii"))
    contract = metadata.get("probe_contract")
    marker = (f"HDMULTI_LOADED_BYTES_OK profile={profile} resolution={resolution} stage={stage} "
              f"candidate_sha256={candidate} revision={revision}")
    if (metadata.get("profile") != profile or metadata.get("resolution") != resolution
            or metadata.get("stage") != stage or metadata.get("recipe_revision") != revision
            or metadata.get("expanded_battle_installed") is not True
            or metadata.get("candidate_sha256") != candidate or candidate != module["CANDIDATE_SHA256"]
            or metadata.get("probe_sha256") != probe_sha or probe_sha != module["PROBE_SHA256"]
            or type(contract) is not dict or contract.get("acceptance_marker") != marker or probe.count(marker) != 1
            or type(contract.get("required_chunks")) is not int or contract["required_chunks"] <= 0
            or metadata.get("source_hashes", {}).get(relative) != _sha(source)):
        raise ValueError("reconstructed battle candidate identity differs from its pinned constructor")
    adapter = _read(ROOT / SOURCE)
    if _read(ROOT / relative) != source:
        raise ValueError("battle release sources changed during reconstruction")
    release = dict(metadata, launcher_registered=True,
                   source_hashes=dict(metadata["source_hashes"], **{SOURCE: _sha(adapter)}))
    return image, release, probe
