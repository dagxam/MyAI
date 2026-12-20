import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import desktop
from knowledge import approve,best_confirmed
from dialogue_context import effective_latest
from experience import begin_question,finish_question
from privacy import delete_history

class ContextTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.edu=self.root/"education";self.edu.mkdir()
        self.data=self.root/"local_data";self.data.mkdir()
        self.patches=[patch.object(desktop,"DATA",self.data),patch.object(desktop,"ROOT",self.root),patch.object(desktop,"EDU",self.edu)]
        for p in self.patches:p.start()
    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()
    def seed(self):
        with desktop.db() as c:
            for q,a in (("Что такое SSD?","Твердотельный накопитель."),
                        ("Сколько стоит SSD?","90 евро."),
                        ("Для чего нужен SSD?","Хранение файлов."),
                        ("Как работает SSD?","Использует флеш-память."),
                        ("Что такое HDD?","Магнитный накопитель."),
                        ("Сколько стоит HDD?","50 евро."),
                        ("Для чего нужен HDD?","Длительное хранение данных.")):
                approve(c,q,a)
    def test_multi_turn_preserved_after_new_connection(self):
        self.seed()
        self.assertIn("Твердотельный",desktop.answer("Что такое SSD?"))
        self.assertIn("90 евро",desktop.answer("А сколько стоит?"))
        self.assertIn("Хранение файлов",desktop.answer("А для чего нужен?"))
        desktop.answer("Спасибо")
        self.assertIn("флеш-память",desktop.answer("А как он работает?"))
        with desktop.db() as c:
            rows=c.execute("SELECT kind,topic,root_id FROM dialogue_context ORDER BY history_id").fetchall()
            self.assertEqual([x[0] for x in rows],["new","followup","followup","neutral","followup"])
            self.assertEqual(rows[0][2],rows[-1][2])
            self.assertEqual(rows[-1][1],"ssd")
    def test_switch_and_correct_right_subject(self):
        self.seed()
        desktop.answer("Что такое SSD?")
        self.assertIn("Магнитный",desktop.answer("А HDD?"))
        self.assertIn("50 евро",desktop.answer("А сколько стоит?"))
        desktop.correct("А сколько стоит?","65 евро.")
        with desktop.db() as c:
            self.assertIn("65 евро",best_confirmed(c,"Сколько стоит HDD?"))
            self.assertIn("90 евро",best_confirmed(c,"Сколько стоит SSD?"))
            self.assertIsNone(best_confirmed(c,"А сколько стоит?"))
    def test_explicit_new_topic_and_reset(self):
        self.seed()
        desktop.answer("Что такое SSD?")
        self.assertIn("Магнитный",desktop.answer("А что такое HDD?"))
        self.assertIn("50 евро",desktop.answer("А какая цена?"))
        desktop.answer("Начнём новый разговор")
        with patch("web_search.retrieve") as fetch:
            ans=desktop.answer("А сколько он стоит?",online=True)
            self.assertIn("предмете",ans)
            fetch.assert_not_called()
    def test_ambiguous_subject_not_guessed(self):
        self.seed()
        desktop.answer("Что такое SSD и HDD?")
        ans=desktop.answer("А сколько он стоит?")
        self.assertIn("предмете",ans)
        self.assertNotIn("90 евро",ans)
        self.assertNotIn("50 евро",ans)
    def test_repeat_and_numbered_previous_answer(self):
        with desktop.db() as c:
            approve(c,"Что такое набор?","1. Первый элемент.\n2. Второй элемент.")
        desktop.answer("Что такое набор?")
        a=desktop.answer("Повтори второй пункт")
        self.assertIn("2. Второй элемент.",a)
        self.assertIn("предыдущем ответе",a)
        a=desktop.answer("Повтори ответ")
        self.assertIn("Первый элемент",a)
        self.assertIn("Второй элемент",a)
    def test_public_topic_followup_search(self):
        rows1=[{"url":"https://example.org/a","title":"Материал о зебрах","text":"Зебры являются полосатыми животными.", "kind":"snippet"}]
        rows2=[{"url":"https://example.org/b","title":"Зебры","text":"Зебры находятся в саваннах Африки.", "kind":"snippet"}]
        with patch("web_search.retrieve",side_effect=[(rows1,[]),(rows2,[])]) as fetch:
            self.assertIn("полосатыми",desktop.answer("Что такое зебры?",online=True))
            self.assertIn("саваннах",desktop.answer("А где они находятся?",online=True))
            self.assertEqual(fetch.call_args_list[1].args[0].lower(),"где находится зебры")
            self.assertEqual(fetch.call_count,2)
    def test_sensitive_context_never_reused_or_sent(self):
        with patch("web_search.retrieve") as fetch:
            desktop.answer("Что такое мой секретный ключ?",online=True)
            ans=desktop.answer("А сколько стоит?",online=True)
            self.assertIn("предмете",ans)
            fetch.assert_not_called()
        with desktop.db() as c:
            self.assertFalse(any("секретный" in row[0] for row in c.execute("SELECT effective_question FROM dialogue_context")))
    def test_delete_root_does_not_restore_stale_focus(self):
        self.seed()
        desktop.answer("Что такое SSD?")
        desktop.answer("А сколько стоит?")
        with desktop.db() as c:
            root=c.execute("SELECT min(rowid) FROM history").fetchone()[0]
            delete_history(c,[root])
            self.assertEqual(c.execute("SELECT topic,kind FROM dialogue_context").fetchone(),("", "reset"))
        self.assertIn("предмете",desktop.answer("А для чего нужен?"))
        with desktop.db() as c:
            delete_history(c)
            self.assertEqual(c.execute("SELECT count(*) FROM dialogue_context").fetchone()[0],0)
    def test_legacy_migration(self):
        self.seed()
        with desktop.db() as c:
            ident=begin_question(c,"Что такое SSD?")
            finish_question(c,ident,"Твердотельный накопитель.","local")
        self.assertIn("90 евро",desktop.answer("А сколько стоит?"))
    def test_verifiable_calculation_explanation(self):
        self.assertIn("Результат: 56",desktop.answer("20 процентов от 280"))
        self.assertIn("280 × 20",desktop.answer("Почему?"))

if __name__=="__main__":unittest.main()
