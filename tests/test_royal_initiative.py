import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import server, royal_initiative as r, royal_voice as v, chatflow

class InitiativeTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(server,"DATA",Path(tmp.name));p.start();self.addCleanup(p.stop)
        server.init()

    def seed(self,c,mode="royal",prompt="Привет"):
        uid=c.execute("INSERT INTO messages(role,content,created) VALUES('user',?,'2026-01-01 10:00:00')",(prompt,)).lastrowid
        aid=c.execute("INSERT INTO messages(role,content,created) VALUES('assistant','Ответ','2026-01-01 10:00:01')").lastrowid
        policy=v.plan(c,prompt,uid)
        policy["mode"]=mode
        v.store(c,uid,aid,policy)
        return c.execute("SELECT unixepoch(created) FROM messages WHERE id=?",(aid,)).fetchone()[0]

    def test_idle_quiet_and_one_unanswered(self):
        with patch.object(server,"cloud",side_effect=AssertionError("unexpected cloud")):
            with server.db() as c:
                now=self.seed(c)
                self.assertIsNone(r.maybe_send(c,now+60,12))
                self.assertIsNone(r.maybe_send(c,now+3600,23))
                mid=r.maybe_send(c,now+3600,12)
                self.assertIsNotNone(mid)
                self.assertEqual(chatflow.page(c)[-1]["initiative"],1)
                self.assertIsNone(r.maybe_send(c,now+90000,12))
                self.assertEqual(c.execute("SELECT COUNT(*) FROM messages WHERE role='user'").fetchone()[0],1)

    def test_respect_farewell_and_serious_context(self):
        with server.db() as c:
            now=self.seed(c,"royal","Спокойной ночи")
            self.assertIsNone(r.maybe_send(c,now+3600,12))
            now=self.seed(c,"attentive","Устал")
            self.assertIsNone(r.maybe_send(c,now+3600,12))

    def test_commands_local_idempotent(self):
        with patch.object(server,"cloud",side_effect=AssertionError("unexpected cloud")):
            body={"request_id":"local-command-00001","content":"Не пиши первой","allow_cloud":True}
            chatflow.start(server,body)
            chatflow.start(server,body)
            with server.db() as c:
                self.assertFalse(r.snapshot(c)["enabled"])
                self.assertEqual(c.execute("SELECT COUNT(*) FROM messages").fetchone()[0],2)
            chatflow.start(server,{"request_id":"local-command-00002","content":"Можешь писать первой","allow_cloud":True})
        server.init()
        with server.db() as c:self.assertTrue(r.snapshot(c)["enabled"])

    def test_daily_cooldown(self):
        with server.db() as c:
            now=self.seed(c)
            self.assertIsNotNone(r.maybe_send(c,now+3600,12))
            self.seed(c)
            self.assertIsNone(r.maybe_send(c,now+7200,12))

if __name__=="__main__":
    unittest.main()
