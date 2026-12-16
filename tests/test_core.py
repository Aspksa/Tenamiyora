import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import server

class CoreTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.override=patch.object(server,"DATA",Path(self.temp.name))
        self.override.start()
        self.addCleanup(self.override.stop)
        server.init()

    def test_persistence(self):
        server.save_config({"api_key":"test-key","model":"test-model"})
        server.add_memory({"content":"test memory"})
        s=server.state()
        self.assertTrue(s["configured"])
        self.assertNotIn("api_key",s)
        self.assertEqual(s["counts"]["memories"],1)
        with patch.object(server,"cloud",return_value={"choices":[{"message":{"content":"test answer"}}]}) as cloud:
            self.assertEqual(server.chat({"content":"hello","allow_cloud":True})["content"],"test answer")
            self.assertIn("test memory",cloud.call_args.args[1]["messages"][0]["content"])
        self.assertEqual(server.state()["counts"]["messages"],2)
        server.init()
        self.assertEqual(server.state()["counts"]["messages"],2)

    def test_consent(self):
        with self.assertRaises(ValueError):
            server.chat({"content":"hello"})
        self.assertEqual(server.state()["counts"]["messages"],0)

    def test_clear_key(self):
        server.save_config({"api_key":"test"})
        server.save_config({"api_key":""})
        self.assertFalse(server.state()["configured"])

if __name__=="__main__":
    unittest.main()
