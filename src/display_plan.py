from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import importlib
import json
import re
from typing import Any, Mapping


PLAN_SCHEMA = 1
RECIPE_REVISION = {"classic": "classic-frozen-800-v1", "framed": "four-border-partial-initial-v1",
                   "completehd": "complete_hd_v1", "modalwidgets": "owned_modal_widget_bounds_v1"}
HD_MULTIRES_REVISION = "hd_multires_v1"
HD_REPAIR_REVISION = "hd_multires_repairs_v1"
MINIMAP_BOUNDS_REVISION = "hd_multires_minimap_bounds_v1"
MODAL_WIDGETS_REPAIR_REVISION = "hd_multires_modal_widgets_repairs_v2"
BATTLE_INPUT_REVISION = "expanded_battle_edge_native_input_v1"
BATTLE_FRAMED_REVISION = "expanded_battle_framed_map_v1"
BATTLE_FRAMED_1080_REVISION = "expanded_battle_framed_1080_v1"
BATTLE_COMPLETE_1080_REVISION = "complete_hd_tactical_native_present_1080_v2"
BATTLE_COMPLETE_FACILITIES_REVISION = "complete_hd_facilities_list_tactical_1080_v1"
BATTLE_COMPLETE_MOUSE_REVISION = "complete_hd_tactical_present_bounds_mouse_1080_v1"
BATTLE_COMPLETE_PANEL_REVISION = "complete_hd_tactical_castle_panel_1080_v1"
BATTLE_COMPLETE_LOAD_ROWS_REVISION = "complete_hd_tactical_natural_castle_load_rows_1080_v1"
BATTLE_COMPLETE_SAVE_RETURN_REVISION = "complete_hd_tactical_save_return_1080_v1"
BATTLE_COMPLETE_CENTER_REVISION = "complete_hd_tactical_centered_1080_v1"
BATTLE_COMPLETE_ARMY_REVISION = "complete_hd_tactical_army_1080_v1"
BATTLE_COMPLETE_POLISH_REVISION = "complete_hd_tactical_polish_1080_v1"
BATTLE_COMPLETE_CURSOR_REVISION = "complete_hd_tactical_cursor_1080_v1"
BATTLE_COMPLETE_AI_PRESENT_REVISION = "complete_hd_tactical_ai_present_1080_v1"
BATTLE_COMPLETE_TURN_REVISION = "complete_hd_tactical_turn_1080_v1"
BATTLE_COMPLETE_SLOT_CURSOR_REVISION = "complete_hd_tactical_slot_cursor_1080_v1"
BATTLE_COMPLETE_CAMERA_REVISION = "complete_hd_tactical_camera_1080_v1"
BATTLE_COMPLETE_MAP_POINTER_REVISION = "complete_hd_tactical_map_pointer_1080_v1"
BATTLE_COMPLETE_SOUTH_REVISION = "complete_hd_tactical_south_frame_1080_v1"
BATTLE_COMPLETE_FOCUS_REVISION = "complete_hd_tactical_map_focus_1080_v1"
BATTLE_COMPLETE_LIGHTNING_REVISION = "complete_hd_tactical_lightning_1080_v1"
BATTLE_COMPLETE_PAGES_REVISION = "complete_hd_tactical_pages_1080_v1"
BATTLE_COMPLETE_CASTLE_BUILD_REVISION = "complete_hd_tactical_castle_build_1080_v1"
BATTLE_COMPLETE_UNIT_TABLE_REVISION = "complete_hd_tactical_unit_table_1080_v1"
BATTLE_COMPLETE_WINDOW_REVISION = "complete_hd_tactical_window_1080_v1"
BATTLE_COMPLETE_CHOICE_REVISION = "complete_hd_tactical_choice_1080_v1"
BATTLE_COMPLETE_WASD_REVISION = "complete_hd_tactical_wasd_1080_v1"
BATTLE_COMPLETE_NOTICES_REVISION = "complete_hd_main_menu_1080_v1"
RETAIL_MENU_REVISION = "complete_hd_retail_menu_1080_v1"
BATTLE_COMPLETE_SHORTCUTS_REVISION = "complete_hd_map_hotkeys_1080_v1"
RETAIL_SHORTCUTS_REVISION = "complete_hd_retail_hotkeys_1080_v1"
AUTOSCOUT_REVISION = "complete_hd_autoscout_1080_v4"
BATTLE_COMPLETE_TABS_REVISION = "complete_hd_map_tabs_1080_v1"
RETAIL_TABS_REVISION = "complete_hd_retail_tabs_1080_v1"
MAP_TABS_REVISIONS = (BATTLE_COMPLETE_TABS_REVISION, RETAIL_TABS_REVISION, AUTOSCOUT_REVISION)
MAP_SHORTCUTS_REVISIONS = (BATTLE_COMPLETE_SHORTCUTS_REVISION, RETAIL_SHORTCUTS_REVISION,
                           *MAP_TABS_REVISIONS)
