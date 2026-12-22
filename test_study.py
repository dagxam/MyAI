"""Network learning tests use offline fixtures; they never call public websites."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import desktop
from study import PHP_DOCS,request_topic,ready,statistics,training_texts
from project_skills import build_page
from word_model import WordLanguage
from knowledge import training_pairs

def manual_fixture(item):
    title,url,markers=item
    body=("PHP позволяет создавать веб-страницы. Первая страница PHP содержит сценарий echo и HTML-разметку. "
          "Функция htmlspecialchars преобразует специальные символы HTML. Флаги ENT_QUOTES применяют для экранирования кавычек. ")*4
    return {"title":title,"url":url,"text":body,"kind":"official"}

class StudyTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.edu=self.root/"education";self.edu.mkdir()
        self.data=self.root/"local_data";self.data.mkdir()
        self.patches=[patch.object(desktop,"DATA",self.data),patch.object(desktop,"EDU",self.edu),patch.object(desktop,"ROOT",self.root)]
        for p in self.patches:p.start()
    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()
    def test_command_detection(self):
        self.assertEqual(request_topic("Обучись в сети, как создать страницу PHP"),"как создать страницу PHP")
        self.assertEqual(request_topic("обучись в сети"),"")
        self.assertEqual(request_topic("Изучи: PHP"),"PHP")
        self.assertIsNone(request_topic("Как создать PHP страницу?"))
    def test_manual_parser_ignores_user_notes(self):
        from study import ManualParser,php_topic
        parser=ManualParser()
        parser.feed('<main><p>PHP documentation</p><div id="usernotes">unverified user comment</div></main>')
        self.assertIn("PHP documentation",parser.text())
        self.assertNotIn("unverified",parser.text())
        self.assertTrue(php_topic("как создать страницу на PHP"))
        self.assertFalse(php_topic("массивы PHP"))
    def test_network_off_and_private(self):
        with patch("study.fetch_manual") as fetch,patch("web_search.retrieve") as retrieve:
            self.assertIn("Включи кнопку",desktop.answer("Обучись в сети: PHP"))
            self.assertIn("без личных данных",desktop.answer("Обучись в сети: мой адрес local@example.org",online=True))
            fetch.assert_not_called();retrieve.assert_not_called()
    def test_php_study_trains_and_creates_offline(self):
        self.assertIn("Сначала",desktop.answer("Создай страницу на PHP «Мой сайт»"))
        with patch("study.fetch_manual",side_effect=manual_fixture) as fetch:
            ans=desktop.answer("Обучись в сети: как создать страницу на PHP",online=True)
            self.assertIn("полных материалов — 3",ans)
            self.assertIn("словесная модель",ans)
            self.assertEqual(fetch.call_count,3)
        self.assertGreater(WordLanguage(self.data/"words.npz").steps,0)
        with desktop.db() as c:
            self.assertTrue(ready(c))
            self.assertEqual(statistics(c)["Сохранённые сетевые материалы"],3)
            self.assertTrue(training_texts(c))
            self.assertEqual(training_pairs(c),[])
        with patch("study.fetch_manual") as network,patch("project_skills.shutil.which",return_value=None):
            ans=desktop.answer("Создай страницу на PHP «Мой сайт», текст: Привет мир")
            self.assertIn("Готово!",ans)
            self.assertIn("не проверен",ans)
            network.assert_not_called()
        paths=list((self.root/"projects").glob("*/index.php"))
        self.assertEqual(len(paths),1)
        code=paths[0].read_text(encoding="utf-8")
        self.assertIn("Мой сайт",code);self.assertIn("Привет мир",code)
        self.assertIn("htmlspecialchars",code)
        self.assertIn("Мой сайт",desktop.answer("Покажи проекты"))
        self.assertIn("PHP",desktop.answer("Что ты изучил?"))
    def test_partial_docs_do_not_unlock_skill(self):
        def partial(item):
            if item!=PHP_DOCS[0]:raise OSError("network")
            return manual_fixture(item)
        with patch("study.fetch_manual",side_effect=partial):
            ans=desktop.answer("Обучись в сети: PHP",online=True)
            self.assertIn("пока не получены все разделы",ans)
        with desktop.db() as c:self.assertFalse(ready(c))
    def test_generic_topic_available_offline(self):
        rows=[{"title":"Теплотрасса","url":"https://example.org/a","kind":"article","text":
               "Теплотрасса служит для передачи тепловой энергии от источника к потребителям. Теплотрасса содержит трубопроводы, теплоизоляцию и оборудование. Теплотрасса соединяет источник тепла с отопительными системами."},
              {"title":"Материал о теплотрассе","url":"https://example.org/b","kind":"snippet","text":"Теплотрасса передаёт тепло."}]
        with patch("web_search.retrieve",return_value=(rows,[])) as fetch:
            self.assertIn("полных материалов — 1",desktop.answer("Обучись в сети: теплотрасса",online=True))
            ans=desktop.answer("Что такое теплотрасса?",online=False)
            self.assertIn("тепловой",ans)
            self.assertNotIn("https://example.org/a",ans)
            self.assertIn("https://example.org/a",desktop.answer("Покажи источники"))
            fetch.assert_called_once()
        with desktop.db() as c:self.assertEqual(len(training_texts(c)),1)
    def test_dialogue_and_context(self):
        desktop.answer("Меня зовут Абдул")
        self.assertIn("Абдул",desktop.answer("Привет"))
        self.assertIn("А у тебя",desktop.answer("Как ты?"))
        self.assertIn("Пожалуйста",desktop.answer("Спасибо большое"))
        (self.edu/"notes.txt").write_text("Теплотрасса служит для передачи тепловой энергии. Теплотрасса требует теплоизоляции.",encoding="utf-8")
        desktop.learn(lambda s:None)
        desktop.answer("Что такое теплотрасса?")
        self.assertIn("тепловой",desktop.answer("Расскажи подробнее"))
    def test_php_literal_does_not_make_user_text_executable(self):
        page=build_page("x'; system('bad'); //", "<script>alert(1)</script>")
        self.assertIn("x\\'; system(\\'bad\\'); //",page)
        self.assertIn("<?= e($body) ?>",page)
        self.assertIn("ENT_QUOTES",page)
    def test_no_overwrites(self):
        from study import save
        from project_skills import create
        with desktop.db() as c:
            save(c,"PHP",[manual_fixture(x) for x in PHP_DOCS])
            with patch("project_skills.shutil.which",return_value=None):
                create(c,self.root,"Создай PHP страницу «Тест»")
                create(c,self.root,"Создай PHP страницу «Тест»")
        self.assertEqual(len(list((self.root/"projects").glob("*/index.php"))),2)

if __name__=="__main__":unittest.main()
