import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
import server, royal_panel, royal_dashboard

class MinimalTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(server,"DATA",Path(tmp.name));p.start();self.addCleanup(p.stop)
        server.init()

    def test_auto_period(self):
        with server.db() as c:
            today=date(2026,12,16)
            self.assertEqual(royal_dashboard.auto_period(c,today),90)
            for i in range(14):
                c.execute("INSERT INTO royal_experience(event_id,intent,complexity,status,model,agent,skill,created) VALUES(?,?,?,?,?,?,?,?)",(str(i),"work","normal","done","a","","","2026-12-16 10:00:00"))
                if i==4:self.assertEqual(royal_dashboard.auto_period(c,today),30)
            self.assertEqual(royal_dashboard.auto_period(c,today),7)

    def test_conditional_snapshot(self):
        with patch.object(server,"cloud",side_effect=AssertionError("unexpected cloud call")):
            with server.db() as c:
                a=royal_panel.response(c,"overview",days=7)
                b=royal_panel.response(c,"overview",days=7,known=a["revision"])
                self.assertEqual(b,{"revision":a["revision"],"unchanged":True})
                c.execute("INSERT INTO messages(role,content) VALUES('user','test')")
                changed=royal_panel.response(c,"overview",days=7,known=a["revision"])
                self.assertNotEqual(changed["revision"],a["revision"])
                self.assertEqual(changed["dashboard"]["message_count"],1)

if __name__=="__main__":
    unittest.main()
