import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import server, royal_soul as soul, royal_voice as v, royal_bond as bond, chatflow

class SoulTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(server,"DATA",Path(tmp.name));p.start();self.addCleanup(p.stop)
        server.init()

    def turn(self,c,prompt,answer,status="done",now=10000):
        u=c.execute("INSERT INTO messages(role,content) VALUES('user',?)",(prompt,)).lastrowid
        a=c.execute("INSERT INTO messages(role,content) VALUES('assistant',?)",(answer,)).lastrowid
        policy=v.plan(c,prompt,u)
        soul.record(c,prompt,answer,u,a,status,policy,v.scene_action(prompt,{}),now=now)
        return u,a

    def test_scene_continuity_expiry_and_work_reset(self):
        with server.db() as c:
            self.turn(c,"Преклони колено","*Опускаюсь на одно колено.*")
            self.assertEqual(soul.current(c,10001)["pose"],"на одном колене")
            self.turn(c,"Дай руку","*Протягиваю вам ладонь.*",now=10002)
            self.assertEqual(soul.current(c,10003)["pose"],"на одном колене")
            self.assertEqual(soul.current(c,10003)["gesture"],"протянула руку")
            self.turn(c,"Встань","*Плавно поднимаюсь.*",now=10004)
            self.assertEqual(soul.current(c,10005)["pose"],"стоит")
            self.assertFalse(soul.current(c,18000)["active"])
            self.turn(c,"Проверь код","Результат",now=10006)
            self.assertFalse(soul.current(c,10007)["active"])

    def test_unconfirmed_or_stopped_does_not_change_pose(self):
        with server.db() as c:
            self.turn(c,"Преклони колено","*Опускаюсь на одно колено.*")
            self.turn(c,"Встань","Я не хочу вставать.",now=10001)
            self.turn(c,"Встань","*Поднимаюсь.*","stopped",10002)
            self.assertEqual(soul.current(c,10003)["pose"],"на одном колене")
            self.assertEqual(c.execute("SELECT COUNT(*) FROM soul_turns").fetchone()[0],2)

    def test_real_search_excludes_fiction_but_history_kept(self):
        with server.db() as c:
            _,a=self.turn(c,"Дай руку","*Протягиваю руку.*")
            self.turn(c,"Проверь код","Рука робота в проекте")
            self.assertTrue(any(r["id"]==a for r in bond.search(c,"руку")))
            self.assertFalse(any(r["id"]==a for r in bond.search(c,"руку",real_only=True)))
            self.assertEqual(c.execute("SELECT COUNT(*) FROM messages").fetchone()[0],4)

    def test_interests_only_explicit(self):
        with server.db() as c:
            self.turn(c,"Люблю загадки","Интересно")
            self.assertEqual(len(soul.topics(c)),1)
            self.turn(c,"Давай потанцуем","*Начинаю танец.*")
            self.assertEqual(len(soul.topics(c)),1)
        server.init()
        with server.db() as c:self.assertEqual(len(soul.topics(c)),1)

    def test_scene_followup_and_work_role_override(self):
        import time
        now=int(time.time())
        with server.db() as c:
            self.turn(c,"Дай руку","*Протягиваю вам ладонь.*",now=now)
            p=v.plan(c,"Я взял твою руку")
            self.assertTrue(p["scene_followup"])
            self.assertEqual(soul.domain("Я взял твою руку",p),"fiction")
            p=v.plan(c,"Дай руку",opts={"agent":"developer"})
            self.assertTrue(p["work_override"])
            self.assertEqual(soul.domain("Дай руку",p),"work")
            self.assertFalse(v.plan(c,"Я починил машину")["scene_followup"])
        messages=chatflow.context(server,"Проверь код",{},100)
        self.assertTrue(any("Художественный контекст, не факт" in m["content"] for m in messages[1:]))

    def test_visual_canon_mismatch_guard(self):
        answer,changed=v.repair_scene("Какие у тебя глаза?","У меня голубые глаза.",{})
        self.assertTrue(changed)
        self.assertIn("янтар",answer.lower())
        answer,changed=v.repair_scene("Сколько у тебя хвостов?","У меня 9 хвостов.",{})
        self.assertTrue(changed)
        self.assertIn("двадцать",answer.lower())
        answer,changed=v.repair_scene("Какие у тебя глаза?","Янтарные, хозяин.",{})
        self.assertFalse(changed)

    def test_dashboard_and_idempotence(self):
        with server.db() as c:
            u,a=self.turn(c,"Улыбнись","*Улыбаюсь.*")
            soul.record(c,"Улыбнись","*Улыбаюсь.*",u,a,"done",v.plan(c,"Улыбнись"),"smile")
            d=soul.snapshot(c)
            self.assertEqual(d["domains"]["fiction"],1)
            self.assertEqual(len(d["identity"]),12)
            self.assertEqual(len(d["daily"]),1)

if __name__=="__main__":
    unittest.main()
