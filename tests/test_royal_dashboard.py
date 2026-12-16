import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
import server, royal_dashboard as d, royal_panel

class DashboardTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(server,"DATA",Path(tmp.name));p.start();self.addCleanup(p.stop)
        server.init()

    def test_calendar_zero_fill_and_status(self):
        with server.db() as c:
            for i,status,day in [(1,"done","2026-12-10"),(2,"error","2026-12-10"),(3,"stopped","2026-12-16"),(4,"done","2026-12-09")]:
                c.execute("INSERT INTO royal_experience(event_id,intent,complexity,status,model,agent,skill,created) VALUES(?,?,?,?,?,?,?,?)",(str(i),"work","normal",status,"a","","",day+" 10:00:00"))
            x=d.metrics(c,7,date(2026,12,16))
            self.assertEqual(len(x["series"]),7)
            self.assertEqual(x["totals"],{"total":3,"completed":1,"errors":1,"stopped":1})
            self.assertEqual(x["series"][1]["total"],0)
            self.assertIsNone(x["timing"][0]["ms"])

    def test_latency_uses_only_completed(self):
        with server.db() as c:
            for i,status,ms in [(1,"done",200),(2,"done",400),(3,"error",900)]:
                c.execute("INSERT INTO personality_reflections(event_id,model,agent,skill,status,chars,address_present,elapsed_ms,created) VALUES(?,?,?,?,?,?,?,?,?)",(str(i),"a","","",status,0,0,ms,"2026-12-16 10:00:00"))
            x=d.metrics(c,7,date(2026,12,16))
            self.assertEqual(x["timing"][-1]["ms"],300)
            self.assertEqual(x["timing"][-1]["samples"],2)

    def test_panel_is_local_and_period_validated(self):
        with patch.object(server,"cloud",side_effect=AssertionError("unexpected cloud")):
            with server.db() as c:
                for days in (7,30,90):
                    self.assertEqual(len(royal_panel.read(c,"development",days=days)["dashboard"]["series"]),days)
                with self.assertRaises(ValueError):royal_panel.read(c,"identity",days=100)
                self.assertIn("role_period",royal_panel.read(c,"agents"))

if __name__=="__main__":
    unittest.main()
