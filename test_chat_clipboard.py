import unittest
from unittest.mock import MagicMock,patch
from types import SimpleNamespace
import chat_clipboard

class ClipboardTests(unittest.TestCase):
    def test_windows_shortcut_russian_layout(self):
        with patch("os.name","nt"):
            self.assertEqual(chat_clipboard.action(SimpleNamespace(keysym="Cyrillic_em",keycode=86,state=4)),"paste")
            self.assertEqual(chat_clipboard.action(SimpleNamespace(keysym="unknown",keycode=67,state=4)),"copy")
            self.assertIsNone(chat_clipboard.action(SimpleNamespace(keysym="unknown",keycode=90,state=4)))
    def test_paste_replaces_selection_without_sending(self):
        entry=MagicMock()
        entry.instate.return_value=False
        entry.selection_present.return_value=True
        entry.clipboard_get.return_value="Привет\r\nКак дела?"
        self.assertEqual(chat_clipboard.perform(entry,"paste"),"break")
        entry.delete.assert_called_once_with("sel.first","sel.last")
        entry.insert.assert_called_once_with("insert","Привет Как дела?")
        entry.event_generate.assert_not_called()
    def test_readonly_chat_copies_only_selected_text(self):
        chat=MagicMock()
        chat.get.return_value="Ответ MyAI"
        chat_clipboard.perform(chat,"copy",True)
        chat.clipboard_append.assert_called_once_with("Ответ MyAI")
        chat_clipboard.perform(chat,"paste",True)
        chat.clipboard_get.assert_not_called()
    def test_disabled_entry_not_edited(self):
        entry=MagicMock()
        entry.instate.return_value=True
        chat_clipboard.perform(entry,"paste")
        entry.clipboard_get.assert_not_called()

if __name__=="__main__":unittest.main()
