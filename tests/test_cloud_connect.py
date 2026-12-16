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

    def test_auto_connect(self):
        server.save_config({"api_key":"old","model":"b"})
        with patch.object(server,"cloud",return_value={"data":[{"id":"b"},{"id":"a"},{"id":"b"}]}) as request:
            self.assertEqual(server.connect_cloud({"api_key":"new"}),{"models":["a","b"],"model":"b","embedding_model":"","chat_models":["a","b"],"embedding_models":[]})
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
            self.assertEqual(server.connect_cloud({}),{"models":["a"],"model":"","embedding_model":"","chat_models":["a"],"embedding_models":[]})
        self.assertEqual(server.config()["model"],"")

if __name__=="__main__":
    unittest.main()
