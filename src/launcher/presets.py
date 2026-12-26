#!/usr/bin/env python3
"""Profile-scoped resolution metadata and shared recipe validation."""
from __future__ import annotations

import copy
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.display_plan import (DEFAULT_BOUNDS, RECIPE_REVISION, HD_MULTIRES_REVISION,
    HD_MULTIRES_RESOLUTIONS, DisplayPlan, DisplayPlanError, battle_stage, latest_repair_stage, multires_stage,
    is_custom_size, parse_dimensions, resolve_display_plan)


MANIFEST_PATH = Path(__file__).resolve().parent / "resolutions.json"
RESOLUTION_KEY_RE = re.compile(r"([1-9][0-9]{2,3})x([1-9][0-9]{2,3})")
VALID_STATUSES = ("stable", "validated", "experimental")


class ManifestError(ValueError):
    pass


@dataclass(frozen=True)
class ResolutionOption:
    key: str
    width: int
    height: int
    status: str
    tiles: tuple[int, int] | None
    evidence: dict[str, str] | None

    @property
    def is_experimental(self) -> bool:
        return self.status == "experimental"


def parse_resolution_key(key: str) -> tuple[int, int]:
    match = RESOLUTION_KEY_RE.fullmatch(key) if type(key) is str else None
    if not match:
        raise ManifestError(f"Resolution key must look like 800x600, got: {key!r}")
    return int(match.group(1)), int(match.group(2))


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ManifestError(f"Duplicate resolution manifest key: {key}")
        result[key] = value
    return result


def load_manifest(path: Path = MANIFEST_PATH) -> dict[str, Any]:
    if not path.is_file():
        raise ManifestError(f"Resolutions manifest not found: {path}")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object)
    except (json.JSONDecodeError, UnicodeError) as exc:
        raise ManifestError(f"Resolutions manifest is not valid JSON: {path}: {exc}") from exc
    validate_manifest(manifest)
    return manifest


def _profile(manifest: dict[str, Any], renderer: str) -> dict[str, Any]:
    if type(renderer) is not str or renderer not in RECIPE_REVISION:
        raise ManifestError(f"Unknown renderer profile: {renderer!r}")
    if manifest["schema"] == 2:
        if renderer not in manifest["profiles"]:
            raise ManifestError(f"Renderer profile is unavailable in this manifest: {renderer}")
        return manifest["profiles"][renderer]
    if renderer in ("completehd", "modalwidgets"):
        raise ManifestError("Complete-HD requires an explicit schema-2 profile.")
    stage = str(manifest.get("stable_stage"))
    entries = manifest["resolutions"]
    if renderer == "framed":
        stage += "-combinedui-partialtiles-initialpaint-framed-validation"
        entries = {key: {"status": "experimental", "tiles": None, "evidence": None} for key in entries}
    return {"stage": stage, "recipe_revision": RECIPE_REVISION[renderer],
            "features": {"minimap_viewport": renderer == "framed"},
            "default": manifest["default"], "resolutions": entries}


def _scope(config: dict[str, Any]) -> dict[str, Any]:
    return {key: copy.deepcopy(config[key]) for key in ("stage", "recipe_revision", "features")}


def _bounds(manifest: dict[str, Any]) -> tuple[tuple[int, int], tuple[int, int]]:
    if "custom_bounds" not in manifest and manifest.get("schema") == 1:
        return DEFAULT_BOUNDS
    data = manifest.get("custom_bounds")
    if (not isinstance(data, dict) or any(not isinstance(data.get(key), list) or len(data[key]) != 2
            or any(type(n) is not int for n in data[key]) for key in ("min", "max"))):
        raise ManifestError("custom_bounds requires integer min/max dimension pairs.")
    low, high = tuple(data["min"]), tuple(data["max"])
    if any(not DEFAULT_BOUNDS[0][i] <= low[i] <= high[i] <= DEFAULT_BOUNDS[1][i] for i in (0, 1)):
        raise ManifestError("custom_bounds must stay within the 800x600..3840x2160 launcher envelope.")
    if any(n % 2 for n in low + high):
        raise ManifestError("custom_bounds must use even dimensions for centered screens.")
    return low, high