BATTLE_COMPLETE_SOLO_REVISION = "complete_hd_tactical_solo_1080_v1"
BATTLE_COMPLETE_CAMPAIGN_REVISION = "complete_hd_campaign_label_1080_v1"
BATTLE_COMPLETE_END_TURN_REVISION = "complete_hd_tactical_end_turn_1080_v1"
BATTLE_COMPLETE_WASD_REVISIONS = (
    BATTLE_COMPLETE_WASD_REVISION, BATTLE_COMPLETE_SOLO_REVISION, BATTLE_COMPLETE_CAMPAIGN_REVISION,
    BATTLE_COMPLETE_END_TURN_REVISION, BATTLE_COMPLETE_NOTICES_REVISION, BATTLE_COMPLETE_SHORTCUTS_REVISION,
    BATTLE_COMPLETE_TABS_REVISION, AUTOSCOUT_REVISION,
)
BATTLE_COMPLETE_MAP_MENU_REVISION = "complete_hd_tactical_map_menu_1080_v1"
BATTLE_COMPLETE_KEEP_RETURN_REVISION = "complete_hd_tactical_keep_return_1080_v1"
BATTLE_COMPLETE_CASTLE_CLICK_REVISION = "complete_hd_tactical_castle_click_1080_v1"
BATTLE_COMPLETE_TRIM_REVISION = "complete_hd_tactical_trim_1080_v1"
BATTLE_COMPLETE_BACKDROP_REVISION = "complete_hd_tactical_backdrop_1080_v1"
BATTLE_COMPLETE_CONTROLS_REVISION = "complete_hd_tactical_controls_1080_v1"
BATTLE_COMPLETE_ENTRY_FOOTER_REVISION = "complete_hd_tactical_entry_footer_1080_v1"
PREVIOUS_RETAIL_FIXES_REVISION = "complete_hd_retail_fixes_1080_v4"
RETAIL_FIXES_REVISION = "complete_hd_retail_fixes_1080_v5"
RETAIL_FIXES_REVISIONS = (PREVIOUS_RETAIL_FIXES_REVISION, RETAIL_FIXES_REVISION, RETAIL_MENU_REVISION,
                          RETAIL_SHORTCUTS_REVISION, RETAIL_TABS_REVISION)
