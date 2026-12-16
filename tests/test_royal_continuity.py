import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import royal_soul as soul
import royal_voice as voice
import server


class ContinuityTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data=patch.object(server,"DATA",Path(tmp.name));data.start();self.addCleanup(data.stop)
        server.init()
        server.save_config({"api_key":"test-key","model":"test-model"})

    def test_full_conversation_scene_then_work(self):
        turns=[
            ("Дай свою руку","Кладу в твою ладонь слово. Это не рука — то, что у меня вместо неё."),
            ("Я осторожно взял твою руку","*Не отнимаю ладонь и встречаю ваш взгляд.*"),
            ("Я взял тебя за правую руку","*Мягко киваю.*"),
            ("Я нежно сжал ладонь","*Слегка улыбаюсь.*"),
            ("Проверь код","Назовите файл для проверки."),
        ]
        for prompt,answer in turns:
            with patch.object(server,"cloud",return_value={"choices":[{"message":{"content":answer}}]}) as cloud:
                result=server.chat({"content":prompt,"allow_cloud":True})
                cloud.assert_called_once()
            if prompt=="Дай свою руку":
                self.assertIn("Протягиваю",result["content"])
                self.assertNotIn("слово",result["content"])
        with server.db() as c:
            turns=c.execute("SELECT domain FROM soul_turns ORDER BY answer_id").fetchall()
            self.assertEqual([x[0] for x in turns],["fiction"]*4+["work"])
            self.assertFalse(soul.current(c)["active"])
            self.assertFalse(voice.plan(c,"Я осторожно взял твою руку")["scene_followup"])

    def test_active_scene_does_not_override_real_capabilities_or_work(self):
        with patch.object(server,"cloud",return_value={"choices":[{"message":{"content":"*Протягиваю ладонь.*"}}]}):
            server.chat({"content":"Дай руку","allow_cloud":True})
        with server.db() as c:
            for prompt in ("Я не взял твою руку", "Я взял твою руку?", "Я взял твою руку и проверь код",
                           "Я взял руку робота", "Ты физически можешь взять меня за руку?"):
                with self.subTest(prompt=prompt):
                    p=voice.plan(c,prompt)
                    self.assertFalse(p["scene_followup"])
                    self.assertIsNone(voice.guarded_kind(prompt,{"_royal_voice":p}))
            p=voice.plan(c,"Я осторожно взял твою руку",opts={"attachments":["example"]})
            self.assertFalse(p["scene_followup"])

    def test_canon_in_full_sentences_and_visual_details(self):
        cases=[
            ("Какой у тебя цвет глаз?", "Мои глаза голубые, как зимнее небо.", "янтар"),
            ("Какие у тебя глаза?", "У меня голубые глаза. Платье золотистое.", "янтар"),
            ("Сколько хвостов у тебя?", "Мои двадцать три хвоста очень пушистые.", "двадцать"),
            ("Какие у тебя хвосты?", "У меня девять пушистых хвостов.", "двадцать"),
            ("Опиши свою внешность подробно", "Мои глаза голубые. Мои волосы чёрные.", "янтар"),
            ("Какие у тебя волосы?", "Мои волосы рыжие, с лёгкими волнами.", "золот"),
        ]
        for prompt,answer,expected in cases:
            with self.subTest(prompt=prompt,answer=answer):
                repaired,changed=voice.repair_scene(prompt,answer,{})
                self.assertTrue(changed)
                self.assertIn(expected,repaired.casefold())
        unchanged=[
            ("Какие у тебя глаза?", "Мои глаза янтарные, а платье голубое."),
            ("Какие у тебя глаза?", "У меня не голубые, а янтарные глаза."),
            ("Опиши свою внешность", "На мне синее платье, а глаза янтарные."),
            ("Сколько у тебя хвостов?", "Двадцать, хозяин."),
            ("Ты физически можешь дать руку?", "У меня нет физического тела."),
            ("Дай руку", "Не хочу этого. Вместо руки слова."),
        ]
        for prompt,answer in unchanged:
            self.assertEqual(voice.repair_scene(prompt,answer,{}),(answer,False))

    def test_intent_specific_repair_keeps_natural_answer(self):
        good="*Протягиваю правую руку и улыбаюсь.*"
        self.assertEqual(voice.repair_scene("Дай правую руку",good,{}),(good,False))
        repaired,changed=voice.repair_scene("Встань","Я всего лишь языковая модель.",{})
        self.assertTrue(changed)
        self.assertTrue(repaired.startswith("*"))
        self.assertNotIn("Вот, хозяин.",repaired)
