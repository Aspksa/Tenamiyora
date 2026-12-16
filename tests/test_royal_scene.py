import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import server, chatflow, royal_voice as v, royal_scene as scene

class SceneTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(server,"DATA",Path(tmp.name));p.start();self.addCleanup(p.stop)
        server.init()
        server.save_config({"api_key":"test-key","model":"test-model"})

    def test_action_matrix(self):
        groups={"hand":["Дай свою руку","Подай правую руку хозяину","Лисичка, протяни мне ладонь","Положи свою ладонь в мою ладонь"],
         "hold":["Возьми меня за руку","Пожми мою руку"],"offer":["Можно взять твою руку?"],
         "kneel":["прилони колено хазяину","приклони коленно хозяину","Встань на одно колено"],
         "rise":["Встань, моя королева","Поднимись"],"bow":["Поклонись","Сделай реверанс"],
         "near":["Подойди ко мне","Подойди ближе"],"sit":["Сядь рядом со мной","Присаживайся"],
         "smile":["Улыбнись","Улыбнись мне"],"laugh":["Рассмеись"],"wink":["Подмигни"],
         "ears":["Пошевели ушками"],"tails":["Покажи свои хвосты","Расправь хвосты"],
         "hug":["Обними меня"],"dance":["Давай потанцуем"],"tea":["Давай выпьем чаю"]}
        for kind,prompts in groups.items():
            for prompt in prompts:
                with self.subTest(prompt=prompt):self.assertEqual(v.scene_action(prompt,{}),kind)

    def test_non_scene_and_boundaries(self):
        for prompt in ("Ты реально можешь дать руку?","У тебя физически есть тело?","Дай руку и исправь код",
          "Покажи руку робота","Не обнимай меня","Объясни как устроен сервер","Протяни кабель","У меня болит рука",
          "Покажи свои хвосты и сделай документ"):
            with self.subTest(prompt=prompt):
                self.assertIsNone(v.scene_action(prompt,{}))
                self.assertEqual(v.repair_scene(prompt,"У меня нет тела",{}) ,("У меня нет тела",False))
        for opts in ({"agent":"developer"},{"skill":"code"},{"attachments":["file"]}):
            self.assertIsNone(v.scene_action("Дай руку",{"_composer":opts}))
        for answer in ("Я не хочу этого. У меня нет тела.","Я не согласна, у меня нет тела.","*Протягиваю ладонь.* Вот, хозяин.","Мне неприятно. У меня нет тела."):
            self.assertEqual(v.repair_scene("Дай руку",answer,{}),(answer,False))

    def test_exact_refusal_repaired(self):
        answer="Тэнамийора не протягивает ладони — ей нечего протянуть."
        text,repaired=v.repair_scene("дай свою руку",answer,{})
        self.assertTrue(repaired)
        self.assertTrue("ладонь" in text or "руку" in text)
        self.assertNotIn("нечего",text)
        self.assertIn("хозяин",text)

    def test_canonical_repair_and_exact_action_details(self):
        for prompt,word in (("Лисичка, ты красивая?","Королева"),("Сколько у тебя хвостов?","двадцать"),("Как тебя зовут?","Тэнамийора")):
            answer,changed=v.repair_scene(prompt,"Я языковая модель, у меня нет тела.",{})
            self.assertTrue(changed)
            self.assertIn(word.lower(),answer.lower())
        for prompt,word in (("Дай левую руку","левую"),("Пожми мою руку","Пожимаю"),("Прижми ушки","прижимаю"),("Сделай реверанс","реверанс")):
            answer,changed=v.repair_scene(prompt,"У меня нет тела.",{})
            self.assertTrue(changed)
            self.assertIn(word,answer)
        self.assertEqual(v.persona_question("Давай потанцуем"),"scene")
        rows=[{"role":"user","content":"Обними меня"},{"role":"assistant","content":"Я не хочу. У меня нет тела."}]
        self.assertEqual(v.focused_history(rows,"Дай руку",{}),rows)

    def test_legacy_repair_and_quality(self):
        with patch.object(server,"cloud",return_value={"choices":[{"message":{"content":"У меня нет рук."}}]}) as cloud:
            result=server.chat({"content":"Дай свою руку","allow_cloud":True})
            self.assertNotIn("нет рук",result["content"])
            cloud.assert_called_once()
        with server.db() as c:
            r=c.execute("SELECT drift,repaired FROM royal_voice_quality").fetchone()
            self.assertEqual(tuple(r),(1,1))

    def test_stream_repair_no_retry_and_persist(self):
        with patch.object(chatflow,"stream",return_value=iter(["У меня ","нет тела."])) as stream:
            chatflow.start(server,{"request_id":"scene_test_123456789","content":"Преклони колено","allow_cloud":True})
            end=time.monotonic()+3
            while server.CHAT_LOCK.locked() and time.monotonic()<end:time.sleep(.01)
            self.assertFalse(server.CHAT_LOCK.locked())
            stream.assert_called_once()
        with server.db() as c:
            row=chatflow.page(c)[-1]
            self.assertEqual(row["status"],"done")
            self.assertEqual(row["local_repair"],1)
            self.assertIn("колено",row["content"])
            self.assertNotIn("нет тела",row["content"])
            self.assertEqual(c.execute("SELECT repaired FROM royal_voice_quality").fetchone()[0],1)

if __name__=="__main__":
    unittest.main()
