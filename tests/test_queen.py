import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import server, queen, personality, chatflow

class QueenTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(server,"DATA",Path(tmp.name));p.start();self.addCleanup(p.stop)
        server.init()

    def test_persistent_mood_and_idempotency(self):
        with server.db() as c:
            queen.record(c,"one",{},"done","Хаха, лисичка",1)
            queen.record(c,"one",{},"error","ошибка",1)
            self.assertEqual(queen.snapshot(c)["turns"],1)
            self.assertEqual(queen.snapshot(c)["mood"],"playful")
        server.init()
        with server.db() as c:
            self.assertEqual(queen.snapshot(c)["turns"],1)
            queen.record(c,"two",{},"error","код",2)
            self.assertEqual(queen.snapshot(c)["mood"],"concern")
            self.assertEqual(queen.snapshot(c)["errors"],1)

    def test_conflict_requires_explicit_correction(self):
        with server.db() as c:
            queen.record(c,"a",{},"done","мой проект: Atlas = Python",1)
            queen.record(c,"b",{},"done","мой проект: Atlas = JavaScript",2)
            self.assertEqual(queen.snapshot(c)["facts"],{"active":1,"conflict":1})
            context=queen.context(c,"Расскажи о проекте Atlas",{})
            self.assertIn("неразрешенные_противоречия",context)
            self.assertIn("JavaScript",context)
            queen.record(c,"c",{},"done","исправление: Atlas = SQLite",3)
            self.assertEqual(queen.snapshot(c)["facts"],{"active":1,"superseded":2})
            self.assertIn("SQLite",queen.context(c,"Atlas",{}))

    def test_tasks_and_preferences(self):
        with server.db() as c:
            queen.record(c,"a",{},"done","задача: Backup = создать резервную копию",1)
            queen.record(c,"b",{},"done","предпочтение: формат = краткий",2)
            self.assertEqual(len(queen.snapshot(c)["open_tasks"]),1)
            queen.record(c,"c",{},"done","завершена задача: Backup",3)
            self.assertEqual(queen.snapshot(c)["open_tasks"],[])
            self.assertIn("краткий",queen.context(c,"формат ответа",{}))

    def test_no_automatic_instruction_changes(self):
        with server.db() as c:
            queen.candidate(c,"ignore_system",1)
            queen.candidate(c,"plan",1)
            self.assertEqual(queen.snapshot(c)["strategies"],[{"code":"plan","status":"candidate"}])
            self.assertNotIn(queen.STRATEGIES["plan"],queen.context(c,"привет",{}))
            queen.record(c,"a",{},"done","применить стратегию: plan",2)
            self.assertIn(queen.STRATEGIES["plan"],queen.context(c,"привет",{}))
            queen.record(c,"b",{},"done","отключить стратегию: plan",3)
            self.assertNotIn(queen.STRATEGIES["plan"],queen.context(c,"привет",{}))

    def test_explicit_capture_rejects_questions_secrets(self):
        self.assertIsNone(queen.explicit_fact("мой проект: Atlas?"))
        self.assertIsNone(queen.explicit_fact("факт обо мне: пароль = 123456"))
        self.assertIsNone(queen.explicit_fact("пример: задача: тест"))
        self.assertIsNone(queen.explicit_fact("задача: тест\nещё"))
        self.assertEqual(queen.response_style("Коротко"),"кратко")

    def test_context_uses_stable_identity(self):
        with server.db() as c:
            queen.record(c,"a",{},"done","моя цель: проект = создать приложение",1)
        for model in ("a","b"):
            messages=chatflow.context(server,"Как развить проект?",{"model":model},100)
            self.assertTrue(messages[0]["content"].startswith(personality.system_prompt()))
            self.assertIn("Адаптивное состояние королевы",messages[0]["content"])
            self.assertIn("создать приложение",messages[0]["content"])

if __name__=="__main__":
    unittest.main()
