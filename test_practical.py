import unittest
from unittest.mock import patch
from topic_catalog import classify,guide,HTML_DOCS,ANIMATION_DOCS,SHORTCUT_DOCS
from study import request_topic,ready,official_url
from reasoning import compose
from test_study import StudyTests
from pathlib import Path
import desktop

class PracticalTests(StudyTests):
    def test_screenshot(self):
        self.assertEqual(request_topic("учись как создать ярлык ссылку на рабочем столе пк"),"как создать ярлык ссылку на рабочем столе пк")
        self.assertEqual(classify(request_topic("выучи в сети какотрыть создать страницу html и css дизайн")),"html")
        with desktop.db() as c:
            c.execute("INSERT INTO documents VALUES (?,?)",("sample.docx","В папке создан HTML-документ index.html с базовой структурой HTML5. Научиться самостоятельно создавать HTML-документы."))
        self.assertIn("@keyframes",desktop.answer("так как создать двигающуюся строку в html"))
        self.assertIn("Ярлык",desktop.answer("Как создать ярлык ссылку на рабочем столе ПК?"))
    def test_study_and_html_project(self):
        def fake(item):
            title,url,markers=item
            return {"title":title,"url":url,"text":(" ".join(markers)+" учебный материал по HTML CSS. ")*12,"kind":"official"}
        with patch("study.fetch_manual",side_effect=fake):
            answer=desktop.answer("выучи в сети какотрыть создать страницу html и css дизайн",online=True)
            self.assertIn("полных материалов — 2",answer)
            self.assertIn("словесная модель",answer)
            desktop.answer("учись как создать бегущую строку в html",online=True)
            desktop.answer("учись как создать ярлык ссылку на рабочем столе пк",online=True)
        with desktop.db() as c:
            self.assertTrue(ready(c,"html_page"))
            self.assertTrue(ready(c,"css_animation"))
            self.assertTrue(ready(c,"desktop_shortcut"))
        res=desktop.answer("Создай страницу HTML «Мой сайт», текст: Привет")
        self.assertIn("Готово",res)
        res=desktop.answer("Создай бегущую строку в HTML «Новости», текст: Привет")
        self.assertIn("Готово",res)
        files=list((self.root/"projects").glob("*/index.html"))
        self.assertEqual(len(files),2)
        self.assertTrue(any("@keyframes" in p.read_text() for p in (self.root/"projects").glob("*/style.css")))
        self.assertIn("index.html",desktop.answer("Покажи проекты"))
    def test_failure_not_claimed_as_success(self):
        with patch("study.fetch_manual",side_effect=OSError),patch("web_search.retrieve",return_value=([],["нет результатов"])):
            result=desktop.answer("учись как создать ярлык на рабочем столе ПК",online=True)
        self.assertIn("не удалось получить учебные",result)
        self.assertIn("не результат интернет-обучения",result)
        with desktop.db() as c:self.assertFalse(ready(c,"desktop_shortcut"))
    def test_source_allowlist_and_generic_retry(self):
        self.assertTrue(all(official_url(x[1]) for x in HTML_DOCS+ANIMATION_DOCS+SHORTCUT_DOCS))
        self.assertFalse(official_url("https://example.org/doc"))
        from web_search import retrieve
        with patch("web_search._retrieve_once",side_effect=[([],["нет"]),([{"title":"x"}],[])]) as call:
            rows,notes=retrieve("как создать сложную модель")
            self.assertEqual(len(rows),1)
            self.assertEqual(call.call_count,2)
    def test_generic_answer_avoid_unrelated_result(self):
        self.assertFalse(compose("как создать двигающуюся строку в html",[("doc","HTML","В папке создан HTML-документ index.html. Научиться создавать HTML-документы и страницы.")]))
# Do not discover inherited tests twice under this module.
del StudyTests
if __name__=="__main__":unittest.main()
