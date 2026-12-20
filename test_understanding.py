import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import desktop
from understanding import equivalent,context_question
from knowledge import approve,best_confirmed
from calculation import reply

class UnderstandingTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.data=self.root/"local_data";self.data.mkdir()
        self.edu=self.root/"education";self.edu.mkdir()
        self.patches=[patch.object(desktop,"DATA",self.data),patch.object(desktop,"ROOT",self.root),patch.object(desktop,"EDU",self.edu)]
        for p in self.patches:p.start()
    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()
    def test_learned_answer_in_new_words(self):
        with desktop.db() as c:
            approve(c,"Что такое фотосинтез?","Синтез органических веществ с использованием света.")
        self.assertIn("Синтез органических",desktop.answer("Подскажи, что означает фотосинтез?"))
        self.assertIn("Синтез органических",desktop.answer("Объясни мне, что представляет собой фотосинтез"))
    def test_intent_and_negation_not_confused(self):
        with desktop.db() as c:
            approve(c,"Где находится сервер?","В помещении А.")
            self.assertIsNone(best_confirmed(c,"Почему сервер находится?"))
            approve(c,"Как создать файл?","Создать новый файл.")
            self.assertIsNone(best_confirmed(c,"Как не создать файл?"))
            self.assertIsNone(best_confirmed(c,"Как удалить файл?"))
            approve(c,"Является ли Альфа частью Бета?","Да")
            self.assertIsNone(best_confirmed(c,"Является ли Бета частью Альфа?"))
    def test_followup_local(self):
        with desktop.db() as c:
            approve(c,"Что такое SSD?","Твердотельный накопитель.")
            approve(c,"Для чего нужен SSD?","Для хранения файлов.")
        desktop.answer("Что такое SSD?")
        self.assertIn("хранения файлов",desktop.answer("А для чего он нужен?"))
    def test_context_does_not_send_history(self):
        with desktop.db() as c:
            approve(c,"Что такое проект Альфа?","Локальный проект.")
        desktop.answer("Что такое проект Альфа?")
        with patch("web_search.retrieve") as fetch:
            ans=desktop.answer("А сколько он стоит?",online=True)
            self.assertIn("предыдущей теме",ans)
            fetch.assert_not_called()
    def test_numbers(self):
        for q,a in (("Сколько будет 15 процентов от 240?", "36"),("Уменьши 250 на 12%","220"),("3,2 плюс 2,1","5,3"),("19 разделить на 2","9,5"),("Что больше, 3 или 8?","8 больше")):
            with self.subTest(q=q):self.assertIn(a,desktop.answer(q))
        self.assertIn("нельзя делить на ноль",reply("5 разделить на 0"))
    def test_transitive_comparison_and_conflict(self):
        desktop.answer("Алиса старше Бориса")
        desktop.answer("Борис старше Веры")
        ans=desktop.answer("Кто старше: Алиса или Вера?")
        self.assertIn("Логический вывод",ans)
        self.assertIn("старше — Алиса",ans)
        self.assertIn("Борис старше Веры",ans)
        desktop.answer("Вера старше Алисы")
        self.assertIn("противоречие",desktop.answer("Кто старше: Алиса или Вера?"))
        desktop.answer("Забудь факт: Вера старше Алисы")
        self.assertIn("Логический вывод",desktop.answer("Кто старше: Алиса или Вера?"))
    def test_question_rephrase_does_not_match_unrelated(self):
        self.assertGreater(equivalent("что такое двигатель","расскажи что означает двигатель"),0)
        self.assertEqual(equivalent("Что такое двигатель","где двигатель"),0)
        self.assertEqual(equivalent("Сколько стоит SSD 500","сколько стоит SSD 1000"),0)
        self.assertEqual(equivalent("Как включить ноутбук","как выключить ноутбук"),0)
        self.assertEqual(equivalent("Что такое исправный диск","что такое неисправный диск"),0)
        self.assertEqual(equivalent("Можно ли устанавливать программу","есть ли устанавливать программу"),0)
    def test_select_answer_type(self):
        from reasoning import compose
        self.assertFalse(compose("Почему двигатель перегревается?",[("x","Двигатель","Двигатель может перегреваться во время работы.")]))
        self.assertTrue(compose("Почему двигатель перегревается?",[("x","Двигатель","Двигатель перегревается из-за недостаточного охлаждения.")]))
        self.assertFalse(compose("Сколько стоит двигатель?",[("x","Двигатель","Двигатель работает в автомобиле.")]))
    def test_privacy_search(self):
        with patch("web_search.retrieve") as fetch:
            ans=desktop.answer("Найди в интернете мой секретный ключ тест",online=True)
            self.assertIn("Не отправляю",ans)
            fetch.assert_not_called()

if __name__=="__main__":unittest.main()