BATTLE_COMPLETE_WALK_BATCH_REVISION = "complete_hd_tactical_walk_batch_1080_v1"
BATTLE_COMPLETE_BRIEFING_FOOTER_REVISION = "complete_hd_tactical_briefing_footer_1080_v1"
BATTLE_COMPLETE_MENU_BACKING_REVISION = "complete_hd_tactical_menu_backing_1080_v1"
BATTLE_COMPLETE_MAP_CAPTION_REVISION = "complete_hd_tactical_map_caption_1080_v1"
BATTLE_COMPLETE_MAP_BATCH_REVISION = "complete_hd_tactical_map_batch_1080_v1"
BATTLE_COMPLETE_LEAD_INFO_REVISION = "complete_hd_tactical_lead_info_1080_v2"
BATTLE_COMPLETE_GROUP_PREVIEW_REVISION = "complete_hd_tactical_group_preview_1080_v1"
_BOUNDED_TACTICAL = "-castle-primary-peasants-list-presentbounds-tactical-nativepresent-mousepoll"
_NATURAL_CASTLE = _BOUNDED_TACTICAL + "-castlepanel-castleentry-naturalexit-loadrows"
_ENTRY_FOOTER_SUFFIX = (_NATURAL_CASTLE + "-castleoverlays-savereturn-centered-army-polish-cursor-aipresent-turn-slotcursor-camera-pointer-south-mapfocus-grouppreview-leadinfo-mapbatch-mapcaption-menubacking-briefingfooter-walkbatch-entryfooter-validation")
_CONTROLS_SUFFIX = _ENTRY_FOOTER_SUFFIX.removesuffix("-validation") + "-relative-return-validation"
PREVIOUS_COMPLETE_BATTLE_SUFFIXES = {
    BATTLE_COMPLETE_SHORTCUTS_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-hotkeys-validation",
    RETAIL_SHORTCUTS_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-fix5-kb-validation",
    BATTLE_COMPLETE_NOTICES_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-start-validation",
    RETAIL_MENU_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-fix5-ui-validation",
    PREVIOUS_RETAIL_FIXES_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-box-fix4-validation",
    RETAIL_FIXES_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-box-fix5-validation",
    BATTLE_COMPLETE_END_TURN_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-endturn-validation",
    BATTLE_COMPLETE_CAMPAIGN_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-campaign-validation",
    BATTLE_COMPLETE_SOLO_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-solo-validation",
    BATTLE_COMPLETE_WASD_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-wasd-validation",
    BATTLE_COMPLETE_CHOICE_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-choice-validation",
    BATTLE_COMPLETE_WINDOW_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-box-validation",
    BATTLE_COMPLETE_MAP_MENU_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-menu-validation",
    BATTLE_COMPLETE_LIGHTNING_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-bolt-validation",
    BATTLE_COMPLETE_PAGES_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-page-validation",
    BATTLE_COMPLETE_CASTLE_BUILD_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-wall-validation",
    BATTLE_COMPLETE_UNIT_TABLE_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-unit-validation",
    BATTLE_COMPLETE_KEEP_RETURN_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-keep-validation",
    BATTLE_COMPLETE_CASTLE_CLICK_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-trim-tap-validation",
    BATTLE_COMPLETE_TRIM_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-trim-validation",
    BATTLE_COMPLETE_BACKDROP_REVISION: _CONTROLS_SUFFIX.removesuffix("-validation") + "-haze-validation",
    BATTLE_COMPLETE_CONTROLS_REVISION: _CONTROLS_SUFFIX,
    BATTLE_COMPLETE_ENTRY_FOOTER_REVISION: _ENTRY_FOOTER_SUFFIX,
    BATTLE_COMPLETE_WALK_BATCH_REVISION: _NATURAL_CASTLE + "-castleoverlays-savereturn-centered-army-polish-cursor-aipresent-turn-slotcursor-camera-pointer-south-mapfocus-grouppreview-leadinfo-mapbatch-mapcaption-menubacking-briefingfooter-walkbatch-validation",
    BATTLE_COMPLETE_BRIEFING_FOOTER_REVISION: _NATURAL_CASTLE + "-castleoverlays-savereturn-centered-army-polish-cursor-aipresent-turn-slotcursor-camera-pointer-south-mapfocus-grouppreview-leadinfo-mapbatch-mapcaption-menubacking-briefingfooter-validation",
    BATTLE_COMPLETE_MENU_BACKING_REVISION: _NATURAL_CASTLE + "-castleoverlays-savereturn-centered-army-polish-cursor-aipresent-turn-slotcursor-camera-pointer-south-mapfocus-grouppreview-leadinfo-mapbatch-mapcaption-menubacking-validation",
    BATTLE_COMPLETE_MAP_CAPTION_REVISION: _NATURAL_CASTLE + "-castleoverlays-savereturn-centered-army-polish-cursor-aipresent-turn-slotcursor-camera-pointer-south-mapfocus-grouppreview-leadinfo-mapbatch-mapcaption-validation",
    BATTLE_COMPLETE_MAP_BATCH_REVISION: _NATURAL_CASTLE + "-castleoverlays-savereturn-centered-army-polish-cursor-aipresent-turn-slotcursor-camera-pointer-south-mapfocus-grouppreview-leadinfo-mapbatch-validation",
    BATTLE_COMPLETE_LEAD_INFO_REVISION: _NATURAL_CASTLE + "-castleoverlays-savereturn-centered-army-polish-cursor-aipresent-turn-slotcursor-camera-pointer-south-mapfocus-grouppreview-leadinfo-validation",
    BATTLE_COMPLETE_GROUP_PREVIEW_REVISION: _NATURAL_CASTLE + "-castleoverlays-savereturn-centered-army-polish-cursor-aipresent-turn-slotcursor-camera-pointer-south-mapfocus-grouppreview-validation",
    BATTLE_COMPLETE_FOCUS_REVISION: _NATURAL_CASTLE + "-castleoverlays-savereturn-centered-army-polish-cursor-aipresent-turn-slotcursor-camera-pointer-south-mapfocus-validation",
    BATTLE_COMPLETE_SOUTH_REVISION: _NATURAL_CASTLE + "-castleoverlays-savereturn-centered-army-polish-cursor-aipresent-turn-slotcursor-camera-pointer-south-validation",
    BATTLE_COMPLETE_MAP_POINTER_REVISION: _NATURAL_CASTLE + "-castleoverlays-savereturn-centered-army-polish-cursor-aipresent-turn-slotcursor-camera-pointer-validation",
    BATTLE_COMPLETE_CAMERA_REVISION: _NATURAL_CASTLE + "-castleoverlays-savereturn-centered-army-polish-cursor-aipresent-turn-slotcursor-camera-validation",
    BATTLE_COMPLETE_SLOT_CURSOR_REVISION: _NATURAL_CASTLE + "-castleoverlays-savereturn-centered-army-polish-cursor-aipresent-turn-slotcursor-validation",
    BATTLE_COMPLETE_TURN_REVISION: _NATURAL_CASTLE + "-castleoverlays-savereturn-centered-army-polish-cursor-aipresent-turn-validation",
    BATTLE_COMPLETE_AI_PRESENT_REVISION: _NATURAL_CASTLE + "-castleoverlays-savereturn-centered-army-polish-cursor-aipresent-validation",
    BATTLE_COMPLETE_CURSOR_REVISION: _NATURAL_CASTLE + "-castleoverlays-savereturn-centered-army-polish-cursor-validation",
    BATTLE_COMPLETE_POLISH_REVISION: _NATURAL_CASTLE + "-castleoverlays-savereturn-centered-army-polish-validation",
    BATTLE_COMPLETE_ARMY_REVISION: _NATURAL_CASTLE + "-castleoverlays-savereturn-centered-army-validation",
    BATTLE_COMPLETE_1080_REVISION: "-tactical-1080-nativepresent-validation",
    BATTLE_COMPLETE_FACILITIES_REVISION: "-castle-primary-peasants-list-tactical-nativepresent-validation",
    BATTLE_COMPLETE_MOUSE_REVISION: _BOUNDED_TACTICAL + "-validation",
    BATTLE_COMPLETE_PANEL_REVISION: _BOUNDED_TACTICAL + "-castlepanel-validation",
    BATTLE_COMPLETE_LOAD_ROWS_REVISION: _NATURAL_CASTLE + "-validation",
    BATTLE_COMPLETE_SAVE_RETURN_REVISION: _NATURAL_CASTLE + "-castleoverlays-savereturn-validation",
    BATTLE_COMPLETE_CENTER_REVISION: _NATURAL_CASTLE + "-castleoverlays-savereturn-centered-validation",
}
# The suffix and revision identify the exact tactical constructor for each cell.
BATTLE_RECIPES = {
    ("classic", "1280x720"): ("-edgecontrols-nativeinput-validation", BATTLE_INPUT_REVISION),
    ("framed", "1280x720"): ("-edgecontrols-nativeinput-framedmap-validation", BATTLE_FRAMED_REVISION),
    ("framed", "1920x1080"): ("-edgecontrols-nativeinput-framedmap-1080-validation", BATTLE_FRAMED_1080_REVISION),
    ("completehd", "1920x1080"): (
        PREVIOUS_COMPLETE_BATTLE_SUFFIXES[BATTLE_COMPLETE_BACKDROP_REVISION].removesuffix("-validation")
        + "-tabs-validation", BATTLE_COMPLETE_TABS_REVISION),
}
HD_MULTIRES_RESOLUTIONS = ("1024x768", "1280x720", "1280x960", "1366x768",
                           "1920x1080", "2560x1440", "3440x1440", "3840x2160")
