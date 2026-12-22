"""Use an optional local CUDA worker, with the exact same CPU checkpoint format."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import queue
from word_model import WordLanguage

def _train(root,data,corpus,report,cancel,kind):
    from brain import Brain
    model_class=Brain if kind=="brain" else WordLanguage
    path=data/("brain.npz" if kind=="brain" else "words.npz")
    py=root/".venv"/"Scripts"/"python.exe"
    worker=root/"gpu_worker.py"
    if os.name=="nt" and py.is_file() and worker.is_file() and not cancel():
        try:
            with tempfile.TemporaryDirectory(prefix="myai-training-",dir=data) as tmp:
                temp=Path(tmp); source=temp/"corpus.txt"; flag=temp/"cancel"
                source.write_text(corpus,encoding="utf-8")
                env=os.environ.copy();env["PYTHONUTF8"]="1";env["PYTHONIOENCODING"]="utf-8"
                env["PYINSTALLER_RESET_ENVIRONMENT"]="1"
                if getattr(sys,"frozen",False):
                    import ctypes
                    ctypes.windll.kernel32.SetDllDirectoryW(None)
                try:
                    p=subprocess.Popen([str(py),str(worker),"--corpus",str(source),"--model",str(path),"--cancel",str(flag),"--kind",kind],
                      stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding="utf-8",errors="replace",
                      cwd=root,env=env,creationflags=subprocess.CREATE_NO_WINDOW)
                finally:
                    if getattr(sys,"frozen",False):
                        ctypes.windll.kernel32.SetDllDirectoryW(sys._MEIPASS)
                messages=queue.Queue()
                def read():
                    for line in p.stdout:messages.put(line.strip())
                reader=threading.Thread(target=read,daemon=True);reader.start()
                while p.poll() is None or reader.is_alive() or not messages.empty():
                    if cancel() and not flag.exists():flag.touch()
                    try:
                        line=messages.get(timeout=.1)
                        if line.startswith(("CUDA:","Словесная модель:","Нейронное ядро:")):report(line)
                    except queue.Empty:pass
                reader.join();p.stdout.close()
                if p.returncode==0:
                    return model_class(path)
                report("CUDA недоступна — продолжаю на CPU.")
        except OSError:
            report("CUDA недоступна — продолжаю на CPU.")
    model=model_class(path)
    if not cancel():
        if kind=="brain":
            import json
            docs,pairs=json.loads(corpus)
            model.train(docs,pairs,cancel=cancel,report=report)
        else:model.train(corpus,cancel=cancel,report=report)
    return model


def train_words(root,data,corpus,report,cancel):
    return _train(root,data,corpus,report,cancel,"words")

def train_brain(root,data,docs,pairs,report,cancel):
    import json
    return _train(root,data,json.dumps([docs,pairs],ensure_ascii=False),report,cancel,"brain")
