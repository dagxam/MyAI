"""Offline acceptance tests through the public chat path, with separate data."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import desktop
import dialogue_model
import local_study
from brain import Brain
from conversation_bootstrap import initialize
from neural_model import STARTER
from reasoning import normalize
from word_model import WordLanguage


class Student(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "installation"
        self.data = self.root / "local_data"
        self.data.mkdir(parents=True)
        for key, path in (("ROOT", self.root), ("DATA", self.data)):
            swap = patch.object(desktop, key, path)
            swap.start()
            self.addCleanup(swap.stop)
        block = patch("web_search.retrieve", side_effect=AssertionError("unexpected network"))
        block.start()
        self.addCleanup(block.stop)

    def test_held_out_dialogue_and_abstention(self):
        initialize(self.data)
        probes = {"Привет, как ты?": "готов", "Ты кто такой?": "помощник",
                  "Как тибя завут?": "myai", "Зовут как тебя?": "myai",
                  "Пожалуйста, скажи, ты для чего нужен?": "помог"}
        training = {normalize(q) for q, _ in STARTER}
        training.update(normalize(q) for rows in dialogue_model.INPUTS.values() for q in rows)
        for q in [*probes, "Москва это что?"]:
            self.assertNotIn(normalize(q), training)
        for q, part in probes.items():
            answer = desktop.answer(q).casefold()
            self.assertTrue(part in answer or (part=="помог" and "задач" in answer), answer)
        self.assertIn("?", desktop.answer("Москва это что?"))
        from clipboard_learning import save
        with desktop.db() as c:
            save(c, "Москва — столица России, город федерального значения. " + "Москва стоит на реке. "*40)
        answer = desktop.answer("Москва это что?")
        self.assertIn("столица России", answer)
        self.assertLess(len(answer), 100)
        self.assertIn("город федерального значения", desktop.answer("Покажи источники"))
        for q in ("Как зовут моего друга?", "Ты кто такой, Павел?", "Не удаляй папки", "Что значит имя?"):
            self.assertIsNone(dialogue_model.intent(q, self.data))

    def test_after_lesson_new_relation_transfer_and_retention(self):
        from portable import transfer
        initialize(self.data)
        before = Brain(self.data/"brain.npz")
        old = WordLanguage(self.data/"words.npz")
        self.assertIn("MyAI", desktop.answer("Ты кто такой?"))
        self.assertIn("?", desktop.answer("Что такое великсор?"))
        self.assertIn("?", desktop.answer("Что такое синибор?"))
        retry = desktop.answer("Синибор — учебный прибор для измерения света.")
        self.assertIn("Проверяю снова", retry)
        self.assertIn("измерения света", retry)
        with desktop.db() as c:
            self.assertEqual(c.execute("SELECT answer FROM history ORDER BY rowid DESC LIMIT 1").fetchone()[0], retry)
            self.assertIsNone(c.execute("SELECT answer FROM approved_knowledge WHERE question LIKE '%великсор%'").fetchone())
        self.assertEqual(desktop.answer("А для чего он нужен?"), "Для измерения света.")
        self.assertIn("пользователем", desktop.answer("Покажи источники"))
        self.assertIn("измерения света", desktop.answer("Что означает слово синибор?"))
        self.assertNotIn("измерения света", desktop.answer("Где находится синибор?"))
        updated = WordLanguage(self.data/"words.npz")
        self.assertIn("синибор", updated.vocab)
        self.assertEqual(old.vocab, updated.vocab[:len(old.vocab)])
        self.assertFalse(np.array_equal(before.params["q"], Brain(self.data/"brain.npz").params["q"]))
        self.assertFalse(np.array_equal(old.w, updated.w))
        (self.root/"MyAI.exe").write_bytes(b"transfer fixture")
        drive = self.root.parent/"drive"
        drive.mkdir()
        dest = transfer(self.root, drive)/"local_data"
        np.testing.assert_array_equal(updated.w, WordLanguage(dest/"words.npz").w)
        with patch.object(desktop, "DATA", dest):
            self.assertIn("измерения света", desktop.answer("Синибор это что?"))
            self.assertIn("MyAI", desktop.answer("Как тибя завут?"))
            self.assertIn("помощник", desktop.answer("Ты кто такой?"))
            self.assertIn("готов", desktop.answer("Привет, как ты?").lower())

    def test_declined_lesson_and_ambiguity(self):
        self.assertIn("?", desktop.answer("Новое слово: Зонтар"))
        self.assertIn("?", desktop.answer("Ответ: Не знаю"))
        desktop.answer("Ответ: Лимар — игрушка.")
        with desktop.db() as c:
            self.assertFalse(c.execute("SELECT * FROM approved_knowledge").fetchall())
        self.assertIn("игрушка", desktop.answer("Ответ: Зонтар — игрушка."))
        self.assertIn("игрушка", desktop.answer("Что означает зонтар?"))
        self.assertNotIn("игрушка", desktop.answer("Какова цена зонтара?"))

    def test_short_teacher_explanation(self):
        desktop.answer("Новое слово: Велир")
        self.assertIn("?",desktop.answer("Ответ: возможно, это таймер"))
        self.assertIn("Велир",desktop.answer("Ответ: это прибор для подсчёта шагов"))
        self.assertIn("подсчёта шагов",desktop.answer("Для чего нужен велир?"))

    def test_new_composition_not_in_lessons(self):
        q = "Составь предложение из слов схему, пилот, изучает"
        self.assertIn("?", desktop.answer(q))
        for lesson in ("Пилот изучает карту.", "Мастер изучает схему."):
            desktop.answer("Учебное предложение: " + lesson)
        self.assertIn("Пилот изучает схему.", desktop.answer(q))
        self.assertIn("Мастер изучает карту.", desktop.answer("Придумай новое предложение со словом мастер"))
        self.assertIn("?", desktop.answer("Составь предложение из слов мастер читает схему"))
        self.assertIn("?", desktop.answer("Составь предложение из слов пилот изучает карту"))

    def test_contradiction_checks_precede_confirmation(self):
        from knowledge import approve, training_pairs
        from reflection import clean_arithmetic
        with desktop.db() as c:
            c.execute("INSERT INTO documents VALUES (?,?)", ("A.txt", "2+2=4. "*20))
            c.execute("INSERT INTO documents VALUES (?,?)", ("B.txt", "2+2=5."))
            approve(c, "Что такое ферон?", "Ферон — минерал.")
            from mind import sync
            sync(c)
        desktop.answer("Ферон не является минералом.")
        self.assertIn("противореч", desktop.answer("Ферон это что?"))
        self.assertIn("противореч", desktop.answer("2+2=5"))
        self.assertIn("Результат: 4", desktop.answer("2+2=4"))
        desktop.correct("2+2", "5")
        with desktop.db() as c:
            self.assertNotIn(("2+2", "5"), training_pairs(c))
        self.assertIn("5 [B.txt]", desktop.answer("Сколько будет 2+2?"))
        self.assertIn("2+2=4", clean_arithmetic("2+2=4. 2+2=5."))
        self.assertNotIn("2+2=5", clean_arithmetic("2+2=4. 2+2=5."))

    def test_rejected_definition_not_reused(self):
        from knowledge import best_confirmed, training_pairs
        desktop.answer("Что такое мивор?")
        desktop.answer("Ответ: Мивор — минерал.")
        desktop.answer("Мивор не является минералом.")
        self.assertIn("Ответ: 2",desktop.answer("Мивор это что?"))
        desktop.answer("Ответ: 2")
        with desktop.db() as c:
            self.assertIsNone(best_confirmed(c,"Что такое мивор?"))
            self.assertNotIn("Мивор — минерал.", [a for _,a in training_pairs(c)])
        self.assertNotIn("Мивор — минерал.",desktop.answer("Что такое мивор?"))
        self.assertIn("?",desktop.answer("Что за слово мивор?"))
        self.assertIn("растение", desktop.answer("Ответ: Мивор — растение."))
        self.assertIn("растение", desktop.answer("Что такое мивор?"))

    def test_orphan_reply_stays_local(self):
        with patch("web_search.search", side_effect=AssertionError("unexpected network")):
            self.assertIn("К какому вопросу",desktop.answer("Ответ: Ривон — металл.",online=True))
        with desktop.db() as c:
            self.assertFalse(c.execute("SELECT * FROM approved_knowledge").fetchall())

    def test_corrected_alias_wins_and_retrains(self):
        from knowledge import approve,training_pairs
        with desktop.db() as c:
            approve(c, "Что такое зорин?", "Старый ответ.")
        desktop.train(lambda _: None)
        first = Brain(self.data/"brain.npz")
        desktop.correct("Что означает зорин?", "Зорин — условная метка.")
        desktop.train(lambda _: None, only_changed=True)
        self.assertIn("условная метка",desktop.answer("Что такое зорин?"))
        self.assertGreater(Brain(self.data/"brain.npz").steps, first.steps)
        with desktop.db() as c:
            self.assertNotIn("Старый ответ.", [a for _,a in training_pairs(c)])

    def test_single_word_and_predictive_change(self):
        path = self.data/"words.npz"
        model = WordLanguage(path)
        model.train("флорим", steps=4)
        self.assertIn("флорим", WordLanguage(path).vocab)
        model.train("река пруд лес берег вода", steps=4)
        def margin(net):
            scores = net.next_logits("лес")
            return scores["река"] - scores["пруд"]
        baseline = margin(model)
        model.train("лес река\nберег пруд", steps=45)
        trained = WordLanguage(path)
        self.assertGreater(margin(trained), baseline + 1.)
        reverse = trained.next_logits("берег")
        self.assertGreater(reverse["пруд"], reverse["река"] + 1.)
        checkpoint = path.read_bytes()
        model.train("неизвестный", cancel=lambda: True)
        self.assertEqual(checkpoint, path.read_bytes())

    def test_interrupted_folder_and_later_pages(self):
        books = self.root/"books"
        books.mkdir()
        for i in range(6):
            (books/f"{i}.txt").write_text("А"*100 if i<2 else f"Глава {i}.", encoding="utf-8")
        with patch.object(local_study,"MAX_FILES",2), patch.object(local_study,"MAX_BYTES",65):
            with desktop.db() as c:
                self.assertTrue(local_study.collect_batches(c,[books],desktop.extract,max_batches=1)[4])
            with desktop.db() as c:
                stop = []
                first = local_study.collect_batches(c,[books],desktop.extract,lambda s:stop.append(s) if "символов" in s else None,lambda:bool(stop))
                self.assertEqual(first[0],1)
            with desktop.db() as c:
                self.assertEqual(local_study.collect_batches(c,[books],desktop.extract)[:2],(3,1))
                c.executemany("INSERT INTO local_lessons VALUES (?,?,?)",[(str(i),f"Урок {i}",i) for i in range(107)])
                self.assertIn("Урок 0",local_study.training_texts(c,phase=1))

    def test_rule_order_play_to_end_and_changed_rules(self):
        desktop.answer("Правила игры Штурм: за ход прибавлять от 1 до 2, цель 6, выигрывает достигший цели.")
        self.assertIn("Цель 6", desktop.answer("Сыграем в Штурм"))
        self.assertIn("теперь 3", desktop.answer("Ход: 2"))
        self.assertIn("выиграл", desktop.answer("Ход: 1"))
        from game_learning import training_examples, active
        with desktop.db() as c:
            self.assertIsNone(active(c))
            self.assertTrue(any("победа" in a for q,a in training_examples(c)))
        desktop.answer("Сыграем в Штурм")
        desktop.answer("Правила игры Штурм: каждое слово начинается с последней буквы предыдущего.")
        self.assertIn("Нет активной игры", desktop.answer("Ход: 2"))

    def test_text_drop_is_data_only(self):
        from material_drop import parse
        body = "import os\nprint('учебный текст')"
        self.assertEqual(parse(body, None, plain_text=True), ("text", body))
        with self.assertRaises(ValueError):
            parse("password = sample", None, plain_text=True)

    def test_real_browser_repair_and_recall(self):
        import code_practice
        from clipboard_learning import save
        with desktop.db() as c:
            save(c, "<style>p {color: bluue;}</style><script>throw 1</script>")
        result = desktop.answer("Создай HTML страницу, цвет текста как в примере")
        self.assertIn("bluue → blue", result)
        self.assertNotIn("<script>", result)
        if "Браузер подтвердил" not in result:
            self.assertIn("браузерн", result)
            self.assertIn("Пока нет", code_answer := desktop.answer("Покажи проверенный код"))
            self.assertNotIn("<style>", code_answer)
            self.skipTest("Local sandboxed Edge/Chromium unavailable")
        self.assertIn("успешный опыт",desktop.answer("Код верный"))
        saved = desktop.answer("Покажи проверенный код")
        self.assertIn("color: blue;", saved)
        self.assertIn("пользователь",saved)
        self.assertEqual(code_practice.browser_check("color","red",expected="blue")[0],"failed")


if __name__ == "__main__":
    unittest.main()
