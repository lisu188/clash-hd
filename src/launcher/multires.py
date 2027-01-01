"""Isolated launcher adapter for the versioned HD successor candidates."""
from __future__ import annotations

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
    BATTLE_COMPLETE_WINDOW_REVISION, BATTLE_COMPLETE_CHOICE_REVISION, BATTLE_COMPLETE_WASD_REVISION,
    BATTLE_COMPLETE_NOTICES_REVISION, RETAIL_MENU_REVISION,
    BATTLE_COMPLETE_SHORTCUTS_REVISION, RETAIL_SHORTCUTS_REVISION, MAP_SHORTCUTS_REVISIONS,
    BATTLE_COMPLETE_TABS_REVISION, RETAIL_TABS_REVISION, MAP_TABS_REVISIONS,
    BATTLE_COMPLETE_CAMPAIGN_REVISION, BATTLE_COMPLETE_END_TURN_REVISION, BATTLE_COMPLETE_WASD_REVISIONS,
    AUTOSCOUT_REVISION,
    BATTLE_COMPLETE_SOLO_REVISION, PREVIOUS_RETAIL_FIXES_REVISION, RETAIL_FIXES_REVISION, RETAIL_FIXES_REVISIONS,
    BATTLE_FRAMED_1080_REVISION, BATTLE_FRAMED_REVISION,
    BATTLE_INPUT_REVISION, HD_MULTIRES_RESOLUTIONS, RECIPE_REVISION, battle_resolution, battle_revision,
    CASTLE_PRESETS, framed_presets,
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
CHOICE_METADATA_SHA256 = "b78a6e69f8cedfdb95c1fffe8841567703f9dc9c6ac9151c431269aedc94a832"
WASD_METADATA_SHA256 = "63d2ce0cc473f8f1624cc02881850546beecd1d97d56bcf0512b28a9cc770a48"
NOTICES_METADATA_SHA256 = "0e34625568b4e517fcc451f33f3b8c1d339da8092d9b63dc12bb877414421a4b"
RETAIL_MENU_METADATA_SHA256 = "15ec5aa4d95777299756f54fa9eb00edf86a708427cdf1ba30357734976d6314"
TABS_METADATA_SHA256 = "3e2f24c7bdc8d5e3ab4cc11b6c57c38a208d24451f00113677205780e536c310"
RETAIL_TABS_METADATA_SHA256 = "89c8d939993110fff6fd2ec39edcfb0b8d8fcf9a23902b60680b638f84d3d324"
SHORTCUTS_METADATA_SHA256 = "c36be0937199634f8bf71a916b805fe35e04537ed24a2c27d70782f76947046f"
RETAIL_SHORTCUTS_METADATA_SHA256 = "a7d4f496aaa838db617d1acf317239a8b2b24e66ecb0f195334c0c0cf5cfe082"
SOLO_METADATA_SHA256 = "ab2132b5e861f48ab7785790e363afbd1d66ec3f5d950aa5b961de9da4c2db2f"
CAMPAIGN_METADATA_SHA256 = "ed82421eb5462a298b950db1fda139aaa13c986c0d738cadd367eb80fcb956b7"
END_TURN_METADATA_SHA256 = "2170cf26aab4827628615e389a4727a5b4b5767de7e33035f3ff7c64c6a0ec25"
AUTOSCOUT_METADATA_SHA256 = "b90b39b9efffab40c7ad7193ba75562a8cc55d8b9c15517e95112d4ac50ceebe"
PREVIOUS_RETAIL_FIXES_METADATA_SHA256 = "f46e4bf10146e3d467edfbf317dc5e32147c3edfe2465ace197bdcc6a2147d64"
RETAIL_FIXES_METADATA_SHA256 = "44d77883571805c76f4982ea215406c34c380010e4102bd91879eb67ccc70be0"
# Bound reads by the actual serialized length for each pinned digest.
# Some records exceed 16 MiB. Keep smaller recipes bounded too.
_REPLAY_1080 = {
    BATTLE_COMPLETE_ENTRY_FOOTER_REVISION: ("battle_hd_complete_entry_footer", 16_143_207, ENTRY_FOOTER_METADATA_SHA256),
    BATTLE_COMPLETE_CONTROLS_REVISION: ("battle_hd_complete_controls", 16_154_191, CONTROLS_METADATA_SHA256),
    BATTLE_COMPLETE_BACKDROP_REVISION: ("battle_hd_complete_backdrop", 16_181_469, BACKDROP_METADATA_SHA256),
    BATTLE_COMPLETE_TRIM_REVISION: ("battle_hd_complete_trim", 16_048_264, TRIM_METADATA_SHA256),
    BATTLE_COMPLETE_CASTLE_CLICK_REVISION: ("battle_hd_complete_castle_click", 16_533_125, CASTLE_CLICK_METADATA_SHA256),
    BATTLE_COMPLETE_KEEP_RETURN_REVISION: ("battle_hd_complete_keep_return", 16_389_168, KEEP_RETURN_METADATA_SHA256),
    BATTLE_COMPLETE_MAP_MENU_REVISION: ("battle_hd_complete_map_menu", 18_610_082, MAP_MENU_METADATA_SHA256),
    BATTLE_COMPLETE_LIGHTNING_REVISION: ("battle_hd_complete_lightning", 16_932_339, LIGHTNING_METADATA_SHA256),
    BATTLE_COMPLETE_PAGES_REVISION: ("battle_hd_complete_pages", 16_974_898, PAGES_METADATA_SHA256),
    BATTLE_COMPLETE_CASTLE_BUILD_REVISION: ("battle_hd_complete_castle_build", 16_913_124, CASTLE_BUILD_METADATA_SHA256),
    BATTLE_COMPLETE_UNIT_TABLE_REVISION: ("battle_hd_complete_unit_table", 16_714_764, UNIT_TABLE_METADATA_SHA256),
    BATTLE_COMPLETE_WINDOW_REVISION: ("battle_hd_complete_window", 16_232_948, WINDOW_METADATA_SHA256),
    BATTLE_COMPLETE_CHOICE_REVISION: ("battle_hd_complete_choice", 16_516_506, CHOICE_METADATA_SHA256),
    BATTLE_COMPLETE_WASD_REVISION: ("battle_hd_complete_wasd", 16_323_472, WASD_METADATA_SHA256),
    BATTLE_COMPLETE_NOTICES_REVISION: ("battle_hd_complete_notices", 16_765_459, NOTICES_METADATA_SHA256),
    RETAIL_MENU_REVISION: ("retail_main_menu", 17_650_550, RETAIL_MENU_METADATA_SHA256),
    BATTLE_COMPLETE_TABS_REVISION: ("battle_hd_complete_tabs", 16_527_884, TABS_METADATA_SHA256),
    RETAIL_TABS_REVISION: ("retail_tabs", 17_874_063, RETAIL_TABS_METADATA_SHA256),
    BATTLE_COMPLETE_SHORTCUTS_REVISION: ("battle_hd_complete_shortcuts", 16_734_049, SHORTCUTS_METADATA_SHA256),
    RETAIL_SHORTCUTS_REVISION: ("retail_shortcuts", 18_066_136, RETAIL_SHORTCUTS_METADATA_SHA256),
    BATTLE_COMPLETE_SOLO_REVISION: ("battle_hd_complete_solo", 16_467_957, SOLO_METADATA_SHA256),
    BATTLE_COMPLETE_CAMPAIGN_REVISION: ("battle_hd_complete_campaign", 16_717_364, CAMPAIGN_METADATA_SHA256),
    BATTLE_COMPLETE_END_TURN_REVISION: ("battle_hd_complete_end_turn", 16_457_784, END_TURN_METADATA_SHA256),
    AUTOSCOUT_REVISION: ("battle_hd_complete_autoscout", 18_642_509, AUTOSCOUT_METADATA_SHA256),
    PREVIOUS_RETAIL_FIXES_REVISION: ("retail_fixes", 18_277_114, PREVIOUS_RETAIL_FIXES_METADATA_SHA256),
    RETAIL_FIXES_REVISION: ("retail_fixes_solo", 18_282_790, RETAIL_FIXES_METADATA_SHA256),
}
REPLAY_1080_MODULES = {rev: name for rev, (name, _, _) in _REPLAY_1080.items()}
REPLAY_1080_METADATA_BYTES = {rev: size for rev, (_, size, _) in _REPLAY_1080.items()}
REPLAY_1080_HASHES = {rev: digest for rev, (_, _, digest) in _REPLAY_1080.items()}


