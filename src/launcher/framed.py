from __future__ import annotations

from dataclasses import replace
import importlib
import json
from pathlib import Path
from typing import Any, Callable

import core
import multires
from src.display_plan import is_custom_size
from src.patcher import framed_custom

PROFILE = "framed"
DIRECTORY = "framed-minimap"
STAGE = core.patch_clash95_hd.DEFAULT_STAGE + "-combinedui-partialtiles-initialpaint-framed-validation"
CUSTOM_STAGE = STAGE.removesuffix("-validation") + framed_custom.SUFFIX
CUSTOM_DIRECTORY = "framed-custom-canvas-haze-system-commands-groups-entry-edges"
BUILDER_SHA256 = "fbe2f2c571154312329ab23603d8de45fb8ec5fafcdfd10bad4049876dfb14bc"
BUILD_REPORT = "framed-build.json"
PROBE = "framed-probe.cdb"
WARNING = (
    "Framed rendering with minimap correction is experimental at every resolution. "
    "Available screens and controls depend on the resolution. "
    "Preparing a build does not verify gameplay or physical input."
)


def source_status(stage: str = STAGE) -> dict[str, Any]:
    try:
        multires.require_packaged_sources()
    except core.LauncherError as error:
        return {"passed": False, "error": str(error), "runtime_executed": False}
    from run_framed_offline_tests import source_preflight
    result = source_preflight(core.REPO_ROOT)
    if result.get("builder_sha256") != BUILDER_SHA256:
        result = dict(result, passed=False, error="The reviewed framed builder source has changed.")
    if stage == CUSTOM_STAGE:
        try:
            sources = framed_custom.extra_sources()
            for name, digest in sources.items():
                if core.sha256_bytes((core.REPO_ROOT / name).read_bytes()) != digest:
                    raise ValueError(f"Custom Framed source verification failed for {name}.")
        except (OSError, ValueError) as error:
            return dict(result, passed=False, error=str(error))
        result = dict(result, custom_sources=sources)
    successor = multires.source_status(PROFILE)
    result = dict(result, passed=result.get("passed") is True and successor["passed"],
                  multires_source_preflight=successor)
    return result


def _bindings(stage: str = STAGE) -> dict[str, str]:
    status = source_status(stage)
    if status.get("passed") is not True:
        failed = ", ".join(name for name, row in status.get("checks", {}).items() if not row.get("passed"))
        raise core.LauncherError(status.get("error") or f"Framed source verification failed: {failed}")
    return {"tools/build_framed_candidate.py": status["builder_sha256"],
            **{name: row["actual_sha256"] for name, row in status["checks"].items()},
            **status.get("custom_sources", {})}


def _directory(plan: core.CandidatePlan) -> Path:
    if plan.stage == STAGE:
        name = DIRECTORY
    elif plan.stage == CUSTOM_STAGE and is_custom_size(plan.resolution):
        name = CUSTOM_DIRECTORY
    else:
        raise core.LauncherError("Framed stage does not match the selected resolution.")
    return plan.candidates_root / name / plan.resolution


def plan_candidate(*, stage: str | None = None, **kwargs: Any) -> core.CandidatePlan:
    if multires.selected(PROFILE, kwargs.get("resolution", "800x600"), stage, kwargs.get("manifest")):
        return multires.plan_candidate(profile=PROFILE, stage=stage, **kwargs)
    if stage not in (None, STAGE, CUSTOM_STAGE):
        raise core.LauncherError("The framed profile cannot be combined with another --stage.")
    multires.require_packaged_sources()
    plan = core.plan_candidate(stage=stage, renderer=PROFILE, **kwargs)
    profile = core.patch_clash95_hd.parse_resolution(plan.resolution)
    if profile.key != plan.resolution:
        raise core.LauncherError("Framed resolution must use canonical WxH spelling.")
    directory = _directory(plan)
    plan = replace(plan, candidate_dir=directory,
                   candidate_exe=directory / f"clash95_hd_{plan.resolution}.exe",
                   wrapper_target=directory / core.WRAPPER_DLL_NAME,
                   dxcfg_target=directory / core.DXCFG_NAME,
                   manifest_path=directory / core.MANIFEST_NAME)
    _assert_plan(plan)
    return plan


def _paths(plan: core.CandidatePlan) -> tuple[Path, ...]:
    return (plan.candidate_exe, plan.candidate_dir / BUILD_REPORT,
            plan.candidate_dir / PROBE, plan.wrapper_target, plan.dxcfg_target,
            plan.manifest_path)


