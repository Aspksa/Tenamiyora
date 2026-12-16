import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import time
import server, royal_growth as g, royal_voice as v, royal_dialogue as rd, queen, living_memory as lm, freefirst

class MindTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(server,"DATA",Path(tmp.name));p.start();self.addCleanup(p.stop)
        server.init()
        server.save_config({"api_key":"test-key","model":"paid"})

    def test_logic_growth_free_only_and_scoped(self):
        with server.db() as c:
            for i in range(5):
                u=c.execute("INSERT INTO messages(role,content) VALUES('user','Проверь код')").lastrowid
                a=c.execute("INSERT INTO messages(role,content) VALUES('assistant','Ответ')").lastrowid
                v.store(c,u,a,v.plan(c,"Проверь код",u))
                c.execute("INSERT INTO royal_experience(event_id,source_id,answer_id,intent,complexity,status,model,agent,skill) VALUES(?,?,?,'work','normal','done','paid','','')",(str(i),u,a))
                if i<2:
                    feedback=c.execute("INSERT INTO messages(role,content) VALUES('user','ошибка в рассуждении')").lastrowid
                    c.execute("INSERT INTO royal_feedback(event_id,target_id,source_id,kind) VALUES(?,?,?,'style')",("f"+str(i),a,feedback))
            self.assertIn({"mode":"work","code":"verify","count":2},g.evidence(c))
        freefirst.store(server,"available_models",{"checked":time.time(),"cards":[{"id":"free/model","role":"llm","context":100,"features":[]}]})
        with patch.object(freefirst,"prices",return_value={"ok":True,"ids":["free/model"]}),patch.object(server,"cloud",return_value={"choices":[{"message":{"content":'{"mode":"work","code":"verify"}'}}]}) as cloud:
            self.assertTrue(g.run_once(server))
            self.assertEqual(cloud.call_args.args[1]["model"],"free/model")
            self.assertNotIn("ошибка в рассуждении",str(cloud.call_args.args[1]))
        with server.db() as c:
            self.assertIn("verify",[code for code,_ in g.active(c,"work",rd.settings(c))])
            self.assertFalse(g.active(c,"royal",rd.settings(c)))
            self.assertEqual(g.snapshot(c)["domains"]["reasoning"],1)

    def test_conflict_contains_both_values_and_sources(self):
        with server.db() as c:
            queen.put_fact(c,"project","atlas","Python",1)
            queen.put_fact(c,"project","atlas","JavaScript",2)
            result=queen.context(c,"Проект Atlas",{})
            self.assertIn("Python",result)
            self.assertIn("JavaScript",result)
            self.assertIn("source_id",result)
            self.assertEqual(lm.health(c)["conflicts"],1)

    def test_maintenance_preserves_memory(self):
        with server.db() as c:
            mid=lm.put(c,"Знание об Атласе","context",80)
            c.execute("INSERT INTO memory_links VALUES(?,?,.5)",(mid,999))
            c.execute("INSERT INTO memory_meta VALUES(999,'context',50)")
            c.execute("INSERT INTO messages(role,content) VALUES('user','Не удалять')")
            lm.maintain(c)
            self.assertEqual(lm.health(c)["memories"],1)
            self.assertEqual(lm.health(c)["links"],0)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM messages").fetchone()[0],1)

if __name__=="__main__":
    unittest.main()
