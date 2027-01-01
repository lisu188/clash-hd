"""Verify battle option isolation, native-input composition and expected ancestry."""
from pathlib import Path
from contextlib import redirect_stderr
from io import StringIO
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"src/launcher")]
import run
from src.patcher import battle_hd_edge_input as battle
from src.patcher import battle_hd_edge_controls as edge
from src.patcher import battle_hd_framed as framed_battle
from src.patcher import battle_hd_complete_facilities_list as facilities, battle_hd_complete_v2
from src.patcher import battle_hd_complete_mouse as mouse_tactical
from src.patcher import battle_hd_complete_castle_panel as previous_panel
from src.patcher import battle_hd_complete_castle_load_rows as previous_rows
from src.patcher import battle_hd_complete_save_return as previous_save
from src.patcher import battle_hd_complete_center as previous_center
from src.patcher import battle_hd_complete_army as previous_army
from src.patcher import battle_hd_complete_polish as previous_polish
from src.patcher import battle_hd_complete_cursor as previous_cursor
from src.patcher import battle_hd_complete_ai_present as previous_ai
from src.patcher import battle_hd_complete_turn as previous_turn
from src.patcher import battle_hd_complete_slot_cursor as previous_slot_cursor
from src.patcher import battle_hd_complete_camera as previous_camera
from src.patcher import battle_hd_complete_map_pointer as previous_pointer
from src.patcher import battle_hd_complete_south as previous_south
from src.patcher import battle_hd_complete_focus as previous_focus
from src.patcher import battle_hd_complete_group_preview as previous_preview
from src.patcher import battle_hd_complete_lead_info as previous_roster
from src.patcher import battle_hd_complete_map_batch as previous_batch
from src.patcher import battle_hd_complete_map_caption as previous_caption
from src.patcher import battle_hd_complete_menu_backing as previous_menu
from src.patcher import battle_hd_complete_briefing_footer as previous_briefing
from src.patcher import battle_hd_complete_walk_batch as previous_walk
from src.patcher import battle_hd_complete_entry_footer as previous_entry
from src.patcher import battle_hd_complete_controls as previous_controls
from src.patcher import battle_hd_complete_backdrop as previous_backdrop
from src.patcher import battle_hd_complete_trim as previous_trim
from src.patcher import battle_hd_complete_castle_click as previous_click
from src.patcher import battle_hd_complete_keep_return as previous_keep
from src.patcher import battle_hd_complete_map_menu as previous_map_menu
from src.patcher import battle_hd_complete_lightning as previous_lightning
from src.patcher import battle_hd_complete_pages as previous_pages
from src.patcher import battle_hd_complete_castle_build as previous_castle
from src.patcher import battle_hd_complete_unit_table as previous_units
from src.patcher import battle_hd_complete_window as previous_window
from src.patcher import battle_hd_complete_choice as previous_choice
from src.patcher import battle_hd_complete_wasd as previous_wasd
from src.patcher import battle_hd_complete_solo as previous_solo
from src.patcher import battle_hd_complete_campaign as previous_campaign
from src.patcher import battle_hd_complete_end_turn as previous_end
from src.patcher import battle_hd_complete_shortcuts as current_tactical


