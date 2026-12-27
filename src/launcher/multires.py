"""Isolated launcher adapter for the versioned HD successor candidates."""
from __future__ import annotations

from dataclasses import replace
import importlib
from pathlib import Path
from types import SimpleNamespace
import sys

import core
from src.display_plan import (BATTLE_COMPLETE_1080_REVISION, BATTLE_COMPLETE_FACILITIES_REVISION,
    BATTLE_COMPLETE_MOUSE_REVISION, BATTLE_COMPLETE_PANEL_REVISION, BATTLE_COMPLETE_LOAD_ROWS_REVISION,
    BATTLE_COMPLETE_SAVE_RETURN_REVISION, BATTLE_COMPLETE_CENTER_REVISION, BATTLE_COMPLETE_ARMY_REVISION,
    BATTLE_COMPLETE_POLISH_REVISION,
    BATTLE_COMPLETE_CURSOR_REVISION,
    BATTLE_COMPLETE_AI_PRESENT_REVISION, BATTLE_COMPLETE_TURN_REVISION, BATTLE_COMPLETE_SLOT_CURSOR_REVISION,
    BATTLE_COMPLETE_CAMERA_REVISION, BATTLE_COMPLETE_MAP_POINTER_REVISION, BATTLE_COMPLETE_SOUTH_REVISION,
    BATTLE_COMPLETE_FOCUS_REVISION, BATTLE_COMPLETE_GROUP_PREVIEW_REVISION,
    BATTLE_COMPLETE_LEAD_INFO_REVISION, BATTLE_COMPLETE_MAP_BATCH_REVISION,
    BATTLE_COMPLETE_MAP_CAPTION_REVISION, BATTLE_COMPLETE_MENU_BACKING_REVISION,
    BATTLE_COMPLETE_BRIEFING_FOOTER_REVISION,
    BATTLE_COMPLETE_WALK_BATCH_REVISION,
    BATTLE_COMPLETE_ENTRY_FOOTER_REVISION,
    BATTLE_COMPLETE_CONTROLS_REVISION,
    BATTLE_COMPLETE_BACKDROP_REVISION,
    BATTLE_COMPLETE_TRIM_REVISION,
    BATTLE_COMPLETE_CASTLE_CLICK_REVISION,
    BATTLE_COMPLETE_KEEP_RETURN_REVISION,
    BATTLE_COMPLETE_MAP_MENU_REVISION,
    BATTLE_COMPLETE_LIGHTNING_REVISION,
    BATTLE_COMPLETE_PAGES_REVISION,
    BATTLE_COMPLETE_CASTLE_BUILD_REVISION,
    BATTLE_COMPLETE_UNIT_TABLE_REVISION,
    BATTLE_COMPLETE_WINDOW_REVISION,
    BATTLE_FRAMED_1080_REVISION, BATTLE_FRAMED_REVISION,
    BATTLE_INPUT_REVISION, HD_MULTIRES_RESOLUTIONS, RECIPE_REVISION, battle_resolution, battle_revision,
    CASTLE_PRESETS, CASTLE_PRESET_REVISION, castle_preset_stage,
    is_multires_selection, latest_repair_stage, multires_repair_stage, multires_revision, multires_stage)

