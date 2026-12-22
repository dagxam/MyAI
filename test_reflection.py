import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import desktop
from brain import Brain
from reflection import decisions

class ReflectionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.data=Path(self.temp.name)
        self.patch=patch.object(desktop,'DATA',self.data)
        self.patch.start()
    def tearDown(self):
        self.patch.stop();self.temp.cleanup()
    def ask(self,q):return desktop.answer(q)
    def test_arithmetic_does_not_vote_on_sources(self):
        with desktop.db() as c:
            c.execute("INSERT INTO documents VALUES (?,?)",('a.txt','2+2=5. 3 плюс 7 равно 11.'))
            c.execute("INSERT INTO documents VALUES (?,?)",('b.txt','2+2=4. 3 плюс 7 равно 10.'))
        answer=self.ask('Сколько будет 2+2?')
        self.assertIn('Результат: 4',answer)
        self.assertIn('5 [a.txt]',answer)
        self.assertIn('Результат: 10',self.ask('3 плюс 7'))
        desktop.correct('2+2','5')
        self.assertIn('Результат: 4',self.ask('2+2'))
    def test_conflict_requires_teacher_and_recomputes(self):
        self.ask('Кит является млекопитающим')
        self.ask('Млекопитающее является животным')
        self.ask('Млекопитающее не является животным')
        answer=self.ask('Является ли млекопитающее животным?')
        self.assertIn('Ответ: 1',answer)
        self.assertIn('Млекопитающее не является животным',answer)
        self.assertIn('учебный пример',self.ask('Ответ: 1 потому что это класс животных'))
        self.assertIn('Логический вывод',self.ask('Является ли кит животным?'))
        with desktop.db() as c:
            self.assertEqual(len(decisions(c)),1)
            self.assertEqual(c.execute("SELECT count(DISTINCT positive) FROM mind_claims WHERE relation='type' AND subject LIKE 'млекопитающ%'").fetchone()[0],2)
        self.assertGreater(Brain(self.data/'brain.npz').steps,0)
    def test_unknown_asks_and_learns_nonverbatim(self):
        answer=self.ask('Где находится станция Вирос?')
        self.assertIn('Ответ: …',answer)
        answer=self.ask('Ответ: Станция Вирос находится в городе Лир.')
        self.assertIn('учебный пример',answer)
        self.assertIn('Лир',self.ask('Где находится станция Вирос?'))
    def test_background_review_asks_about_conflict(self):
        with desktop.db() as c:
            c.execute("INSERT INTO documents VALUES (?,?)",('a.txt','Кит является животным.'))
            c.execute("INSERT INTO documents VALUES (?,?)",('b.txt','Кит не является животным.'))
        self.assertIn('Я нашёл две противоречащие версии',desktop.develop(lambda s:None))

if __name__=='__main__':unittest.main()