class BattleSelection(unittest.TestCase):
    def test_selected_stage_and_isolated_directory(self):
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            candidates = root / "candidates"
            settings = dict(run.settings_mod.defaults(), clash_dir=str(root / "install"),
                            candidates_root=str(candidates))
            with (patch.object(run.settings_mod, "load_settings", return_value=settings),
                  patch.object(run.completehd, "CANDIDATE_ROOT", candidates)):
                plan = run.build_plan(run.parse_args(["--battle-hd", "--dry-run"]))
                default = run.build_plan(run.parse_args(["--dry-run", "--resolution", "1280x720"]))
                framed = run.build_plan(run.parse_args(["--battle-hd", "--profile", "framed", "--dry-run"]))
                hd = run.build_plan(run.parse_args(["--battle-hd", "--profile", "framed",
                                                    "--resolution", "1920x1080", "--dry-run"]))
                complete = run.build_plan(run.parse_args(["--battle-hd", "--profile", "completehd", "--dry-run"]))
                army = run.build_plan(run.parse_args(["--stage", previous_army.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                polished = run.build_plan(run.parse_args(["--stage", previous_polish.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                whole_menus = run.build_plan(run.parse_args(["--stage", previous_map_menu.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                own_lightning = run.build_plan(run.parse_args(["--stage", previous_lightning.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                whole_pages = run.build_plan(run.parse_args(["--stage", previous_pages.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                end = run.build_plan(run.parse_args(["--stage", previous_end.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                window = run.build_plan(run.parse_args(["--stage", previous_window.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                campaign = run.build_plan(run.parse_args(["--stage", previous_campaign.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                solo = run.build_plan(run.parse_args(["--stage", previous_solo.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                wasd = run.build_plan(run.parse_args(["--stage", previous_wasd.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                choice = run.build_plan(run.parse_args(["--stage", previous_choice.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                valid_units = run.build_plan(run.parse_args(["--stage", previous_units.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                better_walls = run.build_plan(run.parse_args(["--stage", previous_castle.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                left_keep = run.build_plan(run.parse_args(["--stage", previous_keep.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                clicked_castle = run.build_plan(run.parse_args(["--stage", previous_click.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                framed_castle = run.build_plan(run.parse_args(["--stage", previous_trim.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                backdrop = run.build_plan(run.parse_args(["--stage", previous_backdrop.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                controls = run.build_plan(run.parse_args(["--stage", previous_controls.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                entry = run.build_plan(run.parse_args(["--stage", previous_entry.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                walk = run.build_plan(run.parse_args(["--stage", previous_walk.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                briefing = run.build_plan(run.parse_args(["--stage", previous_briefing.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                menu = run.build_plan(run.parse_args(["--stage", previous_menu.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                caption = run.build_plan(run.parse_args(["--stage", previous_caption.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                batch = run.build_plan(run.parse_args(["--stage", previous_batch.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                roster = run.build_plan(run.parse_args(["--stage", previous_roster.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                preview = run.build_plan(run.parse_args(["--stage", previous_preview.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                focus = run.build_plan(run.parse_args(["--stage", previous_focus.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                south = run.build_plan(run.parse_args(["--stage", previous_south.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                pointer = run.build_plan(run.parse_args(["--stage", previous_pointer.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                camera = run.build_plan(run.parse_args(["--stage", previous_camera.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                slot_cursor = run.build_plan(run.parse_args(["--stage", previous_slot_cursor.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                turn = run.build_plan(run.parse_args(["--stage", previous_turn.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                ai = run.build_plan(run.parse_args(["--stage", previous_ai.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                cursor = run.build_plan(run.parse_args(["--stage", previous_cursor.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                centered = run.build_plan(run.parse_args(["--stage", previous_center.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                panel = run.build_plan(run.parse_args(["--stage", previous_panel.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                legacy = run.build_plan(run.parse_args(["--stage", battle_hd_complete_v2.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                previous = run.build_plan(run.parse_args(["--stage", facilities.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
                mouse = run.build_plan(run.parse_args(["--stage", mouse_tactical.STAGE,
                    "--profile", "completehd", "--resolution", "1920x1080", "--dry-run"]))
            self.assertFalse(candidates.exists())
        self.assertEqual((plan.renderer, plan.resolution, plan.stage), ("classic","1280x720",battle.STAGE))
        self.assertEqual(plan.candidate_dir.relative_to(plan.candidates_root).parts,
                         ("battle", battle.REVISION, "1280x720"))
        self.assertNotEqual(default.stage, plan.stage)
        self.assertNotEqual(default.candidate_dir, plan.candidate_dir)
        self.assertEqual((framed.renderer, framed.resolution, framed.stage), ("framed", "1280x720", framed_battle.STAGE))
        self.assertEqual(framed.candidate_dir.relative_to(framed.candidates_root).parts,
                         ("battle", framed_battle.REVISION, "1280x720"))
        self.assertTrue(run.core.display_for_plan(framed).bounded_world_renderer)
        self.assertNotEqual(framed.candidate_dir, plan.candidate_dir)
        self.assertEqual(hd.candidate_dir.relative_to(hd.candidates_root).parts,
                         ("battle", "expanded_battle_framed_1080_v1", "1920x1080"))
        self.assertNotEqual(hd.stage, framed.stage)
        self.assertTrue(run.core.display_for_plan(hd).bounded_world_renderer)
        self.assertEqual((complete.renderer, complete.resolution, complete.stage),
                         ("completehd", "1920x1080", current_tactical.STAGE))
        self.assertEqual(complete.candidate_dir.relative_to(complete.candidates_root).parts,
                         ("battle", current_tactical.REVISION,
                          "bundle-" + run.multires.SHORTCUTS_METADATA_SHA256[:16], "1920x1080"))
        self.assertEqual(end.candidate_dir.relative_to(end.candidates_root).parts,
                         ("battle", previous_end.REVISION,
                          "bundle-" + run.multires.END_TURN_METADATA_SHA256[:16], "1920x1080"))
        self.assertEqual(campaign.candidate_dir.relative_to(campaign.candidates_root).parts,
                         ("battle", previous_campaign.REVISION,
                          "bundle-" + run.multires.CAMPAIGN_METADATA_SHA256[:16], "1920x1080"))
        self.assertEqual(solo.candidate_dir.relative_to(solo.candidates_root).parts,
                         ("battle", previous_solo.REVISION,
                          "bundle-" + run.multires.SOLO_METADATA_SHA256[:16], "1920x1080"))
        self.assertEqual(wasd.candidate_dir.relative_to(wasd.candidates_root).parts,
                         ("battle", previous_wasd.REVISION,
                          "bundle-" + run.multires.WASD_METADATA_SHA256[:16], "1920x1080"))
        self.assertEqual(run.multires._builder("completehd", wasd.stage).build_candidate,
                         previous_wasd.build_candidate)
        self.assertEqual(choice.candidate_dir.relative_to(choice.candidates_root).parts,
                         ("battle", previous_choice.REVISION,
                          "bundle-" + run.multires.CHOICE_METADATA_SHA256[:16], "1920x1080"))
        self.assertEqual(window.candidate_dir.relative_to(window.candidates_root).parts,
                         ("battle", previous_window.REVISION,
                          "bundle-" + run.multires.WINDOW_METADATA_SHA256[:16], "1920x1080"))
        self.assertEqual(valid_units.candidate_dir.relative_to(valid_units.candidates_root).parts,
                         ("battle", previous_units.REVISION,
                          "bundle-" + run.multires.UNIT_TABLE_METADATA_SHA256[:16], "1920x1080"))
        self.assertEqual(better_walls.candidate_dir.relative_to(better_walls.candidates_root).parts,
                         ("battle", previous_castle.REVISION,
                          "bundle-" + run.multires.CASTLE_BUILD_METADATA_SHA256[:16], "1920x1080"))
        self.assertEqual(whole_pages.candidate_dir.relative_to(whole_pages.candidates_root).parts,
                         ("battle", previous_pages.REVISION,
                          "bundle-" + run.multires.PAGES_METADATA_SHA256[:16], "1920x1080"))
        self.assertEqual(own_lightning.candidate_dir.relative_to(own_lightning.candidates_root).parts,
                         ("battle", previous_lightning.REVISION,
                          "bundle-" + run.multires.LIGHTNING_METADATA_SHA256[:16], "1920x1080"))
        self.assertEqual(whole_menus.candidate_dir.relative_to(whole_menus.candidates_root).parts,
                         ("battle", previous_map_menu.REVISION,
                          "bundle-" + run.multires.MAP_MENU_METADATA_SHA256[:16], "1920x1080"))
        self.assertEqual(run.core.display_for_plan(better_walls).recipe_revision, previous_castle.REVISION)
        self.assertEqual(run.multires._builder("completehd", better_walls.stage).build_candidate,
                         previous_castle.build_candidate)
        self.assertEqual(run.core.display_for_plan(end).recipe_revision, previous_end.REVISION)
        self.assertEqual(run.multires._builder("completehd", end.stage).build_candidate,
                         previous_end.build_candidate)
        self.assertEqual(run.core.display_for_plan(window).recipe_revision, previous_window.REVISION)
        self.assertEqual(run.core.display_for_plan(choice).recipe_revision, previous_choice.REVISION)
        self.assertEqual(run.core.display_for_plan(campaign).recipe_revision, previous_campaign.REVISION)
        self.assertEqual(run.multires._builder("completehd", campaign.stage).build_candidate,
                         previous_campaign.build_candidate)
        self.assertEqual(run.core.display_for_plan(solo).recipe_revision, previous_solo.REVISION)
        self.assertEqual(run.multires._builder("completehd", solo.stage).build_candidate,
                         previous_solo.build_candidate)
        self.assertEqual(run.core.display_for_plan(wasd).recipe_revision, previous_wasd.REVISION)
        self.assertEqual(run.multires._builder("completehd", choice.stage).build_candidate,
                         previous_choice.build_candidate)
        self.assertEqual(run.multires._builder("completehd", window.stage).build_candidate,
                         previous_window.build_candidate)
        self.assertEqual(run.core.display_for_plan(valid_units).recipe_revision, previous_units.REVISION)
        self.assertEqual(run.multires._builder("completehd", valid_units.stage).build_candidate,
                         previous_units.build_candidate)
        self.assertEqual(run.core.display_for_plan(whole_pages).recipe_revision, previous_pages.REVISION)
        self.assertEqual(run.multires._builder("completehd", whole_pages.stage).build_candidate,
                         previous_pages.build_candidate)
        self.assertEqual(run.core.display_for_plan(own_lightning).recipe_revision, previous_lightning.REVISION)
        self.assertEqual(run.multires._builder("completehd", own_lightning.stage).build_candidate,
                         previous_lightning.build_candidate)
        self.assertEqual(run.core.display_for_plan(whole_menus).recipe_revision, previous_map_menu.REVISION)
        self.assertEqual(run.multires._builder("completehd", whole_menus.stage).build_candidate,
                         previous_map_menu.build_candidate)
        self.assertEqual(left_keep.candidate_dir.relative_to(left_keep.candidates_root).parts,
                         ("battle", previous_keep.REVISION,
                          "bundle-" + run.multires.KEEP_RETURN_METADATA_SHA256[:16], "1920x1080"))
        self.assertEqual(run.core.display_for_plan(left_keep).recipe_revision, previous_keep.REVISION)
        self.assertEqual(run.multires._builder("completehd", left_keep.stage).build_candidate,
                         previous_keep.build_candidate)
        self.assertEqual(clicked_castle.candidate_dir.relative_to(clicked_castle.candidates_root).parts,
                         ("battle", previous_click.REVISION,
                          "bundle-" + run.multires.CASTLE_CLICK_METADATA_SHA256[:16], "1920x1080"))
        self.assertEqual(run.core.display_for_plan(clicked_castle).recipe_revision, previous_click.REVISION)
        self.assertEqual(run.multires._builder("completehd", clicked_castle.stage).build_candidate,
                         previous_click.build_candidate)
        self.assertEqual(framed_castle.candidate_dir.relative_to(framed_castle.candidates_root).parts,
                         ("battle", previous_trim.REVISION,
                          "bundle-" + run.multires.TRIM_METADATA_SHA256[:16], "1920x1080"))
        self.assertEqual(run.core.display_for_plan(framed_castle).recipe_revision, previous_trim.REVISION)
        self.assertEqual(run.multires._builder("completehd", framed_castle.stage).build_candidate,
                         previous_trim.build_candidate)
        self.assertEqual(backdrop.candidate_dir.relative_to(backdrop.candidates_root).parts,
                         ("battle", previous_backdrop.REVISION,
                          "bundle-" + run.multires.BACKDROP_METADATA_SHA256[:16], "1920x1080"))
        self.assertEqual(run.core.display_for_plan(backdrop).recipe_revision, previous_backdrop.REVISION)
        self.assertEqual(run.multires._builder("completehd", backdrop.stage).build_candidate,
                         previous_backdrop.build_candidate)
        self.assertEqual(controls.candidate_dir.relative_to(controls.candidates_root).parts,
                         ("battle", previous_controls.REVISION,
                          "bundle-" + run.multires.CONTROLS_METADATA_SHA256[:16], "1920x1080"))
        self.assertEqual(run.core.display_for_plan(controls).recipe_revision, previous_controls.REVISION)
        self.assertEqual(run.multires._builder("completehd", controls.stage).build_candidate,
                         previous_controls.build_candidate)
        self.assertEqual(entry.candidate_dir.relative_to(entry.candidates_root).parts,
                         ("battle", previous_entry.REVISION,
                          "bundle-" + run.multires.ENTRY_FOOTER_METADATA_SHA256[:16], "1920x1080"))
        self.assertEqual(run.core.display_for_plan(entry).recipe_revision, previous_entry.REVISION)
        self.assertEqual(run.multires._builder("completehd", entry.stage).build_candidate,
                         previous_entry.build_candidate)
        self.assertEqual(run.core.display_for_plan(complete).recipe_revision, current_tactical.REVISION)
        for plan, warning in ((controls, "last map row"), (backdrop, "Clicking a castle"),
                              (framed_castle, "Clicking a castle"), (clicked_castle, "Leaving a Keep"),
                              (left_keep, "build menu are invisible"), (whole_menus, "lightning"),
                              (own_lightning, "main menu after a game"), (whole_pages, "walls line"),
                              (better_walls, "units that do not exist"), (valid_units, "edge of the screen")):
            self.assertIn(warning, run.multires.profile_layout("completehd", plan.stage)[2])
            self.assertNotIn(warning, run.multires.profile_layout("completehd", complete.stage)[2])
        self.assertIn("centered frame", run.multires.profile_layout("completehd", complete.stage)[2])
        self.assertIn("Lead or Auto", run.multires.profile_layout("completehd", complete.stage)[2])
        self.assertIn("Map notices", run.multires.profile_layout("completehd", complete.stage)[2])
        notices = current_tactical.parent
        self.assertEqual(run.multires._builder("completehd", notices.STAGE).build_candidate, notices.build_candidate)
        self.assertIn("Map notices", run.multires.profile_layout("completehd", notices.STAGE)[2])
        for action in ("Tab selects", "Space centers", "N cycles", "B opens", "F5 opens Save", "F9 opens Load"):
            self.assertIn(action, run.multires.profile_layout("completehd", complete.stage)[2])
            self.assertNotIn(action, run.multires.profile_layout("completehd", notices.STAGE)[2])
        self.assertIn("Lead or Auto", run.multires.profile_layout("completehd", choice.stage)[2])
        self.assertNotIn("Map notices", run.multires.profile_layout("completehd", choice.stage)[2])
        self.assertIn("WASD", run.multires.profile_layout("completehd", complete.stage)[2])
        self.assertIn("WASD", run.multires.profile_layout("completehd", wasd.stage)[2])
        self.assertIn("single-player", run.multires.profile_layout("completehd", complete.stage)[2])
        self.assertNotIn("single-player", run.multires.profile_layout("completehd", wasd.stage)[2])
        self.assertIn("single-player", run.multires.profile_layout("completehd", solo.stage)[2])
        self.assertIn("single-player", run.multires.profile_layout("completehd", campaign.stage)[2])
        self.assertNotIn("Press E", run.multires.profile_layout("completehd", campaign.stage)[2])
        self.assertNotIn("Press E", run.multires.profile_layout("completehd", solo.stage)[2])
        self.assertIn("Press E", run.multires.profile_layout("completehd", complete.stage)[2])
        self.assertIn("Press E", run.multires.profile_layout("completehd", end.stage)[2])
        self.assertNotIn("Map notices", run.multires.profile_layout("completehd", end.stage)[2])
        self.assertIn("directly at the main menu", run.multires.profile_layout("completehd", complete.stage)[2])
        self.assertNotIn("Press E", run.multires.profile_layout("completehd", wasd.stage)[2])
        self.assertNotIn("WASD", run.multires.profile_layout("completehd", choice.stage)[2])
        self.assertNotIn("Lead or Auto", run.multires.profile_layout("completehd", window.stage)[2])
        self.assertEqual(army.candidate_dir.relative_to(army.candidates_root).parts,
                         ("battle", previous_army.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(army).recipe_revision, previous_army.REVISION)
        self.assertEqual(run.multires._builder("completehd", army.stage).build_candidate,
                         previous_army.build_candidate)
        self.assertIn("castle controls", run.multires.profile_layout("completehd", army.stage)[2])
        self.assertNotIn("castle controls", run.multires.profile_layout("completehd", complete.stage)[2])
        self.assertEqual(polished.candidate_dir.relative_to(polished.candidates_root).parts,
                         ("battle", previous_polish.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(polished).recipe_revision, previous_polish.REVISION)
        self.assertEqual(run.multires._builder("completehd", polished.stage).build_candidate,
                         previous_polish.build_candidate)
        self.assertIn("cursor fragment", run.multires.profile_layout("completehd", polished.stage)[2])
        self.assertNotIn("cursor fragment", run.multires.profile_layout("completehd", complete.stage)[2])
        self.assertEqual(walk.candidate_dir.relative_to(walk.candidates_root).parts,
                         ("battle", previous_walk.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(walk).recipe_revision, previous_walk.REVISION)
        self.assertEqual(run.multires._builder("completehd", walk.stage).build_candidate,
                         previous_walk.build_candidate)
        self.assertEqual(briefing.candidate_dir.relative_to(briefing.candidates_root).parts,
                         ("battle", previous_briefing.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(briefing).recipe_revision, previous_briefing.REVISION)
        self.assertEqual(run.multires._builder("completehd", briefing.stage).build_candidate,
                         previous_briefing.build_candidate)
        self.assertEqual(menu.candidate_dir.relative_to(menu.candidates_root).parts,
                         ("battle", previous_menu.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(menu).recipe_revision, previous_menu.REVISION)
        self.assertEqual(run.multires._builder("completehd", menu.stage).build_candidate,
                         previous_menu.build_candidate)
        self.assertEqual(caption.candidate_dir.relative_to(caption.candidates_root).parts,
                         ("battle", previous_caption.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(caption).recipe_revision, previous_caption.REVISION)
        self.assertEqual(run.multires._builder("completehd", caption.stage).build_candidate,
                         previous_caption.build_candidate)
        self.assertEqual(batch.candidate_dir.relative_to(batch.candidates_root).parts,
                         ("battle", previous_batch.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(batch).recipe_revision, previous_batch.REVISION)
        self.assertEqual(run.multires._builder("completehd", batch.stage).build_candidate,
                         previous_batch.build_candidate)
        self.assertEqual(roster.candidate_dir.relative_to(roster.candidates_root).parts,
                         ("battle", previous_roster.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(roster).recipe_revision, previous_roster.REVISION)
        self.assertEqual(run.multires._builder("completehd", roster.stage).build_candidate,
                         previous_roster.build_candidate)
        self.assertEqual(preview.candidate_dir.relative_to(preview.candidates_root).parts,
                         ("battle", previous_preview.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(preview).recipe_revision, previous_preview.REVISION)
        self.assertEqual(run.multires._builder("completehd", preview.stage).build_candidate,
                         previous_preview.build_candidate)
        self.assertIn("Battle roster", run.multires.profile_layout("completehd", preview.stage)[2])
        self.assertNotIn("Battle roster", run.multires.profile_layout("completehd", complete.stage)[2])
        self.assertEqual(focus.candidate_dir.relative_to(focus.candidates_root).parts,
                         ("battle", previous_focus.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(focus).recipe_revision, previous_focus.REVISION)
        self.assertEqual(run.multires._builder("completehd", focus.stage).build_candidate,
                         previous_focus.build_candidate)
        self.assertIn("Temporary group", run.multires.profile_layout("completehd", focus.stage)[2])
        self.assertNotIn("Temporary group", run.multires.profile_layout("completehd", complete.stage)[2])
        self.assertEqual(south.candidate_dir.relative_to(south.candidates_root).parts,
                         ("battle", previous_south.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(south).recipe_revision, previous_south.REVISION)
        self.assertEqual(run.multires._builder("completehd", south.stage).build_candidate,
                         previous_south.build_candidate)
        self.assertIn("Minimap clicks", run.multires.profile_layout("completehd", south.stage)[2])
        self.assertNotIn("Minimap clicks", run.multires.profile_layout("completehd", complete.stage)[2])
        self.assertEqual(pointer.candidate_dir.relative_to(pointer.candidates_root).parts,
                         ("battle", previous_pointer.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(pointer).recipe_revision, previous_pointer.REVISION)
        self.assertEqual(run.multires._builder("completehd", pointer.stage).build_candidate,
                         previous_pointer.build_candidate)
        self.assertIn("black strip", run.multires.profile_layout("completehd", pointer.stage)[2])
        self.assertNotIn("black strip", run.multires.profile_layout("completehd", complete.stage)[2])
        self.assertEqual(camera.candidate_dir.relative_to(camera.candidates_root).parts,
                         ("battle", previous_camera.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(camera).recipe_revision, previous_camera.REVISION)
        self.assertEqual(run.multires._builder("completehd", camera.stage).build_candidate,
                         previous_camera.build_candidate)
        self.assertIn("pointer can jump", run.multires.profile_layout("completehd", camera.stage)[2])
        self.assertNotIn("pointer can jump", run.multires.profile_layout("completehd", complete.stage)[2])
        self.assertEqual(slot_cursor.candidate_dir.relative_to(slot_cursor.candidates_root).parts,
                         ("battle", previous_slot_cursor.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(slot_cursor).recipe_revision, previous_slot_cursor.REVISION)
        self.assertEqual(run.multires._builder("completehd", slot_cursor.stage).build_candidate,
                         previous_slot_cursor.build_candidate)
        self.assertIn("saved camera", run.multires.profile_layout("completehd", slot_cursor.stage)[2])
        self.assertNotIn("saved camera", run.multires.profile_layout("completehd", complete.stage)[2])
        self.assertEqual(turn.candidate_dir.relative_to(turn.candidates_root).parts,
                         ("battle", previous_turn.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(turn).recipe_revision, previous_turn.REVISION)
        self.assertEqual(run.multires._builder("completehd", turn.stage).build_candidate,
                         previous_turn.build_candidate)
        self.assertIn("slot menu fragment", run.multires.profile_layout("completehd", turn.stage)[2])
        self.assertNotIn("slot menu fragment", run.multires.profile_layout("completehd", complete.stage)[2])
        self.assertEqual(ai.candidate_dir.relative_to(ai.candidates_root).parts,
                         ("battle", previous_ai.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(ai).recipe_revision, previous_ai.REVISION)
        self.assertEqual(run.multires._builder("completehd", ai.stage).build_candidate,
                         previous_ai.build_candidate)
        self.assertIn("turn picture", run.multires.profile_layout("completehd", ai.stage)[2])
        self.assertNotIn("turn picture", run.multires.profile_layout("completehd", complete.stage)[2])
        self.assertEqual(cursor.candidate_dir.relative_to(cursor.candidates_root).parts,
                         ("battle", previous_cursor.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(cursor).recipe_revision, previous_cursor.REVISION)
        self.assertEqual(run.multires._builder("completehd", cursor.stage).build_candidate,
                         previous_cursor.build_candidate)
        self.assertIn("Some AI turns", run.multires.profile_layout("completehd", cursor.stage)[2])
        self.assertNotIn("Some AI turns", run.multires.profile_layout("completehd", complete.stage)[2])
        self.assertEqual(centered.candidate_dir.relative_to(centered.candidates_root).parts,
                         ("battle", previous_center.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(centered).recipe_revision, previous_center.REVISION)
        self.assertEqual(run.multires._builder("completehd", centered.stage).build_candidate,
                         previous_center.build_candidate)
        self.assertIn("army meter", run.multires.profile_layout("completehd", centered.stage)[2])
        self.assertNotIn("army meter", run.multires.profile_layout("completehd", complete.stage)[2])
        self.assertEqual(previous.candidate_dir.relative_to(previous.candidates_root).parts,
                         ("battle", facilities.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(previous).recipe_revision, facilities.REVISION)
        self.assertEqual(mouse.candidate_dir.relative_to(mouse.candidates_root).parts,
                         ("battle", mouse_tactical.REVISION, "1920x1080"))
        self.assertEqual(legacy.candidate_dir.relative_to(legacy.candidates_root).parts,
                         ("battle", battle_hd_complete_v2.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(legacy).recipe_revision, battle_hd_complete_v2.REVISION)
        self.assertEqual(panel.candidate_dir.relative_to(panel.candidates_root).parts,
                         ("battle", previous_panel.REVISION, "1920x1080"))
        self.assertEqual(run.core.display_for_plan(panel).recipe_revision, previous_panel.REVISION)
        self.assertEqual(run.multires._builder("completehd", complete.stage).build_candidate,
                         current_tactical.build_candidate)
        self.assertEqual(run.multires._builder("completehd", panel.stage).build_candidate,
                         previous_panel.build_candidate)
        self.assertEqual(run.multires._builder("completehd", previous_rows.STAGE).build_candidate,
                         previous_rows.build_candidate)
        self.assertEqual(run.multires._builder("completehd", previous_save.STAGE).build_candidate,
                         previous_save.build_candidate)
        self.assertTrue(run.core.display_for_plan(complete).bounded_world_renderer)
        for invalid in (["--resolution","1920x1080"], ["--profile","completehd","--resolution","1280x720"],
                        ["--profile","modalwidgets"], ["--hd-repairs"]):
            with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
                run.parse_args(["--battle-hd", *invalid])

    @unittest.skipUnless(Path("C:/Clash/clash95.exe").is_file(), "local supported game required")
    def test_exact_input_and_unaffected_battle_code(self):
        original = Path("C:/Clash/clash95.exe").read_bytes()
        frozen, _, _ = edge.build_candidate(original)
        new, metadata, probe = battle.build_candidate(original,"1280x720")
        restored = bytearray(new)
        for e in edge.PREDECESSOR_RESTORATIONS:
            self.assertEqual(new[e.offset:e.offset+len(e.old)], e.old)
            self.assertEqual(frozen[e.offset:e.offset+len(e.new)], e.new)
            restored[e.offset:e.offset+len(e.old)] = e.new
        self.assertEqual(restored, frozen)
        self.assertEqual(metadata["candidate_sha256"], "d4c95f68f21396f4b818d3e8f077944a6715c424b870e04b6a1810b00c03af98")
        self.assertIn(battle.STAGE, probe)
        self.assertNotIn("stage="+edge.STAGE+" ", probe)


if __name__ == "__main__":
    unittest.main()
