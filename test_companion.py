import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
import desktop,desktop_control as control,avatar

class AvatarTests(unittest.TestCase):
    def test_states_are_based_on_real_actions(self):
        for status,kwargs,expected in [
            ("Готов к работе",{},"idle"),
            ("Ищу папку…",{"busy":True},"folder"),
            ("Ищу ответ среди своих знаний…",{"busy":True},"search"),
            ("Анализирую вопрос",{"busy":True},"think"),
            ("Запускаю приложение…",{"busy":True},"opening_app"),
            ("Открываю папку…",{"busy":True},"opening"),
            ("Обучаю нейросети…",{"busy":True,"training":True},"learn"),
            ("Готов",{"listening":True},"listen"),
            ("Готов",{"speaking":True},"speak"),
            ("Готов",{"notice":"conflict"},"conflict")]:
            self.assertEqual(avatar.classify(status,**kwargs),expected)
        self.assertEqual(list(avatar.SKINS),["robot"])
        self.assertEqual(avatar.clamp(-1000,2000,1280,800),(0,615))
    def test_ready_uses_green_eyes_and_check_not_button(self):
        for state in ("idle","happy"):
            canvas=MagicMock()
            avatar.draw_frame(canvas,"robot",state,.5)
            self.assertFalse(any(call.kwargs.get("text") in ("Готов","Готово!") for call in canvas.create_text.call_args_list))
            self.assertTrue(any(call.kwargs.get("fill")==avatar.READY_GREEN for call in canvas.create_oval.call_args_list))
            self.assertTrue(any(call.args==(142,21,147,26,155,16) and call.kwargs.get("fill")==avatar.READY_GREEN for call in canvas.create_line.call_args_list))
        canvas=MagicMock()
        avatar.draw_frame(canvas,"robot","learn",.5,50)
        self.assertTrue(any(call.kwargs.get("text")=="Учусь…" for call in canvas.create_text.call_args_list))
        self.assertFalse(any(call.args==(142,21,147,26,155,16) for call in canvas.create_line.call_args_list))
    def test_only_real_left_click_opens_chat(self):
        pet=avatar.DesktopPet.__new__(avatar.DesktopPet)
        pet.on_chat=MagicMock()
        pet.on_settings=MagicMock()
        pet.drag=None;pet.moved=False;pet.popup_open=True
        pet.release(MagicMock())
        pet.on_chat.assert_not_called()
        pet.popup_open=False
        pet.release(MagicMock())
        pet.on_chat.assert_not_called()
        pet.drag=(1,1,1,1)
        pet.release(MagicMock())
        pet.on_chat.assert_called_once()
    def test_every_frame_renders(self):
        canvas=MagicMock()
        for state in avatar.STATE_LABELS:
            for phase in (0.,.4,1.2,1.7,2.4):
                avatar.draw_frame(canvas,"robot",state,phase,47,True,True)
        self.assertGreater(canvas.create_polygon.call_count,40)
        self.assertTrue(any(avatar.walk_offset(i)!=0 for i in range(13,17)))

class ControlTests(unittest.TestCase):
    def test_named_folder_only_in_approved_area(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d:
            base=Path(d);allowed=base/"allowed";allowed.mkdir()
            folder=allowed/"Music";folder.mkdir()
            outside=base/"other";outside.mkdir();(outside/"Music").mkdir()
            (allowed/"passwords").mkdir();(allowed/"passwords"/"Music").mkdir()
            req=control.request("Открой папку Music")
            self.assertEqual(req.kind,"folder")
            self.assertEqual(control.find_folders(req.name,[allowed]),[folder])
            self.assertEqual(control.find_folders("Music",[allowed],lambda:True),[])
            self.assertIsNone(control.request("Открой https://example.com"))
    def test_apps_and_alias_memory_hash(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d:
            root=Path(d); y=root/"Yandex Browser.lnk"; y.write_bytes(b"one")
            firefox=root/"Firefox.lnk";firefox.write_bytes(b"two")
            (root/"Yandex Browser.exe").write_bytes(b"ignored")
            self.assertEqual(control.find_apps("Яндекс браузер",[root]),[y])
            self.assertEqual(control.find_apps("Firefox",[root]),[firefox])
            c=sqlite3.connect(":memory:")
            req=control.request("Открой Яндекс браузер")
            control.remember(c,req,y,"Открой Яндекс браузер")
            self.assertEqual(control.recalled(c,control.request("Запусти Яндекс"),[root]),y)
            stat=y.stat();y.write_bytes(b"new");os.utime(y,ns=(stat.st_atime_ns,stat.st_mtime_ns))
            self.assertIsNone(control.recalled(c,req,[root]))
            self.assertIsNotNone(control.describe(c,"Как открыть Яндекс браузер?"))
            examples=list(control.training_examples(c))
            self.assertTrue(examples)
            self.assertNotIn(str(root),examples[0][1])
    def test_open_wait_and_cancel(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d:
            root=Path(d);shortcut=root/"App.lnk";shortcut.write_bytes(b"test")
            digest=control.shortcut_hash(shortcut)
            with patch.object(control.os,"startfile",create=True) as start:
                self.assertIn("остановлено",control.open_target(shortcut,"app",[root],lambda:True,0,digest))
                start.assert_not_called()
                self.assertIn("Windows приняла",control.open_target(shortcut,"app",[root],lambda:False,0,digest))
                start.assert_called_once_with(str(shortcut))
                shortcut.write_bytes(b"modified")
                with self.assertRaises(ValueError):control.open_target(shortcut,"app",[root],lambda:False,0,digest)
                self.assertEqual(start.call_count,1)
if __name__=="__main__":unittest.main()
