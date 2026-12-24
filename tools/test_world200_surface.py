#!/usr/bin/env python3
"""Source-only checks for World200 hidden capture. No game, debugger or asset access."""

import json
from pathlib import Path
import struct
import tempfile
import unittest

import world200_surface as surface


def frame(day, left=12, top=18):
    return (f"FRAME player=0 day={day} x={left} y={top} owner=0000ad40 "
            "battle=0 width=200 height=200")


def synthetic(*, pan=False, turns=0, day=1):
    events = ["BASE 10200000", "INITIAL_SNAPSHOT", "BYPASS_MOUSE", "BYPASS_KEYBOARD",
              "RULES_READY", "MAP_SETUP", "ENTER_SCENARIO", "SCAN_MAP", "MINIMAP",
              "SEED_FACTS", "CENTER_VIEW", "PLAY", frame(day), "VIEW start"]
    if pan:
        events.extend(("REVEAL_HUMAN", frame(day), frame(day, 85, 92), "VIEW crossing",
                       frame(day, 171, 184), "VIEW far"))
    if turns:
        for i in range(day, day + turns + int(day == 0)):
            events.extend((f"END_TURN player=0 day={i}", f"ADVANCE player=0 day={i}",
                           f"NEXT player=1 day={i}"))
            if i:
                events.extend((f"AI_CALL player=1 day={i}", f"AI_RETURN player=1 day={i}"))
            events.extend((f"ADVANCE player=1 day={i}", "BANNER_ACK", f"NEXT player=0 day={i+1}",
                           frame(i + 1)))
        events.append("VIEW returned")
    return "\n".join(f"W200_{line}" for line in [*events, "DONE"])


