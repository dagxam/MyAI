import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
import numpy as np
import desktop,windows_study,explorer_integration as explorer,compute_runtime as compute
from brain import Brain,GroundedRanker

class HardwareTests(unittest.TestCase):
    def test_device_tiers_and_gpu_fallback(self):
        low=compute.plan(2,1.2)
        high=compute.plan(16,16,True,"CUDA fixture",True,True)
        slower=compute.plan(16,16,True,"slow GPU",True,False)
        self.assertEqual(low.tier,"light")
        self.assertGreater(high.brain_steps,low.brain_steps)
        self.assertGreater(high.candidates,low.candidates)
        self.assertTrue(high.prefer_gpu_training)
        self.assertTrue(slower.cuda_ready)
        self.assertFalse(slower.prefer_gpu_training)
    def test_batched_scores_match_serial_and_handle_long_unicode(self):
        with tempfile.TemporaryDirectory() as d:
            model=Brain(Path(d)/"brain.npz")
            model.train(["Мама мыла раму. Папа мыл посуду."],[("Вопрос","Ответ")],steps=3)
            q="Очень длинный русский вопрос "*20
            candidates=["Ответ","Совсем другое","Очень длинный ответ "*20,"",*["Вариант "+str(i) for i in range(10)]]
            serial=[model.score(q,s) for s in candidates]
            np.testing.assert_allclose(serial,model.score_batch(q,candidates),atol=1e-5)
    def test_gpu_latency_and_wrong_results_choose_cpu(self):
        model=MagicMock()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);model.path=root/"brain.npz";model.path.touch()
            texts=["слово "+str(i) for i in range(24)]
            model.score_batch.return_value=[0.1]*24
            p=compute.plan(8,12,True,"fixture",True)
            with patch.object(compute,"_profile",p),patch.object(compute,"_root",root),patch.object(compute,"_inference_choice",{}),patch.object(compute,"_gpu_scores",return_value=[0.9]*24):
                self.assertEqual(compute.rank_scores(model,"вопрос",texts),[0.1]*24)
                self.assertEqual(compute._inference_choice[24],"CPU")
        self.assertEqual(compute.last_inference(),"CPU")

class ExplorerTests(unittest.TestCase):
    def test_command_is_quoted_and_not_user_code(self):
        cmd=explorer.command(r"C:\My AI\MyAI.exe")
        self.assertEqual(cmd,r'"C:\My AI\MyAI.exe" --study-folder "%1"')
    def test_local_handoff_queue(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);data=root/"data";first=root/"One Folder";second=root/"Two Folder"
            first.mkdir();second.mkdir()
            explorer.enqueue(data,first);time.sleep(.02);explorer.enqueue(data,second)
            self.assertEqual(explorer.pop(data),str(first))
            self.assertEqual(explorer.pop(data),str(second))
            self.assertIsNone(explorer.pop(data))
            doc=root/"Учебный файл.docx";doc.write_bytes(b"fixture")
            explorer.enqueue(data,doc)
            self.assertEqual(explorer.pop(data),str(doc))
            with self.assertRaises(ValueError):explorer.enqueue(data,root/"missing")
    def test_registry_changes_only_own_exact_verb_mock(self):
        class FakeKey:
            def __init__(self,name):self.name=name
            def __enter__(self):return self
            def __exit__(self,*args):pass
        registry={}
        def full(key,name):
            return key.name+"\\"+name if isinstance(key,FakeKey) else name
        def create(key,name,*args):
            name=full(key,name);registry.setdefault(name,{})
            return FakeKey(name)
        def open_key(key,name,*args):
            name=full(key,name)
            if name not in registry:raise FileNotFoundError(name)
            return FakeKey(name)
        def set_value(key,name,res,kind,value):registry[key.name][name]=value
        def get_value(key,name):
            try:return registry[key.name][name],1
            except KeyError:raise FileNotFoundError(name)
        fake=MagicMock()
        fake.CreateKeyEx.side_effect=create;fake.OpenKey.side_effect=open_key
        fake.SetValueEx.side_effect=set_value;fake.QueryValueEx.side_effect=get_value
        fake.DeleteKey.side_effect=lambda key,name:registry.pop(name)
        with patch.dict("sys.modules",{"winreg":fake}),patch.object(explorer.os,"name","nt"),patch.object(explorer,"expected_command",return_value='"MyAI.exe" --study-folder "%1"'):
            explorer.install()
            self.assertTrue(explorer.installed())
            self.assertEqual(registry[explorer.KEY][""],"Изучить с MyAI")
            self.assertEqual(registry[explorer.FILE_KEY][""],"Изучить с MyAI")
            self.assertTrue(explorer.remove())
            self.assertFalse(explorer.installed())
            registry[explorer.FILE_KEY]={"MyAIOwner":"someone else"}
            with self.assertRaises(OSError):explorer.install()
            self.assertNotIn(explorer.KEY,registry)
            self.assertEqual(registry[explorer.FILE_KEY]["MyAIOwner"],"someone else")

class WindowsStudyTests(unittest.TestCase):
    def test_whitelisted_metadata_never_visits_unlisted_files(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);s=root/"System32";s.mkdir()
            (s/"kernel32.dll").write_bytes(b"fixture")
            (s/"unlisted.dll").write_bytes(b"fixture")
            (s/"config").mkdir();(s/"config"/"SAM").write_bytes(b"private test")
            calls=[]
            def metadata(p):
                calls.append(p.name);return {"FileDescription":"Metadata fixture","FileVersion":"1.0"}
            records=windows_study.collect(root,s,metadata=metadata)
            self.assertEqual(calls,["kernel32.dll"])
            self.assertIn("Metadata fixture",records["System32/kernel32.dll"])
            self.assertFalse(any("SAM" in k for k in records))
            with self.assertRaises(ValueError):windows_study.collect(root,s/"config")
    def test_metadata_flows_into_training(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);system=root/"Windows";system.mkdir()
            (system/"System32").mkdir();(system/"System32"/"kernel32.dll").write_bytes(b"dummy")
            data=root/"data";data.mkdir()
            with patch.object(desktop,"DATA",data),patch.object(windows_study,"system_root",return_value=system):
                self.assertIn("Изучил безопасные сведения",desktop.study_windows(lambda s:None,lambda:False))
                self.assertGreater(Brain(data/"brain.npz").steps,0)
                with desktop.db() as c:
                    rows=c.execute("SELECT path,body FROM documents WHERE path LIKE 'Windows%'").fetchall()
                    self.assertTrue(any("kernel32.dll" in path for path,body in rows))
            self.assertEqual((system/"System32"/"kernel32.dll").read_bytes(),b"dummy")

if __name__=="__main__":unittest.main()
