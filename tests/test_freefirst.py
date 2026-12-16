import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import server, freefirst, living_memory, chatflow

class FreeTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(server,"DATA",Path(tmp.name));p.start();self.addCleanup(p.stop)
        server.init()
        server.save_config({"api_key":"key","model":"paid","free_first":True,"embedding_model":"paid-embed"})
    def test_server_failures_never_replay(self):
        from urllib.error import HTTPError
        for code in (500,502,503,504):
            cfg=dict(server.config(),model="sample-"+str(code))
            failure=HTTPError("https://example.invalid",code,"test",{},None)
            with patch("urllib.request.urlopen",side_effect=failure) as post:
                with self.assertRaisesRegex(ValueError,"HTTP "+str(code)+".*sample-"+str(code)):
                    list(chatflow.stream(server,cfg,[]))
                post.assert_called_once()
            self.assertIn(cfg["model"],freefirst.get(server.config(),"free_cooldowns",{}))
            self.assertEqual(server.config()["model"],"paid")

    def test_parse_conservative(self):
        html="<table><tr><td>A/model</td><td>LLM</td><td>JSON Бесплатно, модель в стадии Preview</td></tr><tr><td>B/model</td><td>LLM</td><td>Выходные токены бесплатно</td></tr></table>"
        self.assertEqual(freefirst.parse_free(html),["A/model"])
    def test_route_never_paid(self):
        cards=[{"id":"free","role":"llm","context":100,"features":[]},{"id":"paid","role":"llm","context":200,"features":[]}]
        import time
        freefirst.store(server,"available_models",{"checked":time.time(),"cards":cards})
        with patch.object(freefirst,"prices",return_value={"ok":True,"ids":["free"],"checked":1}):
            cfg=freefirst.route(server,server.config())
            self.assertEqual(cfg["model"],"free")
            self.assertEqual(cfg["embedding_model"],"")
        with patch.object(freefirst,"prices",return_value={"ok":False,"ids":[],"checked":1}):
            with self.assertRaises(ValueError):
                freefirst.route(server,server.config())
    def test_normalized_duplicate(self):
        with server.db() as c:
            a=living_memory.put(c,"Я люблю золотой цвет","preference",80)
            b=living_memory.put(c," я  люблю ЗОЛОТОЙ цвет ","preference",80)
            self.assertEqual(a,b)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM memories").fetchone()[0],1)
    def test_local_hybrid(self):
        with server.db() as c:
            living_memory.put(c,"Мой проект золотой интерфейс","context",75)
            living_memory.put(c,"Золотой интерфейс использует SQLite","context",75)
            self.assertTrue(living_memory.hybrid(c,"золотой интерфейс"))
            self.assertGreater(c.execute("SELECT COUNT(*) FROM memory_links").fetchone()[0],0)
        with patch.object(server,"cloud") as mock:
            self.assertTrue(chatflow.retrieve(server,"золотой интерфейс",server.config()))
            mock.assert_not_called()
    def test_rank_and_cooldown(self):
        cards=[{"id":"a","role":"llm","context":100,"features":[]},{"id":"b","role":"llm","context":1000,"features":["json"]}]
        self.assertEqual(freefirst.rank(cards,["a","b"])[0]["id"],"b")
        self.assertEqual(freefirst.rank(cards,["a","b"],{"b":100},now=1)[0]["id"],"a")

if __name__=="__main__":
    unittest.main()
