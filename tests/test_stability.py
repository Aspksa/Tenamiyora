import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import server
import chatflow

class StabilityTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(server,"DATA",Path(tmp.name))
        p.start()
        self.addCleanup(p.stop)
        server.init()

    def test_selective_memory(self):
        with server.db() as c:
            for text in ("Привет", "Как дела?", "Напиши стих", "Я люблю золотой цвет", "Мой проект Tenamiyora", "API key: secret"):
                chatflow.remember(c,text)
            rows=c.execute("SELECT category,importance FROM memory_meta ORDER BY memory_id").fetchall()
            self.assertEqual([r["category"] for r in rows],["preference","context"])

    def test_delta_sync(self):
        first=chatflow.sync(server,{"since":-1})
        self.assertTrue(first["reset"])
        unchanged=chatflow.sync(server,{"since":first["revision"]})
        self.assertFalse(unchanged["changed"])
        self.assertNotIn("messages",unchanged)
        with server.db() as c:
            c.execute("INSERT INTO messages(role,content) VALUES('user','test')")
        delta=chatflow.sync(server,{"since":first["revision"]})
        self.assertEqual(len(delta["messages"]),1)
        self.assertFalse(delta["reset"])

    def test_repair_orphan(self):
        with server.db() as c:
            u=c.execute("INSERT INTO messages(role,content) VALUES('user','hello')").lastrowid
            a=c.execute("INSERT INTO messages(role,content) VALUES('assistant','partial')").lastrowid
            c.execute("INSERT INTO chat_jobs(request_id,user_id,answer_id,status) VALUES(?,?,?,'running')",("test_request_123456",u,a))
        result=chatflow.sync(server,{"since":-1,"request_id":"test_request_123456"})
        self.assertFalse(result["active"])
        self.assertEqual(result["request_status"],"interrupted")

    def test_same_id_cannot_be_reused_for_another_prompt(self):
        with server.db() as c:
            u=c.execute("INSERT INTO messages(role,content) VALUES('user','first')").lastrowid
            a=c.execute("INSERT INTO messages(role,content) VALUES('assistant','answer')").lastrowid
            c.execute("INSERT INTO chat_jobs(request_id,user_id,answer_id,status) VALUES(?,?,?,'done')",("test_request_123456",u,a))
        with self.assertRaises(ValueError):
            chatflow.start(server,{"request_id":"test_request_123456","content":"different","allow_cloud":True})

    def test_model_roles(self):
        chat,emb=chatflow.model_roles([{"id":"chat-a"},{"id":"bge-m3"},{"id":"rerank-a"},{"id":"unknown","type":"embedding"}])
        self.assertEqual(chat,["chat-a"])
        self.assertEqual(emb,["bge-m3","unknown"])

if __name__=="__main__":
    unittest.main()
