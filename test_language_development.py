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
    def test_combined_greeting_and_status(self):
        for phrase in ("Привет, как ты?", "Добрый вечер! Как твои дела?", "Салам, как поживаешь?",
                       "Привет, что делаешь?", "Здравствуй, MyAI, как у тебя настроение?"):
            reply=self.ask(phrase)
            self.assertNotIn("Не нашёл",reply)
            self.assertTrue(any(x in reply.lower() for x in ("готов","общаюсь","на связи","учиться","обучение")),reply)
            with desktop.db() as c:
                self.assertEqual(c.execute("SELECT origin FROM dialogue_meta ORDER BY history_id DESC LIMIT 1").fetchone()[0],"conversation")
        self.ask("Твоё имя будет Альфа")
        self.assertIn("готов",self.ask("Привет, Альфа, как ты?").lower())
        with desktop.db() as c:
            from conversation import reply
            self.assertIsNone(reply(c,"Привет, что такое SSD?",self.data))
    def test_basic_role_dialogue_from_empty_memory(self):
        for phrase in ("Зачем ты?", "Для чего ты нужен?", "Почему тебя создали?", "Что ты можешь?", "Как ты устроен?", "Привет, кто ты?", "Привет, зачем ты?", "Ты кто?", "Ты кто такой?", "ты кто ткой?", "ты что умееш?"):
            answer=self.ask(phrase)
            self.assertNotIn("Не нашёл",answer)
            self.assertTrue(any(x in answer.lower() for x in ("помога","помощник","учить","учусь","учиться","задач")),answer)
        self.ask("Твоё имя будет Альфа")
        self.assertIn("Альфа",self.ask("Привет, как тебя зовут?"))
        self.assertIn("Альфа",self.ask("Как тибя завут?"))
        from conversation import basic_intent
        self.assertIsNone(basic_intent("Кто такой Пушкин?"))
        self.assertIsNone(basic_intent("Как зовут моего друга?"))
        self.assertIsNone(basic_intent("Удали все файлы"))
    def test_local_definition_concise_sources_on_request(self):
        from clipboard_learning import save
        with desktop.db() as c:
            save(c,"Москва находится в Евразии. Москва находится в России. Москва — столица России, город федерального значения, центр Центрального федерального округа. Московская область в состав не входит.")
        self.assertEqual(self.ask("Москва это что?"),"По изученному материалу: Москва — столица России.")
        details=self.ask("Покажи источники")
        self.assertIn("Источники:",details)
        self.assertIn("Учебный текст из буфера",details)
        self.assertIn("город федерального значения",details)
        with desktop.db() as c:
            from privacy import delete_history
            delete_history(c)
            self.assertEqual(c.execute("SELECT count(*) FROM answer_evidence").fetchone()[0],0)
    def test_web_answer_keeps_sources_off_chat_but_available(self):
        rows=[{"url":"https://example.org/a","title":"Зебры","text":"Зебры являются полосатыми животными.","kind":"snippet"}]
        with patch("web_search.retrieve",return_value=(rows,[])):
            answer=desktop.answer("Что такое зебры?",online=True)
        self.assertIn("полосатыми",answer)
        self.assertIn("не проверены независимо",answer)
        self.assertNotIn("https://",answer)
        self.assertIn("https://example.org/a",self.ask("Покажи источники"))
    def test_natural_sentence_creation_and_missing_skill(self):
        self.ask("Учебное предложение: Мама мыла раму.")
        self.assertIn("изученный пример",self.ask("Создай предложение из изученного слова"))
        self.ask("Учебное предложение: Папа мыл посуду.")
        for question in ("Создай предложение из изученных слов","Напиши новое предложение из выученных слов","Сделай мне предложение"):
            self.assertIn("Новое учебное предложение",self.ask(question))
        self.assertIn("предложение",self.ask("Создай приложение из изученных слов"))
        self.assertIn("Какое приложение",self.ask("Создай приложение"))
    def test_unknown_word_teacher_and_persistent_knowledge(self):
        self.assertIn("Ответ: …",self.ask("Что такое зорб?"))
        self.assertIn("учебный пример",self.ask("Ответ: Зорб — вымышленное устройство для опыта."))
        self.assertIn("вымышленное устройство",self.ask("Зорб это что?"))
        self.assertIn("Новое слово",self.ask("Составь предложение со словом лирана"))
        self.assertIn("Изучил слово",self.ask("Новое слово: Лирана — название вымышленной книги"))
        self.assertIn("вымышленной книги",self.ask("Что означает слово лирана?"))
        self.assertGreater(Brain(self.data/"brain.npz").steps,0)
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
