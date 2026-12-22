import sqlite3
import tempfile
import unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch
import desktop,rehearsal
from brain import Brain

class RehearsalTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.data=Path(self.temp.name)
        self.patch=patch.object(desktop,'DATA',self.data)
        self.patch.start()
    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()
    def test_schedule_and_rotating_book_samples(self):
        body=''.join(f'Глава {i:04d} содержит информацию. ' for i in range(1000))
        first=rehearsal.sample_text(body,3000,0)
        second=rehearsal.sample_text(body,3000,1)
        self.assertNotEqual(first,second)
        self.assertLessEqual(sum(map(len,second)),3000)
        c=sqlite3.connect(':memory:')
        now=datetime(2026,1,1,tzinfo=timezone.utc)
        self.assertTrue(rehearsal.due(c,now))
        rehearsal.complete(c,"Готово",now)
        self.assertFalse(rehearsal.due(c,now+timedelta(hours=5)))
        self.assertTrue(rehearsal.due(c,now+timedelta(hours=6)))
        self.assertEqual(rehearsal.phase(c),1)
    def test_rehearsal_updates_model_even_without_new_docs(self):
        desktop.correct("Что такое сапфир?","Минерал.")
        desktop.correct("Что такое кит?","Млекопитающее.")
        desktop.train(lambda s:None)
        self.assertEqual(Brain(self.data/'brain.npz').steps,80)
        answer=desktop.answer("Повтори изученное")
        self.assertIn("не проверка истинности",answer)
        self.assertEqual(Brain(self.data/'brain.npz').steps,160)
        self.assertIn("Новых учебных данных нет",desktop.train(lambda s:None,only_changed=True))
        with desktop.db() as c:self.assertEqual(rehearsal.phase(c),1)
    def test_targeted_missing_premise(self):
        desktop.answer("Правило: если сигнал поступает, то диагностика возможна")
        question=desktop.answer("Диагностика возможна?")
        self.assertIn("Уточни одно звено",question)
        self.assertIn("сигнал поступает",question)
        self.assertIn("учебный пример",desktop.answer("Ответ: да"))
        self.assertIn("Логический вывод",desktop.answer("Диагностика возможна?"))
        self.assertIn("все исходные утверждения сообщены",desktop.answer("Диагностика возможна?"))
    def test_source_grading_without_fake_confidence(self):
        with desktop.db() as c:
            c.execute("INSERT INTO documents VALUES (?,?)",('a.txt','Кит является млекопитающим.'))
            c.execute("INSERT INTO documents VALUES (?,?)",('b.txt','Кит является млекопитающим.'))
        desktop.develop(lambda s:None)
        answer=desktop.answer("Является ли кит млекопитающим?")
        self.assertIn("нескольких источниках",answer)
        self.assertIn("не доказывает",answer)
        self.assertIn("a.txt",answer)
        self.assertIn("b.txt",answer)
        desktop.answer("Млекопитающее является животным")
        answer=desktop.answer("Является ли кит животным?")
        self.assertIn("часть предпосылок взята из непроверенных",answer)
        self.assertNotIn("%",answer)

if __name__=='__main__':unittest.main()
