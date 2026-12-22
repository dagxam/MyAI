import tempfile
import unittest
from pathlib import Path
from conversation_bootstrap import needed,initialize,MODEL_FILES
from brain import Brain
from word_model import WordLanguage

class BootstrapTests(unittest.TestCase):
    def test_first_run_trains_local_models_without_replacing_existing(self):
        with tempfile.TemporaryDirectory() as d:
            data=Path(d)
            self.assertTrue(needed(data))
            initialize(data)
            self.assertFalse(needed(data))
            self.assertGreater(Brain(data/"brain.npz").steps,0)
            model=WordLanguage(data/"words.npz")
            self.assertGreater(model.steps,0)
            self.assertIn("помощник",model.vocab)
            originals={name:(data/name).read_bytes() for name in MODEL_FILES}
            initialize(data)
            self.assertEqual(originals,{name:(data/name).read_bytes() for name in MODEL_FILES})
    def test_word_vocabulary_grows_and_preserves_checkpoint(self):
        import numpy as np
        from neural_model import atomic_save
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"words.npz"
            old=WordLanguage(path)
            old.vocab.extend(["старое","слово"])
            atomic_save(path,steps=3,vocab=np.asarray(old.vocab),backend="CPU",
                        **{name:getattr(old,name) for name in ("e","w","b","o","c")})
            current=WordLanguage(path)
            current.grow(4096)
            self.assertEqual(current.ids("старое слово"),[3,4])
            np.testing.assert_array_equal(current.e[:2048],old.e)
            np.testing.assert_array_equal(current.o[:,:2048],old.o)
            np.testing.assert_array_equal(current.c[:2048],old.c)
            # Old checkpoint still loads and grows from real vocabulary training.
            current=WordLanguage(path)
            corpus=" ".join("word"+str(i) for i in range(2500))
            current.train(corpus,steps=1)
            reloaded=WordLanguage(path)
            self.assertGreater(reloaded.capacity,2048)
            self.assertEqual(reloaded.ids("старое слово"),[3,4])
            self.assertIn("word2499",reloaded.vocab)
    def test_cancel_does_not_create_weights(self):
        with tempfile.TemporaryDirectory() as d:
            initialize(d,cancel=lambda:True)
            self.assertTrue(needed(d))

if __name__=="__main__":unittest.main()
