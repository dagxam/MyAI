"""Portable CPU/GPU planning. No downloads, no mandatory accelerator."""
from dataclasses import dataclass,replace
from pathlib import Path
import os,json,sys,subprocess,tempfile,threading,time,shutil

@dataclass(frozen=True)
class Profile:
    cores:int=2
    memory_gib:float=4.0
    tier:str="base"
    brain_steps:int=80
    word_steps:int=160
    rank_steps:int=80
    char_steps:int=100
    candidates:int=12
    review_limit:int=12
    cuda_ready:bool=False
    cuda_name:str=""
    cuda_checked:bool=False
    prefer_gpu_training:bool=False

def plan(cores,memory_gib,cuda=False,name="",checked=False,gpu_fast=True):
    cores=max(1,int(cores or 1))
    mem=max(0.,float(memory_gib))
    if mem and mem<2 or cores<=2:
        p=Profile(cores,mem,"light",50,100,60,75,8,8)
    elif cores>=8 and mem>=8:
        p=Profile(cores,mem,"high",120,240,120,150,30,20)
    else:p=Profile(cores,mem,"base")
    if cuda and p.tier!="light":
        p=replace(p,brain_steps=max(p.brain_steps,120),word_steps=max(p.word_steps,240),candidates=max(p.candidates,30))
    return replace(p,cuda_ready=cuda,cuda_name=name,cuda_checked=checked,prefer_gpu_training=bool(cuda and gpu_fast))

def memory_gib():
    try:
        if os.name=="nt":
            import ctypes
            from ctypes import wintypes
            class Stats(ctypes.Structure):
                _fields_=[("length",wintypes.DWORD),("load",wintypes.DWORD)]+[(s,ctypes.c_ulonglong) for s in ("total","available","page","page_available","virtual","virtual_available","extended")]
            m=Stats();m.length=ctypes.sizeof(m)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):return m.available/2**30
        else:return os.sysconf("SC_AVPHYS_PAGES")*os.sysconf("SC_PAGE_SIZE")/2**30
    except (OSError,ValueError,AttributeError):pass
    return 4.

_profile=Profile(cuda_checked=True)
_root=None
_last="CPU"
_inference_choice={}
_selected_worker=None
_lock=threading.Lock()

def profile():return _profile
def last_inference():return _last

def worker_candidates(root):
    root=Path(root)
    if os.name!="nt":return []
    # Frozen distributions carry trusted lightweight worker sources. CUDA
    # itself is optional and is never downloaded or installed automatically.
    script=(Path(sys._MEIPASS)/"gpu_runtime"/"gpu_worker.py"
            if getattr(sys,"frozen",False) else root/"gpu_worker.py")
    if not script.is_file():return []
    candidates=[root/".venv"/"Scripts"/"python.exe"]
    if not getattr(sys,"frozen",False):candidates.append(Path(sys.executable))
    found=shutil.which("python.exe")
    if found and "windowsapps" not in found.casefold():candidates.append(Path(found))
    result=[]
    for py in candidates:
        try:
            py=py.resolve(strict=True)
            if py.is_file() and (py,script) not in result:result.append((py,script))
        except OSError:pass
    return result

def worker_paths(root):
    if _selected_worker and _root==Path(root):return _selected_worker
    candidates=worker_candidates(root)
    if candidates:return candidates[0]
    return Path(root)/".venv"/"Scripts"/"python.exe",Path(root)/"gpu_worker.py"

def worker_available(root):
    return bool(worker_candidates(root))

def spawn(args,**kwargs):
    env=os.environ.copy()
    env.update(PYTHONUTF8="1",PYTHONIOENCODING="utf-8",PYINSTALLER_RESET_ENVIRONMENT="1")
    kwargs.setdefault("env",env)
    if os.name=="nt":kwargs.setdefault("creationflags",subprocess.CREATE_NO_WINDOW)
    with _lock:
        frozen=os.name=="nt" and getattr(sys,"frozen",False)
        if frozen:
            import ctypes
            ctypes.windll.kernel32.SetDllDirectoryW(None)
        try:return subprocess.Popen(args,**kwargs)
        finally:
            if frozen:ctypes.windll.kernel32.SetDllDirectoryW(sys._MEIPASS)