# Raw candidate JSON from a full GOG build of each 1080p revision.
# Keep the old 1080p directory intact when the source hashes or records change.
# The path distinguishes bundles. Replay authenticates the full digest.
ENTRY_FOOTER_METADATA_SHA256 = "bb20c0bee5de8682a5aa83adfeb2aabbe1a5a18a46d594d35b65ce88fc53aa03"
CONTROLS_METADATA_SHA256 = "b08ffa71116a4d9d0a6d0d907727c502f87214a1e3a29e7d52ae9133be07c7a1"
BACKDROP_METADATA_SHA256 = "2eaa8310cedcf2b714589410ba7fd91263c420534c831aaf5e31389a4f6093da"
TRIM_METADATA_SHA256 = "ef3272954027bf67dba37ee893672273c298472d11a08b788ace36fee46c25f8"
CASTLE_CLICK_METADATA_SHA256 = "3e3e6ff0d4daf7596ed0be6226642a3ede5c2089e7a3917c9bb63debaa660e94"
KEEP_RETURN_METADATA_SHA256 = "44f7eb6f376710c75365fdb4374f2435e0ab74cc4ab79688b54b00f76bf7cfbd"
MAP_MENU_METADATA_SHA256 = "965d64f53e1efff9832d00c04c48cac4d8e81d445aa7e49c8c79f018e14e9005"
LIGHTNING_METADATA_SHA256 = "bbb3600a1a42e81d6b4c64c509cc6aee2e41209c90f31e2f0e60c8088cd3dd77"
PAGES_METADATA_SHA256 = "9a8edd2c8d72dcf2f3bfc2e67c0d42899d21e1c7720c1ef3bb3edc558eb857d6"
CASTLE_BUILD_METADATA_SHA256 = "ff9820e08cf5638cf98d187e87a0730967468ca233bf920e9fbb8d84d3a7a8a0"
UNIT_TABLE_METADATA_SHA256 = "8fc1c8f82c5fbd4c5902650c3524ba7393c0a05ce46b466d9817cf00dbfe8ba3"
WINDOW_METADATA_SHA256 = "b538c257a56bed23d5d27c5317579daaae331a31308c67ff70f39f723ada0df1"
# Bound reads by the actual serialized length for each pinned digest.
# Four historical records exceed 16 MiB. Keep smaller recipes bounded too.
REPLAY_1080_METADATA_BYTES = {
    BATTLE_COMPLETE_ENTRY_FOOTER_REVISION: 16_143_207,
    BATTLE_COMPLETE_CONTROLS_REVISION: 16_154_191,
    BATTLE_COMPLETE_BACKDROP_REVISION: 16_181_469,
    BATTLE_COMPLETE_TRIM_REVISION: 16_048_264,
    BATTLE_COMPLETE_CASTLE_CLICK_REVISION: 16_533_125,
    BATTLE_COMPLETE_KEEP_RETURN_REVISION: 16_389_168,
    BATTLE_COMPLETE_MAP_MENU_REVISION: 18_610_082,
    BATTLE_COMPLETE_LIGHTNING_REVISION: 16_932_339,
    BATTLE_COMPLETE_PAGES_REVISION: 16_974_898,
    BATTLE_COMPLETE_CASTLE_BUILD_REVISION: 16_913_124,
    BATTLE_COMPLETE_UNIT_TABLE_REVISION: 16_714_764,
    BATTLE_COMPLETE_WINDOW_REVISION: 16_232_948,
}
REPLAY_1080_MODULES = {
    BATTLE_COMPLETE_ENTRY_FOOTER_REVISION: "battle_hd_complete_entry_footer",
    BATTLE_COMPLETE_CONTROLS_REVISION: "battle_hd_complete_controls",
    BATTLE_COMPLETE_BACKDROP_REVISION: "battle_hd_complete_backdrop",
    BATTLE_COMPLETE_TRIM_REVISION: "battle_hd_complete_trim",
    BATTLE_COMPLETE_CASTLE_CLICK_REVISION: "battle_hd_complete_castle_click",
    BATTLE_COMPLETE_KEEP_RETURN_REVISION: "battle_hd_complete_keep_return",
    BATTLE_COMPLETE_MAP_MENU_REVISION: "battle_hd_complete_map_menu",
    BATTLE_COMPLETE_LIGHTNING_REVISION: "battle_hd_complete_lightning",
    BATTLE_COMPLETE_PAGES_REVISION: "battle_hd_complete_pages",
    BATTLE_COMPLETE_CASTLE_BUILD_REVISION: "battle_hd_complete_castle_build",
    BATTLE_COMPLETE_UNIT_TABLE_REVISION: "battle_hd_complete_unit_table",
    BATTLE_COMPLETE_WINDOW_REVISION: "battle_hd_complete_window",
}
REPLAY_1080_HASHES = {
    BATTLE_COMPLETE_ENTRY_FOOTER_REVISION: ENTRY_FOOTER_METADATA_SHA256,
    BATTLE_COMPLETE_CONTROLS_REVISION: CONTROLS_METADATA_SHA256,
    BATTLE_COMPLETE_BACKDROP_REVISION: BACKDROP_METADATA_SHA256,
    BATTLE_COMPLETE_TRIM_REVISION: TRIM_METADATA_SHA256,
    BATTLE_COMPLETE_CASTLE_CLICK_REVISION: CASTLE_CLICK_METADATA_SHA256,
    BATTLE_COMPLETE_KEEP_RETURN_REVISION: KEEP_RETURN_METADATA_SHA256,
    BATTLE_COMPLETE_MAP_MENU_REVISION: MAP_MENU_METADATA_SHA256,
    BATTLE_COMPLETE_LIGHTNING_REVISION: LIGHTNING_METADATA_SHA256,
    BATTLE_COMPLETE_PAGES_REVISION: PAGES_METADATA_SHA256,
    BATTLE_COMPLETE_CASTLE_BUILD_REVISION: CASTLE_BUILD_METADATA_SHA256,
    BATTLE_COMPLETE_UNIT_TABLE_REVISION: UNIT_TABLE_METADATA_SHA256,
    BATTLE_COMPLETE_WINDOW_REVISION: WINDOW_METADATA_SHA256,
}

