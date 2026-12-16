import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import royal_companion as companion
import royal_evolution as evolution
import royal_initiative as initiative
import royal_soul as soul
import royal_voice as voice
import server


class CompanionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data=patch.object(server,"DATA",Path(tmp.name))
        data.start()
        self.addCleanup(data.stop)
        server.init()
        db=server.db()
        self.c=db.__enter__()
        self.addCleanup(db.__exit__,None,None,None)
        self.now=int(time.time())

    def turn(self,text,answer="Ответ",status="done",now=None):
        c=self.c
        uid=c.execute("INSERT INTO messages(role,content) VALUES('user',?)",(text,)).lastrowid
        aid=c.execute("INSERT INTO messages(role,content) VALUES('assistant',?)",(answer,)).lastrowid
        p=voice.plan(c,text,uid)
        voice.store(c,uid,aid,p)
        soul.record(c,text,answer,uid,aid,status,p,voice.scene_action(text,{"_royal_voice":p}),now=now)
        return p

    def context(self,text):
        return companion.context(self.c,text,voice.plan(self.c,text))

    def test_explicit_and_reversible(self):
        self.turn("Я люблю музыку")
        self.assertIn("музыку",self.context("Что я люблю?"))
        self.turn("Больше не люблю музыку")
        self.turn("Обсудим позже пароль от сайта")
        self.turn("Я обещаю сделать это?",status="done")
        self.turn("Запомни событие: выставка",status="stopped")
        self.assertFalse(companion.notes(self.c))
        self.turn("Запомни событие: выставка")
        n=companion.notes(self.c)[0]
        self.assertEqual(n["content"],"выставка")
        companion.forget(self.c,n["source_id"])
        self.assertFalse(companion.notes(self.c))

    def test_promises_are_not_displaced_by_newer_topics(self):
        self.turn("Я обещаю закончить рисунок")
        for topic in ("книги","музыка","архитектура","живопись"):
            self.turn("Обсудим позже "+topic)
        self.assertIn("закончить рисунок",self.context("Что я обещал?"))
        self.turn("Обещание выполнено")
        self.assertNotIn("закончить рисунок",self.context("Что я обещал?"))

    def test_mood_and_decay(self):
        self.turn("Спасибо",now=self.now)
        values=companion.snapshot(self.c,self.now)["scores"]
        self.assertGreater(values["Доверие"],companion.BASE["Доверие"])
        self.assertEqual(companion.snapshot(self.c,self.now+86400*3)["scores"],companion.BASE)

    def test_never_force_agreement(self):
        self.assertIn("условие",self.context("Что думаешь о выборе?"))

    def test_topic_and_quiet_hours(self):
        self.turn("Обсудим позже рисунок")
        self.assertIsNone(initiative.maybe_send(self.c,self.now+2000,23))
        mid=initiative.maybe_send(self.c,self.now+2000,13)
        self.assertIn("рисунок",self.c.execute("SELECT content FROM messages WHERE id=?",(mid,)).fetchone()[0])
        self.turn("Тема закрыта")
        self.assertFalse(companion.starter(self.c,self.now))

    def test_scene_location_gesture_pause_resume_and_exit(self):
        self.turn("Сцена: сад у озера, на столе чай")
        self.turn("Дай руку","*Протягиваю вам ладонь.*")
        self.assertIn("у озера",self.context("Улыбнись"))
        self.turn("Проверь код")
        self.assertNotIn("у озера",self.context("Проверь код"))
        with patch("time.time",return_value=self.now+86400):
            self.assertIn("у озера",self.context("Продолжи сцену"))
            self.assertTrue(self.turn("Продолжи сцену")["resume"])
            self.assertEqual(soul.current(self.c)["gesture"],"протянула руку")
            self.turn("Заверши сцену")
            self.assertFalse(companion.scene(self.c))
            self.assertFalse(soul.current(self.c)["active"])

    def test_scene_expiry_and_isolation(self):
        self.turn("Сцена: зал с фонтаном",now=self.now)
        self.turn("Я люблю орхидеи")
        self.assertFalse(companion.notes(self.c))
        self.assertFalse(companion.scene(self.c,self.now+8*86400))

    def test_lessons_are_scoped_and_expire(self):
        for _ in range(2):
            self.turn("Проверь код")
            self.turn("Не работает")
        self.assertIn("повторное замечание",self.context("Проверь код"))
        self.assertNotIn("повторное замечание",self.context("Привет"))
        self.assertFalse(companion.snapshot(self.c,self.now+31*86400)["lessons"])

    def test_reflection(self):
        self.assertIn("исправь конкретное место",self.context("Неправильно"))

    def test_aliases_do_not_change_identifiers(self):
        self.assertEqual(evolution.normalize_intent("Как улутшить Королеву?"),"как улучшить королеву")
        self.assertEqual(evolution.normalize_intent("сливвй"),"сливай")
        self.assertEqual(evolution.normalize_intent("улутши.py"),"улутши.py")

    def test_numbered_selection(self):
        self.turn("Что выбрать?","1. Память\n2. Голос\n3. Проверка")
        self.assertEqual(companion.selected_steps(self.c,"1 3"),[(1,"Память"),(3,"Проверка")])
        self.assertFalse(companion.selected_steps(self.c,"1 4"))
        self.assertIn("проверяемый результат",self.context("1 2 3"))