def validate_manifest(manifest: dict[str, Any]) -> None:
    if not isinstance(manifest, dict) or type(manifest.get("schema")) is not int or manifest["schema"] not in (1, 2):
        raise ManifestError("Resolutions manifest must have schema 1 or 2.")
    if not isinstance(manifest.get("resolutions"), dict) or not manifest["resolutions"]:
        raise ManifestError("Resolutions manifest lists no Classic compatibility resolutions.")
    if type(manifest.get("custom_allowed")) is not bool:
        raise ManifestError("custom_allowed must be an explicit boolean.")
    if type(manifest.get("default")) is not str or manifest["default"] not in manifest["resolutions"]:
        raise ManifestError("Classic default must identify an available resolution.")
    if type(manifest.get("stable_stage")) is not str or not manifest["stable_stage"]:
        raise ManifestError("Classic stable_stage is missing.")
    bounds = _bounds(manifest)
    if manifest["schema"] == 2:
        profiles = manifest.get("profiles")
        if not isinstance(profiles, dict) or not {"classic", "framed"} <= set(profiles) <= set(RECIPE_REVISION):
            raise ManifestError("Schema 2 requires Classic and Framed profiles and permits the source-only HD profiles.")
        if not all(isinstance(config, dict) for config in profiles.values()):
            raise ManifestError("Renderer profiles must be objects.")
        classic = profiles["classic"]
        if (manifest.get("default_renderer") != "classic" or manifest.get("default") != classic.get("default")
                or manifest["stable_stage"] != classic.get("stage") or manifest["resolutions"] != classic.get("resolutions")):
            raise ManifestError("Legacy fields must exactly project the Classic profile, not another renderer.")
    for renderer in (manifest["profiles"] if manifest["schema"] == 2 else ("classic", "framed")):
        config = _profile(manifest, renderer)
        successor = config.get("multires_recipe")
        if successor is not None and successor != {
                "stage": multires_stage(renderer), "recipe_revision": HD_MULTIRES_REVISION,
                "resolutions": list(HD_MULTIRES_RESOLUTIONS)}:
            raise ManifestError(f"Unrecognized {renderer} multiresolution recipe.")
        if (config.get("recipe_revision") != RECIPE_REVISION[renderer] or type(config.get("stage")) is not str
                or not config["stage"] or config.get("features") != {"minimap_viewport": renderer != "classic"}
                or type(config.get("features", {}).get("minimap_viewport")) is not bool):
            raise ManifestError(f"Unrecognized {renderer} recipe or feature configuration.")
        if renderer in ("completehd", "modalwidgets"):
            # Validate the advertised frozen profile without importing source-
            # only builders in packaged launchers. Selection checks the builder.
            if (config["stage"] != manifest["stable_stage"] + ("-completehd-validation" if renderer == "completehd" else "-completehd-modalwidgets-validation") or config.get("default") != "800x600"
                    or set(config.get("resolutions", {})) != ({"800x600", "1024x768", "1280x720", "1280x960", "1920x1080", "802x602"}
                        | (set(HD_MULTIRES_RESOLUTIONS) if successor else set()))):
                raise ManifestError("Complete-HD must use its exact experimental legacy and successor resolution sets.")
        wide = config.get("wide_menu_recipe")
        if wide is not None:
            if renderer != "classic" or wide != {"minimum_width": 1144,
                    "stage": manifest["stable_stage"] + "-menuwidgets-validation",
                    "recipe_revision": "classic_menu_widgets_v1"} or type(wide.get("minimum_width")) is not int:
                raise ManifestError("Unrecognized Classic wide-menu recipe.")
        entries = config.get("resolutions")
        if not isinstance(entries, dict) or not entries or type(config.get("default")) is not str or config["default"] not in entries:
            raise ManifestError(f"{renderer} must have an available default resolution.")
        if successor and not set(successor["resolutions"]) <= entries.keys():
            raise ManifestError("Every multiresolution preset must be advertised explicitly.")
        for key, entry in entries.items():
            parse_resolution_key(key)
            try:
                parse_dimensions(key, bounds)
            except DisplayPlanError as exc:
                raise ManifestError(str(exc)) from exc
            if not isinstance(entry, dict) or entry.get("status") not in VALID_STATUSES:
                raise ManifestError(f"Resolution {renderer}/{key} has invalid status metadata.")
            if renderer in ("completehd", "modalwidgets") and entry["status"] != "experimental":
                raise ManifestError("Complete-HD requires separate evidence-backed promotion before changing experimental status.")
            if successor and key in successor["resolutions"] and entry["status"] != "experimental":
                raise ManifestError("HD multiresolution candidates require separate evidence-backed promotion.")
            tiles, evidence = entry.get("tiles"), entry.get("evidence")
            if tiles is not None and (not isinstance(tiles, list) or len(tiles) != 2 or any(type(n) is not int or n <= 0 for n in tiles)):
                raise ManifestError(f"Resolution {renderer}/{key} has invalid tile metadata.")
            if evidence is not None and (not isinstance(evidence, dict) or not evidence
                    or any(type(value) is not str or not value for value in evidence.values())):
                raise ManifestError(f"Resolution {renderer}/{key} has invalid evidence references.")
            if entry["status"] != "experimental":
                if evidence is None:
                    raise ManifestError(f"Resolution {renderer}/{key} has no evidence references for its status.")
                if manifest["schema"] == 2:
                    scope = entry.get("evidence_scope")
                    if (not isinstance(scope, dict) or scope != _scope(config)
                            or not isinstance(scope.get("features"), dict)
                            or type(scope["features"].get("minimap_viewport")) is not bool):
                        raise ManifestError(f"Resolution {renderer}/{key} evidence belongs to a different recipe or feature set.")


