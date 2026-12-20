"""Regression tests for local inference, contradiction handling and self-review."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import desktop
from mind import closure,statistics
from knowledge import training_pairs

class MindTests(unittest.TestCase):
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
    def ask(self,question):return desktop.answer(question)
    def test_conditional_scenario(self):
        self.ask("Если кабель подключен и питание поступает, то диагностика возможна")
        self.ask("Факт: кабель подключен")
        self.assertIn("проверить питание поступает",self.ask("Диагностика возможна?"))
        self.assertIn("диагностика возможна",self.ask("Что будет, если питание поступает?"))
        self.assertIn("проверить питание поступает",self.ask("Диагностика возможна?"))
        self.ask("Факт: питание поступает")
        self.assertIn("Логический вывод",self.ask("Диагностика возможна?"))
        self.assertIn("кабель подключен",self.ask("Почему?"))
    def test_multi_hop_persists_and_proves(self):
        self.ask("SSD является накопителем")
        self.ask("Накопитель является устройством хранения данных")
        ans=self.ask("Является ли SSD устройством хранения данных?")
        self.assertIn("Логический вывод:",ans)
        self.assertIn("SSD является накопителем",ans)
        self.assertIn("Накопитель является устройством хранения данных",ans)
        self.assertIn("Логические выводы: 1",self.ask("Статистика интеллекта"))
        with desktop.db() as c:
            examples=training_pairs(c)
            self.assertEqual(len(examples),2)
            self.assertTrue(all("Пользователь сообщил" in answer for _,answer in examples))
    def test_location_and_part(self):
        self.ask("Модуль входит в состав прибора")
        self.ask("Прибор входит в состав комплекса")
        self.assertIn("Логический вывод",self.ask("В состав чего входит модуль?"))
        self.ask("Москва находится в России")
        self.ask("Россия находится в Евразии")
        self.assertIn("Москва находится в Евразии",self.ask("Где находится Москва?"))
    def test_rules_do_not_assert_their_premises(self):
        self.ask("Правило: если индикатор горит, то питание поступает")
        self.assertNotIn("Да, при данных",self.ask("Следует ли, что питание поступает?"))
        self.ask("Факт: индикатор горит")
        self.assertIn("Да, при данных",self.ask("Следует ли, что питание поступает?"))
        self.ask("Правило: если питание поступает, то диагностика возможна")
        self.assertIn("Логический вывод",self.ask("Следует ли, что диагностика возможна?"))
        self.assertNotIn("Да, при данных",self.ask("Следует ли, что устройство исправно?"))
    def test_contradiction_prevents_inference(self):
        self.ask("SSD является накопителем")
        self.ask("Накопитель является устройством")
        self.ask("Накопитель не является устройством")
        result=self.ask("Является ли накопитель устройством?")
        self.assertIn("противоречие",result)
        self.assertNotIn("Да, при данных",self.ask("Является ли SSD устройством?"))
        with desktop.db() as c:
            self.assertEqual(statistics(c)["Логические выводы"],0)
            self.assertEqual(statistics(c)["Противоречивые пары"],1)
    def test_retract_and_question_without_punctuation(self):
        self.ask("SSD является накопителем")
        self.ask("Накопитель является устройством")
        self.ask("Накопитель не является устройством")
        self.assertIn("противоречие",self.ask("Является ли накопитель устройством?"))
        self.assertIn("отозвано",self.ask("Забудь факт: Накопитель не является устройством"))
        self.assertIn("Логический вывод",self.ask("Является ли SSD устройством?"))
        before=self.ask("Статистика интеллекта")
        self.ask("Кто является президентом")
        self.assertEqual(before,self.ask("Статистика интеллекта"))
    def test_document_extraction_and_replacement(self):
        path=self.edu/"учебник.txt"
        path.write_text("SSD является накопителем. Накопитель является устройством хранения данных.",encoding="utf-8")
        desktop.learn(lambda s:None)
        ans=self.ask("Является ли SSD устройством хранения данных?")
        self.assertIn("Логический вывод",ans)
        self.assertIn("Документ: учебник.txt",ans)
        path.write_text("SSD является накопителем. Другое учебное утверждение.",encoding="utf-8")
        desktop.learn(lambda s:None)
        with desktop.db() as c:self.assertEqual(statistics(c)["Логические выводы"],0)
    def test_revisits_previous_question_without_network(self):
        self.assertIn("Не нашёл",self.ask("Где находится маяк?"))
        with desktop.db() as c:
            self.assertEqual(c.execute("SELECT origin FROM dialogue_meta ORDER BY history_id DESC LIMIT 1").fetchone()[0],"unresolved")
            # Questions recorded by 2.0–2.2 must still be retried after upgrade.
            c.execute("UPDATE history SET answer='Для задачи «Где находится маяк?» мне пока не хватает знаний. Включи сеть.'")
            c.execute("UPDATE dialogue_meta SET origin='local'")
        self.ask("Маяк находится в городе")
        self.ask("Город находится в регионе")
        with patch("web_search.retrieve") as retrieve:
            result=desktop.develop(lambda s:None)
            retrieve.assert_not_called()
        self.assertIn("новых возможных ответов: 1",result)
        self.assertIn("маяк",self.ask("Покажи новые ответы").lower())
        with desktop.db() as c:self.assertEqual(c.execute("SELECT COUNT(*) FROM approved_knowledge").fetchone()[0],0)
    def test_does_not_infer_from_unrelated_or_uncertain_text(self):
        path=self.edu/"notes.txt"
        path.write_text("Возможно, SSD является процессором. Устройство находится в аварийном состоянии.",encoding="utf-8")
        desktop.learn(lambda s:None)
        with desktop.db() as c:self.assertEqual(statistics(c)["Исходные утверждения"],0)
        self.assertNotIn("Да, при данных",self.ask("Является ли SSD процессором?"))

if __name__=="__main__":unittest.main()
