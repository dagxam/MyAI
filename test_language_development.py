import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from datetime import datetime,timezone,timedelta
import desktop
from reading_memory import record,date_words
from brain import Brain

class LanguageDevelopmentTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.data=Path(self.temp.name)
        self.patch=patch.object(desktop,"DATA",self.data)
        self.patch.start()
    def tearDown(self):
        self.patch.stop();self.temp.cleanup()
    def ask(self,q):return desktop.answer(q)
    def test_learn_and_create_new_sentence(self):
        self.assertIn("учебную структуру",self.ask("Учебное предложение: Мама мыла раму."))
        self.ask("Учебное предложение: Папа мыл посуду.")
        self.assertGreater(Brain(self.data/"brain.npz").steps,0)
        res=self.ask("Составь новое предложение со словом мама")
        self.assertIn("Мама мыла посуду",res)
        self.assertIn("не утверждение",res)
        with desktop.db() as c:
            from syntax_learning import sample
            self.assertTrue(any("Папа мыл раму" in t for t,_ in sample(c)))
    def test_differing_phrases_and_real_date(self):
        self.ask("Твоё имя будет Альфа");self.ask("Меня зовут Тест")
        replies={self.ask("Спасибо") for _ in range(4)}
        self.assertGreaterEqual(len(replies),3)
        yesterday=datetime.now(timezone.utc)-timedelta(days=1)
        with desktop.db() as c:record(c,"Учебник.txt","Мама мыла раму.",yesterday)
        variants={self.ask("Ты прочитал книгу Учебник?") for _ in range(3)}
        self.assertGreaterEqual(len(variants),2)
        self.assertTrue(all("вчера" in s for s in variants))
        self.assertIn("Не нахожу",self.ask("Ты прочитал книгу Несуществующая?"))
    def test_remember_dialogue_without_fabricating_fact(self):
        self.ask("Где находится станция Вирос?")
        reply=self.ask("Запомни это")
        self.assertTrue(any(s in reply.lower() for s in ("запомнил","сохранил","памяти")))
        self.assertIn("Вирос",self.ask("Что я просил запомнить"))
        self.ask("Запомни: использовать учебный диск для обучения")
        self.assertIn("учебный диск",self.ask("Что я просил запомнить"))
        with desktop.db() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM remembered_notes").fetchone()[0],2)
            self.assertEqual(c.execute("SELECT count(*) FROM approved_knowledge").fetchone()[0],0)
if __name__=="__main__":unittest.main()
