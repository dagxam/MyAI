import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import tkinter
import desktop,config_learning,clipboard_learning,material_drop,coding_knowledge,game_learning
from brain import Brain

class SkillTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.root=Path(self.temp.name)
        self.data=self.root/"data";self.data.mkdir()
        self.patch=patch.object(desktop,"DATA",self.data)
        self.patch.start()
    def tearDown(self):
        self.patch.stop();self.temp.cleanup()
    def test_drag_file_path_and_article(self):
        folder=self.root/"Study Folder";folder.mkdir()
        book=folder/"Учебная статья.html"
        book.write_text("<html><p>Кит является млекопитающим. Млекопитающее является животным.</p></html>",encoding="utf-8")
        interp=tkinter.Tcl()
        kind,paths=material_drop.parse("{"+str(book)+"} {"+str(folder)+"}",interp.splitlist)
        self.assertEqual(kind,"paths")
        self.assertEqual(paths,(book,folder))
        self.assertIn("Изучено новых/изменённых материалов: 1",desktop.study_local(paths,lambda s:None,lambda:False))
        self.assertGreater(Brain(self.data/"brain.npz").steps,0)
        self.assertIn("Логический вывод",desktop.answer("Является ли кит животным?"))
        self.assertEqual(material_drop.parse("https://example.org/article",interp.splitlist),("url","https://example.org/article"))
        with self.assertRaises(ValueError):material_drop.parse("произвольная строка",interp.splitlist)
        self.assertIn("Учебная статья",desktop.answer("Ты прочитал книгу Учебная статья?"))
    def test_clipboard_declaration_is_applied_to_new_value(self):
        q="Создай HTML страницу, цвет текста красный"
        self.assertIn("не хватает",desktop.answer(q))
        with desktop.db() as c:
            clipboard_learning.save(c,"<html><body><p>Учебный пример</p><style>p { color: blue; }</style></body></html>")
        desktop.train(lambda s:None,only_changed=True)
        with patch("code_practice.browser_path",return_value=None):
            res=desktop.answer(q)
        self.assertIn("color: red",res)
        self.assertIn("браузерная проверка не выполнена",res)
        self.assertIn("парный тег p",desktop.answer("Из чего состоит HTML?"))
        self.assertIn("не хватает",desktop.answer("Создай HTML страницу, цвет фона страницы синий"))
    def test_config_data_and_secrets(self):
        config=self.root/"settings.json"
        config.write_text('{"game":{"max_players": 4}}',encoding="utf-8")
        self.assertIn("game.max_players",config_learning.extract(config))
        config.write_text('{"api_key":"secret123"}',encoding="utf-8")
        with self.assertRaises(ValueError):config_learning.extract(config)
        with desktop.db() as c:
            with self.assertRaises(ValueError):clipboard_learning.save(c,"password = topsecret")
            self.assertEqual(c.execute("SELECT count(*) FROM documents").fetchone()[0],0)
    def test_custom_rule_game_and_saved_moves(self):
        q="Правила игры Шаги: до 21, за ход прибавлять от 1 до 3, выигрывает достигший 21."
        self.assertIn("Изучил правила",desktop.answer(q))
        self.assertIn("Цель 21",desktop.answer("Сыграем в Шаги"))
        self.assertIn("Недопустимый",desktop.answer("Ход: 5"))
        self.assertIn("Прибавляю 2, теперь 5",desktop.answer("Ход: 3"))
        self.assertIn("Прибавляю 2, теперь 9",desktop.answer("Ход: 2"))
        with desktop.db() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM game_moves").fetchone()[0],4)
        self.assertIn("пока не знаю",desktop.answer("Сыграем в Неизвестная").lower())
    def test_new_word_chain_rules(self):
        desktop.answer("Правила игры Звенья: каждое новое слово начинается последней буквой предыдущего.")
        desktop.answer("Слова игры Звенья: арка, автобус, сок, кот, туман")
        answer=desktop.answer("Сыграем в Звенья")
        self.assertIn("Мой ход",answer)
        self.assertIn("не подходит",desktop.answer("Ход: 123"))
if __name__=="__main__":unittest.main()
