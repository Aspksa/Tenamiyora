import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import server, royal_bond as b, royal_panel, personality

class BondTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(server,"DATA",Path(tmp.name));p.start();self.addCleanup(p.stop)
        server.init()

    def test_search_old_messages_and_updates(self):
        with server.db() as c:
            c.execute("INSERT INTO messages(id,role,content) VALUES(1,'user','архитектура Атлас')")
            c.executemany("INSERT INTO messages(role,content) VALUES('user',?)",[("другая тема",)]*330)
            self.assertEqual(b.search(c,"Атлас")[0]["id"],1)
            c.execute("UPDATE messages SET content='архитектура Орион' WHERE id=1")
            self.assertEqual(b.search(c,"Атлас"),[])
            self.assertEqual(b.search(c,"Орион")[0]["id"],1)
        server.init()
        with server.db() as c:self.assertEqual(b.search(c,"Орион")[0]["id"],1)

    def test_episode_and_vocabulary_are_source_linked(self):
        with server.db() as c:
            text="решение: Атлас SQLite"
            c.execute("INSERT INTO messages(id,role,content) VALUES(1,'user',?)",(text,))
            b.record(c,text,1,2,"done")
            b.record(c,text,1,2,"done")
            c.execute("INSERT INTO messages(id,role,content) VALUES(3,'user','запомни выражение: сливай = объединить изменения')")
            b.record(c,"запомни выражение: сливай = объединить изменения",3,4,"done")
            self.assertEqual(len(b.timeline(c)["episodes"]),1)
            self.assertIn("объединить изменения",b.context(c,"сливай"))
            c.execute("DELETE FROM messages WHERE id=3")
            self.assertEqual(b.timeline(c)["terms"],[])

    def test_secret_filter_and_panel_local(self):
        with patch.object(server,"cloud",side_effect=AssertionError("unexpected cloud")):
            with server.db() as c:
                c.execute("INSERT INTO messages(role,content) VALUES('user','Атлас пароль 123')")
                self.assertEqual(b.search(c,"Атлас"),[])
                self.assertIn("bond",royal_panel.read(c,"memory"))
                self.assertIn("bond",royal_panel.read(c,"development"))
        self.assertIn("двадцатью хвостами",personality.system_prompt())

if __name__=="__main__":
    unittest.main()