WARNING = ("HD multiresolution candidates are experimental. Source preparation does not "
           "establish rendering, controls, save/load, endurance or release acceptance.")


def selected(profile, resolution, stage=None, manifest=None):
    if not is_multires_selection(profile, resolution, stage):
        return False
    manifest = manifest if manifest is not None else core.presets.load_manifest()
    return bool(manifest.get("profiles", {}).get(profile, {}).get("multires_recipe"))


def is_plan(plan):
    return plan.stage is not None and is_multires_selection(plan.renderer, plan.resolution, plan.stage)


def profile_layout(profile, stage=None):
    if profile not in RECIPE_REVISION:
        raise core.LauncherError("Unknown HD multiresolution profile.")
    size = battle_resolution(profile, stage)
    if size:
        revision = battle_revision(profile, size, stage)
        description = f"Experimental {size} tactical battle with native units and edge controls."
        if revision == BATTLE_COMPLETE_1080_REVISION:
            description += " The school can retain map pixels around its panel."
        if revision == BATTLE_COMPLETE_FACILITIES_REVISION:
            description += " The return from Peasants to the adventure map is still under test."
        if revision == BATTLE_COMPLETE_MOUSE_REVISION:
            description += " Four command buttons can disappear after leaving the castle."
        if revision == BATTLE_COMPLETE_PANEL_REVISION:
            description += " The startup Load rows and castle return may display incorrectly."
        if revision == BATTLE_COMPLETE_LOAD_ROWS_REVISION:
            description += " Castle Back uses its old coordinates and saving can interrupt the map frame."
        if revision == BATTLE_COMPLETE_SAVE_RETURN_REVISION:
            description += " In-game dialogs and the tactical field use their earlier positions."
        if revision == BATTLE_COMPLETE_ARMY_REVISION:
            description += " Some castle controls and Options still use their earlier positions."
        if revision == BATTLE_COMPLETE_POLISH_REVISION:
            description += " A cursor fragment can remain after closing Options."
        if revision == BATTLE_COMPLETE_BRIEFING_FOOTER_REVISION:
            description += " Movement can be slow on software displays."
        if revision == BATTLE_COMPLETE_MENU_BACKING_REVISION:
            description += " The first mission can open with a black gap in the caption."
        if revision == BATTLE_COMPLETE_MAP_CAPTION_REVISION:
            description += " Closing a map menu can duplicate terrain in unexplored areas."
        if revision == BATTLE_COMPLETE_MAP_BATCH_REVISION:
            description += " A minimap move can leave the terrain caption stale."
        if revision == BATTLE_COMPLETE_LEAD_INFO_REVISION:
            description += " Short minimap presses can be missed during map animation."
        if revision == BATTLE_COMPLETE_GROUP_PREVIEW_REVISION:
            description += " Battle roster portraits do not show unit names on right-click."
        if revision == BATTLE_COMPLETE_FOCUS_REVISION:
            description += " Temporary group portraits can disappear while right-clicking an army."
        if revision == BATTLE_COMPLETE_SOUTH_REVISION:
            description += " Minimap clicks and map details use the upper-left corner."
        if revision == BATTLE_COMPLETE_MAP_POINTER_REVISION:
            description += " A black strip can appear below the last map row."
        if revision == BATTLE_COMPLETE_CAMERA_REVISION:
            description += " After you select an army, the pointer can jump to the old window edge."
        if revision == BATTLE_COMPLETE_SLOT_CURSOR_REVISION:
            description += " The saved camera can place your army near the upper-left corner."
        if revision == BATTLE_COMPLETE_TURN_REVISION:
            description += " A slot menu fragment can remain after Save or Cancel."
        if revision == BATTLE_COMPLETE_AI_PRESENT_REVISION:
            description += " The player turn picture can repeat across the top of the map."
        if revision == BATTLE_COMPLETE_CURSOR_REVISION:
            description += " Some AI turns can take several minutes while animating the map."
        if revision == BATTLE_COMPLETE_CENTER_REVISION:
            description += " The footer text can lose its background and the army meter can appear on the map."
        if revision == BATTLE_COMPLETE_ENTRY_FOOTER_REVISION:
            description += " Older mouse handling can lose input or read outside a castle picture."
        if revision == BATTLE_COMPLETE_CONTROLS_REVISION:
            description += " The last map row can stay black after you leave a castle."
        if revision in (BATTLE_COMPLETE_BACKDROP_REVISION, BATTLE_COMPLETE_TRIM_REVISION):
            description += " Clicking a castle can draw garbage over the map."
        if revision == BATTLE_COMPLETE_CASTLE_CLICK_REVISION:
            description += " Leaving a Keep can damage the map frame and hide action buttons."
        if revision == BATTLE_COMPLETE_KEEP_RETURN_REVISION:
            description += (" The buttons of the build menu are invisible. The map menu can damage the frame,"
                            " and some small windows and films open at the upper left.")
        if revision == BATTLE_COMPLETE_MAP_MENU_REVISION:
            description += " The lightning of an angry god strikes beside the battlefield."
        if revision == BATTLE_COMPLETE_LIGHTNING_REVISION:
            description += " The main menu after a game and the title of the next mission are garbled."
        if revision == BATTLE_COMPLETE_PAGES_REVISION:
            description += (" Pointing at the walls line of a castle's menu can end the game,"
                            " and a new building first appears at the upper left.")
        if revision == BATTLE_COMPLETE_CASTLE_BUILD_REVISION:
            description += " The barracks offer units that do not exist, and scrolling down to them ends the game."
        if revision == BATTLE_COMPLETE_UNIT_TABLE_REVISION:
            description += " The battle commands sit at the edge of the screen."
        if revision == BATTLE_COMPLETE_WINDOW_REVISION:
            description = (f"Experimental {size} tactical battle with native units. "
                           "Battles open in a centered frame with commands beside the field.")
        directory = Path("battle") / revision
        if revision in REPLAY_1080_HASHES:
            directory /= "bundle-" + REPLAY_1080_HASHES[revision][:16]
        return str(directory), stage, description
    revision = multires_revision(profile, stage)
    return str(Path("multires") / revision / profile), stage or multires_stage(profile), WARNING


