import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import server, royal_panel, queen, royal_dialogue

class CompactTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(server,"DATA",Path(tmp.name));p.start();self.addCleanup(p.stop)
        server.init()

    def test_grouped_views_preserve_data(self):
        with patch.object(server,"cloud",side_effect=AssertionError("unexpected cloud call")):
            with server.db() as c:
                queen.record(c,"a",{},"done","задача: Атлас = SQLite",1)
                overview=royal_panel.read(c,"overview",days=7)
                self.assertEqual(len(overview["dashboard"]["series"]),7)
                self.assertIn("traits",overview)
                self.assertIn("analytics",overview)
                self.assertEqual(len(royal_panel.read(c,"memory")["goals"]),1)
                tools=royal_panel.read(c,"tools","developer","code")
                self.assertEqual(tools["agent_data"]["selected"],"developer")
                self.assertEqual(tools["skill_data"]["selected"],"code")
                self.assertIn("roles",royal_panel.read(c,"agents"))

if __name__=="__main__":
    unittest.main()