WARNING = ("HD multiresolution candidates are experimental. Source preparation does not "
           "establish rendering, controls, save/load, endurance or release acceptance.")


def selected(profile, resolution, stage=None, manifest=None):
    if not is_multires_selection(profile, resolution, stage):
        return False
    manifest = manifest if manifest is not None else core.presets.load_manifest()
    return bool(manifest.get("profiles", {}).get(profile, {}).get("multires_recipe"))


def is_plan(plan):
    return plan.stage is not None and is_multires_selection(plan.renderer, plan.resolution, plan.stage)


_BATTLE_NOTES = {
    BATTLE_COMPLETE_1080_REVISION: " The school can retain map pixels around its panel.",
    BATTLE_COMPLETE_FACILITIES_REVISION: " The return from Peasants to the adventure map is still under test.",
    BATTLE_COMPLETE_MOUSE_REVISION: " Four command buttons can disappear after leaving the castle.",
    BATTLE_COMPLETE_PANEL_REVISION: " The startup Load rows and castle return may display incorrectly.",
    BATTLE_COMPLETE_LOAD_ROWS_REVISION: " Castle Back uses its old coordinates and saving can interrupt the map frame.",
    BATTLE_COMPLETE_SAVE_RETURN_REVISION: " In-game dialogs and the tactical field use their earlier positions.",
    BATTLE_COMPLETE_ARMY_REVISION: " Some castle controls and Options still use their earlier positions.",
    BATTLE_COMPLETE_POLISH_REVISION: " A cursor fragment can remain after closing Options.",
    BATTLE_COMPLETE_BRIEFING_FOOTER_REVISION: " Movement can be slow on software displays.",
    BATTLE_COMPLETE_MENU_BACKING_REVISION: " The first mission can open with a black gap in the caption.",
    BATTLE_COMPLETE_MAP_CAPTION_REVISION: " Closing a map menu can duplicate terrain in unexplored areas.",
    BATTLE_COMPLETE_MAP_BATCH_REVISION: " A minimap move can leave the terrain caption stale.",
    BATTLE_COMPLETE_LEAD_INFO_REVISION: " Short minimap presses can be missed during map animation.",
    BATTLE_COMPLETE_GROUP_PREVIEW_REVISION: " Battle roster portraits do not show unit names on right-click.",
    BATTLE_COMPLETE_FOCUS_REVISION: " Temporary group portraits can disappear while right-clicking an army.",
    BATTLE_COMPLETE_SOUTH_REVISION: " Minimap clicks and map details use the upper-left corner.",
    BATTLE_COMPLETE_MAP_POINTER_REVISION: " A black strip can appear below the last map row.",
    BATTLE_COMPLETE_CAMERA_REVISION: " After you select an army, the pointer can jump to the old window edge.",
    BATTLE_COMPLETE_SLOT_CURSOR_REVISION: " The saved camera can place your army near the upper-left corner.",
    BATTLE_COMPLETE_TURN_REVISION: " A slot menu fragment can remain after Save or Cancel.",
    BATTLE_COMPLETE_AI_PRESENT_REVISION: " The player turn picture can repeat across the top of the map.",
    BATTLE_COMPLETE_CURSOR_REVISION: " Some AI turns can take several minutes while animating the map.",
    BATTLE_COMPLETE_CENTER_REVISION: " The footer text can lose its background and the army meter can appear on the map.",
    BATTLE_COMPLETE_ENTRY_FOOTER_REVISION: " Older mouse handling can lose input or read outside a castle picture.",
    BATTLE_COMPLETE_CONTROLS_REVISION: " The last map row can stay black after you leave a castle.",
    BATTLE_COMPLETE_BACKDROP_REVISION: " Clicking a castle can draw garbage over the map.",
    BATTLE_COMPLETE_TRIM_REVISION: " Clicking a castle can draw garbage over the map.",
    BATTLE_COMPLETE_CASTLE_CLICK_REVISION: " Leaving a Keep can damage the map frame and hide action buttons.",
    BATTLE_COMPLETE_KEEP_RETURN_REVISION: (" The buttons of the build menu are invisible. The map menu can damage the frame,"
        " and some small windows and films open at the upper left."),
    BATTLE_COMPLETE_MAP_MENU_REVISION: " The lightning of an angry god strikes beside the battlefield.",
    BATTLE_COMPLETE_LIGHTNING_REVISION: " The main menu after a game and the title of the next mission are garbled.",
    BATTLE_COMPLETE_PAGES_REVISION: (" Pointing at the walls line of a castle's menu can end the game,"
        " and a new building first appears at the upper left."),
    BATTLE_COMPLETE_CASTLE_BUILD_REVISION: " The barracks offer units that do not exist, and scrolling down to them ends the game.",
    BATTLE_COMPLETE_UNIT_TABLE_REVISION: " The battle commands sit at the edge of the screen.",
}


