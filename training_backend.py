"""Use an optional local CUDA worker, with the exact same CPU checkpoint format."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import queue
import time
from word_model import WordLanguage

def _monitor(worker,flag,report,cancel,grace=3.0,max_silence=300.0):
    """A stuck driver must not defeat the user's Stop button or CPU fallback."""
    messages=queue.Queue()
    def read():
        try:
            for line in worker.stdout:messages.put(line.strip())
        finally:messages.put(None)
    thread=threading.Thread(target=read,daemon=True);thread.start()
    last=time.monotonic();stopped=None;drained=False;killed=False
    try:
        while worker.poll() is None or not drained:
            now=time.monotonic()
            if cancel() and stopped is None:
                stopped=now;flag.touch()
            if not killed and worker.poll() is None and ((stopped is not None and now-stopped>=grace) or now-last>=max_silence):
                worker.kill();killed=True
            try:line=messages.get(timeout=.1)
            except queue.Empty:continue
            if line is None:drained=True;continue
            last=time.monotonic()
            if line.startswith(("CUDA:","Словесная модель:","Нейронное ядро:")):report(line)
    finally:
        if worker.poll() is None:worker.kill()
        worker.wait();thread.join(timeout=1);worker.stdout.close()

def _train(root,data,corpus,report,cancel,kind):
    from brain import Brain
    model_class=Brain if kind=="brain" else WordLanguage
    from compute_runtime import profile,spawn,worker_paths
    config=profile()
    steps=config.brain_steps if kind=="brain" else config.word_steps
    path=data/("brain.npz" if kind=="brain" else "words.npz")
    py,worker=worker_paths(root)
    if os.name=="nt" and py.is_file() and worker.is_file() and not cancel() and (not config.cuda_checked or config.prefer_gpu_training):
        try:
            previous_steps=model_class(path).steps
            with tempfile.TemporaryDirectory(prefix="myai-training-",dir=data) as tmp:
                temp=Path(tmp); source=temp/"corpus.txt"; flag=temp/"cancel"
                source.write_text(corpus,encoding="utf-8")
                p=spawn([str(py),str(worker),"--corpus",str(source),"--model",str(path),"--cancel",str(flag),"--kind",kind,"--steps",str(steps)],
                        stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding="utf-8",errors="replace",cwd=root)
                _monitor(p,flag,report,cancel)
                if cancel():return model_class(path)
                if p.returncode==0:
                    trained=model_class(path)
                    if trained.steps>previous_steps:return trained
                    report("CUDA не записала новые веса.")
                report("CUDA недоступна — продолжаю на CPU.")
        except OSError:
            report("CUDA недоступна — продолжаю на CPU.")
    model=model_class(path)
    if not cancel():
        if kind=="brain":
            import json
            docs,pairs=json.loads(corpus)
            model.train(docs,pairs,steps=steps,cancel=cancel,report=report)
        else:model.train(corpus,steps=steps,cancel=cancel,report=report)
    return model


def train_words(root,data,corpus,report,cancel):
    return _train(root,data,corpus,report,cancel,"words")

def train_brain(root,data,docs,pairs,report,cancel):
    import json
    return _train(root,data,json.dumps([docs,pairs],ensure_ascii=False),report,cancel,"brain")