# An approved record is a compact summary of private evidence. The digest
# covers even the fields that the GUI does not display. Editing a status string
# or supplying a different pair of plausible capture names cannot promote it.
EVIDENCE_PATH = MANIFEST_PATH.with_name("resolution_evidence.json")
CLASSIC_SOURCE = MANIFEST_PATH.parents[1] / "patcher" / "patch_clash95_hd.py"
EVIDENCE_SHA256 = "0955789601ecba200613a1bf0516c6a0d9c025de627c4846a8704fd56bbe323f"
CLASSIC_CANDIDATE = "5e162fa81df59533e0b99a0dcbc9ea24280dbec46411ae871e968d6536c08b33"
CLASSIC_INPUT = "500055d77d03d514e8d3168506bd10f67cd8569bcc450604ff8192f46cdaf3ae"


def _evidence_record(plan: DisplayPlan, config: dict[str, Any], entry: dict[str, Any]) -> dict | None:
    try:
        # Keep release metadata independent of local access to the private game.
        # The public archive includes no frames or executables.
        with EVIDENCE_PATH.open("rb") as stream:
            raw = stream.read(16385)
        if len(raw) > 16384:
            return None
        doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
        canonical = json.dumps(doc, sort_keys=True, separators=(",", ":"), allow_nan=False)
        if hashlib.sha256(canonical.encode("ascii")).hexdigest() != EVIDENCE_SHA256:
            return None
        record, = doc["records"]
        if (record["renderer"] != plan.renderer or record["resolution"] != plan.resolution
                or record["stage"] != plan.stage or record["recipe_revision"] != plan.recipe_revision
                or record["stage"] != config["stage"] or record["recipe_revision"] != config["recipe_revision"]
                or record["features"] != config["features"]
                or record["features"]["minimap_viewport"] is not plan.minimap_viewport
                or record["tiles"] != entry["tiles"] or record["tiles"] != list(plan.full_tiles)
                or record["evidence"] != entry["evidence"] or record["status"] != entry["status"]
                or record["candidate_sha256"] != CLASSIC_CANDIDATE or record["base_sha256"] != CLASSIC_INPUT
                or record["scalar_patch_count"] != plan.scalar_patch_count
                or record["scalar_patch_sha256"] != plan.scalar_patch_sha256):
            return None
        with CLASSIC_SOURCE.open("rb") as stream:
            source = stream.read(4 * 1024 * 1024 + 1)
        if len(source) > 4 * 1024 * 1024:
            return None
        if hashlib.sha256(source.replace(b"\r\n", b"\n")).hexdigest() != record["patcher_lf_sha256"]:
            return None
        return record
    except (OSError, ValueError, RecursionError, TypeError, KeyError):
        return None