CASTLE_PRESETS = ("802x602", "1024x768", "1280x720", "1280x960", "1366x768", "2560x1440", "3440x1440", "3840x2160")
CASTLE_PRESET_REVISION = "modalwidgets_castle_canvas_haze_system_commands_groups_entry_edges_encounter_tactical_turn_wasd_campaign_e_v12"
SOLO_PRESET_REVISION = "modalwidgets_castle_canvas_haze_system_commands_groups_entry_edges_encounter_tactical_turn_wasd_campaign_e_solo_v13"
PAGES_PRESET_REVISION = SOLO_PRESET_REVISION.removesuffix("_v13") + "_pages_v14"
SHORTCUTS_PRESET_REVISION = PAGES_PRESET_REVISION.removesuffix("_v14") + "_keys_v15"
TABS_PRESET_REVISION = SHORTCUTS_PRESET_REVISION.removesuffix("_v15") + "_tabs_v16"
NOTICES_PRESET_REVISION = TABS_PRESET_REVISION.removesuffix("_v16") + "_notices_v17"
DEFAULT_BOUNDS = ((800, 600), (3840, 2160))
SHA256_RE = re.compile(r"[0-9a-f]{64}")
RESOLUTION_RE = re.compile(r"[1-9][0-9]{2,4}x[1-9][0-9]{2,4}")


class DisplayPlanError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def _require(condition: bool, code: str, message: str) -> None:
    if not condition:
        raise DisplayPlanError(code, message)


def _ints(*values: int) -> None:
    _require(all(type(value) is int for value in values), "invalid_type", "Pixel and tile values must be integers, excluding booleans.")


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")).hexdigest()


def _sha(value: str) -> str:
    _require(type(value) is str and SHA256_RE.fullmatch(value) is not None,
             "invalid_identity", "Expected a lowercase SHA-256 identity.")
    return value


def _source_hashes(sources: Mapping[str, str]) -> dict[str, str]:
    _require(isinstance(sources, Mapping) and bool(sources), "invalid_identity", "Source identities must not be empty.")
    result = {}
    for name, digest in sources.items():
        _require(type(name) is str and bool(name) and "\\" not in name and ":" not in name
                 and all(part not in ("", ".", "..") for part in name.split("/")),
                 "invalid_identity", "Source identities require canonical repository-relative paths.")
        result[name] = _sha(digest)
    return result


def parse_dimensions(resolution: str, bounds: tuple[tuple[int, int], tuple[int, int]] = DEFAULT_BOUNDS) -> tuple[int, int]:
    _require(type(resolution) is str and RESOLUTION_RE.fullmatch(resolution) is not None,
             "invalid_resolution", "Resolution must use canonical ASCII WxH spelling, such as 1280x720.")
    try:
        (minimum_w, minimum_h), (maximum_w, maximum_h) = bounds
    except (TypeError, ValueError) as exc:
        raise DisplayPlanError("invalid_bounds", "Expected two width/height pairs for resolution bounds.") from exc
    _ints(minimum_w, minimum_h, maximum_w, maximum_h)
    _require(0 < minimum_w <= maximum_w and 0 < minimum_h <= maximum_h,
             "invalid_bounds", "Resolution bounds are inverted or nonpositive.")
    width, height = map(int, resolution.split("x"))
    _require(minimum_w <= width <= maximum_w and minimum_h <= height <= maximum_h,
             "outside_policy", f"Resolution must be between {minimum_w}x{minimum_h} and {maximum_w}x{maximum_h}.")
    _require(width % 2 == 0 and height % 2 == 0, "odd_dimensions", "Both render dimensions must be even.")
    return width, height


def _rect_tuple(rect: Any) -> tuple[int, int, int, int]:
    return tuple(rect.as_tuple())


def is_custom_size(resolution: str) -> bool:
    """Leave every named HD recipe and its evidence identity intact."""
    return resolution not in ("800x600", "802x602", *HD_MULTIRES_RESOLUTIONS)


def multires_stage(renderer: str) -> str:
    _require(renderer in RECIPE_REVISION, "unknown_profile", "Unknown renderer profile.")
    patcher = importlib.import_module("patch_clash95_hd")
    return patcher.DEFAULT_STAGE + f"-{renderer}-hd-multires-validation"


def multires_repair_stage(renderer: str) -> str:
    return multires_stage(renderer).removesuffix("-validation") + "-repairs-validation"


def latest_repair_stage(renderer: str) -> str:
    if renderer == "modalwidgets":
        return multires_stage(renderer).removesuffix("-validation") + "-repairs-v2-validation"
    return multires_repair_stage(renderer).removesuffix("-validation") + "-minimap-bounds-validation"


def castle_preset_stage() -> str:
    return multires_stage("modalwidgets").removesuffix("-validation") + "-castle-canvas-haze-system-commands-groups-entry-edges-encounter-tactical-turn-wasd-campaign-e-validation"


def solo_preset_stage() -> str:
    return castle_preset_stage().removesuffix("-validation") + "-solo-validation"


def pages_preset_stage() -> str:
    return solo_preset_stage().removesuffix("-validation") + "-pages-validation"


def shortcuts_preset_stage() -> str:
    return pages_preset_stage().removesuffix("-validation") + "-keys-validation"


def tabs_preset_stage() -> str:
    return shortcuts_preset_stage().removesuffix("-validation") + "-tabs-validation"


def notices_preset_stage() -> str:
    return tabs_preset_stage().removesuffix("-validation") + "-notices-validation"


