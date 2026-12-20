"""Small offline regression suite. Run: python -m unittest test_neural_model"""
import tempfile
import unittest
from pathlib import Path
import numpy as np
from neural_model import NeuralRanker, TinyLanguage, train_models

class NeuralTrainingTest(unittest.TestCase):
    def test_weights_change_and_resume(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            before=NeuralRanker(root/'ranker.npz').w.copy()
            old=TinyLanguage(root/'language.npz').w.copy()
            train_models(root,["Теплотрасса находится в аварийном состоянии."],
                         [("кому обращение","председателю правительства")])
            rank=NeuralRanker(root/'ranker.npz')
            lm=TinyLanguage(root/'language.npz')
            self.assertEqual(rank.steps,80)
            self.assertEqual(lm.steps,100)
            self.assertGreater(float(np.max(np.abs(rank.w-before))),0)
            self.assertGreater(float(np.max(np.abs(lm.w-old))),0)
            self.assertTrue(np.isfinite(rank.w).all())
            self.assertTrue(np.isfinite(lm.w).all())
            self.assertEqual(len(lm.generate("привет",40)),40)
            train_models(root,["Теплотрасса находится в аварийном состоянии."],[])
            self.assertEqual(NeuralRanker(root/'ranker.npz').steps,160)
            self.assertEqual(TinyLanguage(root/'language.npz').steps,200)
    def test_cancel_no_checkpoint(self):
        with tempfile.TemporaryDirectory() as d:
            train_models(d,[],[],cancel=lambda:True)
            self.assertFalse((Path(d)/'ranker.npz').exists())
            self.assertFalse((Path(d)/'language.npz').exists())

if __name__=="__main__":
    unittest.main()