def _status(plan: DisplayPlan, config: dict[str, Any], entry: dict | None) -> dict[str, Any]:
    # Only the protected Classic map has a reviewed record. Every other
    # profile, stage, custom size and unknown future revision starts unverified.
    if entry is not None and entry["status"] != "experimental":
        record = _evidence_record(plan, config, entry)
        if record:
            return dict(status=record["status"], status_reason="Original 800 × 600 map checks passed.",
                        evidence_references=copy.deepcopy(record["evidence"]),
                        evidence_record_sha256=EVIDENCE_SHA256, evidence_scope=record["scope"],
                        reviewed_candidate_sha256=record["candidate_sha256"])
        reason = "The saved checks do not match this build. Verify the launcher files."
    elif entry is None:
        reason = "This custom size has no verified gameplay or input results."
    elif plan.renderer == "completehd" and plan.resolution == "1920x1080":
        reason = "Physical input and extended play still need verification at 1920 × 1080."
    else:
        reason = "Gameplay and input checks are incomplete for this layout."
    return dict(status="experimental", status_reason=reason, evidence_references=None,
                evidence_record_sha256=None, evidence_scope=None, reviewed_candidate_sha256=None)


def load_options(manifest: dict[str, Any] | None = None, renderer: str = "classic") -> list[ResolutionOption]:
    manifest = manifest if manifest is not None else load_manifest()
    validate_manifest(manifest)
    result = []
    config = _profile(manifest, renderer)
    for key, entry in config["resolutions"].items():
        width, height = parse_resolution_key(key)
        status, evidence = "experimental", None
        if entry["status"] != "experimental":
            plan = resolve_plan(renderer=renderer, resolution=key, manifest=manifest)
            assessment = _status(plan, config, entry)
            status, evidence = assessment["status"], assessment["evidence_references"]
        result.append(ResolutionOption(key, width, height, status,
                                       tuple(entry["tiles"]) if entry.get("tiles") else None, evidence))
    return result


def default_key(manifest: dict[str, Any] | None = None, renderer: str = "classic") -> str:
    manifest = manifest if manifest is not None else load_manifest()
    validate_manifest(manifest)
    return _profile(manifest, renderer)["default"]


def stable_stage(manifest: dict[str, Any] | None = None) -> str:
    manifest = manifest if manifest is not None else load_manifest()
    validate_manifest(manifest)
    return manifest["stable_stage"]


def custom_bounds(manifest: dict[str, Any] | None = None) -> tuple[tuple[int, int], tuple[int, int]]:
    manifest = manifest if manifest is not None else load_manifest()
    return _bounds(manifest)


def validate_custom_resolution(width: int, height: int, manifest: dict[str, Any] | None = None) -> list[str]:
    manifest = manifest if manifest is not None else load_manifest()
    validate_manifest(manifest)
    if not manifest["custom_allowed"]:
        return ["Custom resolutions are disabled by the manifest."]
    if type(width) is not int or type(height) is not int:
        return ["Custom resolution dimensions must be integers, excluding booleans."]
    try:
        parse_dimensions(f"{width}x{height}", _bounds(manifest))
    except DisplayPlanError as exc:
        return [str(exc)]
    return []


