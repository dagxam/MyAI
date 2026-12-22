import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from brain import Brain,GroundedRanker,encode,decode,BOS,ANSWER,EOS,CONTEXT,PAD
from neural_model import NeuralRanker

class BrainTests(unittest.TestCase):
    def test_training_changes_attention_and_improves_loss(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'brain.npz'
            model=Brain(path)
            docs=['Вода состоит из молекул. Земля вращается вокруг Солнца.']
            pairs=[('Из чего состоит вода?','Из молекул.')]
            original={k:v.copy() for k,v in model.params.items()}
            x=[BOS]+encode(pairs[0][0])+[ANSWER]+encode(pairs[0][1])+[EOS]
            ids=np.array([x[:-1]],np.int32)
            target=np.array([x[1:]],np.int32)
            before,_=model.gradients(ids,target,model.params,np)
            model.train(docs,pairs,steps=120)
            after,_=model.gradients(ids,target,model.params,np)
            self.assertLess(after,before-.2)
            for k in ('embed','q','k','v','head'):
                self.assertGreater(np.max(np.abs(original[k]-model.params[k])),1e-6,k)
            loaded=Brain(path)
            self.assertEqual(loaded.steps,120)
            for k in model.params: np.testing.assert_array_equal(model.params[k],loaded.params[k])
            loaded.train(docs,pairs,steps=5)
            self.assertEqual(Brain(path).steps,125)
            self.assertTrue(np.isfinite(loaded.score('Из чего вода?','Из молекул.')))
            self.assertTrue(np.isfinite(loaded.score('Очень длинный русский вопрос '*20,'Длинный ответ с кириллицей '*20)))
            self.assertIsInstance(loaded.generate('Из чего вода?',length=10),str)

    def test_attention_cannot_see_future_and_cancel_keeps_checkpoint(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'brain.npz';b=Brain(p)
            a,_=b.forward(np.array([[BOS,23,45,56]],np.int32),b.params,np)
            c,_=b.forward(np.array([[BOS,23,89,90]],np.int32),b.params,np)
            np.testing.assert_allclose(a[:,:2],c[:,:2])
            self.assertIsNone(b.train(['Пример'],[],cancel=lambda:True))
            self.assertFalse(p.exists())
            b.train(['Пример'],[],steps=2)
            saved=p.read_bytes()
            self.assertIsNone(b.train(['Другой пример'],[],cancel=lambda:True))
            self.assertEqual(p.read_bytes(),saved)
            self.assertEqual(decode(encode('Русский, English, தமிழ், 日本語 🧠')),'Русский, English, தமிழ், 日本語 🧠')

    def test_local_training_and_evidence_gate(self):
        import desktop
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);edu=root/'education';data=root/'local_data'
            edu.mkdir();data.mkdir()
            (edu/'lesson.txt').write_text('Сапфир является минералом. Минерал является веществом.',encoding='utf-8')
            with patch.object(desktop,'ROOT',root),patch.object(desktop,'EDU',edu),patch.object(desktop,'DATA',data):
                desktop.learn(lambda s:None)
                desktop.correct('Что такое сапфир?','Сапфир является минералом.')
                self.assertIn('нейронное ядро внимания',desktop.train(lambda s:None))
                self.assertEqual(Brain(data/'brain.npz').steps,80)
                self.assertIn('Новых учебных данных нет',desktop.train(lambda s:None,only_changed=True))
                self.assertIn('Сапфир',desktop.answer('Что такое сапфир?'))
                self.assertIn('Не нашёл',desktop.answer('Где находится незнакомая планета Зорб?'))
                self.assertIn('Ядро внимания: 80',desktop.knowledge_report())
                desktop.answer('Твоё имя будет Альфа')
                desktop.answer('Меня зовут Тест')
                self.assertIn('незнакомая планета',desktop.answer('Задай мне вопрос'))
                self.assertIn('учебный пример',desktop.answer('Ответ: Планета Зорб — выдуманная планета.'))
                self.assertIn('выдуманная планета',desktop.answer('Где находится незнакомая планета Зорб?'))
                self.assertIn('Новых учебных данных нет',desktop.train(lambda s:None,only_changed=True))
                self.assertEqual(Brain(data/'brain.npz').steps,160)

if __name__=='__main__':unittest.main()