def require_packaged_sources():
    if getattr(sys, "frozen", False):
        verify = getattr(core.bootstrap, "require_bundled_sources", None)
        if not callable(verify):
            raise core.LauncherError("Verified bundled HD sources are unavailable.")
        try:
            verify()
        except (AttributeError, ImportError, OSError, ValueError) as error:
            raise core.LauncherError(str(error)) from error


def _builder(profile, stage=None):
    if profile not in RECIPE_REVISION:
        raise core.LauncherError("Unknown HD multiresolution profile.")
    require_packaged_sources()
    size = battle_resolution(profile, stage)
    if size:
        expected = battle_revision(profile, size, stage)
        module = {BATTLE_INPUT_REVISION: "battle_hd_edge_input", BATTLE_FRAMED_REVISION: "battle_hd_framed",
                  BATTLE_FRAMED_1080_REVISION: "battle_hd_1080",
                  BATTLE_COMPLETE_1080_REVISION: "battle_hd_complete_v2",
                  BATTLE_COMPLETE_FACILITIES_REVISION: "battle_hd_complete_facilities_list",
                  BATTLE_COMPLETE_MOUSE_REVISION: "battle_hd_complete_mouse",
                  BATTLE_COMPLETE_PANEL_REVISION: "battle_hd_complete_castle_panel",
                  BATTLE_COMPLETE_LOAD_ROWS_REVISION: "battle_hd_complete_castle_load_rows",
                  BATTLE_COMPLETE_SAVE_RETURN_REVISION: "battle_hd_complete_save_return",
                  BATTLE_COMPLETE_CENTER_REVISION: "battle_hd_complete_center",
                  BATTLE_COMPLETE_ARMY_REVISION: "battle_hd_complete_army",
                  BATTLE_COMPLETE_POLISH_REVISION: "battle_hd_complete_polish",
                  BATTLE_COMPLETE_CURSOR_REVISION: "battle_hd_complete_cursor",
                  BATTLE_COMPLETE_AI_PRESENT_REVISION: "battle_hd_complete_ai_present",
                  BATTLE_COMPLETE_TURN_REVISION: "battle_hd_complete_turn",
                  BATTLE_COMPLETE_SLOT_CURSOR_REVISION: "battle_hd_complete_slot_cursor",
                  BATTLE_COMPLETE_CAMERA_REVISION: "battle_hd_complete_camera",
                  BATTLE_COMPLETE_MAP_POINTER_REVISION: "battle_hd_complete_map_pointer",
                  BATTLE_COMPLETE_SOUTH_REVISION: "battle_hd_complete_south",
                  BATTLE_COMPLETE_FOCUS_REVISION: "battle_hd_complete_focus",
                  BATTLE_COMPLETE_GROUP_PREVIEW_REVISION: "battle_hd_complete_group_preview",
                  BATTLE_COMPLETE_LEAD_INFO_REVISION: "battle_hd_complete_lead_info",
                  BATTLE_COMPLETE_MAP_BATCH_REVISION: "battle_hd_complete_map_batch",
                  BATTLE_COMPLETE_MAP_CAPTION_REVISION: "battle_hd_complete_map_caption",
                  BATTLE_COMPLETE_MENU_BACKING_REVISION: "battle_hd_complete_menu_backing",
                  BATTLE_COMPLETE_BRIEFING_FOOTER_REVISION: "battle_hd_complete_briefing_footer",
                  BATTLE_COMPLETE_WALK_BATCH_REVISION: "battle_hd_complete_walk_batch",
                  **REPLAY_1080_MODULES}[expected]
        component = importlib.import_module("src.patcher." + module)
        resolutions = (component.RESOLUTION,) if expected == BATTLE_COMPLETE_LOAD_ROWS_REVISION else component.RESOLUTIONS
        if component.REVISION != expected or component.STAGE != stage or resolutions != (size,):
            raise core.LauncherError("Experimental battle recipe identity differs.")
        return SimpleNamespace(**{key: getattr(component, key) for key in
            ("__file__", "STAGE", "REVISION", "BASE_SHA256", "build_candidate", "source_hashes")},
            RESOLUTIONS=resolutions,
            _write_bundle=importlib.import_module("src.patcher.complete_hd_candidate")._write_bundle)
    if profile == "modalwidgets" and stage == castle_preset_stage():
        component = importlib.import_module("src.patcher.framed_custom")
        if component.PRESET_REVISION != CASTLE_PRESET_REVISION or tuple(component.PRESETS) != CASTLE_PRESETS:
            raise core.LauncherError("Unexpected castle canvas preset or revision.")
        return SimpleNamespace(
            __file__=component.__file__, STAGE=stage, REVISION=component.PRESET_REVISION,
            RESOLUTIONS=component.PRESETS, BASE_SHA256=component.pe.ORIGINAL_SHA256,
            build_candidate=component.build_preset, source_hashes=component.extra_sources,
            _write_bundle=importlib.import_module("src.patcher.complete_hd_candidate")._write_bundle)
    latest = stage == latest_repair_stage(profile)
    if latest and profile == "modalwidgets":
        component = importlib.import_module("src.patcher.hd_multires_modal_widgets_v2")
        supported_profiles = (component.PROFILE,)
        resolutions, original_sha = component.RESOLUTIONS, component.ORIGINAL_SHA256
        pins = lambda: component.source_hashes(profile)
    elif latest:
        component = importlib.import_module("src.patcher.hd_multires_minimap_bounds")
        parent = component.predecessor
        supported_profiles = parent.PROFILES
        resolutions, original_sha = parent.RESOLUTIONS, parent.ORIGINAL_SHA256

        def pins():
            return parent.source_hashes(profile) | {
                component.SOURCE: core.sha256_bytes(Path(component.__file__).read_bytes())}
    else:
        repaired = stage == multires_repair_stage(profile)
        component = importlib.import_module("src.patcher.hd_multires_repairs" if repaired
                                            else "src.patcher.hd_multires_candidate")
        supported_profiles = component.PROFILES
        resolutions, original_sha = component.RESOLUTIONS, component.ORIGINAL_SHA256
        pins = lambda: component.source_hashes(profile)
    expected_profiles = ("modalwidgets",) if latest and profile == "modalwidgets" else tuple(RECIPE_REVISION)
    if (tuple(supported_profiles) != expected_profiles or tuple(resolutions) != HD_MULTIRES_RESOLUTIONS or
            component.REVISION != multires_revision(profile, stage) or
            component.stage(profile) != (stage or multires_stage(profile))):
        raise core.LauncherError("HD multiresolution builder identity differs.")

    def build(original, resolution):
        image, metadata, probe = component.build_candidate(original, resolution, profile=profile)
        if latest:
            metadata = dict(metadata, launcher_registered=True)
        return image, metadata, probe

    writer = importlib.import_module("src.patcher.complete_hd_candidate")._write_bundle
    return SimpleNamespace(__file__=component.__file__, STAGE=component.stage(profile),
        REVISION=component.REVISION, RESOLUTIONS=resolutions, BASE_SHA256=original_sha,
        build_candidate=build, source_hashes=pins, _write_bundle=writer)