def profile_layout(profile, stage=None):
    if profile not in RECIPE_REVISION:
        raise core.LauncherError("Unknown HD multiresolution profile.")
    size = battle_resolution(profile, stage)
    if size:
        revision = battle_revision(profile, size, stage)
        description = f"Experimental {size} tactical battle with native units and edge controls."
        description += _BATTLE_NOTES.get(revision, "")
        if revision in (BATTLE_COMPLETE_WINDOW_REVISION, BATTLE_COMPLETE_CHOICE_REVISION,
                        *BATTLE_COMPLETE_WASD_REVISIONS, *RETAIL_FIXES_REVISIONS):
            description = (f"Experimental {size} tactical battle with native units. "
                           "Battles open in a centered frame with commands beside the field.")
            if revision in (BATTLE_COMPLETE_CHOICE_REVISION, *BATTLE_COMPLETE_WASD_REVISIONS):
                description += " The map dims while you choose Lead or Auto."
            if revision in (*BATTLE_COMPLETE_WASD_REVISIONS, *RETAIL_FIXES_REVISIONS):
                description += " Scroll the adventure map with WASD or the arrow keys."
        if revision in (BATTLE_COMPLETE_SOLO_REVISION, BATTLE_COMPLETE_CAMPAIGN_REVISION,
                        BATTLE_COMPLETE_END_TURN_REVISION, BATTLE_COMPLETE_NOTICES_REVISION,
                        AUTOSCOUT_REVISION, RETAIL_FIXES_REVISION, RETAIL_MENU_REVISION, *MAP_SHORTCUTS_REVISIONS):
            description += " Skip map and battle turn prompts in single-player games."
        if revision in (BATTLE_COMPLETE_END_TURN_REVISION, BATTLE_COMPLETE_NOTICES_REVISION,
                        AUTOSCOUT_REVISION, BATTLE_COMPLETE_SHORTCUTS_REVISION, BATTLE_COMPLETE_TABS_REVISION,
                        *RETAIL_FIXES_REVISIONS):
            description += " Press E to end your turn on the adventure map."
        if revision in MAP_SHORTCUTS_REVISIONS:
            description += (" Tab selects the next army, Space centers it, N cycles buildings and B opens Build"
                            " for a builder. F5 opens Save and F9 opens Load.")
        if revision in MAP_TABS_REVISIONS:
            description += " System and Map stay at the top left and End Turn at the top right during your turn."
        if revision in (BATTLE_COMPLETE_NOTICES_REVISION, BATTLE_COMPLETE_SHORTCUTS_REVISION, BATTLE_COMPLETE_TABS_REVISION):
            description += " Map notices also dim the background."
        if revision in (BATTLE_COMPLETE_NOTICES_REVISION, RETAIL_MENU_REVISION, *MAP_SHORTCUTS_REVISIONS):
            description += " Opens directly at the main menu."
        if revision == AUTOSCOUT_REVISION:
            description += " Hold Shift and click the compass to assign the selected army to Autoscout."
        if revision in RETAIL_FIXES_REVISIONS:
            description += " Includes experimental gameplay and save fixes on standard maps."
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
    if profile == "modalwidgets" and stage in (presets := framed_presets()):
        module, _ = presets[stage]
        component = importlib.import_module("src.patcher." + module)
        if component.PRESET_REVISION != multires_revision(profile, stage) or tuple(component.PRESETS) != CASTLE_PRESETS:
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
    plan = plan.in_directory(directory)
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
