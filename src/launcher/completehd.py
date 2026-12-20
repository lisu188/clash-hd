"""Source-only launcher adapter for the shared, unpromoted complete-HD builder."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

import core
import multires

PROFILE = "completehd"
DIRECTORY = "completehd-validation"
STAGE = core.patch_clash95_hd.DEFAULT_STAGE + "-completehd-validation"
CANDIDATE_ROOT = Path("C:/ClashTests")
WARNING = (
    "Complete HD is experimental at every resolution. The candidate combines the adventure frame, "
    "minimap correction, native modal canvas and army panel, with centered native battles. "
    "Rendering, controls, screen transitions and endurance still require complete validation."
)


WIDGET_PROFILE = "modalwidgets"
WIDGET_DIRECTORY = "modalwidgets-validation"
WIDGET_STAGE = core.patch_clash95_hd.DEFAULT_STAGE + "-completehd-modalwidgets-validation"
WIDGET_WARNING = (
    "Modal widgets HD is experimental at every resolution. It adds native modal composition, "
    "centered barracks quantity text and context-dependent widget bounds above Complete HD. "
    "Startup does not prove map controls, barracks artwork, screen transitions or save/load."
)


CLASSIC_MENU_DIRECTORY = "classic-menu-validation"
CLASSIC_MENU_STAGE = core.patch_clash95_hd.DEFAULT_STAGE + "-menuwidgets-validation"
CLASSIC_MENU_WARNING = "Wide Classic uses experimental menu-only descriptor bounds. Map input and gameplay still require independent validation."


def _profile(profile: str) -> tuple[str, str, str]:
    if profile == "classic":
        return CLASSIC_MENU_DIRECTORY, CLASSIC_MENU_STAGE, CLASSIC_MENU_WARNING
    if profile == PROFILE:
        return DIRECTORY, STAGE, WARNING
    if profile == WIDGET_PROFILE:
        return WIDGET_DIRECTORY, WIDGET_STAGE, WIDGET_WARNING
    raise core.LauncherError("Unknown source-only HD profile.")


def _builder(profile: str = PROFILE):
    multires.require_packaged_sources()
    _profile(profile)
    if profile == "classic":
        module = importlib.import_module("src.patcher.classic_menu_candidate")
        if module.STAGE != CLASSIC_MENU_STAGE or module.REVISION != "classic_menu_widgets_v1":
            raise core.LauncherError("Classic menu builder identity differs.")
        class Supported:
            def __contains__(self, value):
                return module.supports(value)
        complete = importlib.import_module("src.patcher.complete_hd_candidate")
        return SimpleNamespace(__file__=module.__file__, STAGE=module.STAGE, REVISION=module.REVISION,
            BASE_SHA256=module.BASE_SHA256, RESOLUTIONS=Supported(), PINNED=module.PINNED,
            build_candidate=module.build_candidate, _write_bundle=complete._write_bundle)
    if profile == WIDGET_PROFILE:
        module = importlib.import_module("tools.build_framed_modal_widgets_candidate")
        if module.STAGE != WIDGET_STAGE or module.REVISION != "owned_modal_widget_bounds_v1":
            raise core.LauncherError("Modal-widget builder identity differs.")
        return SimpleNamespace(__file__=module.__file__, STAGE=module.STAGE, REVISION=module.REVISION,
            BASE_SHA256=module.pe.ORIGINAL_SHA256, RESOLUTIONS=module.complete.RESOLUTIONS,
            build_candidate=module.build_candidate, _write_bundle=module.complete._write_bundle)
    return importlib.import_module("src.patcher.complete_hd_candidate")


def source_status(profile: str = PROFILE) -> dict[str, Any]:
    """Check the same inherited source pins without reading or running a game."""
    try:
        adapter = _builder(profile)
        pins = dict(adapter.PINNED) if profile == "classic" else {}
        for name in (() if profile == "classic" else ("build_partial_tile_candidate", "build_framed_candidate",
                     "build_framed_modal_candidate", "build_framed_army_candidate")):
            module = importlib.import_module(name)
            sources = dict(module.PINNED_SOURCES)
            if name == "build_framed_candidate":
                sources[module.MINIMAP_SOURCE] = module.MINIMAP_SOURCE_SHA256
            if name == "build_partial_tile_candidate":
                sources["src/patcher/initial_map_paint.py"] = module.INITIAL_SOURCE_SHA256
            for path, expected in sources.items():
                if path in pins and pins[path] != expected:
                    raise ValueError(f"Conflicting inherited source pin: {path}")
                pins[path] = expected
        if profile == WIDGET_PROFILE:
            text_pins = importlib.import_module("tools.modal_primary_text_context").FROZEN_TEXT_SOURCES
            for path, expected in text_pins.items():
                if path in pins and pins[path] != expected:
                    raise ValueError(f"Conflicting inherited text source pin: {path}")
                pins[path] = expected
        checks = {path: {"expected_sha256": expected, "actual_sha256": core.sha256_bytes((core.REPO_ROOT / path).read_bytes())}
                  for path, expected in pins.items()}
        for row in checks.values():
            row["passed"] = row["expected_sha256"] == row["actual_sha256"]
        successor = multires.source_status(profile)
        return {"passed": all(row["passed"] for row in checks.values()) and successor["passed"], "checks": checks,
                "builder_sha256": core.sha256_bytes(Path(adapter.__file__).read_bytes()),
                "multires_source_preflight": successor,
                "runtime_executed": False}
    except (OSError, ValueError, ImportError, core.LauncherError) as exc:
        return {"passed": False, "error": str(exc), "runtime_executed": False}


def plan_candidate(*, stage: str | None = None, profile: str = PROFILE, **kwargs: Any) -> core.CandidatePlan:
    if multires.selected(profile, kwargs.get("resolution", "800x600"), stage, kwargs.get("manifest")):
        return multires.plan_candidate(profile=profile, stage=stage, **kwargs)
    directory_name, selected_stage, _ = _profile(profile)
    _builder(profile)
    if stage not in (None, selected_stage):
        raise core.LauncherError(f"The {profile} profile cannot use another --stage.")
    plan = core.plan_candidate(stage=selected_stage, renderer=profile, **kwargs)
    directory = plan.candidates_root / directory_name / plan.resolution
    plan = replace(plan, candidate_dir=directory, candidate_exe=directory / f"clash95_hd_{plan.resolution}.exe",
                   wrapper_target=directory / core.WRAPPER_DLL_NAME, dxcfg_target=directory / core.DXCFG_NAME,
                   manifest_path=directory / core.MANIFEST_NAME)
    _assert_plan(plan)
    return plan


def _paths(plan: core.CandidatePlan) -> tuple[Path, ...]:
    return (plan.candidate_exe, plan.candidate_exe.with_suffix(".candidate.json"),
            plan.candidate_exe.with_suffix(".cdb"), plan.wrapper_target, plan.dxcfg_target, plan.manifest_path)


def _profile_for_plan(plan):
    return multires.profile_layout(plan.renderer, plan.stage) if multires.is_plan(plan) else _profile(plan.renderer)


def _builder_for_plan(plan):
    return multires._builder(plan.renderer, plan.stage) if multires.is_plan(plan) else _builder(plan.renderer)


def _assert_plan(plan: core.CandidatePlan) -> None:
    core.assert_plan_paths(plan)
    directory_name, selected_stage, _ = _profile_for_plan(plan)
    adapter = _builder_for_plan(plan)
    directory = plan.candidates_root / directory_name / plan.resolution
    expected = (directory / f"clash95_hd_{plan.resolution}.exe",
                directory / f"clash95_hd_{plan.resolution}.candidate.json", directory / f"clash95_hd_{plan.resolution}.cdb",
                directory / core.WRAPPER_DLL_NAME, directory / core.DXCFG_NAME, directory / core.MANIFEST_NAME)
    if (plan.stage != selected_stage or plan.stage != adapter.STAGE or plan.resolution not in adapter.RESOLUTIONS
            or plan.candidate_dir != directory or _paths(plan) != expected):
        raise core.LauncherError("Complete-HD plan does not identify its exact isolated profile.")
    for target in (plan.candidate_dir, *_paths(plan)):
        if (not core.is_under(target, CANDIDATE_ROOT) or not core.is_under(target, plan.candidates_root)
                or core.is_under(target, plan.clash_dir) or core.is_under(target, core.REPO_ROOT)):
            raise core.LauncherError(f"Unsafe complete-HD output path: {target}")
        if target.exists() and target.is_file() and target.stat().st_nlink != 1:
            raise core.LauncherError(f"Complete-HD outputs must not use hard links: {target}")
        if any(path.is_symlink() or getattr(path, "is_junction", lambda: False)()
               for path in (target, *target.parents)):
            raise core.LauncherError(f"Complete-HD outputs must not follow symbolic links: {target}")


def _original(plan: core.CandidatePlan) -> bytes:
    original = plan.base_exe.read_bytes()
    adapter = _builder_for_plan(plan)
    if plan.expected_base_sha != adapter.BASE_SHA256 or core.sha256_bytes(original) != adapter.BASE_SHA256:
        raise core.LauncherError("Unknown base executable; complete-HD has no SHA override.")
    return original


def _json_bytes(value: dict[str, Any]) -> bytes:
    # Same serialization as complete_hd_candidate.write_candidate.
    return (json.dumps(value, indent=2) + "\n").encode("utf-8")


# This pin covers the *raw* candidate JSON including every patch record and
# source hash. It lives outside the recipe to avoid hashing itself. A future
# recipe, or another valid serialization, simply takes the full build path.
_REPLAY_1080 = ("complete_hd_tactical_entry_footer_1080_v1",
                "b70058ba5327b197d56f8cb54bf45169b59eafb60420a4a419bb673c8a962abd")


def _recipe_1080(plan, revision):
    if (plan.renderer, plan.resolution, revision) != (PROFILE, "1920x1080", _REPLAY_1080[0]):
        return None
    recipe = importlib.import_module("src.patcher.battle_hd_complete_entry_footer")
    if plan.stage != recipe.STAGE or revision != recipe.REVISION:
        return None
    return recipe


def _replay_1080(plan, original, revision):
    """Reconstruct a previously prepared bundle without trusting its manifest."""
    recipe = _recipe_1080(plan, revision)
    if recipe is None:
        return None
    exe, details, script = _paths(plan)[:3]
    if not all(path.is_file() for path in (exe, details, script)):
        return None

    # _assert_plan has already checked containment and links. Hash bounded
    # snapshots before parsing any user-writable metadata or PE headers.
    def snapshot(path, limit, digest):
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
        return data if len(data) <= limit and core.sha256_bytes(data) == digest else None

    raw = snapshot(details, 16 << 20, _REPLAY_1080[1])
    if raw is None:
        return None
    image = snapshot(exe, 4 << 20, recipe.CANDIDATE_SHA256)
    probe = snapshot(script, 36 << 20, recipe.PROBE_SHA256)
    if image is None or probe is None:
        raise core.LauncherError("Prepared 1080p executable or probe differs. Choose a new candidates root.")
    metadata = json.loads(raw)
    replayed = recipe.generic.records.apply_records(
        original, metadata["patch_records"], expected_base_sha256=recipe.BASE_SHA256,
        view=recipe.pe.inspect_pe(image))
    if replayed != image:
        raise core.LauncherError("Prepared 1080p patch records do not reproduce the executable.")
    return replayed, metadata, probe.decode("ascii")


def _construct(plan, original, adapter, revision):
    replay = _replay_1080(plan, original, revision)
    if replay is not None:
        return replay
    if (getattr(sys, "frozen", False)
            and (_recipe_1080(plan, revision) is not None or revision == multires.RETAIL_FIXES_REVISION)):
        import package_resources
        with package_resources.checking_1080_sources():
            return adapter.build_candidate(original, plan.resolution)
    return adapter.build_candidate(original, plan.resolution)


_preparation = ContextVar("hd_preparation", default=None)


@contextmanager
def preparation(plan: core.CandidatePlan):
    """Share one deterministic reconstruction only within this Prepare or Play."""
    token = _preparation.set((plan, None))
    try:
        yield
    finally:
        _preparation.reset(token)


def _expected(plan: core.CandidatePlan) -> tuple[dict[Path, bytes], dict[str, Any]]:
    _assert_plan(plan)
    original = _original(plan)
    adapter = _builder_for_plan(plan)
    display = core.display_for_plan(plan)
    current = _preparation.get()
    scoped = current is not None and current[0] == plan and multires.is_plan(plan)
    serialized = None
    if scoped and current[1] is not None:
        # Keep the original bytes and serialized metadata private. The mutable
        # record returned to the caller must never become the expected result.
        base, image, serialized, probe, selected = current[1]
        if original != base or selected != _json_bytes(display.to_dict()):
            raise core.LauncherError("HD original or display changed during preparation.")
        metadata = json.loads(serialized)
    else:
        image, metadata, probe = _construct(plan, original, adapter, display.recipe_revision)
    if (not isinstance(metadata, dict) or metadata.get("stage") != plan.stage
            or metadata.get("recipe_revision") != display.recipe_revision
            or metadata.get("resolution") != plan.resolution
            or metadata.get("candidate_sha256") != core.sha256_bytes(image)
            or metadata.get("probe_sha256") != core.sha256_bytes(probe.encode("utf-8"))):
        raise core.LauncherError("HD builder returned a different recipe or bundle identity.")
    if multires.is_plan(plan) and (
            metadata.get("profile") != plan.renderer or metadata.get("source_hashes") != adapter.source_hashes()
            or metadata.get("bounded_small_world_integrated") is not display.bounded_world_renderer
            or any(metadata.get(key) is not False for key in ("runtime_verified", "manual_input_proof", "promotion_ready"))):
        raise core.LauncherError("HD multiresolution source, capability or acceptance identity differs.")
    paths = _paths(plan)
    if serialized is None:
        serialized = _json_bytes(metadata)
    artifacts = dict(zip(paths[:3], (image, serialized, probe.encode("utf-8"))))
    record = {"base_sha256": core.sha256_bytes(original), "output_sha256": core.sha256_bytes(image),
              "display_plan": display.to_dict(), "build_id": display.build_identity(core.sha256_bytes(original), metadata["source_hashes"]),
              "patch_count": len(metadata["patch_records"] if "patch_records" in metadata else metadata["edits"]), "profile": plan.renderer, "minimap_viewport": display.minimap_viewport,
              "source_sha256": metadata["source_hashes"],
              "candidate_manifest": {"path": str(paths[1].resolve()), "sha256": core.sha256_bytes(artifacts[paths[1]])},
              "artifact_sha256": {path.name: core.sha256_bytes(data) for path, data in artifacts.items()},
              "game_runtime_executed": False, "manual_input_proof": False, "promotion_ready": False}
    if scoped and current[1] is None:
        bundle = (original, bytes(image), serialized, probe, _json_bytes(display.to_dict()))
        _preparation.set((plan, bundle))
    return artifacts, record


def ensure_candidate(plan: core.CandidatePlan, progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    try:
        artifacts, record = _expected(plan)
        missing = {}
        for path, content in artifacts.items():
            if path.exists():
                if not path.is_file() or path.read_bytes() != content:
                    raise core.LauncherError(f"Refusing to replace a different complete-HD artifact: {path}. Choose a new candidates root.")
            else:
                missing[path] = content
        plan.candidate_dir.mkdir(parents=True, exist_ok=True)
        _builder_for_plan(plan)._write_bundle(tuple(missing), tuple(missing.values()))
        if any(path.read_bytes() != content for path, content in artifacts.items()):
            raise core.LauncherError("Complete-HD artifact changed during preparation.")
        if progress:
            progress(_profile_for_plan(plan)[2])
            progress(f"{'Prepared' if missing else 'Reused'} {plan.renderer} candidate: {plan.candidate_exe}")
        return {"reused": not missing, **record}
    except (OSError, ValueError, ImportError) as exc:
        raise core.LauncherError(f"Complete-HD preparation failed: {exc}") from exc


def _verify_artifacts(plan: core.CandidatePlan, record: dict[str, Any], *, deployed: bool) -> None:
    artifacts, expected = _expected(plan)
    paths = _paths(plan)
    for key, value in expected.items():
        if key != "artifact_sha256" and record.get(key) != value:
            raise core.LauncherError(f"Complete-HD candidate provenance differs: {key}")
    if deployed:
        artifacts.update({path: path.read_bytes() for path in paths[3:5]})
    hashes = {path.name: core.sha256_bytes(data) for path, data in artifacts.items()}
    if record.get("artifact_sha256") != hashes or any(path.read_bytes() != data for path, data in artifacts.items()):
        raise core.LauncherError("Complete-HD artifacts differ from the deterministic candidate or deployed identities.")
    if deployed and record.get("deployment_id") != core.deployment_identity(
            expected["build_id"], hashes[core.WRAPPER_DLL_NAME], hashes[core.DXCFG_NAME]):
        raise core.LauncherError("Complete-HD wrapper/configuration identity differs.")


def deploy_runtime_files(plan: core.CandidatePlan, candidate_result: dict[str, Any] | None = None,
                         progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    try:
        if not isinstance(candidate_result, dict):
            raise core.LauncherError("Prepare the complete-HD candidate before deployment.")
        _verify_artifacts(plan, candidate_result, deployed=False)
        if not plan.wrapper_source.is_file():
            return {"wrapper": "missing", "wrapper_dll_sha256": None, "manifest": "not_written"}
        result = core.deploy_runtime_files(plan, candidate_result, progress=progress)
        manifest = core.read_candidate_manifest(plan)
        manifest.update({key: value for key, value in candidate_result.items() if key != "reused"})
        manifest["artifact_sha256"] = {**candidate_result["artifact_sha256"],
                                       **{path.name: core.sha256_bytes(path.read_bytes()) for path in _paths(plan)[3:5]}}
        manifest["warning"] = _profile_for_plan(plan)[2]
        plan.manifest_path.write_bytes(_json_bytes(manifest))
        return result
    except (OSError, ValueError) as exc:
        raise core.LauncherError(f"Complete-HD deployment failed: {exc}") from exc


def verify_launch(plan: core.CandidatePlan) -> None:
    try:
        _assert_plan(plan)
        manifest = core.read_candidate_manifest(plan)
        if (not isinstance(manifest, dict) or manifest.get("schema") != core.MANIFEST_SCHEMA
                or manifest.get("stage") != plan.stage or manifest.get("resolution") != plan.resolution
                or manifest.get("scaling_mode") != plan.scaling_mode):
            raise core.LauncherError("Complete-HD launch requires a matching deployed manifest.")
        _verify_artifacts(plan, manifest, deployed=True)
    except (OSError, ValueError) as exc:
        raise core.LauncherError(f"Complete-HD launch verification failed: {exc}") from exc