def source_status(profile, stage=None):
    try:
        adapter = _builder(profile, stage)
        pins = adapter.source_hashes()
        if not isinstance(pins, dict) or not pins:
            raise ValueError("HD multiresolution source inventory is empty.")
        checks = {}
        for name, expected in pins.items():
            relative = Path(name)
            if (relative.is_absolute() or "\\" in name or ":" in name or
                    any(part in ("", ".", "..") for part in name.split("/"))):
                raise ValueError("HD source path must be canonical and relative.")
            path = core.REPO_ROOT / relative
            if path.resolve(strict=True) != path or any(
                    item.is_symlink() or getattr(item, "is_junction", lambda: False)()
                    for item in (path, *path.parents)):
                raise ValueError("HD source path must not use links.")
            actual = core.sha256_bytes(path.read_bytes())
            checks[name] = {"expected_sha256": expected, "actual_sha256": actual,
                            "passed": expected == actual}
        return {"passed": all(row["passed"] for row in checks.values()), "checks": checks,
                "builder_sha256": core.sha256_bytes(Path(adapter.__file__).read_bytes()),
                "runtime_executed": False}
    except (OSError, ValueError, ImportError, core.LauncherError) as error:
        return {"passed": False, "error": str(error), "runtime_executed": False}


def plan_candidate(*, profile, stage=None, **kwargs):
    resolution = kwargs.get("resolution", "800x600")
    if not selected(profile, resolution, stage, kwargs.get("manifest")):
        raise core.LauncherError("Select one of the registered HD successor resolutions above 800x600.")
    _builder(profile, stage)
    directory_name, selected_stage, _ = profile_layout(profile, stage)
    plan = core.plan_candidate(renderer=profile, stage=selected_stage, **kwargs)
    directory = plan.candidates_root / directory_name / plan.resolution
    plan = replace(plan, candidate_dir=directory,
        candidate_exe=directory / f"clash95_hd_{plan.resolution}.exe",
        wrapper_target=directory / core.WRAPPER_DLL_NAME,
        dxcfg_target=directory / core.DXCFG_NAME,
        manifest_path=directory / core.MANIFEST_NAME)
    import completehd
    completehd._assert_plan(plan)
    return plan


def ensure_candidate(plan, progress=None):
    import completehd
    return completehd.ensure_candidate(plan, progress=progress)


def deploy_runtime_files(plan, candidate_result=None, progress=None):
    import completehd
    return completehd.deploy_runtime_files(plan, candidate_result, progress=progress)


def verify_launch(plan):
    import completehd
    return completehd.verify_launch(plan)