def framed_presets():
    return {castle_preset_stage(): ("framed_custom", CASTLE_PRESET_REVISION),
            solo_preset_stage(): ("framed_solo", SOLO_PRESET_REVISION),
            pages_preset_stage(): ("framed_pages", PAGES_PRESET_REVISION),
            shortcuts_preset_stage(): ("framed_shortcuts", SHORTCUTS_PRESET_REVISION),
            tabs_preset_stage(): ("framed_tabs", TABS_PRESET_REVISION),
            notices_preset_stage(): ("framed_notices", NOTICES_PRESET_REVISION)}


def multires_revision(renderer: str, stage: str | None) -> str:
    if renderer == "modalwidgets" and stage in (presets := framed_presets()):
        return presets[stage][1]
    if stage == latest_repair_stage(renderer):
        return MODAL_WIDGETS_REPAIR_REVISION if renderer == "modalwidgets" else MINIMAP_BOUNDS_REVISION
    if stage == multires_repair_stage(renderer):
        return HD_REPAIR_REVISION
    return HD_MULTIRES_REVISION


def battle_stage(renderer="classic", resolution="1280x720") -> str:
    recipe = BATTLE_RECIPES.get((renderer, resolution))
    _require(recipe is not None, "unsupported_stage", f"No expanded battle recipe for {renderer} at {resolution}.")
    if renderer == "completehd":
        return latest_repair_stage(renderer).removesuffix("-validation") + recipe[0]
    return importlib.import_module("patch_clash95_hd").BATTLE_HD_STAGE + recipe[0]


def autoscout_stage() -> str:
    backdrop = previous_complete_battle_stage(BATTLE_COMPLETE_BACKDROP_REVISION)
    return backdrop.removesuffix("-validation") + "-scout-validation"


def previous_retail_fixes_stage() -> str:
    return previous_complete_battle_stage(PREVIOUS_RETAIL_FIXES_REVISION)


def is_retail_fixes_stage(stage) -> bool:
    return battle_revision("completehd", "1920x1080", stage) in RETAIL_FIXES_REVISIONS


def retail_fixes_stage() -> str:
    fixes = previous_complete_battle_stage(RETAIL_SHORTCUTS_REVISION)
    return fixes.removesuffix("-fix5-kb-validation") + "-f5tabs-validation"


def previous_complete_battle_stage(revision=BATTLE_COMPLETE_1080_REVISION) -> str:
    return latest_repair_stage("completehd").removesuffix("-validation") + PREVIOUS_COMPLETE_BATTLE_SUFFIXES[revision]


def battle_revision(renderer, resolution, stage):
    recipe = BATTLE_RECIPES.get((renderer, resolution))
    if stage is None or recipe is None:
        return None
    if stage == battle_stage(renderer, resolution):
        return recipe[1]
    if renderer == "completehd" and resolution == "1920x1080":
        if stage == autoscout_stage():
            return AUTOSCOUT_REVISION
        if stage == retail_fixes_stage():
            return RETAIL_TABS_REVISION
        return next((revision for revision in PREVIOUS_COMPLETE_BATTLE_SUFFIXES
                     if stage == previous_complete_battle_stage(revision)), None)
    return None


def is_battle_selection(renderer, resolution, stage):
    return battle_revision(renderer, resolution, stage) is not None


def battle_resolution(renderer, stage):
    return next((size for profile, size in BATTLE_RECIPES if profile == renderer and is_battle_selection(profile, size, stage)), None)


def is_multires_selection(renderer: str, resolution: str, stage: str | None = None) -> bool:
    standard = renderer in RECIPE_REVISION and resolution in HD_MULTIRES_RESOLUTIONS
    if stage is None:
        return standard
    if renderer == "modalwidgets" and stage in framed_presets():
        return resolution in CASTLE_PRESETS
    return is_battle_selection(renderer, resolution, stage) or (
        standard and stage in (multires_stage(renderer), multires_repair_stage(renderer), latest_repair_stage(renderer)))


@dataclass(frozen=True)
class DisplayPlan:
    renderer: str
    resolution: str
    stage: str
    recipe_revision: str
    width: int
    height: int
    scaling_mode: str
    minimap_viewport: bool
    native_offset: tuple[int, int]
    terrain: tuple[int, int, int, int]
    full_tiles: tuple[int, int]
    coverage_tiles: tuple[int, int]
    partial_pixels: tuple[int, int]
    frame_bands: tuple[tuple[int, int, int, int], ...]
    action_cells: tuple[tuple[int, int, int, int], ...]
    minimap_right_anchor: int | None
    scalar_patch_count: int
    scalar_patch_sha256: str
    map_geometry_available: bool = True
    bounded_world_renderer: bool = False

    def to_dict(self) -> dict[str, Any]:
        state = asdict(self)
        if not self.bounded_world_renderer:
            state.pop("bounded_world_renderer")
        return json.loads(json.dumps({"schema": PLAN_SCHEMA, **state,
            "recipe_eligible": True, "candidate_built": False,
            "game_runtime_executed": False, "manual_input_proof": False, "promotion_ready": False,
            "map_policy": ("centered small maps with noninteractive faded margins" if self.centers_small_maps else
                           "bounded world cells and empty exterior" if self.bounded_world_renderer else
                           "native full loop requires world >= full_tiles; smaller worlds remain blocked"),
            "coverage_policy": ("clipped ceiling cells; native Classic UI" if self.renderer == "classic" and self.bounded_world_renderer
                else "clipped ceiling cells" if self.renderer != "classic" else "native full-tile grid; legacy strips unchanged")}))

    def build_identity(self, original_sha256: str, sources: Mapping[str, str]) -> str:
        state = asdict(self)
        state.pop("scaling_mode")
        if not self.bounded_world_renderer:
            state.pop("bounded_world_renderer")
        return _digest({"schema": PLAN_SCHEMA, "display": state,
                        "original_sha256": _sha(original_sha256), "source_sha256": _source_hashes(sources)})

    @property
    def centers_small_maps(self) -> bool:
        return self.bounded_world_renderer and (
            self.recipe_revision in (rev for _, rev in framed_presets().values())
            or self.renderer == "framed" and is_custom_size(self.resolution))

    def world_view(self, map_width: int, map_height: int, scroll_x: int = 0, scroll_y: int = 0) -> WorldPlan:
        _require(self.map_geometry_available, "unsupported_map_geometry", "The selected diagnostic stage does not establish an expanded map viewport.")
        _ints(map_width, map_height, scroll_x, scroll_y)
        _require(1 <= map_width <= 100 and 1 <= map_height <= 100,
                 "invalid_world", "The native world backing supports 1..100 tiles per dimension.")
        max_x, max_y = max(0, map_width - self.full_tiles[0]), max(0, map_height - self.full_tiles[1])
        clamped = min(max(scroll_x, 0), max_x), min(max(scroll_y, 0), max_y)
        return WorldPlan(self, (map_width, map_height), (scroll_x, scroll_y), clamped, (max_x, max_y))