def resolve_plan(*, renderer: str = "classic", resolution: str = "800x600", stage: str | None = None,
                 scaling_mode: str = "integer", manifest: dict[str, Any] | None = None) -> DisplayPlan:
    manifest = manifest if manifest is not None else load_manifest()
    validate_manifest(manifest)
    config = _profile(manifest, renderer)
    parse_dimensions(resolution, _bounds(manifest))
    if resolution not in config["resolutions"] and not manifest["custom_allowed"]:
        raise DisplayPlanError("custom_disabled", "Custom resolutions are disabled for this renderer.")
    selected_stage = stage if stage is not None else config["stage"]
    successor = config.get("multires_recipe")
    if stage is None and successor and resolution in successor["resolutions"]:
        selected_stage = successor["stage"]
    elif stage is None and renderer == "framed" and is_custom_size(resolution):
        selected_stage = None  # The display planner selects the custom validation recipe.
    elif stage is None and renderer == "classic" and config.get("wide_menu_recipe"):
        if parse_dimensions(resolution, _bounds(manifest))[0] >= config["wide_menu_recipe"]["minimum_width"]:
            selected_stage = config["wide_menu_recipe"]["stage"]
    return resolve_display_plan(renderer=renderer, resolution=resolution, stage=selected_stage,
                                scaling_mode=scaling_mode, minimap_viewport=config["features"]["minimap_viewport"],
                                bounds=_bounds(manifest))


def resolution_info(resolution: str, *, renderer: str = "classic", stage: str | None = None,
                    scaling_mode: str = "integer", manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    manifest = manifest if manifest is not None else load_manifest()
    validate_manifest(manifest)
    config = _profile(manifest, renderer)
    result = {"renderer": renderer, "resolution": resolution, "status": "experimental",
              "recipe_eligible": False, "evidence_references": None, "runtime_evidence_verified": False}
    try:
        plan = resolve_plan(renderer=renderer, resolution=resolution, stage=stage, scaling_mode=scaling_mode, manifest=manifest)
    except DisplayPlanError as exc:
        result.update(error_code=exc.code, error=str(exc), status_reason=str(exc))
        return result
    entry = config["resolutions"].get(resolution)
    result.update(_status(plan, config, entry))
    result.update(recipe_eligible=True, display_plan=plan.to_dict())
    return result


# This is a launcher preference. The frozen Classic manifest still defines
# its own stable default and supplies the list of supported resolutions.
HD_DEFAULT = "1920x1080"


def hd_options(manifest: dict[str, Any]) -> list[ResolutionOption]:
    """List each named size once, including the native-widget 802x602 preset."""
    choices = {renderer: load_options(manifest, renderer) for renderer in manifest["profiles"]}
    return sorted((option for renderer, options in choices.items() for option in options
                   if hd_recipe(option.key)[0] == renderer), key=lambda option: (option.width, option.height))


def hd_recipe(resolution: str) -> tuple[str, str | None]:
    """Select one compatible build for a size. Never layer independent binary recipes."""
    if resolution == HD_DEFAULT:
        return "completehd", battle_stage("completehd", resolution)
    if resolution == "1280x720":
        return "framed", battle_stage("framed", resolution)
    if resolution in HD_MULTIRES_RESOLUTIONS:
        return "modalwidgets", latest_repair_stage("modalwidgets")
    if resolution == "802x602":
        return "modalwidgets", None
    if resolution == "800x600":
        return "classic", None
    return "framed", None  # The framed backend admits custom sizes.


def hd_resolution(saved: dict[str, Any], manifest: dict[str, Any] | None = None) -> str:
    """Older per-profile settings are independent of the unified launcher's size."""
    value = saved.get("hd_resolution")
    if not value:
        return HD_DEFAULT
    try:
        width, height = parse_resolution_key(value)
    except ManifestError:
        return HD_DEFAULT
    manifest = manifest if manifest is not None else load_manifest()
    # The compatibility list only contains Classic sizes. A named HD size
    # such as 802x602 belongs to the profile chosen by the launcher.
    entries = manifest["resolutions"]
    if manifest.get("schema") == 2:
        renderer, _ = hd_recipe(value)
        entries = manifest["profiles"].get(renderer, {}).get("resolutions", {})
    if value not in entries and validate_custom_resolution(width, height, manifest):
        return HD_DEFAULT
    return value


def patcher_supports_resolutions(patcher: Any) -> bool:
    return callable(getattr(patcher, "parse_resolution", None)) and callable(getattr(patcher, "select_patches_for", None))
