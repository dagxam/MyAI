import threading
import unittest
from unittest.mock import patch,MagicMock
from speech import Speech

class SpeechTests(unittest.TestCase):
    def test_text_to_local_process_not_shell(self):
        finished=threading.Event()
        process=MagicMock()
        process.poll.return_value=None
        process.returncode=0
        def communicate(text,timeout):
            self.assertEqual(text,"Кто это? Что мне изучить?")
            finished.set()
            return ("","")
        process.communicate.side_effect=communicate
        with patch("speech.command",return_value=["local-voice","--stdin"]),patch("speech.subprocess.Popen",return_value=process) as launch:
            voice=Speech()
            voice.say("Кто это? Что мне изучить?")
            self.assertTrue(finished.wait(3))
            self.assertEqual(launch.call_args.args[0],["local-voice","--stdin"])
            self.assertNotIn("shell",launch.call_args.kwargs)
            voice.stop()
            process.terminate.assert_called_once()

    def test_missing_voice(self):
        errors=[]
        with patch("speech.command",return_value=None):
            voice=Speech(errors.append)
            self.assertFalse(voice.available())
            voice.say("Привет")
            self.assertEqual(len(errors),1)


class RecognitionTests(unittest.TestCase):
    def test_confidence_and_commands(self):
        from speech import parse_recognition,spoken_command
        self.assertEqual(parse_recognition('{"text":"Ответ однажды","confidence":0.8}'),('Ответ однажды',''))
        self.assertEqual(spoken_command("Ответ 2 это верно"),"Ответ: 2 это верно")
        self.assertEqual(spoken_command("Место Москва"),"Место: Москва")
        self.assertEqual(spoken_command("Что такое книга"),"Что такое книга")
        self.assertEqual(parse_recognition('{"text":"случайный текст","confidence":0.2}')[0],"")
        self.assertIn("Нет установленного",parse_recognition('{"error":"no_russian_recognizer"}')[1])
    def test_no_microphone_engine(self):
        from speech import listen
        with patch("speech.recognizer_command",return_value=None):
            self.assertIn("только на Windows",listen()[1])


if __name__=='__main__':unittest.main()
