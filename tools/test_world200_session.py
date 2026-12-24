"""Synthetic skirmish receipts. Never create a process or touch the installation."""

from pathlib import Path
import unittest

from test_world200_surface import synthetic
from world200_surface import commands, observations, slot_label


class SessionContract(unittest.TestCase):
    def script(self, **kw):
        return commands(Path("C:/private/World200"), {0: 512}, **kw).decode("ascii")

    def test_native_save_and_resume_are_explicit_and_bounded(self):
        for slot in (0, 3, 10):
            script = self.script(resume_slot=10, save_slot=slot, turns=2)
            self.assertIn("W200_LOAD_SLOT", script)
            self.assertIn(f"W200_SAVED {slot}", script)
            self.assertEqual(len(slot_label(slot)), 16)
            self.assertIn("r eip=@$t19+443e0", script)
            self.assertNotIn("W200_REVEAL_HUMAN", script)
            self.assertNotIn("gc }; .if", script)
        for kw in (dict(turns=51), dict(turns=-1), dict(turns=True), dict(save_slot=11),
                   dict(resume_slot=-1), dict(save_slot=0, pan=True), dict(turns=5, conquest=True),
                   dict(turns=50, conquest=True, save_slot=1)):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                self.script(**kw)

    def test_resume_never_masquerades_as_a_new_world(self):
        log = synthetic(day=34, turns=2).replace(
            "W200_SCAN_MAP\nW200_MINIMAP\nW200_SEED_FACTS\nW200_CENTER_VIEW",
            "W200_LOAD_SLOT 10\nW200_RESTORE\nW200_LOAD_FACTS\nW200_MINIMAP"
        ).replace("W200_DONE", "W200_SAVED 4\nW200_DONE")
        observed = observations(log, False, 2, save_slot=4, resume_slot=10)
        self.assertEqual([f[0] for f in observed["frames"]], [34, 35, 36])
        for bad in (dict(), dict(save_slot=4), dict(save_slot=4, resume_slot=9),
                    dict(resume_slot=10), dict(save_slot=5, resume_slot=10)):
            with self.assertRaises(ValueError):
                observations(log, False, 2, **bad)

    def test_conquest_requires_both_predicate_and_free_game_result(self):
        base = synthetic(turns=2)
        for kind, score in (("DEFEAT", "1 victory=0"), ("VICTORY", "0 victory=1")):
            end = (f"W200_END_TURN player=0 day=3\nW200_{kind} day=3\nW200_VIEW returned\n"
                   f"W200_ENDING player=0 day=3\nW200_{kind}_RETURN\nW200_RESULT defeat={score}\nW200_FREE_GAME\n"
                   "W200_CLEANUP\nW200_DONE")
            log = base.replace("W200_VIEW returned\nW200_DONE", end)
            result = observations(log, False, 50, conquest=True)
            self.assertEqual(result["human_outcome"], kind)
            self.assertEqual(result["ai_returns"], 2)
            for before in (kind + " day=3", "ENDING player=0", kind + "_RETURN", "W200_FREE_GAME",
                           "W200_CLEANUP", "defeat=" + score, "AI_RETURN player=1 day=1"):
                with self.assertRaises(ValueError):
                    observations(log.replace(before, "missing"), False, 50, conquest=True)
            with self.assertRaises(ValueError):
                observations(log, False, 50)

    def test_automatic_battle_sync_and_warning_provenance(self):
        log = synthetic(turns=2)
        log = log.replace("W200_BANNER_ACK\nW200_NEXT player=0 day=2",
                          "W200_BANNER_ACK\nW200_DECLINE_PROPOSAL player=0 day=2\n"
                          "W200_NEXT player=0 day=2\nW200_NOTICE_ACK caller=00045974 player=0 day=2")
        log = log.replace("W200_AI_RETURN player=1 day=2",
                          "W200_AUTO_DECISION caller=0001ba67 player=1 day=2\n"
                          "W200_AUTO_CALL player=1 day=2\nW200_AUTO_RETURN player=1 day=2\n"
                          "W200_AI_RETURN player=1 day=2")
        result = observations(log, False, 2)
        self.assertEqual(len(result["combat"]), 3)
        self.assertEqual(len(result["declined_proposals"]), 1)
        self.assertEqual(len(result["castle_warnings"]), 1)
        for old, new in (("0001ba67", "0001ba68"), ("00045974", "00000000"),
                         ("AUTO_RETURN player=1", "AUTO_RETURN player=0"),
                         ("W200_AUTO_CALL player=1 day=2\n", ""),
                         ("DECLINE_PROPOSAL player=0 day=2", "DECLINE_PROPOSAL player=0 day=1")):
            with self.assertRaises(ValueError):
                observations(log.replace(old, new), False, 2)


if __name__ == "__main__":
    unittest.main()