class TestWorld200Surface(unittest.TestCase):
    def test_autoplay_requires_native_delegation_and_separate_battle_sides(self):
        run = Path("C:/private/duel")
        for options in ({}, dict(turns=1, scout=True), dict(turns=1, tactical=True)):
            with self.assertRaises(ValueError):
                surface.commands(run, {}, autoplay=True, **options)
        script = surface.commands(run, {}, turns=1, autoplay=True).decode("ascii")
        self.assertIn("r eip=@$t19+51f70", script)
        self.assertNotIn("ed @$t18", script)
        calls = ["DELEGATE_CALL", "AUTO_DECISION caller=0001ba67", "AUTO_CALL",
                 "AUTO_RETURN", "DELEGATE_RETURN", "END_TURN"]
        log = synthetic(turns=1).replace("W200_END_TURN player=0 day=1",
            "\n".join(f"W200_{name} player=0 day=1" for name in calls))
        route = surface.observations(log, False, 1, autoplay=True)
        self.assertEqual((route["delegated_turns"], route["ai_returns"], len(route["combat"])), (1, 1, 3))
        with self.assertRaises(ValueError):
            surface.observations(log, False, 1)
        for name in calls:
            with self.assertRaises(ValueError):
                surface.observations(log.replace(name+" player=0", name+" player=1", 1), False, 1, autoplay=True)

    def test_castle_name_window_closes_only_while_the_day_changes_to_the_human(self):
        run = Path("C:/private/duel")
        self.assertIn("W200_CASTLE_NAME", surface.commands(run, {}, turns=1).decode("ascii"))
        self.assertNotIn("CASTLE_NAME", surface.commands(run, {}).decode("ascii"))
        after, window = "W200_NEXT player=0 day=2", "W200_CASTLE_NAME player=0 day=2"
        log = synthetic(turns=1).replace(after, "\n".join((window, window, after)))
        self.assertEqual(len(surface.observations(log, False, 1)["castle_names"]), 2)
        for wrong in (log.replace(window, window.replace("player=0", "player=1"), 1),
                      log.replace(window, window.replace("day=2", "day=1"), 1),
                      synthetic(turns=1).replace(after, after + "\n" + window)):
            with self.assertRaisesRegex(ValueError, "Unexpected castle name window"):
                surface.observations(wrong, False, 1)

    def test_treasure_window_closes_only_in_a_delegated_human_turn(self):
        run = Path("C:/private/duel")
        self.assertIn("W200_TREASURE_ACK", surface.commands(run, {}, turns=1, autoplay=True).decode("ascii"))
        self.assertNotIn("TREASURE", surface.commands(run, {}, turns=1).decode("ascii"))
        end, window = "W200_END_TURN player=0 day=1", "W200_TREASURE_ACK player=0 day=1"
        call, back = (f"W200_DELEGATE_{name} player=0 day=1" for name in ("CALL", "RETURN"))
        log = synthetic(turns=1).replace(end, "\n".join((call, window, window, back, end)))
        route = surface.observations(log, False, 1, autoplay=True)
        self.assertEqual((len(route["treasures"]), route["delegated_turns"]), (2, 1))
        for wrong in (log.replace(window, window.replace("player=0", "player=1"), 1),
                      log.replace(window, window.replace("day=1", "day=2"), 1),
                      synthetic(turns=1).replace(end, "\n".join((call, back, window, end)))):
            with self.assertRaisesRegex(ValueError, "Unexpected treasure window"):
                surface.observations(wrong, False, 1, autoplay=True)
        with self.assertRaises(ValueError):
            surface.observations(log, False, 1)

    def test_low_morale_notice_requires_the_native_caller_and_day_rollover(self):
        notice = "W200_NOTICE_ACK caller=00011748 player=0 day=2"
        log = synthetic(turns=1).replace("W200_NEXT player=0", notice + "\nW200_NEXT player=0")
        route = surface.observations(log, False, 1)
        self.assertEqual(route["desertions"], [notice[5:]])
        for error in ("caller=00011749 player=0 day=2", "caller=00011748 player=1 day=2",
                      "caller=00011748 player=0 day=1"):
            with self.assertRaises(ValueError):
                surface.observations(log.replace(notice, "W200_NOTICE_ACK " + error), False, 1)

    def test_victory_requires_human_win_return_and_free_game_cleanup(self):
        log = synthetic(turns=1).replace("W200_VIEW returned", "\n".join((
            "W200_END_TURN player=0 day=2", "W200_VICTORY day=2", "W200_VIEW returned", "W200_ENDING player=0 day=2",
            "W200_VICTORY_RETURN", "W200_RESULT defeat=0 victory=1", "W200_FREE_GAME", "W200_CLEANUP")))
        route = surface.observations(log, False, 50, conquest=True)
        self.assertEqual(route["human_outcome"], "VICTORY")
        for token in ("VICTORY day=2", "ENDING player=0 day=2", "VICTORY_RETURN", "defeat=0", "victory=1",
                      "FREE_GAME", "CLEANUP"):
            with self.assertRaises(ValueError):
                surface.observations(log.replace(token, "missing"), False, 50, conquest=True)
        # Recipes before v8 closed without a word. Neither rule accepts the other's log.
        silent = log.replace("W200_ENDING player=0 day=2\n", "")
        surface.observations(silent, False, 50, conquest=True, silent_end=True)
        for text, options in ((silent, {}), (log, dict(silent_end=True))):
            with self.assertRaises(ValueError):
                surface.observations(text, False, 50, conquest=True, **options)

    def test_the_end_message_is_kept_and_has_to_name_the_result(self):
        run = Path("C:/private/end")
        whole = surface.commands(run, {0: 1024}, turns=50, conquest=True, autoplay=True)
        turns = surface.commands(run, {0: 1024}, turns=2)
        for body in (whole, turns):
            line = next(row for row in body.splitlines() if row.startswith(b"bp (@$t19+0x45424)"))
            self.assertEqual(line.count(b"{"), line.count(b"}"))
            ending, ordinary = line.split(b"} .else { ", 1)
            self.assertIn(b"poi(@esp+34)-@$t19>0x0ec000", ending)
            self.assertIn(b"NOTICE_ACK", ordinary)
            self.assertEqual(b"/ending-text.bin poi(@esp+8) L?80" in ending, body is whole)
            self.assertEqual(b"W200_FAIL game_over_or_exit" in ending, body is turns)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ending-text.bin"
            for outcome, other in (("VICTORY", "DEFEAT"), ("DEFEAT", "VICTORY")):
                blob = surface.texts(outcome.lower())
                for n, language in enumerate(("pl", "en", "de")):
                    path.write_bytes(blob[n*128:n*128+128])
                    self.assertEqual(surface.ending_text(Path(tmp), outcome), language)
                    with self.assertRaises(ValueError):
                        surface.ending_text(Path(tmp), other)
                for wrong in (blob[1:129], blob[:127], blob[:256], bytes(128)):
                    path.write_bytes(wrong)
                    with self.assertRaises(ValueError):
                        surface.ending_text(Path(tmp), outcome)

    def test_in_game_restore_requires_exact_planes_and_queue_before_and_after(self):
        menu = surface.world200_menu
        slot = menu.LABEL.ljust(menu.SLOT_BYTES, b"\0")
        live = bytes(menu.STATE_BYTES)
        changed = bytearray(live)
        known = menu.compare_states(slot, live, live, live)
        self.assertEqual(known, dict(plane_bytes=1291398, route_bytes=8192, army_records=500))
        for offset in [start + n - 1 for start, n in menu.PLANES] + [menu.STATE_BYTES - 1]:
            changed[offset] = 1
            with self.assertRaises(ValueError):
                menu.compare_states(slot, live, changed, live)
            changed[offset] = 0
        changed[menu.BUILDING_BASE-4] = 1  # runtime handle after relinking
        menu.compare_states(slot, live, live, changed)
        for offset in (menu.ROUTES, menu.ARMY_BASE+316, menu.BUILDING_BASE-5):
            changed[offset] = 1
            with self.assertRaises(ValueError):
                menu.compare_states(slot, changed, live, live)
            with self.assertRaises(ValueError):
                menu.compare_states(slot, live, live, changed)
            changed[offset] = 0
        with self.assertRaises(ValueError):
            menu.compare_states(slot, live, live[:-1], live)

    def test_dialog_only_changes_one_row_and_repeats_the_last_glyph(self):
        import audit_world200_surface as audit

        empty = bytes(surface.PIXELS)
        typed = bytearray(empty)
        for left, width, n in ((951, 10, 58), (961, 11, 64), (972, 11, 64)):
            for i in range(n):
                typed[(441 + i//width)*1920 + left + i%width] = 1
        listed = typed.copy()
        typed[457*1920+989] = 3
        self.assertEqual(audit.menu_label(empty, typed, listed, 0)["changed_pixels"], [187, 186])
        with self.assertRaises(ValueError):
            audit.menu_label(empty, typed, listed, 1)
        with self.assertRaises(ValueError):
            audit.menu_label(empty, typed, empty, 0)
        listed[441*1920+952] = 0
        with self.assertRaises(ValueError):
            audit.menu_label(empty, typed, listed, 0)

    def test_native_save_and_reload_require_the_selected_row_label_and_both_play_calls(self):
        run = Path("C:/private/run")
        for slot in (0, 3, 9):
            script = surface.commands(run, {0: 1024}, save_slot=slot, slot_menu=True).decode("ascii")
            for forbidden in ("ed @$t18", "ed @$t19+143d", "eb @$t19", "r eip=@$t19+443e0",
                              "r eip=@$t19+44490", "SendInput", "PostMessage"):
                self.assertNotIn(forbidden, script)
            self.assertIn(f"0n{451+22*slot}<<@cl", script)
            self.assertIn("W200_MENU_TYPED", script)
            self.assertIn("restore.state poi(@$t19+1202e4) L?152000; }; gc", script)
            events = (
                "MENU_SAVE", f"MENU_ROW 1 {slot}", "MENU_TYPED", "MENU_WRITE",
                f"SAVED {slot}", "MENU_CLOSED", "MENU_REPAINT", "VIEW saved",
                "MENU_LOAD", "MENU_NAMED", "MENU_HIGHLIGHT", f"MENU_ROW 0 {slot}", "MENU_FOUND",
                "MENU_REQUEST", "MENU_LEAVE", f"LOAD_SLOT {slot}", "RESTORE",
                "LOAD_FACTS", "PLAY", frame(1), "VIEW returned", "DONE",
            )
            log = synthetic().replace("W200_DONE", "\n".join("W200_" + line for line in events))
            parsed = surface.observations(log, False, 0, save_slot=slot, slot_menu=True)
            self.assertEqual(parsed["views"], ["start", "saved", "returned"])
            for line in events:
                with self.assertRaises(ValueError):
                    surface.observations(log.replace("W200_" + line, "W200_WRONG", 1), False, 0,
                                         save_slot=slot, slot_menu=True)
        for options in ({}, dict(save_slot=10), dict(save_slot=0, turns=1), dict(save_slot=1, resume_slot=1)):
            with self.assertRaises(ValueError):
                surface.commands(run, {}, slot_menu=True, **options)

    def commands(self, pan=False, turns=0):
        return surface.commands(Path("C:/private/entry-01"), {0: 1024, 0x17000: 0x21600},
                                pan, turns).decode("ascii")

    def test_preflight_has_no_input_or_turn_shortcut(self):
        script = self.commands()
        self.assertIn("poi(@$peb+8)", script)
        self.assertLess(script.index("initial-00017000.bin (@$t19+0x17000) L?21600"),
                        script.index("bp ("))
        self.assertIn("W200_VIEW start", script)
        for word in ("REVEAL_HUMAN", "END_TURN", "1202fc 1", "r eip=@$t19+0xaa60",
                     "SendInput", "PostMessage", "W200_VIEW returned"):
            self.assertNotIn(word, script)
        with self.assertRaises(ValueError):
            surface.commands(Path("C:/private/name;bad"), {0: 1024})

    def test_routes_are_separate_and_bounded(self):
        pan, stress = self.commands(pan=True), self.commands(turns=50)
        self.assertIn("W200_REVEAL_HUMAN", pan)
        self.assertIn("0n171; ed @$t18+222ec 0n184", pan)
        self.assertNotIn("W200_END_TURN", pan)
        self.assertIn("ed @$t19+1202fc 1", stress)
        self.assertNotIn("W200_REVEAL_HUMAN", stress)
        self.assertNotIn("r eip=@$t19+0xaa60", stress)
        self.assertEqual(stress.count("W200_VIEW "), 2)
        with self.assertRaises(ValueError):
            self.commands(pan=True, turns=1)

    def test_reserve_and_ranges(self):
        self.assertEqual(surface.capacity(125, 1000, 24)["free"], 125)
        with self.assertRaises(ValueError):
            surface.capacity(125, 1000, 25)

        def ranges(*parts):
            rows = [dict(rva=start, bytes=count) for start, count in parts]
            return surface.checked_ranges(dict(probe_contract=dict(checked_ranges=rows)), 8192)

        self.assertEqual(ranges((0, 32), (4096, 4096)), {0: 32, 4096: 4096})
        for invalid in [(), ((0, 0),), ((-1, 2),), ((3, 5),), ((0, 32), (31, 100)),
                        ((0, 8193),), ((0, True),), ((0, 5), (0, 5))]:
            with self.assertRaises(ValueError):
                ranges(*invalid)

    def test_scout_needs_actual_selection_orders_visibility_and_spent_points(self):
        script = surface.commands(Path("C:/private/run"), {0: 1024}, turns=1,
                                  save_slot=3, scout=True).decode("ascii")
        for forbidden in ("REVEAL_HUMAN", "ed @$t18+222e8", "ed @$t18+222ec",
                          "ed @$t1 ", "ed @$t19+111b58", "SendInput", "PostMessage"):
            self.assertNotIn(forbidden, script)
        self.assertIn("by(@$t1+4)!=0", script)
        self.assertIn(".if ((@$t0>=2) & (@$t0<=4))", script)
        for options in ({}, dict(turns=50, conquest=True), dict(turns=2, tactical=True)):
            with self.assertRaises(ValueError):
                surface.commands(Path("C:/private/run"), {0: 1024}, scout=True, **options)
        orders = (
            "SCOUT_CENTER 99 97 85 89 -1", "SCOUT_SEEN 99 97 -1", "SCOUT_PICK",
            "SCOUT_SEEN 99 99 -1", "SCOUT_PLAN 99 97 99 99", "VIEW ordered",
            "SCOUT_SEEN 99 99 -1", f"SCOUT_PATH 2 {0x46363} {0x26263} 0 0",
            "SCOUT_CONFIRM 99 97 36", "SCOUT_ARRIVE 99 99 32 0",
            "SCOUT_SEEN 101 101 -1", "SCOUT_PLAN 99 99 101 101", "SCOUT_SEEN 101 101 -1",
            f"SCOUT_PATH 2 {0x46565} {0x26464} 0 0",
            "SCOUT_CONFIRM 99 99 32", "SCOUT_ARRIVE 101 101 28 0",
        )
        log = synthetic(turns=1).replace("W200_END_TURN", "".join(
            "W200_" + line + "\n" for line in orders) + "W200_END_TURN")
        result = surface.observations(log, False, 1, scout=True)
        self.assertEqual(result["scout_orders"][-1]["to"], [101, 101])
        for bad in (log.replace("W200_SCOUT_PICK\n", ""), log.replace("97 -1\n", "97 0\n"),
                    log.replace("SCOUT_PATH 2", "SCOUT_PATH 1"), log.replace("SCOUT_PATH 2", "SCOUT_PATH 5"),
                    log.replace(str(0x46565), str(0x56565)), log.replace(str(0x26464), str(0x46464)),
                    log.replace(str(0x26464), str(0x26363)), log.replace(str(0x26464), str(0x26666)),
                    log.replace(str(0x46565), str(0x46465)), log.replace("SCOUT_PATH", "MISSING_PATH"),
                    log.replace("101 28 0", "101 32 0"), log.replace("101 28 0", "101 28 1"),
                    log.replace("101 28 0", "102 28 0"), log.replace("99 99 32 0", "99 99 30 0")):
            with self.assertRaises(ValueError):
                surface.observations(bad, False, 1, scout=True)

    def test_minimap_orders_aim_at_the_tile_that_a_click_centers(self):
        # A click centers its tile. The navigation route reads tile (99, 100)
        # at (1780, 123), so both unit routes need the same (1681, 23) origin.
        run = Path("C:/private/run")
        script = surface.commands(run, {0: 1024}, navigate=True).decode("ascii")
        self.assertIn("r @$t2=0n1780; r @$t3=0n123; .echo W200_MAP_POINT 99 100", script)
        scout = surface.commands(run, {0: 1024}, turns=1, scout=True).decode("ascii")
        home = surface.commands(run, {0: 1024}, turns=1, scout=True, home=True,
                                resume_slot=10).decode("ascii")
        for script, count in ((scout, 1), (home, 2)):
            for origin in (1681, 23):
                self.assertEqual(script.count(f"+0n{origin})<<by("), count)

    def test_scout_can_take_a_cheaper_three_step_woodland_detour(self):
        events = [
            "SCOUT_CENTER 49 40 35 32 0", "SCOUT_SEEN 51 42 -1", "SCOUT_PLAN 49 40 51 42",
            "SCOUT_SEEN 51 42 -1", f"SCOUT_PATH 3 {0xF2A33} {0x92A32} {0x42931} 0",
            "SCOUT_CONFIRM 49 40 36", "SCOUT_ARRIVE 51 42 21 0",
            "SCOUT_SEEN 53 44 -1", "SCOUT_PLAN 51 42 53 44", "SCOUT_SEEN 53 44 -1",
            f"SCOUT_PATH 2 {0xD2C35} {0x82B34} 0 0", "SCOUT_CONFIRM 51 42 21",
            "SCOUT_ARRIVE 53 44 8 0",
        ]
        orders = []
        surface.scout_orders(events, 3, False, orders)
        self.assertEqual(events, [])
        self.assertEqual(orders[0]["path"], [[49, 41, 4], [50, 42, 9], [51, 42, 15]])

    def test_missing_layout_tag_rejects_an_otherwise_matching_save(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from src.world200 import generator, landscape

        old = SimpleNamespace(label=surface.slot_label(3), seed=13,
                              generator_revision=generator.GENERATOR_REVISION)
        with tempfile.TemporaryDirectory() as root, patch("src.world200.live_slots.read_slot", return_value=old):
            with self.assertRaisesRegex(ValueError, "generator revision"):
                surface.saved_turn(Path(root), 3, 13, landscape.REVISION)
            self.assertFalse((Path(root) / "3.chdsav").exists())

    def test_saved_scout_needs_matching_camera_owner_occupancy_and_fog(self):
        from types import SimpleNamespace
        import audit_world200_surface as audit
        from src.world200.model import WorldBuffers, WorldLayout
        from src.world200.persistence import ARMY_BASE

        layout = WorldLayout()
        occupancy = bytearray(b"\xff" * layout.occupancy_size)
        fog = bytearray(layout.visibility_size)
        for x, y in ((99, 101), (101, 103)):
            address, mask = layout.visibility_address(0, x, y)
            fog[address] |= mask
        struct.pack_into("<H", occupancy, layout.occupancy_offset(101, 103), 0)
        state = bytearray(ARMY_BASE + 725)
        struct.pack_into("<II", state, 0x222E8, 85, 94)
        struct.pack_into("<H", state, 0x222F6, 19)
        struct.pack_into("<HHBB", state, ARMY_BASE, 101, 103, 0, 3)
        route = dict(frames=[[19, 85, 94]], scout_orders=[dict(start=[99, 101], to=[101, 103])])

        def verify():
            world = WorldBuffers(layout, bytes(560000), bytes(occupancy), bytes(40000), bytes(fog))
            return audit.saved_position(SimpleNamespace(native_state=bytes(state), world=world), route)

        self.assertEqual(verify(), dict(day=19, camera=[85, 94], explored=2, scout=[101, 103], orders=1))
        for blob, offset in ((state, 0x222E8), (state, 0x222F6), (state, ARMY_BASE + 4),
                             (state, ARMY_BASE + 316), (occupancy, layout.occupancy_offset(101, 103))):
            blob[offset] ^= 1
            with self.assertRaises(ValueError):
                verify()
            blob[offset] ^= 1
        fog[address] ^= mask
        with self.assertRaises(ValueError):
            verify()

    def test_return_binding_and_transfer_to_the_last_native_queue(self):
        import world200_home
        route = (
            "HOME_CENTER 108 105 94 97 -1 0", "HOME_SEEN 108 105 -1", "HOME_PICK",
            "HOME_AIM 50 50 36 42 0", "HOME_SEEN 50 50 -1", "HOME_PLAN 108 105 50 50",
            "VIEW ordered", "HOME_SEEN 50 50 -1",
            "HOME_CONFIRM 108 105 36 48 1 0 50 50 60 57 3 60 57",
            "HOME_ADVANCE 102 99 0 42 1 0 50 50 60 57 3 60 57",
        )
        orders = []
        world200_home.order(list(route), 1, orders)
        self.assertEqual(orders[0]["remaining"], 42)
        self.assertEqual(orders[0]["goal"], [50, 50])
        for field in (1, 2, 4, 5, 6, 8, 10, 11):
            events = list(route)
            tokens = events[-2].split()
            tokens[field] = "255"
            events[-2] = " ".join(tokens)
            with self.assertRaises(ValueError):
                world200_home.order(events, 1, [])
        transfer = [
            "HOME_CENTER 62 59 48 51 0 2", "HOME_AIM 50 50 36 42 0", "VIEW ordered",
            "HOME_SEEN 50 50 -1", "HOME_CONFIRM 62 59 36 2 1 0 50 50 60 57 3 60 57",
            "HOME_ADVANCE 56 53 4 6 0 0 0 0 0 0 0 50 50",
        ]
        resumed = []
        world200_home.order(transfer.copy(), 8, resumed)
        self.assertFalse(resumed[0]["planned"])
        self.assertEqual(resumed[0]["after_generation"], 0)
        with self.assertRaises(ValueError):
            world200_home.order(transfer[:-1] + [transfer[-1][:-2] + '51'], 8, [])
        finish = [
            "HOME_CENTER 56 53 42 45 0 6", "HOME_AIM 50 50 36 42 0", "HOME_SEEN 50 50 -1",
            "HOME_CONFIRM 56 53 36 6 0 0 0 0 0 0 0 50 50",
            "HOME_ADVANCE 50 50 8 0 0 0 0 0 0 0 0 50 50",
        ]
        world200_home.order(finish.copy(), 9, resumed)
        self.assertEqual(resumed[-1]["remaining"], 0)
        self.assertEqual(resumed[-1]["to"], [50, 50])

    def test_return_commands_need_a_resumed_human_turn(self):
        run = Path("C:/private/run")
        for options in (dict(turns=3, scout=True), dict(turns=1, resume_slot=10),
                        dict(turns=0, scout=True, resume_slot=10)):
            with self.assertRaises(ValueError):
                surface.commands(run, {0: 1024}, home=True, **options)
        script = surface.commands(run, {0: 1024}, turns=12, scout=True, home=True,
                                  resume_slot=10, save_slot=6).decode("ascii")
        for name in ("HOME_CENTER", "HOME_PICK", "HOME_PLAN", "HOME_CONFIRM", "HOME_ADVANCE"):
            self.assertIn("W200_" + name, script)
        for forbidden in ("REVEAL_HUMAN", "ed @$t18+222e8", "ed @$t18+150000", "ed @$t1 ",
                          "ed @$t19+111b58", "SendInput", "PostMessage"):
            self.assertNotIn(forbidden, script)

    def test_idle_turn_requires_native_cost_comparison_and_matching_refusal(self):
        import world200_home
        route = ["HOME_CENTER 45 35 31 27 0 3", "HOME_AIM 43 32 29 24 0", "VIEW ordered",
                 "HOME_SEEN 43 32 -1", "HOME_SHORT 0 0 5 5",
                 "HOME_WAIT 45 35 0 3 0 0 0 0 0 0 0 43 32"]
        orders = []
        world200_home.order(route.copy(), 33, orders)
        self.assertEqual(orders[0]["remaining"], 3)
        self.assertEqual(orders[0]["next_step_cost"], 5)
        self.assertEqual(orders[0]["start"], orders[0]["to"])
        for marker in ("HOME_SHORT 0 0 5 6", "HOME_SHORT 0 5 5 5", "HOME_SHORT 1 0 5 5",
                       "HOME_SHORT 0 1 5 5", "HOME_SHORT 0 0 0 0"):
            with self.assertRaises(ValueError):
                world200_home.order(route[:-2] + [marker, route[-1]], 33, [])
        for bad in (route[:-1], route[:-2] + [route[-1]], route[:-1] + [route[-1].replace("0 3 ", "0 2 ")]):
            with self.assertRaises(ValueError):
                world200_home.order(bad, 33, [])

    def test_return_marker_must_match_one_whole_destination_sprite(self):
        from unittest.mock import patch
        import audit_world200_surface as audit
        import hd_layout_asset_composition as art

        def glyph(_, index):
            return art.Sprite(64, 64, tuple([index] * 281 + [None] * (4096 - 281)))

        raw = bytearray(surface.PIXELS)
        with patch("modal_primary_surface_audit.resource_member", return_value=b"fixture"), \
                patch.object(art, "decode_sprite", side_effect=glyph):
            self.assertFalse(audit.destination_cross(raw, b"")["exact"])
            for index in (64, 129):
                points = art.sprite_pixels(glyph(None, index), 928, 528)
                for x, y in points:
                    raw[y*1920+x] = index
                self.assertTrue(audit.destination_cross(raw, b"")["exact"])
                raw[528*1920+928] = 193-index  # Opposite version at one pixel.
                self.assertFalse(audit.destination_cross(raw, b"")["exact"])

    def test_exact_four_bands_centered_footer_and_six_cells(self):
        import audit_world200_surface as audit
        from hd_layout_asset_composition import Sprite

        footer = Sprite(324, 15, (12,) * (324 * 15))
        borders = audit.frame.NativeFrame((11,) * (640 * 480), footer, "", "", 0, 0)
        sprites = {i: Sprite(64, 32, (100 + i,) * 2048) for i in range(12)}
        sprites[14] = Sprite(64, 32, (None,) * 2048)
        raw = bytearray([11]) * (1920 * 1080)
        for y in range(1065, 1080):
            start = y * 1920 + 798
            raw[start:start + 324] = bytes([12]) * 324
        for i in range(6):
            for y in range(32):
                start = (1000 + i // 3 * 32 + y) * 1920 + 1696 + i % 3 * 64
                raw[start:start + 64] = bytes([100 + 2 * i]) * 64
        result = audit.inspect_pixels(raw, sprites, borders)
        self.assertTrue(result["all_six_cells_exact"] and result["frame_with_footer_exact"])
        for x, y in ((800, 0), (0, 700), (1919, 100), (1600, 1079), (798, 1065), (1887, 1063)):
            raw[y * 1920 + x] = 0
        result = audit.inspect_pixels(raw, sprites, borders)
        self.assertEqual({k: v["mismatches"] for k, v in result["bands"].items()},
                         dict(top=1, bottom=1, left=1, right=1))
        self.assertFalse(result["footer"]["exact"])
        self.assertEqual([cell["mismatches"] for cell in result["action_bar"]], [0, 0, 0, 0, 0, 1])

    def test_south_strip_excludes_border_and_controls(self):
        import audit_world200_surface as audit

        raw = bytearray([1]) * (1920 * 1080)
        # A uniformly hidden strip is valid. Ignore adjacent HUD samples.
        for x, y in ((31, 1040), (32, 1039), (1696, 1063), (1695, 1064)):
            raw[y * 1920 + x] = 3
        self.assertEqual(audit.measure_south_strip(raw), dict(
            rect=[32, 1040, 1695, 1063], pixels=39936, palette_indices=1,
            index_one_pixels=39936, differences_from_last_row=0))
        raw[1040 * 1920 + 32] = raw[976 * 1920 + 32] = 2
        raw[1063 * 1920 + 1695] = 3
        strip = audit.measure_south_strip(raw)
        self.assertEqual(strip["palette_indices"], 3)
        self.assertEqual(strip["index_one_pixels"], 39934)
        self.assertEqual(strip["differences_from_last_row"], 1)
        with self.assertRaises(ValueError):
            audit.measure_south_strip(raw[:-1])

    def test_pan_observation(self):
        log = synthetic(pan=True)
        self.assertEqual(surface.observations(log, True, 0)["frames"][-1], (1, 171, 184))
        for bad in ("owner=0000ad40", "W200_REVEAL_HUMAN", "x=85", "x=171", "height=200",
                    "W200_INITIAL_SNAPSHOT", "W200_SEED_FACTS", "W200_SCAN_MAP",
                    "W200_PLAY", "W200_DONE", "battle=0"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                surface.observations(log.replace(bad, "missing"), True, 0)

    def test_minimap_route_uses_native_reader_and_checks_all_four_frame_pixels(self):
        body = surface.commands(Path("C:/private/minimap"), {0: 1024}, navigate=True)
        for edit in (b"ed @$t18+222e8", b"ed @$t18+222ec", b"ed @$t19+144cfc", b"ed @$t19+144d00"):
            self.assertNotIn(edit, body)
        self.assertIn(b"+0xdc1f", body)
        self.assertIn(b"+0xdc74", body)
        with self.assertRaises(ValueError):
            surface.commands(Path("C:/private/minimap"), {0: 1024}, navigate=True, save_slot=3)
        moves = [("REVEAL_HUMAN", frame(1))]
        for xy, camera, label in (
                ("99 100", (85, 92), "crossing"), ("-1 15", (85, 92), None),
                ("200 15", (85, 92), None), ("35 -1", (85, 92), None), ("35 200", (85, 92), None),
                ("0 0", (0, 0), "northwest"), ("199 0", (171, 0), "northeast"),
                ("0 199", (0, 184), "southwest"), ("199 199", (171, 184), "far")):
            step = ("MAP_POINT " + xy, frame(1, *camera))
            moves.append(step + ("VIEW " + label,) if label else step)
        body = "\n".join("W200_" + line for step in moves for line in step)
        log = synthetic().replace("W200_DONE", body + "\nW200_DONE")
        route = surface.observations(log, False, 0, navigate=True)
        self.assertEqual(len(route["frames"]), 11)
        for malformed in (log.replace("x=85", "x=86"), log.replace("y=184", "y=183"),
                          log.replace("MAP_POINT 35 -1", "MAP_POINT 35 1")):
            with self.assertRaises(ValueError):
                surface.observations(malformed, False, 0, navigate=True)

    def test_castle_requires_tile_selection_overview_and_same_camera_on_return(self):
        body = surface.commands(Path("C:/private/castle"), {0: 1024}, castle=True)
        self.assertIn(b"@$t19+84a0", body)
        self.assertIn(b"/castle.indexed8 @$t16 L?4b000", body)
        self.assertIn(b"/castle-primary.indexed8 poi(@$t17+5c) L?1fa400", body)
        self.assertNotIn(b"r eip=@$t19+22180", body)
        for conflict in (dict(turns=1), dict(navigate=True), dict(resume_slot=10), dict(save_slot=0)):
            with self.assertRaises(ValueError):
                surface.commands(Path("C:/private/castle"), {0: 1024}, castle=True, **conflict)
        steps = (*surface.CASTLE_EVENTS, frame(1), "VIEW returned", "DONE")
        log = synthetic().replace("W200_DONE", "\n".join("W200_" + line for line in steps))
        route = surface.observations(log, False, 0, castle=True)
        self.assertTrue(route["castle_return"])
        for bad in (log.replace("CASTLE_ESCAPE", "CASTLE_OVERVIEW"),
                    log.replace("W200_CASTLE_SEEN", ""), log.replace("x=12", "x=13", 1)):
            with self.assertRaises(ValueError):
                surface.observations(bad, False, 0, castle=True)

    def test_revealed_castle_visit_has_to_repaint_the_partial_last_row(self):
        import audit_world200_surface as audit
        run = Path("C:/private/castle")
        plain = surface.commands(run, {0: 1024}, castle=True)
        body = surface.commands(run, {0: 1024}, castle=True, reveal=True)
        self.assertNotIn(b"REVEAL_HUMAN", plain)
        self.assertLess(body.index(b"r eip=@$t19+ed70"), body.index(b"/revealed.indexed8"))
        self.assertLess(body.index(b"/revealed.indexed8"), body.index(b"r eip=@$t19+84a0"))
        with self.assertRaises(ValueError):
            surface.commands(run, {0: 1024}, reveal=True)
        steps = ("REVEAL_HUMAN", frame(1), frame(1), "VIEW revealed", *surface.CASTLE_EVENTS,
                 frame(1), "VIEW returned", "DONE")
        log = synthetic().replace("W200_DONE", "\n".join("W200_" + line for line in steps))
        self.assertEqual(surface.observations(log, False, 0, castle=True, reveal=True)["views"],
                         ["start", "revealed", "returned"])
        with self.assertRaises(ValueError):
            surface.observations(log, False, 0, castle=True)
        with self.assertRaises(ValueError):
            surface.observations(log.replace("W200_REVEAL_HUMAN", ""), False, 0, castle=True, reveal=True)

        ground = bytearray([1]) * surface.PIXELS
        self.assertFalse(audit.rows_after_castle(ground, ground)["exact"])
        ground[1920*1040+32:1920*1040+1696] = bytes([7]) * 1664
        ground[1920*1064+32] = 3  # The bottom frame band is measured elsewhere.
        after = bytearray(ground)
        after[1920*1064+32] = 4
        self.assertEqual(audit.rows_after_castle(ground, after),
                         dict(pixels=1664*24, revealed=1664, mismatches=0, exact=True))
        after[1920*1040+32:1920*1040+1696] = bytes(1664)
        self.assertEqual(audit.rows_after_castle(ground, after)["mismatches"], 1664)
        self.assertFalse(audit.rows_after_castle(ground, after)["exact"])

    def test_water_in_the_partial_last_row_shows_one_of_its_own_pictures(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        import audit_world200_surface as audit

        def paint(raw, column, value, rows=24):
            raw = bytearray(raw)
            for y in range(1040, 1040 + rows):
                raw[1920*y + 32 + 64*column:1920*y + 96 + 64*column] = bytes([value]) * 64
            return bytes(raw)

        # Column 3 is water that shows its third picture, column 25 water below an overlay and a road.
        words = [[4] * 40000, [0xFFFF] * 40000, [0xFFFF] * 40000]
        for column, tile in ((3, 597), (25, 610), (26, 595)):
            words[0][(70 + 16) * 200 + 50 + column] = tile
        words[1][(70 + 16) * 200 + 75], words[2][(70 + 16) * 200 + 75] = 700, 701
        world = SimpleNamespace(theme=0, width=200, **{name: struct.pack("<40000H", *row) for name, row in
                                                       zip(("terrain", "overlay", "roads"), words)})

        def picture(sheet, word):
            self.assertEqual(sheet, b"sheet")
            half = 64 * 12
            pixels = {700: (200,) * 64 + (None,) * (64 * 63), 701: (None,) * half + (201,) * half}.get(word, (word % 100,) * 4096)
            return SimpleNamespace(width=64, height=len(pixels) // 64, pixels=pixels)

        with patch.object(audit, "decode_sprite", picture), \
                patch.object(audit, "resource_member", lambda data, name: b"sheet" if name == "BACKGR1.S32" else None):
            water = audit.water_pictures(b"resource", world, 50, 70)
        self.assertEqual({k: len(v) for k, v in water.items()}, {3: 8, 25: 8})  # Column 26 lies under the buttons.
        self.assertEqual(water[3], {bytes([n]) * 1536 for n in range(95, 100)} | {bytes([n]) * 1536 for n in range(3)})
        self.assertEqual({(cell[0], cell[64], cell[-1]) for cell in water[25]}, {(200, n, 201) for n in range(3, 11)})

        before = paint(bytes([7]) * surface.PIXELS, 3, 97)
        still = {3: water[3]}
        for n in (95, 97, 2):  # The first, the same and the last picture of the cycle.
            self.assertEqual(audit.rows_after_castle(before, paint(before, 3, n), still),
                             dict(pixels=1664*24, revealed=1664*24, exact=True, mismatches=0, water_cells=1, water_cells_right=1))
        # A picture of another cycle, a cell that was painted in part, and changed ground beside the water.
        for bad in (paint(before, 3, 3), paint(paint(before, 3, 97), 3, 95, rows=12), paint(before, 4, 8, rows=1)):
            self.assertFalse(audit.rows_after_castle(before, bad, still)["exact"])
        self.assertFalse(audit.rows_after_castle(before, paint(before, 3, 95))["exact"])  # recipes before v8
        self.assertEqual(audit.BEFORE_PAGES[-1], "world200_completehd_1080_v7")

    def test_keep_visit_borrows_the_building_kind_until_the_window_closes(self):
        run = Path("C:/private/keep")
        castle = surface.commands(run, {0: 1024}, castle=True)
        body = surface.commands(run, {0: 1024}, castle=True, keep=True)
        for site in (b"0x4120f)", b"0x411f9)", b"0x1ed00)"):
            self.assertIn(b"bp (@$t19+" + site, body)
            self.assertNotIn(b"bp (@$t19+" + site, castle)
        for site in (b"0x2239f)", b"0x223cb)", b"0x224b7)", b"0x1ed6f)"):
            self.assertIn(b"bp (@$t19+" + site, castle)
            self.assertNotIn(b"bp (@$t19+" + site, body)
        self.assertNotIn(b"eb @$t1+4", castle)
        self.assertNotIn(b"castle.indexed8", body)
        self.assertLess(body.index(b"eb @$t1+4 0; "), body.index(b"r eip=@$t19+84a0"))
        self.assertLess(body.index(b"/keep-primary.indexed8"),
                        body.index(b"eb @$t1+4 2; ed @$t19+143c84 1"))
        with self.assertRaises(ValueError):
            surface.commands(run, {0: 1024}, keep=True)
        steps = (*surface.KEEP_EVENTS, frame(1), "VIEW returned", "DONE")
        log = synthetic().replace("W200_DONE", "\n".join("W200_" + line for line in steps))
        self.assertEqual(surface.observations(log, False, 0, castle=True, keep=True)["views"],
                         ["start", "keep", "returned"])
        for bad, options in ((log, {}), (log, dict(keep=True, reveal=True)),
                             (log.replace("W200_KEEP_REPAINT", ""), dict(keep=True)),
                             (log.replace("KEEP_BACK", "CASTLE_BACK"), dict(keep=True))):
            with self.assertRaises(ValueError):
                surface.observations(bad, False, 0, castle=True, **options)
        self.assertEqual(surface.requested_views(False, 0, castle=True, reveal=True, keep=True),
                         ("start", "revealed", "keep", "returned"))

    def test_only_the_pointer_may_stay_on_the_screen_after_a_window_closed(self):
        import audit_world200_surface as audit

        def paint(raw, left, top, right, bottom):
            raw = bytearray(raw)
            for y in range(top, bottom):
                raw[1920*y+left:1920*y+right] = bytes([9]) * (right - left)
            return bytes(raw)

        back, window, former = bytes([5]) * surface.PIXELS, (840, 400, 1100, 652), (200, 100, 460, 352)
        self.assertEqual(window, (*audit.KEEP, *(a + b for a, b in zip(audit.KEEP, audit.KEEP_SIZE))))
        pointer = paint(back, 1, 1, 30, 28)
        self.assertEqual(audit.screen_only(back, back), dict(pixels=0, bounds=None, pointer_only=True))
        self.assertEqual(audit.screen_only(back, paint(pointer, *audit.CAPTION)),
                         dict(pixels=29 * 27, bounds=[1, 1, 30, 28], pointer_only=True))
        self.assertTrue(audit.screen_only(back, paint(pointer, *window), window)["window_open"])
        for place in (back, paint(pointer, *former)):
            self.assertFalse(audit.screen_only(back, place, window)["window_open"])
        # No repaint at all, a repaint without the last row, and one at the former place.
        for rest in (window, (840, 651, 1100, 652), former):
            self.assertFalse(audit.screen_only(back, paint(pointer, *rest))["pointer_only"])
        with self.assertRaises(ValueError):
            audit.screen_only(back, back[:-1])

    def test_a_session_passes_only_with_an_intact_map_and_a_clean_screen(self):
        import audit_world200_surface as audit
        intact = dict(all_six_cells_exact=True, frame_with_footer_exact=True)
        clean = dict(screen_only=dict(pointer_only=True))
        # The pointer may cover the frame on the screen. That is no fault of the map.
        views = {"start": intact, "start-primary": dict(clean, frame_with_footer_exact=False),
                 "returned": dict(intact, rows_after_castle=dict(exact=True)), "returned-primary": clean}
        self.assertTrue(audit.acceptable(views))
        for name, change in (("start", dict(all_six_cells_exact=False)), ("returned", dict(frame_with_footer_exact=False)),
                             ("returned", dict(rows_after_castle=dict(exact=False))),
                             ("returned-primary", dict(screen_only=dict(pointer_only=False))),
                             ("returned-primary", dict(screen_only=dict(pointer_only=True, window_open=False))),
                             ("start-primary", dict(destination_cross=dict(exact=False)))):
            self.assertFalse(audit.acceptable(dict(views, **{name: dict(views[name], **change)})), name)
        self.assertFalse(audit.acceptable({"start": intact}))
        self.assertFalse(audit.acceptable({"start": intact, "start-primary": intact}))

    def test_an_earlier_session_is_graded_against_its_own_recipe(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from src.world200 import candidate as recipe
        image = b"an earlier build"
        *_, (revision, earlier), _ = recipe.RECIPES.items()
        meta = dict(candidate_sha256=surface.digest(image), recipe_revision=revision, resolution="1920x1080",
                    stage=earlier.stage, parent_sha256=earlier.parent.CANDIDATE_SHA256, resume_slot=None)
        layout = SimpleNamespace(image_base=0x400000, image_size=4096, sections=[
            SimpleNamespace(name=b".w2code"), SimpleNamespace(name=b".w2data")])
        with tempfile.TemporaryDirectory() as tmp, patch.object(recipe, "_identity") as identity, \
                patch.object(surface, "inspect_pe", return_value=layout), \
                patch.object(surface, "checked_ranges", return_value={}):
            folder = Path(tmp)
            (folder / surface.EXE).write_bytes(image)
            (folder / "world200.json").write_text(json.dumps(meta), encoding="ascii")
            with self.assertRaisesRegex(ValueError, "newest recipe"):
                surface.candidate(folder, meta["candidate_sha256"])
            self.assertEqual(surface.candidate(folder, meta["candidate_sha256"], current=False)[:2], (image, meta))
            self.assertEqual(identity.call_count, 2)  # It checks the recipe entry of the build in both cases.
            with self.assertRaises(ValueError):
                surface.candidate(folder, "0" * 64, current=False)

    def test_castle_center_and_outer_pixels_are_separate_from_map_cells(self):
        import audit_world200_surface as audit
        scene = bytearray(1920 * 1080)
        scene[300*1920+640] = scene[779*1920+1279] = 9
        scene[2*1920] = 2
        scene[-1] = 2
        data = audit.castle_metrics(bytes(640 * 480), scene)
        self.assertEqual(data["different_pixels"], 2)
        self.assertEqual(data["outside_nonzero"], 2)
        self.assertEqual(data["difference_bounds"], [0, 0, 640, 480])
        self.assertEqual(data["outer_edge_nonzero"], dict(top=0, bottom=1, left=1, right=1))
        with self.assertRaises(ValueError):
            audit.castle_metrics(bytes(640 * 480), scene[:-1])

    def test_field_dimensions_come_from_the_loaded_terrain(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "arena-header.bin"
            for size in (1, 16, 20):
                header = bytearray(0x330)
                if size < 20:
                    struct.pack_into("<h", header, size * 40, -1)
                struct.pack_into("<4I", header, 0x320, 7, size, 0, 0)
                path.write_bytes(header)
                self.assertEqual(surface.arena_size(root)["columns"], size)
                for bad in ((7, 0, 0, 0), (7, size + 1, 0, 0), (6, size, 0, 0), (7, size, 0, 1)):
                    struct.pack_into("<4I", header, 0x320, *bad)
                    path.write_bytes(header)
                    with self.assertRaises(ValueError):
                        surface.arena_size(root)

    def test_tactical_battle_requires_real_field_ownership_and_the_full_return(self):
        body = surface.commands(Path("C:/private/field"), {0: 1024}, turns=2, tactical=True)
        self.assertIn(b"@$t19+2d560", body)
        self.assertIn(b"@$t19+2dab0", body)
        self.assertNotIn(b"ed @$t18+22313", body)
        with self.assertRaises(ValueError):
            surface.commands(Path("C:/private/field"), {0: 1024}, tactical=True)
        plain = synthetic(turns=2, day=34)
        seq = "\n".join(f"W200_TACTICAL_{step}" for step in surface.TACTICAL_EVENTS)
        anchor = "W200_AI_CALL player=1 day=35"
        log = plain.replace(anchor, anchor + "\n" + seq)
        route = surface.observations(log, False, 2, tactical=True)
        self.assertEqual(tuple(route["tactical"]), surface.TACTICAL_EVENTS)
        for bad in (plain, log.replace("TACTICAL_RETREAT", "TACTICAL_YES"),
                    log.replace("W200_TACTICAL_RELEASE", ""), plain.replace(anchor, seq + "\n" + anchor)):
            with self.assertRaises(ValueError):
                surface.observations(bad, False, 2, tactical=True)
        with self.assertRaises(ValueError):
            surface.observations(log, False, 2)

    def test_human_ai_round_trip_includes_every_day(self):
        for day in (0, 1, 33):
            for turns in (1, 50):
                log = synthetic(day=day, turns=turns)
                observed = surface.observations(log, False, turns)
                self.assertEqual(observed["ai_returns"], turns)
                self.assertEqual(observed["end_turns"], turns + int(day == 0))
                self.assertEqual(observed["frames"][-1][0], day + turns + int(day == 0))
        log = synthetic(day=1, turns=50)
        for malformed in (log.replace("W200_AI_RETURN player=1 day=23", ""),
                          log.replace("W200_NEXT player=1 day=32", "W200_NEXT player=0 day=32"),
                          log.replace("W200_DONE", "W200_AV\nW200_DONE"),
                          log.replace("W200_VIEW returned", "W200_VIEW start")):
            with self.assertRaises(ValueError):
                surface.observations(malformed, False, 50)


if __name__ == "__main__":
    unittest.main()
