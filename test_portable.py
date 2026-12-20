import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from collections import namedtuple
from portable import request,transfer,TransferError,SpaceError,Cancelled

class PortableTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.base=Path(self.temp.name)
        self.source=self.base/"original";self.source.mkdir()
        self.target=self.base/"drive";self.target.mkdir()
        for folder in ("education","local_data","projects","models",".git",".venv","build","empty"):
            (self.source/folder).mkdir()
        for file in ("MyAI.exe","education/test.txt","local_data/words.npz","projects/index.php","models/model.npz",".git/config",".venv/cache","build/cache","update.bat"):
            (self.source/file).write_bytes((file+" пример").encode())
        with sqlite3.connect(self.source/"local_data"/"knowledge.sqlite3") as c:
            c.execute("CREATE TABLE memory (text TEXT)")
            c.execute("INSERT INTO memory VALUES ('память')")
        c.close()
    def tearDown(self):self.temp.cleanup()
    def test_requests(self):
        self.assertEqual(request("Перенеси себя на E:"),(True,"E:\\"))
        self.assertEqual(request("Перемести MyAI на флешку"),(True,None))
        self.assertEqual(request("Перенеси себя на F:\\Мои программы"),(True,"F:\\Мои программы"))
        self.assertFalse(request("Перенеси письмо")[0])
    def test_full_copy_and_database(self):
        dest=transfer(self.source,self.target)
        for f in ("MyAI.exe","education/test.txt","local_data/words.npz","projects/index.php","models/model.npz",".git/config","update.bat"):
            self.assertEqual((self.source/f).read_bytes(),(dest/f).read_bytes())
        self.assertTrue((dest/"empty").is_dir())
        self.assertFalse((dest/".venv").exists());self.assertFalse((dest/"build").exists())
        with sqlite3.connect(dest/"local_data"/"knowledge.sqlite3") as c:
            self.assertEqual(c.execute("SELECT text FROM memory").fetchone()[0],"память")
        c.close()
        self.assertTrue((self.source/"MyAI.exe").exists())
    def test_space(self):
        usage=namedtuple("Usage","total used free")
        with patch("portable.shutil.disk_usage",return_value=usage(100,99,1)):
            with self.assertRaises(SpaceError):transfer(self.source,self.target)
        self.assertEqual(list(self.target.iterdir()),[])
    def test_no_overwrite(self):
        dest=self.target/"MyAI";dest.mkdir();(dest/"existing").write_text("keep")
        with self.assertRaises(TransferError):transfer(self.source,self.target)
        self.assertEqual((dest/"existing").read_text(),"keep")
    def test_nested_target(self):
        with self.assertRaises(TransferError):transfer(self.source,self.source/"education")
    def test_cancel_during_copy(self):
        flag=False
        def report(s):
            nonlocal flag
            if s.startswith("Копирую"):flag=True
        with self.assertRaises(Cancelled):transfer(self.source,self.target,report,lambda:flag)
        self.assertEqual(list(self.target.iterdir()),[])
        self.assertTrue((self.source/"MyAI.exe").exists())
    def test_corruption(self):
        with patch("portable.digest",return_value=b"bad"):
            with self.assertRaises(TransferError):transfer(self.source,self.target)
        self.assertEqual(list(self.target.iterdir()),[])
    def test_source_change(self):
        def report(s):
            if s.startswith("Проверяю целостность"):
                (self.source/"education"/"test.txt").write_text("new")
        with self.assertRaises(TransferError):transfer(self.source,self.target,report)
        self.assertEqual(list(self.target.iterdir()),[])
    def test_external_link(self):
        outside=self.base/"outside.txt";outside.write_text("external")
        try:(self.source/"education"/"link.txt").symlink_to(outside)
        except OSError:self.skipTest("symlinks unavailable")
        with self.assertRaises(TransferError):transfer(self.source,self.target)
        self.assertEqual(list(self.target.iterdir()),[])
    def test_missing_exe(self):
        (self.source/"MyAI.exe").unlink()
        with self.assertRaises(TransferError):transfer(self.source,self.target)
    def test_git_pointer(self):
        import shutil
        shutil.rmtree(self.source/".git")
        (self.source/".git").write_text("gitdir: external")
        with self.assertRaises(TransferError):transfer(self.source,self.target)

if __name__=="__main__":unittest.main()

class LocalUpdates(unittest.TestCase):
    def test_local_upgrade(self):
        from portable_update import manifest,prepare,install,verify
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);src=base/"source";dst=base/"usb"
            src.mkdir();dst.mkdir()
            runtime="runtime_123456789012345"
            (src/runtime).mkdir();(src/runtime/"library.dll").write_bytes(b"lib")
            (src/"MyAI.exe").write_bytes(b"new")
            (dst/"MyAI.exe").write_bytes(b"old")
            (dst/"local_data").mkdir()
            (dst/"local_data"/"memory").write_bytes(b"keep")
            (src/"local_data").mkdir()
            (src/"local_data"/"memory").write_bytes(b"private")
            manifest(src,runtime)
            stage=prepare(src,dst)
            self.assertFalse((stage/"local_data").exists())
            install(stage,dst,lambda a,b:a.replace(b))
            self.assertEqual(verify(dst),verify(src))
            self.assertEqual((dst/"local_data"/"memory").read_bytes(),b"keep")
            with self.assertRaises(ValueError):prepare(src,dst)
            (src/runtime/"library.dll").write_bytes(b"corrupted")
            with self.assertRaises(ValueError):verify(src)
    def test_failed_upgrade(self):
        from portable_update import manifest,install
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);src=base/"source";dst=base/"usb"
            src.mkdir();dst.mkdir()
            runtime="runtime_123456789012345"
            (src/runtime).mkdir();(src/runtime/"library.dll").write_bytes(b"lib")
            (src/"MyAI.exe").write_bytes(b"new")
            (dst/"MyAI.exe").write_bytes(b"old")
            manifest(src,runtime)
            def locked(a,b):raise PermissionError("locked")
            with self.assertRaises(PermissionError):install(src,dst,locked)
            self.assertEqual((dst/"MyAI.exe").read_bytes(),b"old")
            self.assertFalse((dst/runtime).exists())
