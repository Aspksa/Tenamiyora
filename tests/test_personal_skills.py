import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import chatflow
import royal_companion as companion
import royal_skills as skills
import royal_voice as voice
import server


class PersonalSkills(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        override=patch.object(server,"DATA",Path(tmp.name))
        override.start()
        self.addCleanup(override.stop)
        server.init()
        server.save_config({"api_key":"dummy-key","model":"offline"})
        self.seq=0

    def send(self,prompt,answer="Результат"):
        self.seq+=1
        body={"content":prompt,"allow_cloud":True,"request_id":"local_example_id_"+str(self.seq)}
        with patch("chatflow.threading.Thread.start",lambda thread:thread.run()), \
             patch("chatflow.stream",return_value=iter([answer])) as stream, \
             patch.object(server,"cloud",side_effect=AssertionError):
            chatflow.start(server,body)
            chatflow.start(server,body)
            stream.assert_called_once()
        with server.db() as c:
            row=chatflow.page(c)[-1]
        self.assertEqual(row["status"],"done",row)
        return row

    def test_numbering_and_provenance(self):
        self.assertEqual(set(skills.catalog()),set(range(1,91)))
        self.assertTrue(all(v["hint"] for v in skills.catalog().values()))
        self.assertFalse(set(skills.GUIDES)&set(skills.LOCAL))
        row=self.send("Сравни варианты оформления Звездопад")
        self.assertIn(7,row["skills"]["cues"])
        self.assertNotIn(7,row["skills"]["actions"])
        with server.db() as c:
            raw=str(tuple(c.execute("SELECT * FROM skill_trace").fetchone()))
            self.assertNotIn("Звездопад",raw)
            self.assertNotIn("dummy-key",raw)
        self.assertEqual(chatflow.sync(server,{"since":0})["messages"][-1],row)

    def test_tact_and_boundaries(self):
        with server.db() as c:
            prompt="Не спрашивай, предложи идеи и задай вопрос"
            selected=skills.choose(prompt,voice.plan(c,prompt))
            self.assertIn(30,selected)
            self.assertTrue({83,85}.isdisjoint(selected))
            prompt="Мне страшно, лисичка, пошути"
            selected=skills.choose(prompt,voice.plan(c,prompt))
            self.assertTrue({21,22,54}.isdisjoint(selected))

    def test_adaptation_indicator_and_off(self):
        with server.db() as c:
            c.execute("INSERT INTO growth_rules VALUES('work','verify',1,?,1)",(int(time.time()),))
        row=self.send("Проверь код")
        self.assertTrue(row["skills"]["debut"])
        self.assertFalse(self.send("Проверь код")["skills"]["debut"])
        with server.db() as c:
            server.royal_growth.set_enabled(c,False)
        self.assertFalse(self.send("Проверь код")["skills"]["applied"])

    def test_failure_does_not_count_as_experience(self):
        with patch("chatflow.threading.Thread.start",lambda thread:thread.run()),patch("chatflow.stream",side_effect=ValueError("test")):
            chatflow.start(server,{"content":"Проверь код","request_id":"failed_example_0001","allow_cloud":True})
        with server.db() as c:
            self.assertEqual(chatflow.page(c)[-1]["skills"]["phase"],"error")
            self.assertFalse(skills.report(c)["stats"])

    def test_live_and_terminal_phases(self):
        states=[]
        def stream(*args):
            states.append(server.state()["messages"][-1]["skills"]["phase"])
            yield "OK"
        with patch("chatflow.threading.Thread.start",lambda thread:thread.run()),patch("chatflow.stream",side_effect=stream):
            chatflow.start(server,{"content":"Привет","request_id":"live_example_0001","allow_cloud":True})
        self.assertEqual(states,["waiting"])
        self.assertEqual(server.state()["messages"][-1]["skills"]["phase"],"done")

    def test_coverage_warning_preserves_answer(self):
        self.send("Предложи идеи","1. Первая\n2. Вторая")
        row=self.send("1 2","1. Только первая")
        self.assertEqual(row["content"],"1. Только первая")
        self.assertIn("2",row["skills"]["checks"][0])

    def test_reminder_privacy_and_pause(self):
        now=int(time.time())
        with server.db() as c:
            skills.change(c,{"op":"remind","due":now+180,"label":"Личная заметка"})
            self.assertIsNone(skills.due(c,now))
            skills.change(c,{"op":"quiet","minutes":60})
            self.assertIsNone(skills.due(c,now+600))
            skills.change(c,{"op":"quiet","minutes":0})
            reminder=skills.due(c,now+600)
            self.assertEqual(reminder["label"],"Личная заметка")
        messages=chatflow.context(server,"Привет",server.config(),1)
        self.assertNotIn("Личная заметка",json.dumps(messages,ensure_ascii=False))
        self.assertNotIn("reminder",chatflow.sync(server,{"since":-1,"present":False}))
        with server.db() as c:
            skills.change(c,{"op":"dismiss","id":reminder["id"]})
            self.assertFalse(skills.reminders(c))
            with self.assertRaises(ValueError):skills.change(c,{"op":"ttl","days":-1})

    def test_sources_expiry_and_consolidation(self):
        self.send("Запомни переживание: радость после выставки")
        repeated=self.send("Запомни переживание: радость после выставки")
        self.assertIn(39,repeated["skills"]["actions"])
        with server.db() as c:
            self.assertEqual(len(companion.notes(c)),1)
            c.execute("UPDATE companion_notes SET created=created-86400*10")
            skills.change(c,{"op":"ttl","days":7})
            self.assertFalse(companion.notes(c))
            skills.change(c,{"op":"ttl","days":0})
            self.assertEqual(companion.notes(c)[0]["source_id"],repeated["user_id"])
        row=self.send("Помнишь, что я переживал?")
        self.assertTrue({18,37,44}.issubset(row["skills"]["actions"]))

    def test_learning_is_model_specific_and_reversible(self):
        with server.db() as c:
            p=voice.plan(c,"Проверь код")
            p["length"]="auto"
            def vote(n,length,positive):
                aid=c.execute("INSERT INTO messages(role,content) VALUES('assistant',?)",("x"*length,)).lastrowid
                uid=c.execute("INSERT INTO messages(role,content) VALUES('user',?)",("Хороший ответ" if positive else "Не понравилось",)).lastrowid
                skills.save(c,aid,{"model":"a","_royal_voice":p},"waiting")
                c.execute("INSERT INTO royal_feedback(event_id,target_id,source_id,kind) VALUES(?,?,?,?)",(str(n),aid,uid,"positive" if positive else "negative"))
            for n in range(4):vote(n,800 if n<2 else 120,n>=2)
            self.assertFalse(skills.learned(c,{"model":"b"},p,skills.init_trace({})))
            self.assertIn("краткий",skills.learned(c,{"model":"a"},p,skills.init_trace({})))
            vote(4,120,False)
            vote(5,120,False)
            t=skills.init_trace({})
            self.assertFalse(skills.learned(c,{"model":"a"},p,t))
            self.assertIn(73,t["actions"])

    def test_project_context_and_feedback_stats(self):
        self.send("Запомни проект: золотая корона")
        result=self.send("Продолжи проект")
        self.assertIn(35,result["skills"]["actions"])
        self.send("Хороший ответ")
        with server.db() as c:
            stats=skills.report(c)["stats"]
            self.assertTrue(any(r["id"]==35 and r["positive"]==1 for r in stats))

    def test_respect_fixed_mode_and_pause(self):
        self.send("Слишком сложно")
        self.send("Слишком сложно")
        with server.db() as c:
            server.royal_growth.set_enabled(c,False)
        self.assertFalse(self.send("Привет")["skills"]["applied"])
        with server.db() as c:
            skills.change(c,{"op":"quiet","minutes":480})
            self.assertIsNone(server.royal_initiative.maybe_send(c,time.time()+3000,12))
