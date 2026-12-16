import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import server
import model_catalog

class ModelCatalogTests(unittest.TestCase):
    def test_metadata_and_roles(self):
        cards=model_catalog.catalog([
            {"id":"a","metadata":{"type":"embedding","context_length":8192,"provider":"cloud.ru"}},
            {"id":"b","metadata":{"type":"llm","capabilities":["reasoning","function calling"]}},
            {"id":"c","metadata":{"type":"rerank"}},
            {"id":"unknown"},
            {"id":"deepseek-ai/DeepSeek-OCR-2"},
        ])
        self.assertEqual(model_catalog.roles(cards),(["b","unknown"],["a"]))
        self.assertEqual(cards[0]["context"],8192)
        self.assertEqual(cards[1]["features"],["reasoning","tools"])
        self.assertFalse(any(c["free_preview"] for c in cards))

    def test_free_snapshot_exact_id(self):
        rows=model_catalog.catalog([{"id":"GigaChat/GigaChat-4-708B-A41"},{"id":"free-model"}])
        self.assertTrue(rows[0]["free_preview"])
        self.assertFalse(rows[1]["free_preview"])

    def test_favorites_persist(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(server,"DATA",Path(tmp)):
            server.init()
            self.assertEqual(server.set_favorite({"model":"a","enabled":True})["favorites"],["a"])
            self.assertEqual(server.favorites(),["a"])
            self.assertEqual(server.set_favorite({"model":"a","enabled":False})["favorites"],[])

if __name__=="__main__":
    unittest.main()
