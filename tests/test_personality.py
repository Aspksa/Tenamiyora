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

    def test_queen_identity_without_unsolicited_disclaimer(self):
        prompt=personality.system_prompt()
        self.assertIn("В обычной беседе сохраняй образ королевы",prompt)
        self.assertIn("Не отрицай наличие памяти вообще",prompt)
        self.assertIn("отвечай достоверно",prompt)

    def test_visual_canon_shared_and_focused(self):
        import royal_voice as v
        import royal_appearance
        self.assertIn(royal_appearance.DESCRIPTION,personality.system_prompt())
        for prompt,word in (("Как ты выглядишь?","янтар"),("Какие у тебя глаза?","янтар"),("Какие у тебя волосы?","волнист"),("Какие у тебя хвосты?","кремово"),("Во что ты одета?","вышив"),("Какие у тебя украшения?","цвет")):
            with self.subTest(prompt=prompt):
                self.assertEqual(v.persona_question(prompt),"appearance")
                messages=chatflow.context(server,prompt,{},100)
                self.assertIn(royal_appearance.DESCRIPTION,messages[0]["content"])
                answer,changed=v.repair_scene(prompt,"Я языковая модель, у меня нет тела.",{})
                self.assertTrue(changed)
                self.assertIn(word,answer.lower())
        self.assertFalse(v.persona_turn("У тебя действительно есть физическое тело?",{}))
        server.init()
        self.assertIn(royal_appearance.DESCRIPTION,personality.system_prompt())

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

    def test_reflection_is_local_idempotent_and_role_scoped(self):
        cfg=server.config()
        cfg["_composer"]={"agent":"developer","skill":"code"}
        with server.db() as c:
            for i in range(3):
                personality.record(c,"test-"+str(i),cfg,"done","Готово",100)
            personality.record(c,"test-0",cfg,"error","Хозяин",100)
            personality.record(c,"failed",cfg,"error","",200)
            stats=personality.reflection_stats(c,"developer","code")
            self.assertEqual(stats["observed"],4)
            self.assertEqual(stats["completed"],3)
            self.assertEqual(stats["errors"],1)
            self.assertEqual(personality.reflection_stats(c)["observed"],0)
            self.assertIn("не обнаружено обращения",personality.reflection_context(c,cfg))
        server.init()
        with server.db() as c:
            self.assertEqual(personality.reflection_stats(c,"developer","code")["observed"],4)

    def test_reflection_address_and_limit(self):
        with server.db() as c:
            for i in range(510):
                personality.record(c,str(i),{},"done","Хозяин, я готова.",100)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM personality_reflections").fetchone()[0],500)
            self.assertEqual(personality.reflection_stats(c)["address_present"],20)
            self.assertEqual(personality.reflection_stats(c)["observed"],20)

    def test_role_coordination_does_not_claim_separate_agents(self):
        prompt=personality.agent_prompt("code","reviewer","Проверь код","Найди ошибки")
        self.assertIn("Тэнамийорой",prompt)
        self.assertIn("внутри одного ответа",prompt)
        self.assertIn("Не утверждай",prompt)

if __name__=="__main__":
    unittest.main()