def _assert_plan(plan: core.CandidatePlan) -> None:
    core.assert_plan_paths(plan)
    if core.patch_clash95_hd.parse_resolution(plan.resolution).key != plan.resolution:
        raise core.LauncherError("Framed resolution must use canonical WxH spelling.")
    expected_dir = _directory(plan)
    expected = (expected_dir / f"clash95_hd_{plan.resolution}.exe",
                expected_dir / BUILD_REPORT, expected_dir / PROBE,
                expected_dir / core.WRAPPER_DLL_NAME, expected_dir / core.DXCFG_NAME,
                expected_dir / core.MANIFEST_NAME)
    if plan.renderer != PROFILE or plan.candidate_dir != expected_dir or _paths(plan) != expected:
        raise core.LauncherError("Framed candidate plan does not match its isolated profile.")
    for target in (plan.candidate_dir, *_paths(plan)):
        if (not core.is_under(target, plan.candidates_root)
                or core.is_under(target, plan.clash_dir) or core.is_under(target, core.REPO_ROOT)):
            raise core.LauncherError(f"Unsafe framed output path: {target}")
        if target.exists() and target.is_file() and target.stat().st_nlink != 1:
            raise core.LauncherError(f"Framed outputs must not use hard links: {target}")
        if any(path.is_symlink() or getattr(path, "is_junction", lambda: False)()
               for path in (target, *target.parents)):
            raise core.LauncherError(f"Framed outputs must not follow symbolic links: {target}")


def _original(plan: core.CandidatePlan) -> bytes:
    data = plan.base_exe.read_bytes()
    if (plan.expected_base_sha != core.patch_clash95_hd.EXPECTED_SHA256
            or core.sha256_bytes(data) != core.patch_clash95_hd.EXPECTED_SHA256):
        raise core.LauncherError("Base executable SHA-256 mismatch; framed building has no override.")
    return data


def _json_bytes(value: dict[str, Any]) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _build(original: bytes, resolution: str, stage: str = STAGE) -> tuple[bytes, dict[str, Any], str]:
    if stage == CUSTOM_STAGE and is_custom_size(resolution):
        return framed_custom.build_candidate(original, resolution)
    if stage != STAGE:
        raise core.LauncherError("Unsupported Framed build recipe.")
    builder = importlib.import_module("build_framed_candidate")
    return builder.build_candidate(original, resolution, minimap_viewport=True)


