import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import desktop
from experience import add_repair, memory_command, repair_context, setup
from knowledge import training_pairs

class ExperienceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.data=self.root/"local_data"; self.data.mkdir()
        self.edu=self.root/"education"; self.edu.mkdir()
        self.patches=[patch.object(desktop,"DATA",self.data),patch.object(desktop,"EDU",self.edu),patch.object(desktop,"ROOT",self.root)]
        for p in self.patches:p.start()
    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()
    def test_identity_across_connections(self):
        ask=desktop.answer
        with patch("web_search.retrieve") as net:
            self.assertIn("пока нет",ask("У тебя еть имя?",online=True))
            ask("Меня зовут Абдул")
            self.assertIn("Арсен",ask("Твое имя будет Арсен"))
            self.assertIn("Абдул",ask("Как меня зовут?"))
            self.assertIn("Арсен",ask("А тебя?"))
            ask("Тебя зовут Иван?")
            self.assertIn("Арсен",ask("Как тебя зовут?",online=True))
            ask("Теперь тебя будут звать Руслан")
            self.assertIn("Руслан",ask("Кто ты?"))
            self.assertIn("Абдул",ask("Привет, Руслан!"))
            ask("Забудь своё имя")
            self.assertIn("MyAI",ask("Как тебя зовут?"))
            net.assert_not_called()
    def test_compare_profiles(self):
        ask=desktop.answer
        ask("Мой любимый цвет — синий")
        ask("Твой любимый цвет — зелёный")
        self.assertIn("зелёный",ask("Какой твой любимый цвет?"))
        self.assertIn("синий",ask("Какой мой любимый цвет?"))
        self.assertIn("разные",ask("У нас одинаковый любимый цвет?"))
        ask("Твой любимый цвет — синий")
        self.assertIn("совпадает",ask("У нас одинаковый любимый цвет?"))
        ask("Забудь свой любимый цвет")
        self.assertNotIn("синий",ask("Какой твой любимый цвет?"))
    def test_database_unlocks_after_context(self):
        with desktop.db() as c:
            c.execute("SELECT 1")
        with self.assertRaises(sqlite3.ProgrammingError):
            c.execute("SELECT 1")
        path=self.data/"knowledge.sqlite3"
        path.rename(self.data/"moved.sqlite3")
    def test_every_question_saved_and_recalled(self):
        self.assertIn("Результат",desktop.answer("2+2"))
        self.assertIn("Не нашёл",desktop.answer("Где растут бананы?"))
        self.assertIn("2+2",desktop.answer("Что мы обсуждали?"))
        self.assertIn("Где растут бананы?",desktop.answer("Что я спрашивал про бананы?"))
        with desktop.db() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM history").fetchone()[0],4)
            self.assertEqual(c.execute("SELECT count(*) FROM dialogue_meta WHERE state='done'").fetchone()[0],4)
            self.assertEqual(training_pairs(c),[])
    def test_error_and_old_history_survive(self):
        with closing(sqlite3.connect(self.data/"knowledge.sqlite3")) as c:
            with c:
                c.execute("CREATE TABLE history(question TEXT,answer TEXT)")
                c.execute("INSERT INTO history VALUES (?,?)",("Старый вопрос","Старый ответ"))
        with patch("dialogue.respond",side_effect=RuntimeError("test error")):
            with self.assertRaises(RuntimeError):desktop.answer("Новый вопрос")
        with desktop.db() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM history").fetchone()[0],2)
            self.assertEqual(c.execute("SELECT state FROM dialogue_meta").fetchone()[0],"failed")
        self.assertIn("Старый ответ",desktop.answer("Вспомни старый вопрос"))
    def test_web_answer_reused_offline_no_auto_approval(self):
        records=[{"url":"https://example.org/a","title":"Теплотрасса","text":"Теплотрасса служит для передачи тепловой энергии.","kind":"article"}]
        with patch("web_search.retrieve",return_value=(records,[])) as fetch:
            ans=desktop.answer("Что такое теплотрасса?",online=True)
            self.assertIn("тепловой",ans)
            old=desktop.answer("Что такое теплотрасса?",online=False)
            self.assertIn("Вспомнил предыдущий ответ",old)
            self.assertIn("тепловой",old)
            fetch.assert_called_once()
        with desktop.db() as c:self.assertEqual(training_pairs(c),[])
    def test_repair_guide_and_case_outcomes(self):
        self.assertIn("Диспетчер задач",desktop.answer("Почему ноутбук тормозит?"))
        self.assertIn("Источник",desktop.answer("Нет звука"))
        desktop.record_repair("Нет звука","MSI","Выбраны правильные динамики","fixed")
        desktop.record_repair("Нет звука","MSI","Перезагрузка","failed")
        related=desktop.answer("У меня опять пропал звук")
        self.assertIn("Выбраны правильные динамики",related)
        self.assertIn("Не помогло",related)
        self.assertIn("Перезагрузка",desktop.answer("Что мы ремонтировали?"))
        with desktop.db() as c:
            pairs=training_pairs(c)
            self.assertEqual(len(pairs),1)
            self.assertIn("Выбраны правильные динамики",pairs[0][1])
    def test_chat_case_and_profile(self):
        self.assertIn("сохранён",desktop.answer("опыт: нет интернета | MSI | подключился к нужной сети | помогло"))
        self.assertIn("Запомнил",desktop.answer("Меня зовут Абдул"))
        self.assertIn("Абдул",desktop.answer("Как меня зовут?",online=True))
        self.assertIn("Запомнил",desktop.answer("У меня видеокарта GTX 1050 Ti"))
        self.assertIn("GTX 1050 Ti",desktop.answer("Какая у меня видеокарта?"))
    def test_feedback_and_moving_storage(self):
        import shutil
        desktop.answer("Нет звука")
        self.assertIn("сохранён",desktop.answer("Помогло: выбрал динамики"))
        newroot=self.root/"portable";newroot.mkdir()
        newdata=newroot/"local_data";shutil.copytree(self.data,newdata)
        with patch.object(desktop,"DATA",newdata),patch.object(desktop,"ROOT",newroot):
            self.assertIn("выбрал динамики",desktop.answer("Пропал звук"))
            self.assertIn("выбрал динамики",desktop.answer("Что мы ремонтировали?"))
    def test_activity_journal(self):
        (self.edu/"notes.txt").write_text("Учебный материал",encoding="utf-8")
        desktop.learn(lambda s:None)
        desktop.correct("Вопрос","Исправление")
        result=desktop.answer("Что мы делали?")
        self.assertIn("Индексирование документов",result)
        self.assertIn("Исправление ответа",result)

if __name__=="__main__":unittest.main()
