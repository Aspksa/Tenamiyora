import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import time
import json
import server, royal_intelligence as i, royal_voice as v, freefirst

class IntelligenceTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(server,"DATA",Path(tmp.name));p.start();self.addCleanup(p.stop)
        server.init()
        server.save_config({"api_key":"test-key","model":"paid"})

    def test_exact_grading(self):
        raw=json.dumps({k:a for k,_,a in i.TASKS})
        self.assertEqual(sum(i.grade(raw).values()),len(i.TASKS))
        with self.assertRaises(ValueError):i.grade('{"arithmetic":"500"}')

    def test_grounded_cases_and_daily(self):
        with server.db() as c:
            u=c.execute("INSERT INTO messages(role,content) VALUES('user','Проверь код Atlas')").lastrowid
            a=c.execute("INSERT INTO messages(role,content) VALUES('assistant','Решение Atlas')").lastrowid
            v.store(c,u,a,v.plan(c,"Проверь код Atlas",u))
            source=c.execute("INSERT INTO messages(role,content) VALUES('user','решение сработало')").lastrowid
            c.execute("INSERT INTO royal_feedback(event_id,target_id,source_id,kind) VALUES('test',?,?,'positive')",(a,source))
            i.consolidate(c);i.daily(c);i.consolidate(c);i.daily(c)
            self.assertEqual(i.snapshot(c)["cases"]["approved"],1)
            self.assertEqual(len(i.snapshot(c)["daily"]),1)
            self.assertIn("Решение Atlas",i.experience(c,"Atlas","work",100))
            self.assertEqual(i.experience(c,"Atlas","royal",100),"")

    def test_weekly_free_benchmark(self):
        with server.db() as c:
            for n in range(5):
                c.execute("INSERT INTO royal_experience(event_id,intent,complexity,status,model,agent,skill) VALUES(?,'work','normal','done','paid','','')",(str(n),))
        freefirst.store(server,"available_models",{"checked":time.time(),"cards":[{"id":"free/model","role":"llm","context":100,"features":[]}]})
        response={"choices":[{"message":{"content":json.dumps({k:a for k,_,a in i.TASKS})}}]}
        with patch.object(freefirst,"prices",return_value={"ok":True,"ids":["free/model"]}),patch.object(server,"cloud",return_value=response) as cloud:
            self.assertTrue(i.run_once(server))
            self.assertFalse(i.run_once(server))
            self.assertEqual(cloud.call_count,1)
            self.assertEqual(cloud.call_args.args[1]["model"],"free/model")
        with server.db() as c:self.assertEqual(i.snapshot(c)["checks"][-1]["score"],len(i.TASKS))

    def test_adapted_then_baseline(self):
        with server.db() as c:
            for n in range(5):
                c.execute("INSERT INTO royal_experience(event_id,intent,complexity,status,model,agent,skill) VALUES(?,'work','normal','done','paid','','')",(str(n),))
            c.execute("INSERT INTO growth_rules VALUES('work','verify',1,?,1)",(int(time.time()),))
        freefirst.store(server,"available_models",{"checked":time.time(),"cards":[{"id":"free/model","role":"llm","context":100,"features":[]}]})
        response={"choices":[{"message":{"content":json.dumps({k:a for k,_,a in i.TASKS})}}]}
        now=int(time.time())
        with patch.object(freefirst,"prices",return_value={"ok":True,"ids":["free/model"]}),patch.object(server,"cloud",return_value=response) as cloud:
            self.assertTrue(i.run_once(server,now))
            self.assertIn("сопоставь выводы",cloud.call_args.args[1]["messages"][0]["content"])
            self.assertTrue(i.run_once(server,now+i.INTERVAL))
            self.assertNotIn("сопоставь выводы",cloud.call_args.args[1]["messages"][0]["content"])
        with server.db() as c:
            checks=i.snapshot(c)["checks"]
            self.assertEqual([r["variant"] for r in checks],["adapted","baseline"])
            self.assertTrue(checks[0]["signature"])

    def test_no_free_no_call(self):
        with server.db() as c:
            for n in range(5):
                c.execute("INSERT INTO royal_experience(event_id,intent,complexity,status,model,agent,skill) VALUES(?,'work','normal','done','paid','','')",(str(n),))
        with patch.object(freefirst,"prices",return_value={"ok":False,"ids":[]}),patch.object(server,"cloud") as cloud:
            self.assertFalse(i.run_once(server));cloud.assert_not_called()

if __name__=="__main__":
    unittest.main()
