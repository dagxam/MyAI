"""MyAI Windows maintenance: safe update, source backup and staged EXE build."""
import argparse
import hashlib
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback

ROOT = Path.cwd().resolve()
LOG = ROOT / "logs" / "update.log"

def say(message):
    print(message, flush=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(str(message) + "\n")

def run(args, *, check=True):
    say("Running: " + subprocess.list2cmdline([str(x) for x in args]))
    # Preserve the console for Git Credential Manager prompts; log all output.
    with LOG.open("ab") as log:
        proc = subprocess.Popen([str(x) for x in args], cwd=ROOT, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)
        for line in iter(proc.stdout.readline, b""):
            log.write(line); log.flush()
            print(line.decode("utf-8", errors="replace").rstrip(), flush=True)
        proc.stdout.close()
        code = proc.wait()
    if check and code:
        raise RuntimeError(f"Command failed (exit {code}). See logs\\update.log.")
    return code

def capture(args):
    p = subprocess.run([str(x) for x in args], cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=30)
    if p.returncode:
        raise RuntimeError("Git repository check failed. Open the actual MyAI project folder.")
    return p.stdout.strip()

def find_git():
    candidates = []
    git = shutil.which("git.exe") or shutil.which("git")
    if git: candidates.append(Path(git))
    for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if os.environ.get(key):
            root=Path(os.environ[key])
            candidates.extend((root/"Git"/"cmd"/"git.exe",root/"Programs"/"Git"/"cmd"/"git.exe"))
    if os.environ.get("LOCALAPPDATA"):
        desktop = Path(os.environ["LOCALAPPDATA"])/"GitHubDesktop"
        for app in sorted(desktop.glob("app-*"), reverse=True):
            candidates.extend((app/"resources"/"app"/"git"/"cmd"/"git.exe",
                               app/"resources"/"app"/"git"/"mingw64"/"bin"/"git.exe"))
    for candidate in candidates:
        if candidate.is_file():
            try:
                if subprocess.run([str(candidate),"--version"],capture_output=True,timeout=10).returncode==0:
                    return candidate
            except (OSError,subprocess.TimeoutExpired):
                continue
    raise RuntimeError("Git not found. Install Git for Windows or use GitHub Desktop to Pull origin.")

def update_source_paths(git):
    """Only application sources tracked in the old or incoming Git revision.
    Exclude user documents, data, model weights, legacy memory and caches.
    """
    tracked=set(capture([git,"ls-tree","-r","--name-only","HEAD"]).splitlines())
    paths=tracked | set(capture([git,"ls-tree","-r","--name-only","FETCH_HEAD"]).splitlines())
    permitted=[]
    for name in sorted(paths):
        path=Path(name)
        if path.parent==Path("__pycache__") and path.suffix==".pyc":
            permitted.append(name);continue
        if path.name!=name or name in {"memory.json"}:continue
        if name not in tracked and not (ROOT/name).exists():continue
        if name in {".gitignore",".gitattributes","README.md","requirements-desktop.txt"} or path.suffix in {".py",".bat"}:
            permitted.append(name)
    return permitted

def fast_forward(git):
    # Avoid any reset, force or clean. A separate local backup is made only
    # after the user agrees to temporarily put conflicting source files aside.
    if run([git,"merge-base","--is-ancestor","HEAD","FETCH_HEAD"],check=False):
        raise RuntimeError("Local branch has different commits. No files changed. Open GitHub Desktop to inspect local commits.")
    if run([git,"merge","--ff-only","FETCH_HEAD"],check=False)==0:
        return
    paths=update_source_paths(git)
    dirty=capture([git,"status","--porcelain","--untracked-files=all","--",*paths]) if paths else ""
    if not dirty:
        raise RuntimeError("Git merge failed for a reason other than changed app sources. See logs\\update.log.")
    say("Local application source files prevent this update:")
    say(dirty)
    say("The updater can save a local backup of the application sources and stash only these source files.")
    say("Your education, local_data, models and memory files are excluded.")
    try:
        answer=input("Back up the changed app files and continue? [Y/N]: ").strip().lower()
    except EOFError:
        answer=""
    if answer not in {"y","yes","д","да"}:
        raise RuntimeError("Update cancelled. No local changes were moved.")
    stamp=time.strftime("%Y%m%d-%H%M%S")+"-"+str(time.time_ns())
    backup=ROOT/"local_data"/"update_source_backup"/stamp
    backup.mkdir(parents=True)
    for name in paths:
        f=ROOT/name
        if f.is_symlink():raise RuntimeError("Source symlink detected; update cancelled before Git stash.")
        if f.is_file():
            (backup/name).parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(f,backup/name)
    say("Local source backup: "+str(backup))
    run([git,"stash","push","--include-untracked","-m","MyAI source backup "+stamp,"--",*paths])
    say("Saved Git stash: "+capture([git,"rev-parse","refs/stash"]))
    run([git,"merge","--ff-only","FETCH_HEAD"])

CANONICAL_REMOTE="https://github.com/dagxam/MyAI.git"

def expected_revision(git,requested=None):
    line=capture([git,"-c","http.sslVerify=true","ls-remote","--exit-code",CANONICAL_REMOTE,"refs/heads/main"])
    parts=line.split()
    if len(parts)!=2 or parts[1]!="refs/heads/main" or not re.fullmatch(r"[a-f0-9]{40}",parts[0]):
        raise RuntimeError("Cannot verify the expected GitHub main commit.")
    if requested and requested.lower()!=parts[0]:
        raise RuntimeError("The requested commit does not match GitHub main; update cancelled.")
    return parts[0]

def verify_checkout(git,expected):
    if not re.fullmatch(r"[a-f0-9]{40}",expected) or capture([git,"rev-parse","HEAD"])!=expected:
        raise RuntimeError("Unexpected source revision. Build cancelled.")
    changed=capture([git,"diff","--name-only","HEAD","--"]).splitlines()
    untracked=capture([git,"ls-files","--others","--exclude-standard"]).splitlines()
    def source_file(name):
        p=Path(name)
        return p.name==name and (p.suffix.lower() in {".py"} or name in {"requirements-desktop.txt",".gitattributes",".gitignore"})
    if any(source_file(name) for name in changed+untracked):
        raise RuntimeError("Unverified local source files found. Review local files in GitHub Desktop before building.")
    say("Verified source commit: "+expected)

def update(expected=None):
    """Build from a clean GitHub checkout, never merge into user files."""
    git=find_git()
    say(f"Git found: {git}")
    expected=expected_revision(git,expected)
    say("Expected GitHub commit: "+expected)
    import tempfile
    parent=ROOT/"build"
    parent.mkdir(exist_ok=True)
    stage=Path(tempfile.mkdtemp(prefix="github-update-",dir=parent))
    source=stage/"source"
    try:
        run([git,"-c","http.sslVerify=true","-c","fetch.fsckObjects=true","clone","--depth","1","--branch","main","--single-branch",CANONICAL_REMOTE,source])
        if capture([git,"-C",source,"rev-parse","HEAD"])!=expected:
            raise RuntimeError("GitHub main changed during download. Retry.")
        env=os.environ.copy()
        env["PYINSTALLER_RESET_ENVIRONMENT"]="1"
        env["MYAI_BUILD_VENV"]=str(ROOT/".venv")
        env["PIP_CACHE_DIR"]=str(ROOT/"build"/"pip-cache")
        env["PIP_DEFAULT_TIMEOUT"]="180"
        say("Building verified source in an isolated folder...")
        # A venv can point to another computer after moving an SSD. Use the
        # working base interpreter, falling back only if it cannot be started.
        base=getattr(sys,"_base_executable",None)
        interpreter=base if base and usable_python(Path(base)) else sys.executable
        code=subprocess.call([interpreter,str(source/"maintenance.py"),"build","--expected-commit",expected],cwd=source,env=env)
        child_log=source/"logs"/"update.log"
        if child_log.is_file():say(child_log.read_text(encoding="utf-8",errors="replace"))
        if code:raise RuntimeError("Isolated build failed; existing installation retained.")
        # Load the verified installer from the downloaded checkout.
        sys.path.insert(0,str(source))
        from portable_update import prepare,install
        pending=prepare(source,ROOT)
        install(pending,ROOT,replace_exe)
        shutil.rmtree(pending,ignore_errors=True)
        say("Installed GitHub commit: "+expected)
        subprocess.Popen([str(ROOT/"MyAI.exe")],cwd=ROOT,env=env)
    finally:
        shutil.rmtree(stage,ignore_errors=True)

def usable_python(path):
    if not path.is_file(): return False
    try:
        return subprocess.run([str(path),"-c","import sys; assert (3,11) <= sys.version_info[:2] <= (3,14)"],
                              capture_output=True,timeout=15).returncode==0
    except (OSError,subprocess.TimeoutExpired): return False

def find_python_command(root):
    """Probe actual interpreters, not merely the existence of an EXE."""
    candidates=[]
    launcher=shutil.which("py.exe")
    if launcher: candidates.append([launcher,"-3"])
    venv=Path(root)/".venv"/"Scripts"/"python.exe"
    if venv.is_file(): candidates.append([str(venv)])
    system=shutil.which("python.exe")
    if system and "windowsapps" not in system.lower(): candidates.append([system])
    for command in candidates:
        try:
            result=subprocess.run(command+["-I","-c","import sys; assert (3,11) <= sys.version_info[:2] <= (3,14)"],
                                  capture_output=True,timeout=10,
                                  creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            if result.returncode==0: return command
        except (OSError,subprocess.TimeoutExpired):
            pass
    return None

def ensure_venv(venv):
    py=venv/"Scripts"/"python.exe"
    if usable_python(py):return py
    if venv.exists():
        # Never destroy an unrelated folder or a non-portable environment.
        if not (venv/"pyvenv.cfg").is_file() or venv.is_symlink() or getattr(venv.lstat(),"st_file_attributes",0)&1024:
            raise RuntimeError("Cannot safely recreate the Python environment: "+str(venv))
        backup=venv.with_name(venv.name+".previous-"+str(time.time_ns()))
        venv.rename(backup)
        say("Previous Python environment retained: "+str(backup))
    say("Creating virtual environment...")
    base=getattr(sys,"_base_executable",None)
    interpreter=base if base and usable_python(Path(base)) else sys.executable
    run([interpreter,"-m","venv",str(venv)])
    if not usable_python(py):
        raise RuntimeError("Python virtual environment failed. Install a supported 64-bit Python.")
    return py

def hash_file(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()

def replace_exe(staged, target, timeout=60):
    # Copy to a same-volume staging path, leaving the installed EXE untouched.
    pending=target.with_name("MyAI.next.exe")
    shutil.copy2(staged,pending)
    digest=hash_file(staged)
    if hash_file(pending)!=digest:
        raise RuntimeError("Staged EXE verification failed.")
    backup=ROOT/"local_data"/"update_backup"/"MyAI.exe"
    backup.parent.mkdir(parents=True,exist_ok=True)
    backed_up=False
    for n in range(timeout+1):
        try:
            if target.exists() and not backed_up:
                shutil.copy2(target,backup)
                backed_up=True
            os.replace(pending,target)
            break
        except PermissionError:
            if n==timeout:
                raise RuntimeError("MyAI.exe is still locked. Close every MyAI window and run the updater again.")
            if n%10==0: say("Waiting for the previous EXE to close...")
            time.sleep(1)
    if hash_file(target)!=digest:
        raise RuntimeError("Installed EXE verification failed. Previous copy is in local_data/update_backup.")
    say("Installed EXE SHA256: "+digest)

def build(launch=False,expected=None):
    if expected:verify_checkout(find_git(),expected)
    for name in ("desktop.py","neural_model.py","requirements-desktop.txt"):
        if not (ROOT/name).is_file():
            raise RuntimeError(f"{name} missing. Pull the latest source first.")
    venv=Path(os.environ.get("MYAI_BUILD_VENV",str(ROOT/".venv")))
    py=ensure_venv(venv)
    say("Checking tkinter before build...")
    run([py,"-c","import tkinter; r=tkinter.Tk(); r.withdraw(); r.destroy()"])
    say("Checking existing build dependencies...")
    probe_code="""from importlib.metadata import version
from pathlib import Path
for line in Path('requirements-desktop.txt').read_text(encoding='utf-8').splitlines():
    name,wanted=line.split(';',1)[0].strip().split('==')
    assert version(name)==wanted,(name,version(name),wanted)
import pypdf,docx,openpyxl,PyInstaller,numpy,tkinterdnd2
"""
    probe=subprocess.run([str(py),"-c",probe_code],cwd=ROOT,capture_output=True,timeout=60)
    if probe.returncode:
        say("Installing missing or incompatible build dependencies...")
        run([py,"-m","pip","install","--disable-pip-version-check","--only-binary=:all:","-r","requirements-desktop.txt"])
        run([py,"-c",probe_code])
    else:
        say("Build dependencies are already installed.")
    say("Testing neural network before building...")
    run([py,"-m","unittest","discover","-v","-p","test_*.py"])
    # A unique staging directory prevents accidentally copying an old dist EXE.
    stage=ROOT/"build"/("release-"+str(time.time_ns()))
    dist=stage/"dist"
    stage.mkdir(parents=True)
    say("Building a fresh MyAI.exe. This may take several minutes.")
    runtime="runtime_"+str(time.time_ns())
    worker_sources=[]
    for name in ("gpu_worker.py","brain.py","word_model.py","neural_model.py","compute_runtime.py"):
        worker_sources.extend(["--add-data",str(ROOT/name)+":gpu_runtime"])
    run([py,"-m","PyInstaller","--noconfirm","--clean","--onedir","--contents-directory",runtime,"--windowed",
         "--exclude-module","cupy","--add-data",str(ROOT/"maintenance.py")+":trusted",*worker_sources,"--name","MyAI","--distpath",dist,"--workpath",stage/"work","--specpath",stage,
         str(ROOT/"desktop.py")])
    dist=dist/"MyAI"
    exe=dist/"MyAI.exe"
    if not exe.is_file() or exe.stat().st_size==0:
        raise RuntimeError("PyInstaller didn't produce a new executable.")
    say("Checking the new executable...")
    p=subprocess.run([str(exe),"--self-test"],cwd=dist,timeout=180)
    if p.returncode:
        detail=dist/"self_test.log"
        if detail.is_file(): say(detail.read_text(encoding="utf-8",errors="replace"))
        raise RuntimeError(f"New EXE self-test failed (exit {p.returncode}). Old EXE kept.")
    target=ROOT/"MyAI.exe"
    from portable_update import manifest,install
    manifest(dist,runtime)
    install(dist,ROOT,replace_exe)
    say("Build complete: "+str(target))
    # Only remove files made in this staging folder.
    shutil.rmtree(stage,ignore_errors=True)
    for artifact in (ROOT/"build").glob("release-*"):
        try:
            if re.fullmatch(r"release-\d+",artifact.name) and not artifact.is_symlink() and not getattr(artifact.lstat(),"st_file_attributes",0)&1024 and artifact.is_dir() and time.time()-artifact.stat().st_mtime>7*86400:
                shutil.rmtree(artifact)
        except OSError as exc:say("Old build artifact retained: "+str(exc))
    if launch:
        env=os.environ.copy()
        env["PYINSTALLER_RESET_ENVIRONMENT"]="1"
        subprocess.Popen([str(target)],cwd=ROOT,env=env)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=("build","update"))
    parser.add_argument("--launch",action="store_true")
    parser.add_argument("--append-log",action="store_true")
    parser.add_argument("--expected-commit")
    args=parser.parse_args()
    # Windows consoles/CI often use legacy code pages. The log stays UTF-8.
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,"reconfigure"):stream.reconfigure(encoding="utf-8",errors="backslashreplace")
    os.environ["PYTHONUTF8"]="1"
    os.environ["PYTHONIOENCODING"]="utf-8"
    scratch=ROOT/"build"/"temp"
    scratch.mkdir(parents=True,exist_ok=True)
    os.environ["TEMP"]=os.environ["TMP"]=str(scratch)
    LOG.parent.mkdir(parents=True,exist_ok=True)
    if not args.append_log: LOG.write_text("",encoding="utf-8")
    say("MyAI maintenance | "+time.strftime("%Y-%m-%d %H:%M:%S"))
    try:
        if args.action=="update": update(args.expected_commit)
        else: build(args.launch,args.expected_commit)
        return 0
    except Exception as exc:
        say("ERROR: "+str(exc))
        with LOG.open("a",encoding="utf-8") as f: f.write(traceback.format_exc())
        print("See: "+str(LOG),flush=True)
        return 1

if __name__=="__main__":
    sys.exit(main())
