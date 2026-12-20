import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
from reasoning import compose,overlap
from instance_lock import InstanceLock
from document_index import setup as index_setup,candidates
from privacy import delete_history,retain,save_folders,folders,sensitive
from quality import evaluate
import desktop,maintenance

class HardeningTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.data=self.root/"local_data";self.data.mkdir()
        self.edu=self.root/"education";self.edu.mkdir()
        self.patches=[patch.object(desktop,"DATA",self.data),patch.object(desktop,"ROOT",self.root),patch.object(desktop,"EDU",self.edu)]
        for p in self.patches:p.start()
    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()
    def test_history_removal_and_retention(self):
        from experience import begin_question,finish_question
        from knowledge import cache,approve
        with desktop.db() as c:
            old=begin_question(c,"старый запрос");finish_question(c,old,"старый ответ","web")
            c.execute("UPDATE dialogue_meta SET created_at='2001-01-01T00:00:00+00:00' WHERE history_id=?",(old,))
            cache(c,"старый запрос",[{"text":"private"}])
            c.execute("INSERT INTO mind_reviews VALUES (?,?,?,?,?)",(old,"старый запрос","candidate","черновик","2001"))
            latest=begin_question(c,"новый запрос");finish_question(c,latest,"ответ","local")
            approve(c,"проверенный факт","знание")
            self.assertEqual(retain(c,7),1)
            self.assertEqual(c.execute("SELECT count(*) FROM online_cache").fetchone()[0],0)
            self.assertEqual(c.execute("SELECT count(*) FROM mind_reviews").fetchone()[0],0)
            self.assertEqual(delete_history(c,[latest]),1)
            self.assertEqual(c.execute("SELECT count(*) FROM history").fetchone()[0],0)
            self.assertEqual(c.execute("SELECT count(*) FROM approved_knowledge").fetchone()[0],1)
    def test_clear_legacy(self):
        with desktop.db() as c:
            c.execute("INSERT INTO history VALUES ('legacy','answer')")
            self.assertEqual(delete_history(c),1)
            self.assertEqual(c.execute("SELECT count(*) FROM history").fetchone()[0],0)
    def test_fts_migration_update_delete_and_typo(self):
        with closing(sqlite3.connect(":memory:")) as c:
            c.execute("CREATE TABLE documents(path TEXT PRIMARY KEY,body TEXT)")
            c.execute("INSERT INTO documents VALUES ('a','Теплотрасса аварийная')")
            if not index_setup(c):self.skipTest("FTS5 trigram unavailable")
            self.assertIn("a",[p for p,_ in candidates(c,"теплотраса")])
            c.execute("INSERT OR REPLACE INTO documents VALUES ('a','Принтер работает')")
            self.assertFalse(list(candidates(c,"теплотрасса")))
            self.assertIn("a",[p for p,_ in candidates(c,"принтер")])
            c.execute("DELETE FROM documents")
            self.assertFalse(list(candidates(c,"принтер")))
    def test_selected_folder_only(self):
        good=self.root/"chosen";good.mkdir();(good/"a.txt").write_text("Выбранный документ",encoding="utf-8")
        bad=self.root/"private";bad.mkdir();(bad/"b.txt").write_text("Не выбран",encoding="utf-8")
        (self.edu/"lesson.txt").write_text("Урок",encoding="utf-8")
        with desktop.db() as c:save_folders(c,[good])
        desktop.learn(lambda s:None,device=True)
        with desktop.db() as c:
            paths=[x[0] for x in c.execute("SELECT path FROM documents")]
            self.assertTrue(any("a.txt" in p for p in paths))
            self.assertFalse(any("b.txt" in p for p in paths))
            self.assertIn("lesson.txt",paths)
            with self.assertRaises(ValueError):save_folders(c,[Path(good.anchor)])
        self.assertTrue(sensitive("мой пароль abc"))
        self.assertTrue(sensitive("API key xyz"))
    def test_purge_external_preserves_original(self):
        from privacy import purge_external
        path=self.root/"outside.txt";path.write_text("indexed text",encoding="utf-8")
        with desktop.db() as c:
            c.execute("INSERT INTO documents VALUES (?,?)",(str(path),"indexed text"))
            c.execute("INSERT INTO documents VALUES ('lesson.txt','local lesson')")
            self.assertEqual(purge_external(c),1)
            self.assertEqual(c.execute("SELECT path FROM documents").fetchone()[0],"lesson.txt")
        self.assertTrue(path.exists())
    def test_instance_lock(self):
        a,b=InstanceLock(self.root/"lock"),InstanceLock(self.root/"lock")
        self.assertTrue(a.acquire())
        try:self.assertFalse(b.acquire())
        finally:a.release()
        self.assertTrue(b.acquire());b.release()
    def test_false_matches(self):
        for q,text in (("компьютер","Компьютеризация производства продолжается."),("принтер","Принцип работы механизма."),("теплотрасса","Теплоизоляция снижает потери энергии.")):
            self.assertFalse(compose(q,[("x","",text)]),q)
        self.assertTrue(compose("теплотрасса",[("x","","Теплотрассы требуют обслуживания.")]))
        result=evaluate(self.data)
        self.assertEqual(result["false_matches"],0)
        self.assertGreaterEqual(result["correct"],4)
    def test_expected_commit_rejected(self):
        sha="a"*40
        with patch("maintenance.capture",return_value=sha+"\trefs/heads/main"):
            self.assertEqual(maintenance.expected_revision("git"),sha)
            with self.assertRaises(RuntimeError):maintenance.expected_revision("git","b"*40)
        with patch("maintenance.capture",return_value="garbage"):
            with self.assertRaises(RuntimeError):maintenance.expected_revision("git")
    def test_unverified_source_blocks_build(self):
        sha="a"*40
        with patch("maintenance.capture",side_effect=[sha,"desktop.py",""]),patch("maintenance.say"):
            with self.assertRaisesRegex(RuntimeError,"Unverified"):maintenance.verify_checkout("git",sha)
    def test_mismatch_in_isolated_checkout_blocks_build(self):
        sha="a"*40
        # The target can be any portable folder, without a Git repository.
        (self.root/"MyAI.exe").write_bytes(b"old executable")
        (self.data/"memory").write_bytes(b"keep memory")
        with patch.object(maintenance,"ROOT",self.root),patch("maintenance.find_git",return_value="git"),patch("maintenance.say"),patch("maintenance.run") as run,patch("maintenance.fast_forward") as ff,patch("maintenance.capture",side_effect=[sha+"\trefs/heads/main","b"*40]) as capture,patch("maintenance.subprocess.call") as build:
            with self.assertRaisesRegex(RuntimeError,"changed during download"):maintenance.update()
            ff.assert_not_called()
            build.assert_not_called()
            run.assert_called_once()
            args=run.call_args.args[0]
            self.assertIn(maintenance.CANONICAL_REMOTE,args)
            self.assertEqual(args[-1].parent.parent,self.root/"build")
            self.assertEqual(capture.call_args_list[-1].args[0],["git","-C",args[-1],"rev-parse","HEAD"])
        self.assertEqual((self.root/"MyAI.exe").read_bytes(),b"old executable")
        self.assertEqual((self.data/"memory").read_bytes(),b"keep memory")
        self.assertEqual(list((self.root/"build").iterdir()),[])

if __name__=="__main__":unittest.main()
