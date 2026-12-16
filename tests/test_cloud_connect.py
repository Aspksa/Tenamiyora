import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import server

class CloudConnectTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        override=patch.object(server,"DATA",Path(temp.name))
        override.start()
        self.addCleanup(override.stop)
        server.init()
        p=patch('freefirst.read_public',return_value=[])
        p.start()
        self.addCleanup(p.stop)

    def test_auto_connect(self):
        server.save_config({"api_key":"old","model":"b"})
        with patch.object(server,"cloud",return_value={"data":[{"id":"b"},{"id":"a"},{"id":"b"}]}) as request:
            result=server.connect_cloud({"api_key":"new"})
            self.assertEqual(result["models"],["a","b"])
            self.assertEqual(result["model"],"b")
            self.assertEqual(result["chat_models"],["a","b"])
            self.assertGreaterEqual(result["latency_ms"],0)
            request.assert_called_once_with("/models",key="new")
        self.assertEqual(server.config()["api_key"],"new")

    def test_failed_key_preserves_old(self):
        server.save_config({"api_key":"old","model":"b"})
        with patch.object(server,"cloud",side_effect=ValueError("HTTP 401")):
            with self.assertRaises(ValueError):
                server.connect_cloud({"api_key":"new"})
        self.assertEqual(server.config()["api_key"],"old")
        self.assertEqual(server.config()["model"],"b")

    def test_saved_key_loads_models(self):
        server.save_config({"api_key":"old","model":"gone"})
        with patch.object(server,"cloud",return_value={"data":[{"id":"a"}]}):
            result=server.connect_cloud({})
            self.assertEqual(result["models"],["a"])
            self.assertEqual(result["model"],"")
        self.assertEqual(server.config()["model"],"")

if __name__=="__main__":
    unittest.main()
