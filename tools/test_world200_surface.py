#!/usr/bin/env python3
"""Source-only checks for World200 hidden capture. No game, debugger or asset access."""

from pathlib import Path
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
