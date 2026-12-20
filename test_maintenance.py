import tempfile
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch
import maintenance

class MaintenanceTest(unittest.TestCase):
    def test_backup_and_replace(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            target=root/'MyAI.exe'; target.write_bytes(b'old')
            staged=root/'fresh.exe'; staged.write_bytes(b'new')
            with patch.object(maintenance,'ROOT',root),patch.object(maintenance,'LOG',root/'logs'/'update.log'):
                maintenance.replace_exe(staged,target,timeout=0)
            self.assertEqual(target.read_bytes(),b'new')
            self.assertEqual((root/'local_data'/'update_backup'/'MyAI.exe').read_bytes(),b'old')
            self.assertFalse((root/'MyAI.next.exe').exists())
    def test_locked_exe_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            target=root/'MyAI.exe'; target.write_bytes(b'old')
            staged=root/'fresh.exe'; staged.write_bytes(b'new')
            with patch.object(maintenance,'ROOT',root),patch.object(maintenance,'LOG',root/'logs'/'update.log'),patch('maintenance.os.replace',side_effect=PermissionError):
                with self.assertRaisesRegex(RuntimeError,'still locked'):
                    maintenance.replace_exe(staged,target,timeout=0)
            self.assertEqual(target.read_bytes(),b'old')
    @unittest.skipUnless(shutil.which("git"),"Git is required for this integration test")
    def test_conflicting_update_preserves_source_and_data(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            git=shutil.which("git")
            def cmd(*args):
                return subprocess.check_output([git,*args],cwd=root,stderr=subprocess.STDOUT,text=True).strip()
            cmd("init","-b","main")
            cmd("config","user.name","MyAI Test")
            cmd("config","user.email","myai-test@example.invalid")
            cmd("config","commit.gpgsign","false")
            cmd("config","core.autocrlf","false")
            (root/"desktop.py").write_text("old",encoding="utf-8")
            (root/"memory.json").write_text("old memory",encoding="utf-8")
            (root/".gitignore").write_text("local_data/\neducation/\nlogs/\n",encoding="utf-8")
            cmd("add",".");cmd("commit","-m","old")
            cmd("checkout","-b","incoming")
            (root/"desktop.py").write_text("new",encoding="utf-8")
            (root/"experience.py").write_text("new experience",encoding="utf-8")
            (root/"newfile.py").write_text("more source",encoding="utf-8")
            cmd("add",".");cmd("commit","-m","new")
            cmd("checkout","main")
            cmd("fetch",".","incoming")
            (root/"desktop.py").write_text("local edit",encoding="utf-8")
            (root/"experience.py").write_text("local untracked",encoding="utf-8")
            (root/"memory.json").write_text("user memory",encoding="utf-8")
            (root/"education").mkdir();(root/"education"/"notes.txt").write_text("user notes",encoding="utf-8")
            (root/"local_data").mkdir();(root/"local_data"/"db.txt").write_text("user database",encoding="utf-8")
            with patch.object(maintenance,"ROOT",root),patch.object(maintenance,"LOG",root/"logs"/"update.log"),patch("builtins.input",return_value="y"):
                maintenance.fast_forward(git)
            self.assertEqual((root/"desktop.py").read_text(),"new")
            self.assertEqual((root/"experience.py").read_text(),"new experience")
            self.assertEqual((root/"memory.json").read_text(),"user memory")
            self.assertEqual((root/"education"/"notes.txt").read_text(),"user notes")
            self.assertEqual((root/"local_data"/"db.txt").read_text(),"user database")
            backup=next((root/"local_data"/"update_source_backup").iterdir())
            self.assertEqual((backup/"desktop.py").read_text(),"local edit")
            self.assertEqual((backup/"experience.py").read_text(),"local untracked")
            self.assertNotEqual(cmd("stash","list"),"")
            self.assertEqual(cmd("rev-parse","HEAD"),cmd("rev-parse","FETCH_HEAD"))

    def test_wrong_origin_rejected(self):
        with patch.object(maintenance,'find_git',return_value='git'),patch.object(maintenance,'say'),patch.object(maintenance,'capture',side_effect=[str(maintenance.ROOT),'https://github.com/unrelated/project']),patch.object(maintenance,'run') as command:
            with self.assertRaisesRegex(RuntimeError,'Unexpected Git origin'):
                maintenance.update()
            command.assert_not_called()

if __name__=='__main__':
    unittest.main()
