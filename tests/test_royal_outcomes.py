import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import chatflow
import royal_outcomes as outcomes
import royal_panel
import server


class OutcomesTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data=patch.object(server,"DATA",Path(tmp.name));data.start(); self.addCleanup(data.stop)
        server.init()
        server.save_config({"api_key":"test-key","model":"test-model"})
        self.index=0

    def send(self,prompt,answer):
        self.index+=1
        with patch.object(chatflow,"stream",return_value=iter([answer])) as stream:
            chatflow.start(server,{"request_id":f"test_outcome_request_{self.index}","content":prompt,"allow_cloud":True})
            deadline=time.monotonic()+3
            while server.CHAT_LOCK.locked() and time.monotonic()<deadline:time.sleep(.01)
            self.assertFalse(server.CHAT_LOCK.locked())
            stream.assert_called_once()
            return stream.call_args.args[2][0]["content"]

    def test_explicit_trial_then_local_reuse_and_revoke(self):
        task="Как восстановить запуск панели Тэнамийоры после обновления?"
        self.send(task,"Попробуй перезапустить приложение и проверь, откроется ли панель. Служебная строка TEST-SNIPPET.")
        with server.db() as c:self.assertEqual(outcomes.snapshot(c),[])
        self.send("Не сработало.","Сначала открой журнал приложения и посмотри на первую ошибку.")
        self.send("Вот так помогло.","Принято, теперь понятно, что сработало.")
        server.init()
        with server.db() as c:
            items=royal_panel.read(c,"overview")["outcomes"]
            self.assertEqual([(i["verdict"],i["method"]) for i in items],[("helped","logs"),("failed","restart")])
            self.assertEqual(items[0]["task_id"],items[1]["task_id"])
            self.assertGreater(items[0]["feedback_id"],items[0]["advice_id"])
        prompt="Как снова восстановить запуск панели Тэнамийоры после обновления?"
        context=self.send(prompt,"Проверь, что изменилось после обновления.")
        self.assertIn('Локальные наблюдения по похожей задаче',context)
        self.assertIn('Сначала проверь журнал',context)
        self.assertNotIn("TEST-SNIPPET",context)
        unrelated=self.send("Как заменить колесо на автомобиле?","Проверьте руководство к машине.")
        self.assertNotIn('Локальные наблюдения по похожей задаче',unrelated)
        with server.db() as c:outcomes.revoke(c,items[0]["feedback_id"])
        server.init()
        context=self.send(prompt,"Давайте сначала посмотрим причину.")
        self.assertNotIn('Сначала проверь журнал и точный текст ошибки',context)

    def test_unrelated_success_questions_and_paused_do_not_become_lessons(self):
        self.send("У меня хороший день.","Рада за тебя.")
        self.send("Сработало.","Хорошо.")
        self.send("Как исправить запуск панели?","Перезапусти приложение.")
        self.send("Сработало?","Я не могу знать, что произошло на вашем компьютере.")
        self.send("Как исправить запуск панели?","Сначала проверь журнал.")
        with server.db() as c:c.execute("UPDATE growth_state SET enabled=0 WHERE id=1")
        self.send("Сработало.","Хорошо.")
        with server.db() as c:self.assertEqual(outcomes.snapshot(c),[])

    def test_quoted_verdict_not_feedback(self):
        self.assertIsNone(outcomes.verdict('«Это помогло»'))
        self.assertIsNone(outcomes.verdict("Модель пишет, что сработало"))
        self.assertIsNone(outcomes.verdict("Спасибо"))
        self.assertEqual(outcomes.verdict("Попробовал, сработало."),"helped")
