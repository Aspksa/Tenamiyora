import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import server, chatflow, personality

class PersonalityTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(server,"DATA",Path(tmp.name));p.start();self.addCleanup(p.stop)
        server.init()
        server.save_config({"api_key":"test-key","model":"test-model"})

    def test_identity(self):
        prompt=personality.system_prompt()
        for word in ("Тэнамийора","двадцатью хвостами","хозяин","женском роде","Не льсти"):
            self.assertIn(word,prompt)

    def test_streaming_and_agent_share_persona(self):
        cfg=server.config()
        cfg["_composer"]={"attachments":[],"skill":"code","agent":"developer"}
        for model in ("model-a","model-b"):
            cfg["model"]=model
            messages=chatflow.context(server,"Проверь код",cfg,100)
            self.assertTrue(messages[0]["content"].startswith(personality.system_prompt()))
            self.assertIn("Профиль текущей задачи",messages[0]["content"])
            self.assertEqual(messages[-1]["content"],"Проверь код")

    def test_legacy_and_restart(self):
        server.init()
        with patch.object(server,"cloud",return_value={"choices":[{"message":{"content":"Хозяин, я готова."}}]}) as mock:
            server.chat({"content":"Привет","allow_cloud":True})
            self.assertTrue(mock.call_args.args[1]["messages"][0]["content"].startswith(personality.system_prompt()))

if __name__=="__main__":
    unittest.main()
