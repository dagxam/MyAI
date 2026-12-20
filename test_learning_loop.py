import unittest
from unittest.mock import patch
from learning_loop import learn_from_search, next_step

class LearningLoopTests(unittest.TestCase):
    def test_no_candidate(self):
        self.assertEqual(learn_from_search(None,"PHP",[],""),0)
    def test_private(self):
        with patch("learning_loop.sensitive",return_value=True):
            self.assertEqual(learn_from_search(None,"private",[{}],"answer"),0)
    def test_offline(self):
        self.assertIn("PHP",next_step("PHP",False))
    def test_snippets_not_training(self):
        self.assertEqual(learn_from_search(None,"PHP",[{"kind":"snippet","text":"a"*200}],"answer"),0)

if __name__=="__main__":
    unittest.main()