def ensure_candidate(plan: core.CandidatePlan, progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    if multires.is_plan(plan):
        return multires.ensure_candidate(plan, progress=progress)
    say = progress or (lambda message: None)
    try:
        _assert_plan(plan)
        bindings = _bindings(plan.stage)
        display = core.display_for_plan(plan)
        original = _original(plan)
        image, metadata, probe = _build(original, plan.resolution, plan.stage)
        output_sha = core.sha256_bytes(image)
        if (metadata.get("stage") != plan.stage or metadata.get("resolution") != plan.resolution
                or metadata.get("output_sha256") != output_sha
                or metadata.get("minimap_viewport") is not True
                or metadata.get("bounded_small_world_integrated", False) is not display.bounded_world_renderer
                or metadata.get("small_world_input_enabled", False) is not display.bounded_world_renderer
                or metadata.get("validation_stage_only") is not True
                or any(metadata.get(key) is not False for key in ("runtime_executed", "manual_input_proof", "promotion_ready"))
                or metadata.get("source_sha256") != {name: sha for name, sha in bindings.items() if name != "tools/build_framed_candidate.py"}):
            raise core.LauncherError("Framed builder metadata does not match the requested candidate.")
        report = dict(metadata)
        report.pop("generated_at", None)
        artifacts = {plan.candidate_exe: image, plan.candidate_dir / BUILD_REPORT: _json_bytes(report),
                     plan.candidate_dir / PROBE: probe.encode("utf-8")}
        reused = all(path.is_file() for path in artifacts)
        for path, content in artifacts.items():
            if path.exists() and (not path.is_file() or path.read_bytes() != content):
                raise core.LauncherError(f"Refusing to replace a different framed artifact: {path}. Clean this profile first.")
        plan.candidate_dir.mkdir(parents=True, exist_ok=True)
        for path, content in artifacts.items():
            if not path.exists():
                with path.open("xb") as stream:
                    stream.write(content)
            if path.read_bytes() != content:
                raise core.LauncherError(f"Framed artifact verification failed: {path}")
        say(WARNING)
        say(f"{'Reused' if reused else 'Prepared'} framed candidate: {plan.candidate_exe}")
        return {"reused": reused, "base_sha256": core.sha256_bytes(original),
                "output_sha256": output_sha,
                "display_plan": display.to_dict(),
                "build_id": display.build_identity(core.sha256_bytes(original), bindings),
                "patch_count": len(metadata.get("selected_patches", [])) +
                               len(metadata["edits"] if plan.stage == CUSTOM_STAGE else metadata.get("hooks", [])),
                "profile": PROFILE, "minimap_viewport": True, "source_sha256": bindings,
                "artifact_sha256": {path.name: core.sha256_bytes(content) for path, content in artifacts.items()},
                "game_runtime_executed": False, "manual_input_proof": False, "promotion_ready": False}
    except (OSError, ValueError, ImportError) as exc:
        raise core.LauncherError(f"Framed preparation failed: {exc}") from exc


def _verify_artifacts(plan: core.CandidatePlan, record: dict[str, Any], *, deployed: bool) -> None:
    display = core.display_for_plan(plan)
    bindings = _bindings(plan.stage)
    original = _original(plan)
    original_sha = core.sha256_bytes(original)
    if (record.get("profile") != PROFILE or record.get("minimap_viewport") is not True
            or record.get("source_sha256") != bindings
            or record.get("base_sha256") != original_sha
            or record.get("display_plan") != display.to_dict()
            or record.get("build_id") != display.build_identity(original_sha, bindings)
            or any(record.get(key) is not False for key in ("game_runtime_executed", "manual_input_proof", "promotion_ready"))):
        raise core.LauncherError("Framed candidate provenance does not match this source checkout.")
    paths = _paths(plan)[:5 if deployed else 3]
    hashes = record.get("artifact_sha256")
    if not isinstance(hashes, dict) or set(hashes) != {path.name for path in paths}:
        raise core.LauncherError("Framed artifact manifest is incomplete.")
    for path in paths:
        if not path.is_file() or core.sha256_bytes(path.read_bytes()) != hashes[path.name]:
            raise core.LauncherError(f"Framed artifact changed or is missing: {path}")
    if record.get("output_sha256") != hashes[plan.candidate_exe.name]:
        raise core.LauncherError("Framed output identity does not match its artifact manifest.")
    if plan.stage == CUSTOM_STAGE:
        # A local manifest and matching file hashes alone cannot authorize modified code.
        image, metadata, probe = _build(original, plan.resolution, plan.stage)
        expected = (image, _json_bytes(metadata), probe.encode("utf-8"))
        if any(path.read_bytes() != content for path, content in zip(paths[:3], expected, strict=True)):
            raise core.LauncherError("Custom Framed files differ from a fresh build of the original game.")
    if deployed and record.get("deployment_id") != core.deployment_identity(
            record["build_id"], hashes[core.WRAPPER_DLL_NAME], hashes[core.DXCFG_NAME]):
        raise core.LauncherError("Framed deployment identity does not match its wrapper and configuration.")


def deploy_runtime_files(plan: core.CandidatePlan, candidate_result: dict[str, Any] | None = None,
                         progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    if multires.is_plan(plan):
        return multires.deploy_runtime_files(plan, candidate_result, progress=progress)
    try:
        _assert_plan(plan)
        if not isinstance(candidate_result, dict):
            raise core.LauncherError("Prepare a verified framed candidate before deployment.")
        _verify_artifacts(plan, candidate_result, deployed=False)
        if not plan.wrapper_source.is_file():
            return {"wrapper": "missing", "wrapper_dll_sha256": None, "manifest": "not_written"}
        result = core.deploy_runtime_files(plan, candidate_result, progress=progress)
        manifest = core.read_candidate_manifest(plan)
        if not isinstance(manifest, dict):
            raise core.LauncherError("Deployment did not produce a candidate manifest.")
        manifest.update({key: value for key, value in candidate_result.items() if key != "reused"})
        manifest["artifact_sha256"] = {
            **candidate_result["artifact_sha256"],
            **{path.name: core.sha256_bytes(path.read_bytes()) for path in (plan.wrapper_target, plan.dxcfg_target)}}
        manifest["warning"] = WARNING
        plan.manifest_path.write_bytes(_json_bytes(manifest))
        return result
    except (OSError, ValueError) as exc:
        raise core.LauncherError(f"Framed deployment failed: {exc}") from exc


def verify_launch(plan: core.CandidatePlan) -> None:
    if multires.is_plan(plan):
        return multires.verify_launch(plan)
    try:
        _assert_plan(plan)
        manifest = core.read_candidate_manifest(plan)
        if (not isinstance(manifest, dict) or manifest.get("schema") != core.MANIFEST_SCHEMA
                or manifest.get("stage") != plan.stage or manifest.get("resolution") != plan.resolution
                or manifest.get("scaling_mode") != plan.scaling_mode):
            raise core.LauncherError("Framed launch requires a matching deployed manifest.")
        _verify_artifacts(plan, manifest, deployed=True)
    except (OSError, ValueError) as exc:
        raise core.LauncherError(f"Framed launch failed: {exc}") from exc