def resolve_display_plan(*, renderer: str = "classic", resolution: str = "800x600", stage: str | None = None,
                         scaling_mode: str = "integer", minimap_viewport: bool | None = None,
                         bounds: tuple[tuple[int, int], tuple[int, int]] = DEFAULT_BOUNDS) -> DisplayPlan:
    _require(type(renderer) is str and renderer in RECIPE_REVISION, "unknown_profile", "Renderer must be classic, framed, completehd or modalwidgets.")
    width, height = parse_dimensions(resolution, bounds)
    _require(scaling_mode == "integer", "unsupported_presentation", "Only the verified integer wrapper scaling mode is supported.")
    _require(minimap_viewport is None or type(minimap_viewport) is bool,
             "invalid_feature", "minimap_viewport must be an explicit boolean.")
    minimap = renderer != "classic" if minimap_viewport is None else minimap_viewport
    _require(renderer != "classic" or not minimap, "invalid_feature", "Minimap viewport correction requires a framed renderer.")
    _require(renderer not in ("completehd", "modalwidgets") or minimap, "invalid_feature", "The complete-HD recipe requires minimap correction.")
    try:
        patcher = importlib.import_module("patch_clash95_hd")
        successor = is_multires_selection(renderer, resolution, stage)
        battle = is_battle_selection(renderer, resolution, stage)
        bounded_world = False
        if successor and (not battle or renderer != "classic"):
            component = importlib.import_module("src.patcher.hd_multires_candidate")
            _require(component.REVISION == HD_MULTIRES_REVISION and
                     tuple(component.RESOLUTIONS) == HD_MULTIRES_RESOLUTIONS and
                     component.stage(renderer) == multires_stage(renderer),
                     "unsupported_recipe", "HD multiresolution constructor identity differs.")
            capability = getattr(component, "bounded_small_world", None)
            bounded_world = callable(capability) and capability(renderer) is True
        selected_stage = patcher.DEFAULT_STAGE if stage is None else stage
        selected_revision = RECIPE_REVISION[renderer]
        scalar_stage = selected_stage
        profile = patcher.parse_resolution(resolution)
        if renderer in ("framed", "completehd", "modalwidgets"):
            required_stage = patcher.DEFAULT_STAGE + "-combinedui-partialtiles-initialpaint-framed-validation"
            if renderer == "framed" and is_custom_size(resolution) and stage != required_stage:
                _require(minimap, "invalid_feature", "The custom Framed recipe requires the corrected minimap.")
                base = required_stage.removesuffix("-validation")
                for name, _ in framed_presets().values():
                    custom = importlib.import_module("src.patcher." + name)
                    if stage == base + custom.SUFFIX:
                        break
                required_stage = base + custom.SUFFIX
                selected_revision = custom.REVISION
                bounded_world = True
            if renderer in ("completehd", "modalwidgets"):
                complete = importlib.import_module("src.patcher.complete_hd_candidate" if renderer == "completehd"
                                                  else "tools.build_framed_modal_widgets_candidate")
                required_stage = complete.STAGE
                _require(successor or resolution in (complete.RESOLUTIONS if renderer == "completehd" else complete.complete.RESOLUTIONS), "unsupported_resolution", "Complete-HD currently supports only its six fixture resolutions or selected HD successor presets.")
                _require(complete.REVISION == RECIPE_REVISION[renderer], "unsupported_recipe", "Complete-HD recipe revision differs from display planning.")
            _require(successor or stage in (None, required_stage), "unsupported_stage", "A framed renderer cannot use another recipe's stage.")
            selected_stage = required_stage
            recipe = importlib.import_module("src.patcher.framed_recipe")
            viewport = importlib.import_module("src.patcher.framed_viewport").FramedViewport(width, height)
            patches = recipe.select_patches_for(recipe.patcher.parse_resolution(resolution))
            terrain, full, coverage, partial = _rect_tuple(viewport.terrain), viewport.full_tiles, viewport.ceil_tiles, viewport.partial_pixels
            bands, cells = tuple(map(_rect_tuple, viewport.frame_bands)), tuple(map(_rect_tuple, viewport.action_cells))
            minimap_anchor = viewport.minimap_right_anchor
        else:
            if successor:
                selected_stage = patcher.DEFAULT_STAGE
                scalar_stage = patcher.BATTLE_HD_STAGE if battle else selected_stage
            menu_stage = patcher.DEFAULT_STAGE + "-menuwidgets-validation"
            if selected_stage == menu_stage:
                menu = importlib.import_module("src.patcher.classic_menu_candidate")
                _require(menu.STAGE == menu_stage and menu.REVISION == "classic_menu_widgets_v1"
                         and menu.supports(resolution), "unsupported_recipe", "Classic menu correction requires an affected supported resolution.")
                scalar_stage = patcher.DEFAULT_STAGE
                selected_revision = menu.REVISION
            _require(type(scalar_stage) is str and scalar_stage in patcher.STAGE_GROUPS,
                     "unsupported_stage", f"Unknown Classic patch stage: {selected_stage!r}")
            patches = patcher.select_patches_for(scalar_stage, profile)
            terrain = patcher.TILE_ORIGIN_X, patcher.TILE_ORIGIN_Y, profile.edge_x, profile.edge_y
            full = coverage = profile.tiles_x, profile.tiles_y
            partial = profile.partial_col_px, profile.partial_row_px
            bands, cells = (), ()
            minimap_anchor = width if "minimap-hd-right-anchor" in patcher.STAGE_GROUPS[scalar_stage] else None
            if bounded_world:
                terrain = (patcher.TILE_ORIGIN_X, patcher.TILE_ORIGIN_Y, width - 1, height - 1)
                coverage = ((width - patcher.TILE_ORIGIN_X + 63) // 64,
                            (height - patcher.TILE_ORIGIN_Y + 63) // 64)
        encoded = [{"group": p.group, "offset": p.offset, "old": p.old.hex(), "new": p.new.hex()} for p in patches]
        _require(bool(encoded), "unsupported_stage", "The selected recipe contains no patches.")
        if successor:
            selected_stage = stage or multires_stage(renderer)
            selected_revision = multires_revision(renderer, selected_stage)
            if battle:
                selected_revision = battle_revision(renderer, resolution, selected_stage)
        return DisplayPlan(renderer, resolution, selected_stage, selected_revision, width, height,
                           scaling_mode, minimap, (profile.off_x, profile.off_y), terrain, full, coverage, partial,
                           bands, cells, minimap_anchor, len(encoded), _digest(encoded),
                            renderer != "classic" or set(patcher.STAGE_GROUPS[patcher.DEFAULT_STAGE]) <= set(patcher.STAGE_GROUPS[scalar_stage]),
                            bounded_world)
    except DisplayPlanError:
        raise
    except ImportError as exc:
        raise DisplayPlanError("missing_recipe", f"Required renderer source is unavailable: {exc}") from exc
    except (OSError, ValueError) as exc:
        raise DisplayPlanError("recipe_rejected", f"The selected renderer recipe rejected {resolution}: {exc}") from exc


def deployment_identity(build_id: str, wrapper_sha256: str, config_sha256: str) -> str:
    return _digest({"schema": PLAN_SCHEMA, "build_id": _sha(build_id),
                    "wrapper_sha256": _sha(wrapper_sha256), "config_sha256": _sha(config_sha256)})


@dataclass(frozen=True)
class WorldCell:
    column: int
    row: int
    world_x: int
    world_y: int
    rect: tuple[int, int, int, int]
    in_world: bool


@dataclass(frozen=True)
class WorldPlan:
    display: DisplayPlan
    size: tuple[int, int]
    requested_scroll: tuple[int, int]
    scroll: tuple[int, int]
    max_scroll: tuple[int, int]

    @property
    def pixel_origin(self) -> tuple[int, int]:
        left, top, right, bottom = self.display.terrain
        if not self.display.centers_small_maps:
            return left, top
        return (left + max(0, (right + 1 - left) // 2 - 32 * self.size[0]),
                top + max(0, (bottom + 1 - top) // 2 - 32 * self.size[1]))

    @property
    def native_full_loop_safe(self) -> bool:
        return self.pixel_origin == self.display.terrain[:2] and all(
            self.scroll[i] + self.display.full_tiles[i] <= self.size[i] for i in (0, 1))

    def require_native_full_loop(self) -> None:
        if self.display.centers_small_maps:
            _require(self.native_full_loop_safe, "small_world_unsupported",
                     "The world tiles do not fill the viewport. Use the bounded renderer for centered maps.")
            return
        _require(self.native_full_loop_safe, "small_world_unsupported",
                 f"{self.display.renderer} {self.display.resolution} requires at least "
                 f"{self.display.full_tiles[0]}x{self.display.full_tiles[1]} world tiles for the current full renderer. "
                 "A bounded small-world renderer has not been installed.")

    def require_world_rendering(self) -> None:
        if not self.display.bounded_world_renderer:
            self.require_native_full_loop()

    def cells(self) -> tuple[WorldCell, ...]:
        left, top, right, bottom = self.display.terrain
        ox, oy = self.pixel_origin
        # A partial cell can occur on either side of a centered world. Negative
        # column/row numbers describe exterior space before its first tile.
        cols, rows = map(range, self.display.coverage_tiles)
        if ox != left:
            cols = range((left - ox) // 64, (right - ox) // 64 + 1)
        if oy != top:
            rows = range((top - oy) // 64, (bottom - oy) // 64 + 1)
        cells = []
        for row in rows:
            y, wy = oy + row * 64, self.scroll[1] + row
            for col in cols:
                x, wx = ox + col * 64, self.scroll[0] + col
                rect = max(x, left), max(y, top), min(x + 63, right), min(y + 63, bottom)
                cells.append(WorldCell(col, row, wx, wy, rect, 0 <= wx < self.size[0] and 0 <= wy < self.size[1]))
        return tuple(cells)

    def tile_at(self, x: int, y: int, *, excluded: tuple[tuple[int, int, int, int], ...] = ()) -> tuple[int, int] | None:
        _ints(x, y)
        left, top = self.pixel_origin
        right, bottom = self.display.terrain[2:]
        for rectangle in excluded:
            _validate_rect(rectangle)
        if not (left <= x <= right and top <= y <= bottom) or any(l <= x <= r and t <= y <= b for l, t, r, b in excluded):
            return None
        world_x, world_y = self.scroll[0] + (x - left) // 64, self.scroll[1] + (y - top) // 64
        return (world_x, world_y) if world_x < self.size[0] and world_y < self.size[1] else None

    def to_dict(self) -> dict[str, Any]:
        cells = self.cells()
        return {"map_size": list(self.size), "requested_scroll": list(self.requested_scroll), "scroll": list(self.scroll),
                "max_scroll": list(self.max_scroll), "scroll_was_clamped": self.requested_scroll != self.scroll,
                "native_full_loop_safe": self.native_full_loop_safe,
                **({"pixel_origin": list(self.pixel_origin)} if self.display.centers_small_maps else {}),
                "valid_cell_count": sum(cell.in_world for cell in cells),
                "outside_world_cell_count": sum(not cell.in_world for cell in cells),
                "bounded_renderer_installed": self.display.bounded_world_renderer}


def _validate_rect(rect: tuple[int, int, int, int]) -> None:
    _require(isinstance(rect, (tuple, list)) and len(rect) == 4, "invalid_rectangle", "Expected an inclusive L,T,R,B rectangle.")
    _ints(*rect)
    _require(rect[0] <= rect[2] and rect[1] <= rect[3], "invalid_rectangle", "Rectangle is empty or inverted.")


@dataclass(frozen=True)
class PresentationTransform:
    render_width: int
    render_height: int
    left: int
    top: int
    width: int
    height: int

    def __post_init__(self) -> None:
        _ints(self.render_width, self.render_height, self.left, self.top, self.width, self.height)
        _require(min(self.render_width, self.render_height, self.width, self.height) > 0,
                 "invalid_presentation", "Render and presentation dimensions must be positive.")

    @classmethod
    def integer_fit(cls, render_width: int, render_height: int, client_width: int, client_height: int,
                    left: int = 0, top: int = 0) -> PresentationTransform:
        _ints(render_width, render_height, client_width, client_height, left, top)
        _require(min(render_width, render_height, client_width, client_height) > 0,
                 "invalid_presentation", "Render and client dimensions must be positive.")
        scale = min(client_width // render_width, client_height // render_height)
        _require(scale >= 1, "presentation_too_small", "Integer scaling cannot fit the render surface inside this client area.")
        width, height = render_width * scale, render_height * scale
        return cls(render_width, render_height, left + (client_width - width) // 2,
                   top + (client_height - height) // 2, width, height)

    def render_point(self, x: int, y: int) -> tuple[int, int] | None:
        _ints(x, y)
        if not (self.left <= x < self.left + self.width and self.top <= y < self.top + self.height):
            return None
        return (x - self.left) * self.render_width // self.width, (y - self.top) * self.render_height // self.height

    def relative_sample(self, dx: int, dy: int, remainder: tuple[int, int] = (0, 0)) -> tuple[tuple[int, int], tuple[int, int]]:
        _require(isinstance(remainder, tuple) and len(remainder) == 2,
                 "invalid_remainder", "Relative input requires two integer remainder values.")
        _ints(dx, dy, *remainder)
        _require(abs(remainder[0]) < self.width and abs(remainder[1]) < self.height,
                 "invalid_remainder", "Remainders must belong to the current presentation geometry.")
        output, rest = [], []
        for delta, retained, numerator, denominator in ((dx, remainder[0], self.render_width, self.width),
                                                       (dy, remainder[1], self.render_height, self.height)):
            value = delta * numerator + retained
            whole = (abs(value) // denominator) * (-1 if value < 0 else 1)
            output.append(whole)
            rest.append(value - whole * denominator)
        return tuple(output), tuple(rest)


@dataclass(frozen=True)
class SurfaceLayout:
    width: int
    height: int
    pitch: int
    bytes_per_pixel: int = 1

    def __post_init__(self) -> None:
        _ints(self.width, self.height, self.pitch, self.bytes_per_pixel)
        _require(0 < self.width <= 32767 and 0 < self.height <= 32767 and self.bytes_per_pixel in (1, 2, 3, 4)
                 and abs(self.pitch) >= self.width * self.bytes_per_pixel,
                 "invalid_surface", "Surface dimensions, pixel format, or pitch are invalid.")
        _require(self.required_bytes <= 0x7FFFFFFF, "surface_overflow", "Surface addressing exceeds the bounded 32-bit range.")

    @property
    def required_bytes(self) -> int:
        return (self.height - 1) * abs(self.pitch) + self.width * self.bytes_per_pixel

    def row_offset(self, y: int) -> int:
        _ints(y)
        _require(0 <= y < self.height, "surface_bounds", "Scan line lies outside the surface.")
        return y * self.pitch if self.pitch > 0 else (self.height - 1 - y) * -self.pitch

    def byte_spans(self, rect: tuple[int, int, int, int], buffer_size: int) -> tuple[tuple[int, int], ...]:
        _validate_rect(rect)
        _ints(buffer_size)
        left, top, right, bottom = rect
        _require(buffer_size >= self.required_bytes and 0 <= left <= right < self.width and 0 <= top <= bottom < self.height,
                 "surface_bounds", "Rectangle or backing allocation is outside the surface.")
        return tuple((self.row_offset(y) + left * self.bytes_per_pixel, (right - left + 1) * self.bytes_per_pixel)
                     for y in range(top, bottom + 1))
