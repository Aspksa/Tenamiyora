import sqlite3
from contextlib import closing
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import server
import chatflow

class ChatflowTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        override=patch.object(server,"DATA",Path(tmp.name))
        override.start()
        self.addCleanup(override.stop)
        server.init()
        server.save_config({"api_key":"test-key","model":"test-model"})

    def test_stream_and_deduplication(self):
        body={"request_id":"test_request_123456789","content":"Люблю золотой цвет","allow_cloud":True}
        with patch.object(chatflow,"stream",return_value=iter(["При","вет"])) as mock:
            chatflow.start(server,body)
            deadline=time.monotonic()+3
            while server.CHAT_LOCK.locked() and time.monotonic()<deadline:
                time.sleep(.01)
            self.assertFalse(server.CHAT_LOCK.locked())
            chatflow.start(server,body)
            mock.assert_called_once()
        state=server.state()
        self.assertEqual(state["counts"]["messages"],2)
        self.assertEqual(state["messages"][-1]["content"],"Привет")
        self.assertEqual(state["messages"][-1]["status"],"done")
        self.assertEqual(state["counts"]["memories"],1)

    def test_history(self):
        with server.db() as c:
            c.executemany("INSERT INTO messages(role,content) VALUES('user',?)",[(str(i),) for i in range(90)])
            recent=chatflow.page(c)
            earlier=chatflow.page(c,recent[0]["id"])
        self.assertEqual(len(recent),40)
        self.assertEqual(len(earlier),40)
        self.assertLess(earlier[-1]["id"],recent[0]["id"])

    def test_memory_and_backup(self):
        with server.db() as c:
            chatflow.remember(c,"Люблю золотой цвет")
            chatflow.remember(c,"Люблю золотой цвет")
            chatflow.remember(c,"API key: secret")
        self.assertEqual(chatflow.retrieve(server,"золотой",server.config()),["Люблю золотой цвет"])
        self.assertEqual(server.state()["counts"]["memories"],1)
        chatflow.backup(server)
        backups=list((server.DATA/"backups").glob("*.sqlite3"))
        self.assertEqual(len(backups),1)
        with closing(sqlite3.connect(backups[0])) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM memories").fetchone()[0],1)

    def test_semantic_cache(self):
        with server.db() as c:
            chatflow.remember(c,"Мой любимый цвет — золото")
        server.save_config({"embedding_model":"test-embed"})
        result={"data":[{"index":0,"embedding":[1,0]}]}
        with patch.object(server,"cloud",return_value=result) as mock:
            self.assertEqual(chatflow.retrieve(server,"предпочтения",server.config()),["Мой любимый цвет — золото"])
            self.assertEqual(mock.call_count,2)
            chatflow.retrieve(server,"предпочтения",server.config())
            self.assertEqual(mock.call_count,3)

if __name__=="__main__":
    unittest.main()
