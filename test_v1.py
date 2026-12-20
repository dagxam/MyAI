"""Offline v1 regression tests, no network or GPU required."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sqlite3
import numpy as np
from word_model import WordLanguage
from reasoning import compose,formatted
from knowledge import setup,approve,cache,best_confirmed,training_pairs
from web_search import SearchHTML,search,query_from,private_query
from dialogue import respond

class V1(unittest.TestCase):
    def database(self):
        c=sqlite3.connect(":memory:")
        c.execute("CREATE TABLE documents(path TEXT PRIMARY KEY,body TEXT)")
        c.execute("CREATE TABLE history(question TEXT,answer TEXT)")
        setup(c)
        return c
    def test_document_synthesis_and_no_guess(self):
        with tempfile.TemporaryDirectory() as d, self.database() as c:
            c.execute("INSERT INTO documents VALUES (?,?)",("акт.docx","Теплотрасса находится в аварийном состоянии. Теплотрасса требует замены изношенных труб."))
            a=respond("В каком состоянии находится теплотрасса?",c,Path(d))
            self.assertIn("аварийном",a)
            self.assertIn("замены",a)
            self.assertIn("акт.docx",a)
            self.assertIn("Не нашёл",respond("Где растут бананы?",c,Path(d)))
    def test_knowledge_confirm_not_cache(self):
        c=self.database()
        cache(c,"столица Нидерландов",[{"text":"непроверенный текст"}])
        self.assertIsNone(best_confirmed(c,"столица Нидерландов"))
        self.assertEqual(training_pairs(c),[])
        approve(c,"столица Нидерландов","Амстердам",["https://example.org/a"])
        self.assertIn("Амстердам",best_confirmed(c,"Столица Нидерландов?"))
        c.execute("INSERT INTO corrections VALUES(?,?)",("столица Нидерландов","Новый ответ"))
        self.assertIn("Новый ответ",best_confirmed(c,"Столица Нидерландов?"))
        self.assertEqual(training_pairs(c),[("столица Нидерландов","Новый ответ")])
        c.close()
    def test_search_full_material_and_private(self):
        self.assertEqual(query_from("пашел"),None)
        self.assertEqual(query_from("найдй в интернете теплотрасса"),"теплотрасса")
        self.assertTrue(private_query("почта local@example.org"))
        with patch("web_search.retrieve") as fetch:
            fetch.return_value=([{"url":"https://ru.wikipedia.org/?curid=1","title":"Теплотрасса","text":"Теплотрасса переносит тепло от источника к потребителям. Теплотрасса обычно состоит из трубопроводов.","kind":"article"},{"url":"https://example.org/heat","title":"Теплотрасса","text":"Теплотрасса предназначена для передачи тепловой энергии.","kind":"snippet"}],[])
            a,candidate,urls,rows=search("Что такое теплотрасса?")
            self.assertIn("тепло",a)
            self.assertIn("не проверены независимо",a)
            self.assertTrue(candidate)
            self.assertTrue(urls)
            self.assertEqual(len(rows),2)
            search("мой адрес local@example.org")
            fetch.assert_called_once()
    def test_search_parser(self):
        p=SearchHTML()
        p.feed('<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fa">Тест</a><a class="result__snippet">Сведения <b>по теме</b>.</a>')
        self.assertEqual(p.rows[0]["url"],"https://example.org/a")
        self.assertEqual(p.rows[0]["text"],"Сведения по теме.")
    def test_word_weights_resume(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"words.npz"
            model=WordLanguage(p); before=model.w.copy()
            self.assertIsNone(model.train("нет",cancel=lambda:True))
            self.assertFalse(p.exists())
            corpus="вопрос как работает теплотрасса ответ теплотрасса переносит тепло. "*25
            loss=model.train(corpus,steps=20)
            self.assertTrue(np.isfinite(loss))
            self.assertGreater(float(np.max(np.abs(model.w-before))),0)
            loaded=WordLanguage(p); self.assertEqual(loaded.steps,20)
            vocab=loaded.vocab.copy()
            loaded.train(corpus+" новые слова "*40,steps=5)
            self.assertEqual(WordLanguage(p).vocab[:len(vocab)],vocab)
            self.assertEqual(WordLanguage(p).steps,25)
            self.assertTrue(loaded.generate("теплотрасса"))

    def test_desktop_integration(self):
        import desktop
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); edu=root/"education"; data=root/"local_data"
            edu.mkdir(); data.mkdir()
            (edu/"document.txt").write_text("Теплотрасса находится в аварийном состоянии. Теплотрасса требует капитального ремонта.",encoding="utf-8")
            with patch.object(desktop,"DATA",data),patch.object(desktop,"EDU",edu),patch.object(desktop,"ROOT",root):
                self.assertIn("Новых/изменённых: 1",desktop.learn(lambda s:None))
                self.assertIn("без изменений: 1",desktop.learn(lambda s:None))
                with patch("web_search.retrieve") as retrieved:
                    self.assertIn("аварийном",desktop.answer("В каком состоянии теплотрасса?",online=False))
                    self.assertIn("Не нашёл",desktop.answer("Где растут бананы?",online=False))
                    retrieved.assert_not_called()
                    retrieved.return_value=([{"url":"https://example.org/b","title":"Бананы","text":"Бананы растут в тропических регионах планеты.","kind":"snippet"}],[])
                    response,candidate,urls=desktop.answer("Где растут бананы?",previous="секретный локальный контекст",online=True,details=True)
                    retrieved.assert_called_once_with("Где растут бананы?")
                    self.assertIn("тропических",response)
                    with desktop.db() as c:
                        self.assertEqual(len(training_pairs(c)),0)
                        approve(c,"Где растут бананы?",candidate,urls)
                    self.assertIn("тропических",desktop.answer("Где растут бананы?",online=False))
                self.assertIn("словесная модель",desktop.train(lambda s:None))
                model=WordLanguage(data/"words.npz")
                self.assertEqual(model.steps,160)
                self.assertIn("Новых учебных данных нет",desktop.train(lambda s:None,only_changed=True))
                self.assertEqual(WordLanguage(data/"words.npz").steps,160)

    def test_existing_database_upgrade(self):
        c=self.database()
        c.execute("INSERT INTO documents VALUES(?,?)",("education.txt","Старый документ"))
        setup(c); setup(c)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM documents").fetchone()[0],1)
        c.close()

if __name__=="__main__":unittest.main()
