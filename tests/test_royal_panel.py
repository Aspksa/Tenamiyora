import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import server, royal_panel, royal_dialogue, personality, queen

class RoyalPanelTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(server,"DATA",Path(tmp.name));p.start();self.addCleanup(p.stop)
        server.init()

    def test_all_tabs_are_local_and_bounded(self):
        with patch.object(server,"cloud",side_effect=AssertionError("unexpected cloud call")):
            with server.db() as c:
                for tab in royal_panel.TABS:
                    data=royal_panel.read(c,tab,"developer","code")
                    self.assertEqual(data["name"],personality.NAME)
                    self.assertIn("state",data)
                self.assertEqual(royal_panel.read(c,"agents","developer")["selected"],"developer")
                self.assertEqual(royal_panel.read(c,"skills","","code")["selected"],"code")
                with self.assertRaises(ValueError):
                    royal_panel.read(c,"invalid")

    def test_style_persists_and_reset_preserves_memory(self):
        initial=personality.system_prompt()
        with server.db() as c:
            queen.record(c,"event",{},"done","мой проект: Atlas = Python",1)
            result=royal_panel.save_style(c,{"settings":{"pride":"high","address":"ты","humor":"off"}})
            self.assertEqual(result["pride"],"high")
            self.assertEqual(result["address"],"ты")
        server.init()
        with server.db() as c:
            self.assertEqual(royal_dialogue.settings(c)["humor"],"off")
            self.assertIn("Без шуток",royal_dialogue.context(c,"лисичка"))
            result=royal_panel.save_style(c,{"reset":True})
            self.assertEqual(result,royal_dialogue.DEFAULTS)
            self.assertEqual(royal_panel.read(c,"memory")["counts"]["active"],1)
            self.assertEqual(queen.snapshot(c)["turns"],1)
        self.assertEqual(personality.system_prompt(),initial)

    def test_invalid_changes_are_atomic(self):
        with server.db() as c:
            for body in ({"settings":{"pride":"high","identity":"other"}},
                         {"settings":{"humor":[]}},
                         {"reset":True,"settings":{"pride":"high"}}):
                with self.assertRaises(ValueError):
                    royal_panel.save_style(c,body)
                self.assertEqual(royal_dialogue.settings(c),royal_dialogue.DEFAULTS)

if __name__=="__main__":
    unittest.main()