def _probe(root):
    global _profile,_selected_worker
    for py,script in worker_candidates(root):
        try:
            p=spawn([str(py),str(script),"--probe"],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                    text=True,encoding="utf-8",errors="replace",cwd=root)
            try:out,_=p.communicate(timeout=15)
            except subprocess.TimeoutExpired:p.kill();p.communicate();raise
            gpu=next((line[6:] for line in out.splitlines() if line.startswith("CUDA: ")),None)
            if p.returncode==0 and gpu:
                fast="GPU training preferred: yes" in out
                _selected_worker=(py,script)
                _profile=plan(_profile.cores,_profile.memory_gib,True,gpu,True,fast)
                return
        except (OSError,subprocess.SubprocessError):pass
    _profile=replace(_profile,cuda_checked=True)

def configure(root):
    """Call on GUI launch. Headless tests retain a deterministic base profile."""
    global _profile,_root,_selected_worker
    _selected_worker=None
    _inference_choice.clear()
    _root=Path(root)
    _profile=plan(os.cpu_count() or 2,memory_gib())
    threading.Thread(target=_probe,args=(_root,),daemon=True).start()
    return _profile

def _gpu_scores(model,question,texts):
    if _root is None:return None
    py,script=worker_paths(_root)
    try:
        with tempfile.TemporaryDirectory(prefix="myai-score-",dir=model.path.parent) as tmp:
            source=Path(tmp)/"input.json";output=Path(tmp)/"output.json"
            source.write_text(json.dumps({"question":question[:3000],"candidates":[s[:3000] for s in texts]},ensure_ascii=False),encoding="utf-8")
            process=spawn([str(py),str(script),"--model",str(model.path),"--score-input",str(source),"--score-output",str(output)],
                          stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,cwd=_root)
            try:code=process.wait(timeout=15)
            except subprocess.TimeoutExpired:process.kill();process.wait();raise
            if code==0 and output.is_file():
                values=json.loads(output.read_text(encoding="utf-8"))
                import math
                if len(values)==len(texts) and all(isinstance(v,(int,float)) and math.isfinite(v) and -1<=v<=1 for v in values):return values
    except (OSError,ValueError,TypeError,subprocess.SubprocessError):pass
    return None

def rank_scores(model,question,candidates):
    global _last
    texts=list(candidates)
    if not texts:return []
    p=profile()
    if p.cuda_ready and _root is not None and len(texts)>=24 and model.path.is_file():
        # One real latency test per workload size, including process startup and
        # transfers. A GPU is not automatically faster for a very small model.
        bucket=24 if len(texts)<32 else 32
        selected=_inference_choice.get(bucket)
        if selected=="CUDA":
            values=_gpu_scores(model,question,texts)
            if values is not None:_last="CUDA";return values
            _inference_choice[bucket]="CPU"
        elif selected is None:
            start=time.perf_counter();cpu=model.score_batch(question,texts);cpu_time=time.perf_counter()-start
            start=time.perf_counter();gpu=_gpu_scores(model,question,texts);gpu_time=time.perf_counter()-start
            # Verify the same calculation as well as a real speed advantage.
            if gpu is not None and all(abs(a-b)<.005 for a,b in zip(cpu,gpu)) and gpu_time<cpu_time*.9:
                _inference_choice[bucket]="CUDA";_last="CUDA";return gpu
            _inference_choice[bucket]="CPU";_last="CPU";return cpu
    _last="CPU"
    return model.score_batch(question,texts)

def parallel_rank_possible(count):
    return profile().cuda_ready and count>=24 and _inference_choice.get(24 if count<32 else 32)=="CUDA"

def report():
    p=profile()
    tier={"light":"экономный","base":"обычный","high":"расширенный"}[p.tier]
    gpu=("CUDA: "+p.cuda_name+(", обучение на GPU" if p.prefer_gpu_training else ", CPU быстрее для малого ядра") if p.cuda_ready else "CUDA пока проверяется" if not p.cuda_checked else "CUDA недоступна, CPU")
    return f"Вычислительный режим: {tier}; CPU: {p.cores} потоков, доступная RAM: {p.memory_gib:.1f} ГБ. {gpu}. Последнее нейронное ранжирование: {_last}. Улучшение ответов зависит от обучения и источников."
