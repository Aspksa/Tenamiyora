import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import personality
import royal_voice as voice
import server


class TenaNameTests(unittest.TestCase):
    def test_short_name_does_not_replace_full_name_or_technical_mode(self):
        self.assertEqual(personality.NAME,"Тэнамийора")
        self.assertEqual(personality.SHORT_NAME,"Тэна")
        self.assertIn("короткое имя в беседе — Тэна",personality.system_prompt())
        self.assertEqual(voice.social_act("Тэна, привет"),"greeting")
        self.assertEqual(voice.scene_action("Тэна, дай руку",{}),"hand")
        self.assertTrue(voice.identity_question("Тэна, как тебя зовут?"))
        self.assertTrue(voice.identity_question("Можно звать тебя Тэна?"))
        mock,changed=voice.repair_scene("Можно звать тебя Тэна?","Я лишь языковая модель.",{})
        self.assertTrue(changed)
        self.assertIn("Тэнамийора",mock)
        self.assertFalse(voice.identity_question("Тэна, какая у тебя модель?"))
        self.assertIsNone(voice.guarded_kind("Тэна, какая у тебя модель?",{}))

    def test_named_work_does_not_turn_into_banter(self):
        with tempfile.TemporaryDirectory() as d,patch.object(server,"DATA",Path(d)):
            server.init()
            with server.db() as c:
                self.assertEqual(voice.plan(c,"Тэна, проверь код")["mode"],"work")
                self.assertEqual(voice.plan(c,"Тэна, привет")["mode"],"royal")
