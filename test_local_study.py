import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import local_study
import desktop


class LocalStudyTests(unittest.TestCase):
    def test_request(self):
        for phrase in ('Изучи книгу', 'Прочитай эту книгу','Посмотри, что интересного есть на компьютере и научись','Обучись по этой папке'):
            self.assertIsNotNone(local_study.request(phrase))
        self.assertIsNone(local_study.request('Обучись в сети: PHP'))
        self.assertIsNone(local_study.request('Что такое книга?'))

    def test_selected_file_and_folder(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            root=Path(tmp)
            data=root/'data'; data.mkdir()
            books=root/'books'; books.mkdir()
            book=books/'учебник.txt'
            body='Кит является млекопитающим.\n'+'Учебный текст.\n'*9000+'Финальная глава.'
            book.write_text(body,encoding='utf-8')
            (books/'password.txt').write_text('private',encoding='utf-8')
            (root/'outside.txt').write_text('не разрешено',encoding='utf-8')
            with patch.object(desktop,'DATA',data):
                with desktop.db() as c:
                    self.assertEqual(local_study.collect(c,[books],desktop.extract)[:4],(1,0,0,0))
                    self.assertEqual(c.execute('SELECT body FROM documents').fetchall(),[(body,)])
                    corpus=local_study.training_texts(c)
                    self.assertTrue(any('Финальная глава' in part for part in corpus))
                    self.assertEqual(local_study.collect(c,[book],desktop.extract)[:2],(0,1))
                    # An ordinary index update must not alter approved training.
                    c.execute('UPDATE documents SET body=?',('не разрешено',))
                    self.assertEqual(local_study.training_texts(c),corpus)
                    from privacy import purge_external
                    purge_external(c)
                    self.assertEqual(local_study.training_texts(c),[])
                    self.assertTrue(book.exists())

    def test_batched_study_continues_without_manual_splitting(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            root=Path(tmp);data=root/"data";data.mkdir();books=root/"books";books.mkdir()
            for n in range(5):
                (books/f"book{n}.txt").write_text("Учебный текст номер "+str(n),encoding="utf-8")
            with patch.object(desktop,"DATA",data),patch.object(local_study,"MAX_FILES",2):
                with desktop.db() as c:
                    self.assertEqual(local_study.collect_batches(c,[books],desktop.extract)[:4],(5,0,0,0))
                    self.assertEqual(c.execute("SELECT count(*) FROM local_lessons").fetchone()[0],5)
                    self.assertEqual(local_study.collect_batches(c,[books],desktop.extract)[:4],(0,5,0,0))
    def test_study_calls_real_training_entry_point(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            root=Path(tmp)
            data=root/'data';data.mkdir()
            book=root/'book.txt';book.write_text('Кит является млекопитающим.',encoding='utf-8')
            with patch.object(desktop,'DATA',data),patch.object(desktop,'train',return_value='Обучено') as train:
                result=desktop.study_local([book],lambda s:None,lambda:False)
                self.assertIn('Обучено',result)
                train.assert_called_once()
                with desktop.db() as c:
                    self.assertEqual(local_study.training_texts(c),['Кит является млекопитающим.'])


class ArticleStudyTests(unittest.TestCase):
    def test_explicit_url_offline_and_online(self):
        from study import request_url
        url='https://example.org/article'
        self.assertEqual(request_url('Изучи '+url),url)
        self.assertIsNone(request_url('Что думаешь о '+url))
        self.assertEqual(request_url('Разрешаю тебе '+url),url)
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            with patch.object(desktop,'DATA',Path(tmp)),patch('web_search.read_public_article',return_value={'url':url,'title':'Статья','text':'Учебный текст. '*100,'kind':'article'}) as fetch,patch.object(desktop,'train',return_value='Обучено') as train:
                self.assertIn('Включи',desktop.answer('Изучи '+url,online=False))
                fetch.assert_not_called()
                self.assertIn('Обучено',desktop.answer('Изучи '+url,online=True))
                fetch.assert_called_once()
                train.assert_called_once()
                with desktop.db() as c:
                    self.assertEqual(c.execute("SELECT url FROM study_materials").fetchone()[0],url)

if __name__=='__main__':unittest.main()
