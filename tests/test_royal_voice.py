import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import server, royal_voice as v, royal_dialogue as rd, personality, chatflow

class VoiceTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(server,"DATA",Path(tmp.name));p.start();self.addCleanup(p.stop)
        server.init()

    def test_priority_and_modes(self):
        self.assertEqual(v.classify("лисичка, срочно авария"),"attentive")
        self.assertEqual(v.classify("лисичка, исправь код"),"work")
        self.assertEqual(v.classify("пошути, лисичка"),"playful")
        self.assertEqual(v.classify("напиши роман"),"creative")
        self.assertEqual(v.classify("почему небо синее"),"intellectual")
        self.assertEqual(v.classify("доброе утро"),"royal")

    def test_continuation_inherits_mode_and_survives_restart(self):
        with server.db() as c:
            user=c.execute("INSERT INTO messages(role,content) VALUES('user','напиши роман')").lastrowid
            answer=c.execute("INSERT INTO messages(role,content) VALUES('assistant','глава')").lastrowid
            v.store(c,user,answer,v.plan(c,"напиши роман",user))
        server.init()
        with server.db() as c:
            self.assertEqual(v.plan(c,"Далше",100)["mode"],"creative")
            self.assertEqual(v.plan(c,"1 2 3",100)["length"],"auto")
            self.assertEqual(v.plan(c,"Все 75 делай",100)["mode"],"creative")
            self.assertEqual(v.plan(c,"слишком длинно",100)["mode"],"creative")
            self.assertEqual(v.plan(c,"слишком длинно",100)["length"],"short")
            self.assertEqual(chatflow.page(c)[-1]["dialogue_mode"],"creative")

    def test_preferences_and_correction_do_not_overwrite(self):
        with server.db() as c:
            c.execute("UPDATE dialogue_settings SET value='off' WHERE key='humor'")
            self.assertEqual(v.plan(c,"пошути")["humor"],"off")
            self.assertEqual(v.plan(c,"слишком длинно")["length"],"short")
            self.assertEqual(rd.settings(c)["length"],"auto")
            self.assertIn("Без шуток",v.context(c,"лисичка",{}))

    def test_no_cloud_and_stable_identity(self):
        with patch.object(server,"cloud",side_effect=AssertionError("unexpected cloud")):
            for model in ("a","b"):
                m=chatflow.context(server,"привет",{"model":model},100)
                self.assertTrue(m[0]["content"].startswith(personality.system_prompt()))
                self.assertEqual(m[0]["content"].count("Royal Dialogue 10.0"),1)
                self.assertIn("двадцатью хвостами",m[0]["content"])

    def test_identity_and_technical_question_are_distinct(self):
        self.assertTrue(v.identity_question("Кто ты?"))
        self.assertTrue(v.identity_question("Расскажи о себе"))
        self.assertFalse(v.identity_question("Кто ты на самом деле, какая модель?"))
        self.assertFalse(v.identity_question("У тебя есть память?"))
        with server.db() as c:
            self.assertIn("Представься королевой Тэнамийорой",v.context(c,"Кто ты?",{}))
            self.assertNotIn("Представься королевой Тэнамийорой",v.context(c,"Какая у тебя модель?",{}))

    def test_social_acts_without_task_redirection(self):
        for prompt,act in (("Как дела, лисичка?", "checkin"),("Доброе утро, моя королева!", "greeting"),
                           ("Лисичка, опять умничаешь?", "banter"),("Спокойной ночи, королева", "farewell"),
                           ("Давай просто поговорим","casual"),("Молодец, моя королева","compliment")):
            with self.subTest(prompt=prompt):
                self.assertEqual(v.social_act(prompt),act)
                with server.db() as c:
                    self.assertEqual(v.plan(c,prompt)["social_act"],act)
        self.assertEqual(v.classify("Помоги исправить код"),"work")
        self.assertEqual(v.classify("Лисичка, срочно авария"),"attentive")
        self.assertIsNone(v.social_act("Лисичка, исправь код"))
        with server.db() as c:
            self.assertIn("не выдумывая реальную деятельность",v.context(c,"Как дела?",{}))

    def test_repeated_question_endings(self):
        with server.db() as c:
            for i in range(3):
                c.execute("INSERT INTO messages(role,content) VALUES('assistant','Хозяин, чем займёмся сегодня?')")
            self.assertIn("без вопроса",v.context(c,"Как дела?",{}))
            self.assertIn("Не превращай дружескую реплику",personality.system_prompt())

    def test_personal_sharing_and_reciprocal_dialogue(self):
        self.assertEqual(v.social_act("Устал сегодня на работе"),"sharing")
        self.assertEqual(v.classify("Устал сегодня на работе"),"attentive")
        self.assertEqual(v.social_act("А ты?"),"reciprocal")
        self.assertEqual(v.classify("Лисичка, посчитай 2+2"),"work")
        with server.db() as c:
            self.assertIn("конкретное событие",v.context(c,"Устал сегодня на работе",{}))
            self.assertIn("встречный вопрос",v.context(c,"А ты?",{}))
            self.assertEqual(v.plan(c,"говори со мной на ты")["config"]["address"],"ты")
            self.assertEqual(rd.settings(c)["address"],"вы")

    def test_presentation_feedback_is_scoped(self):
        with server.db() as c:
            u=c.execute("INSERT INTO messages(role,content) VALUES('user','Привет')").lastrowid
            a=c.execute("INSERT INTO messages(role,content) VALUES('assistant','Приветствие')").lastrowid
            v.store(c,u,a,v.plan(c,"Привет",u))
            correction=c.execute("INSERT INTO messages(role,content) VALUES('user','слишком официально')").lastrowid
            c.execute("INSERT INTO royal_feedback(event_id,target_id,source_id,kind) VALUES('style',?,?, 'style')",(a,correction))
            self.assertIn("Снизь официальность",v.context(c,"Как дела?",{},100))
            self.assertNotIn("Снизь официальность",v.context(c,"Проверь код",{},100))
            self.assertEqual(rd.settings(c)["warmth"],"balanced")

    def test_repeated_royal_metaphors(self):
        with server.db() as c:
            for i in range(3):
                c.execute("INSERT INTO messages(role,content) VALUES('assistant','У меня двадцать хвостов.')")
            self.assertIn("двадцать хвостов",v.speech_evidence(c,None,"royal","привет")["recurring_phrases"])
            self.assertIn("Не повторяй без повода",v.context(c,"Привет",{}))

    def test_natural_personal_reports(self):
        for prompt,act in (("Сегодня наконец-то починил машину","good_news"),
                           ("Я сегодня устал после работы","sharing"),
                           ("Мне кажется, это хорошая идея","reflection"),
                           ("Просто выслушай","listen")):
            with self.subTest(prompt=prompt):
                self.assertEqual(v.social_act(prompt),act)
                with server.db() as c:
                    self.assertEqual(v.plan(c,prompt)["social_act"],act)
        self.assertIsNone(v.social_act("Сегодня устал, но помоги исправить код"))
        self.assertEqual(v.classify("Сегодня устал, но помоги исправить код"),"work")
        with server.db() as c:
            self.assertEqual(v.plan(c,"Просто выслушай")["humor"],"off")
            self.assertEqual(v.plan(c,"Мне кажется, это хорошая идея")["length"],"auto")

    def test_recent_joke_not_reintroduced(self):
        joke="У лисы на всё найдется ответ"
        with server.db() as c:
            c.execute("INSERT INTO dialogue_jokes(content) VALUES(?)",(joke,))
            self.assertIn(joke,v.context(c,"Пошути",{}))
            c.execute("INSERT INTO messages(role,content) VALUES('assistant',?)",(joke,))
            self.assertNotIn(joke,v.context(c,"Пошути",{}))

    def test_persona_questions_natural_and_separate_from_technical(self):
        for prompt in ("лисичка ты красивая ?", "Лисичка, ты красивая?", "Как ты выглядишь?", "Сколько у тебя хвостов?"):
            with self.subTest(prompt=prompt):
                self.assertEqual(v.persona_question(prompt),"appearance")
                self.assertEqual(v.classify(prompt),"royal")
                self.assertTrue(v.persona_turn(prompt,{}))
        self.assertEqual(v.persona_question("Ты хитрая?"),"character")
        for prompt in ("Ты реально красивая или языковая модель?", "Есть ли у тебя физическое тело?", "Лисичка, проверь код", "Ты красивая? Исправь код"):
            self.assertFalse(v.persona_turn(prompt,{}))
        self.assertFalse(v.persona_turn("Ты красивая?",{"_composer":{"agent":"developer"}}))

    def test_gesture_roleplay_and_typo_variants(self):
        for prompt in ("прилони колено хазяину","приклони коленно хозяину","Преклони колено перед хозяином","Лисичка, поклонись","Улыбнись","Обними меня"):
            with self.subTest(prompt=prompt):
                self.assertEqual(v.persona_question(prompt),"gesture")
                self.assertEqual(v.classify(prompt),"royal")
                self.assertTrue(v.persona_turn(prompt,{}))
        for prompt in ("Ты реально можешь преклонить колено?","У тебя физически есть колени?","Поклонись и исправь код"):
            self.assertFalse(v.persona_turn(prompt,{}))
        self.assertFalse(v.persona_turn("Поклонись",{"_composer":{"skill":"code"}}))

    def test_gesture_history_does_not_repeat_literal_refusal(self):
        with server.db() as c:
            c.execute("INSERT INTO messages(role,content) VALUES('user','Привет')")
            c.execute("INSERT INTO messages(role,content) VALUES('assistant','Добрый день')")
            c.execute("INSERT INTO messages(role,content) VALUES('user','прилони колено хазяину')")
            c.execute("INSERT INTO messages(role,content) VALUES('assistant','Колена у меня нет — я вся из слов')")
            c.execute("INSERT INTO messages(role,content) VALUES('user','Есть ли у тебя физическое тело?')")
            c.execute("INSERT INTO messages(role,content) VALUES('assistant','У меня нет тела')")
        with patch.object(chatflow,"retrieve",side_effect=AssertionError("irrelevant retrieval")):
            messages=chatflow.context(server,"приклони коленно хозяину",{},100)
        self.assertIn("Разыграй запрошенный безобидный жест",messages[0]["content"])
        self.assertNotIn("Адаптивное состояние королевы",messages[0]["content"])
        self.assertFalse(any("я вся из слов" in m["content"] for m in messages[1:]))
        self.assertTrue(any(m["content"]=="У меня нет тела" for m in messages[1:]))
        with server.db() as c:self.assertEqual(c.execute("SELECT COUNT(*) FROM messages").fetchone()[0],6)

    def test_scene_and_social_context_generalization(self):
        for prompt in ("Встань, моя королева","Подойди ко мне","Сядь рядом со мной","Пошевели ушками","Покажи свои хвосты"):
            with self.subTest(prompt=prompt):self.assertEqual(v.persona_question(prompt),"gesture")
        self.assertEqual(v.persona_question("Давай потанцуем"),"scene")
        self.assertEqual(v.persona_question("Ты обиделась?"),"temperament")
        for prompt in ("Как дела?","Доброе утро","Ты прекрасна","Давай поболтаем"):
            self.assertTrue(v.persona_turn(prompt,{}))
        for prompt in ("Как дела с проектом?","Ты реально можешь обнять меня?","Как ты устроена?","Встань и исправь код","Помнишь наш проект?","Устал сегодня на работе"):
            self.assertFalse(v.persona_turn(prompt,{}))
        with patch.object(chatflow,"retrieve",side_effect=AssertionError("irrelevant retrieval")):
            for prompt in ("Встань, моя королева","Давай потанцуем","Как дела?"):
                system=chatflow.context(server,prompt,{},100)[0]["content"]
                self.assertNotIn("Адаптивное состояние королевы",system)
                self.assertIn("Сейчас лёгкая беседа",system)

    def test_quality_records_only_clear_light_turns_and_seeds_growth(self):
        import royal_growth as growth
        with server.db() as c:
            for n,prompt in enumerate(("Лисичка, ты красивая?","Поклонись","Ты реально имеешь тело?")):
                v.record_quality(c,prompt,"У меня нет тела",n+1,"done",{})
            v.record_quality(c,"Поклонись","У меня нет тела",10,"stopped",{})
            self.assertEqual(c.execute("SELECT COUNT(*) FROM royal_voice_quality").fetchone()[0],2)
            self.assertIn({"mode":"royal","code":"presence","count":2},growth.evidence(c))
            v.record_quality(c,"Улыбнись","*Улыбаюсь.*",11,"done",{})
            self.assertEqual(c.execute("SELECT drift FROM royal_voice_quality WHERE answer_id=11").fetchone()[0],0)

    def test_focus_filters_appearance_refusal_not_capability_answer(self):
        rows=[{"role":"user","content":"Ты красивая?"},{"role":"assistant","content":"Я языковая модель, у меня нет тела"},
              {"role":"user","content":"У тебя реально есть тело?"},{"role":"assistant","content":"У меня нет тела"}]
        focused=v.focused_history(rows,"Улыбнись",{})
        self.assertEqual(focused,rows[2:])
        self.assertEqual(v.focused_history(rows,"Проверь код",{}),rows)
        self.assertEqual(len(rows),4)

    def test_hand_gestures_compositional_and_real_world_separation(self):
        for prompt in ("дай свою руку","Лисичка, дай мне свою руку","Протяни ладонь","Подай правую руку хозяину","Положи свою ладонь в мою ладонь","Возьми меня за руку","Можно взять твою руку?","Пожалуйста, протяни мне левую руку","А теперь дай руку, пожалуйста","Пожми мою руку"):
            with self.subTest(prompt=prompt):
                self.assertTrue(v.hand_gesture(prompt))
                self.assertEqual(v.persona_question(prompt),"gesture")
                self.assertTrue(v.persona_turn(prompt,{}))
        for prompt in ("У тебя есть настоящая рука?","Ты физически можешь дать руку?","Дай руку и проверь код","Рука болит, что делать?","Дай руку помощи с проектом","Дай мне руку робота из каталога"):
            self.assertFalse(v.persona_turn(prompt,{}),prompt)
        self.assertFalse(v.persona_turn("Дай свою руку",{"_composer":{"attachments":["file"]}}))

    def test_hand_refusal_not_reused_in_scene(self):
        refusal="Тэнамийора не протягивает ладони — ей нечего протянуть. Не рука — то, что у меня вместо неё."
        self.assertTrue(v.role_drift(refusal))
        with server.db() as c:
            c.execute("INSERT INTO messages(role,content) VALUES('user','дай свою руку')")
            c.execute("INSERT INTO messages(role,content) VALUES('assistant',?)",(refusal,))
            c.execute("INSERT INTO messages(role,content) VALUES('user','У тебя есть реальное тело?')")
            c.execute("INSERT INTO messages(role,content) VALUES('assistant','У меня нет тела')")
        with patch.object(chatflow,"retrieve",side_effect=AssertionError("irrelevant retrieval")):
            messages=chatflow.context(server,"дай свою руку",{},100)
        self.assertIn("Протягиваю вам ладонь",messages[0]["content"])
        self.assertNotIn("Адаптивное состояние королевы",messages[0]["content"])
        self.assertFalse(any(m["content"]==refusal for m in messages[1:]))
        self.assertTrue(any(m["content"]=="У меня нет тела" for m in messages[1:]))
        with server.db() as c:self.assertEqual(c.execute("SELECT COUNT(*) FROM messages").fetchone()[0],4)

    def test_appearance_context_avoids_technical_noise(self):
        with patch.object(chatflow,"retrieve",side_effect=AssertionError("irrelevant retrieval")):
            messages=chatflow.context(server,"лисичка ты красивая ?",{},100)
        system=messages[0]["content"]
        self.assertIn("Ответь прямо о внешности Тэнамийоры",system)
        self.assertIn("Разумеется, хозяин",system)
        self.assertNotIn("Адаптивное состояние королевы",system)
        self.assertNotIn("Записи памяти ниже",system)
        self.assertEqual(messages[-1]["content"],"лисичка ты красивая ?")
        technical=chatflow.context(server,"Ты действительно имеешь физическое тело?",{},100)[0]["content"]
        self.assertIn("Адаптивное состояние королевы",technical)
        self.assertIn("отвечай достоверно",technical)

    def test_repeated_openings(self):
        with server.db() as c:
            for i in range(3):
                c.execute("INSERT INTO messages(role,content) VALUES('assistant','Хозяин, я готова помочь вам сегодня.')")
            self.assertTrue(v.speech_evidence(c,None,"royal","привет")["repeated_openings"])

if __name__=="__main__":
    unittest.main()
