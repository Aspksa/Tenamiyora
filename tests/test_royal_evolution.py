import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import server, royal_evolution as e, royal_panel, queen, personality

class EvolutionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(server,"DATA",Path(tmp.name));p.start();self.addCleanup(p.stop)
        server.init()

    def test_intent_does_not_change_raw_message(self):
        self.assertEqual(e.intent("Далше"),"continuation")
        self.assertEqual(e.intent("1 2 3"),"selection")
        self.assertEqual(e.intent("Перепиши текст"),"revision")
        self.assertEqual(e.intent("Сравни модели"),"comparison")
        self.assertEqual(e.complexity("Сравни модели"),"complex")
        self.assertEqual(e.normalize_intent("Мой проект X7"),"мой проект x7")

    def test_feedback_targets_previous_answer(self):
        with server.db() as c:
            c.execute("INSERT INTO messages(id,role,content) VALUES(1,'assistant','first')")
            c.execute("INSERT INTO messages(id,role,content) VALUES(2,'user','не то')")
            c.execute("INSERT INTO messages(id,role,content) VALUES(3,'assistant','second')")
            for _ in range(2):
                e.record(c,"event","не то","second",2,3,"done",{"model":"a","_composer":{"agent":"reviewer","skill":"code"}})
            rows=e.recent_feedback(c)
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]["target_id"],1)
            self.assertEqual(e.analytics(c)["models"][0]["total"],1)
        server.init()
        with server.db() as c:
            self.assertEqual(e.analytics(c)["agents"][0]["name"],"reviewer")

    def test_local_panel_and_graph(self):
        with patch.object(server,"cloud",side_effect=AssertionError("unexpected cloud")):
            with server.db() as c:
                queen.record(c,"a",{},"done","мой проект: Atlas = Python SQLite",1)
                queen.record(c,"b",{},"done","задача: Atlas = Python SQLite",2)
                graph=royal_panel.read(c,"memory")["graph"]
                self.assertEqual(len(graph["nodes"]),2)
                self.assertEqual(len(graph["links"]),1)
                self.assertIn("models",royal_panel.read(c,"development")["analytics"])

    def test_stopped_and_error_are_not_success(self):
        with server.db() as c:
            for i,status in enumerate(("done","error","stopped")):
                e.record(c,str(i),"код","",i,i+1,status,{"model":"a"})
            r=e.analytics(c)["models"][0]
            self.assertEqual((r["total"],r["completed"],r["errors"],r["stopped"]),(3,1,1,1))

    def test_cached_identity(self):
        self.assertIs(personality.system_prompt(),personality.system_prompt())
        self.assertIn("двадцатью хвостами",personality.system_prompt())

if __name__=="__main__":
    unittest.main()
