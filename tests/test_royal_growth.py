import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import time
import server, royal_growth as g, royal_voice as v, royal_dialogue as rd, freefirst

class GrowthTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(server,"DATA",Path(tmp.name));p.start();self.addCleanup(p.stop)
        server.init()
        server.save_config({"api_key":"test-key","model":"paid"})
        with server.db() as c:
            for i in range(5):
                u=c.execute("INSERT INTO messages(role,content) VALUES('user','Привет')").lastrowid
                a=c.execute("INSERT INTO messages(role,content) VALUES('assistant','Здравствуйте, хозяин. Чем могу помочь?')").lastrowid
                v.store(c,u,a,v.plan(c,"Привет",u))
                c.execute("INSERT INTO royal_experience(event_id,source_id,answer_id,intent,complexity,status,model,agent,skill) VALUES(?,?,?,'greeting','short','done','paid','','')",(str(i),u,a))

    def test_free_only_and_persistent_rule(self):
        freefirst.store(server,"available_models",{"checked":time.time(),"cards":[{"id":"free/model","role":"llm","context":100,"features":[]},{"id":"paid/model","role":"llm","context":200,"features":[]}]})
        with patch.object(freefirst,"prices",return_value={"ok":True,"ids":["free/model"]}),patch.object(server,"cloud",return_value={"choices":[{"message":{"content":'{"mode":"royal","code":"questions"}'}}]}) as cloud:
            self.assertTrue(g.run_once(server))
            payload=cloud.call_args.args[1]
            self.assertEqual(payload["model"],"free/model")
            self.assertNotIn("Здравствуйте",str(payload))
            self.assertFalse(g.run_once(server))
            self.assertEqual(cloud.call_count,1)
        server.init()
        with server.db() as c:
            self.assertIn("questions",[code for code,_ in g.active(c,"royal",rd.settings(c))])
            self.assertIn("Не заканчивай реплику вопросом",v.context(c,"Привет",{}))
            self.assertFalse(g.active(c,"work",rd.settings(c)))
        self.assertEqual(server.config()["model"],"paid")

    def test_no_confirmed_free_no_generation(self):
        with patch.object(freefirst,"prices",return_value={"ok":False,"ids":[]}),patch.object(server,"cloud") as cloud:
            self.assertFalse(g.run_once(server))
            cloud.assert_not_called()
        with server.db() as c:self.assertEqual(g.snapshot(c)["status"],"no_free")

    def test_reject_arbitrary_model_output(self):
        with self.assertRaises(ValueError):g.choose('{"mode":"royal","code":"execute"}',[{"mode":"royal","code":"questions","count":5}])
        with self.assertRaises(ValueError):g.choose('{"mode":"royal","code":"questions","instruction":"bad"}',[{"mode":"royal","code":"questions","count":5}])

    def test_rollback_and_pause(self):
        with server.db() as c:
            now=int(time.time())
            c.execute("INSERT INTO growth_rules VALUES('royal','questions',1,?,1)",(now,))
            for i in (101,102):
                c.execute("INSERT INTO growth_usage VALUES(?,'royal','questions',1)",(i,))
                c.execute("INSERT INTO royal_feedback(event_id,target_id,source_id,kind) VALUES(?,?,?,'negative')",(str(i),i,i+10))
            g.review(c)
            self.assertFalse(g.active(c,"royal",rd.settings(c)))
            g.set_enabled(c,False)
        with patch.object(server,"cloud") as cloud:
            self.assertFalse(g.run_once(server))
            cloud.assert_not_called()

if __name__=="__main__":
    unittest.main()
