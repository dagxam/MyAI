import sqlite3
import unittest
from unittest.mock import patch
import subprocess
import code_practice as p

class PracticeTests(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(":memory:")
    def tearDown(self):
        self.c.close()
    def test_repairs_and_remembers(self):
        with patch.object(p,"browser_check",return_value=("browser","Проверено")) as check:
            value,detail,errors=p.practice(self.c,"color","bluue",["red"])
        self.assertEqual(value,"blue")
        self.assertEqual(errors,["bluue"])
        check.assert_called_once_with("color","blue")
        self.assertEqual(p.preferred(self.c,"color",["bluue","blue","red"])[0],"blue")
        self.assertTrue(any("локальный браузер" in a for q,a in p.training_examples(self.c)))
    def test_does_not_change_requested_value(self):
        with patch.object(p,"browser_check") as check:
            value,_,errors=p.practice(self.c,"color","#12345",["red"],explicit=True)
        self.assertIsNone(value)
        self.assertEqual(errors,["#12345"])
        check.assert_not_called()
    def test_rejects_code_in_value(self):
        with patch.object(p,"browser_path") as browser:
            self.assertEqual(p.browser_check("color","red;url(https://example.org)")[0],"failed")
        browser.assert_not_called()
    def test_browser_output_and_failure(self):
        with patch.object(p,"browser_path",return_value="/fake-browser"), patch.object(p.subprocess,"run",return_value=subprocess.CompletedProcess([],0,'<html><body data-myai-test="passed"></body></html>','')) as run:
            self.assertEqual(p.browser_check("color","red")[0],"browser")
            args=run.call_args.args[0]
            self.assertNotIn("--no-sandbox",args)
            self.assertIn("--host-resolver-rules=MAP * ~NOTFOUND",args)
            self.assertIn("data:text/html",args[-1])
        with patch.object(p,"browser_path",return_value="/fake-browser"),patch.object(p.subprocess,"run",side_effect=OSError):
            self.assertEqual(p.browser_check("color","red")[0],"static")
    def test_explicit_feedback(self):
        p.record(self.c,"color","red","browser","ok")
        self.assertIn("не подошёл",p.feedback(self.c,"код неверный"))
        self.assertEqual(p.preferred(self.c,"color",["red","blue"]),["blue","red"])
        self.assertFalse(any("локальный браузер" in a for q,a in p.training_examples(self.c)))
    def test_browser_failure_retries_alternative(self):
        with patch.object(p,"browser_check",side_effect=[("failed","wrong"),("browser","ok")]):
            value,detail,errors=p.practice(self.c,"color","red",["blue"])
        self.assertEqual((value,errors),("blue",["red"]))
    def test_cancellation(self):
        with patch.object(p,"browser_check") as check:
            self.assertIsNone(p.practice(self.c,"color","red",cancelled=lambda:True)[0])
        check.assert_not_called()

if __name__=="__main__":unittest.main()
