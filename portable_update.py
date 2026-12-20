"""Install a trusted local Windows build without copying anyone's database."""
from pathlib import Path
import os, re, shutil, sys, json, subprocess, tempfile, time
from maintenance import hash_file

MANIFEST="MyAI-build.json"

def inventory(folder,runtime):
    folder=Path(folder)
    if not re.fullmatch(r"runtime_[0-9]{12,22}",runtime):
        raise ValueError("Недопустимое имя каталога сборки.")
    paths=[folder/"MyAI.exe"]
    def visit(p):
        if p.is_symlink() or getattr(p.lstat(),"st_file_attributes",0)&1024:
            raise ValueError("Ссылки внутри сборки запрещены.")
        if p.is_dir():
            for child in p.iterdir():visit(child)
        elif p.is_file():paths.append(p)
        else:raise ValueError("Необычный тип файла.")
    visit(folder/runtime)
    if len(paths)<2 or paths[0].is_symlink():raise ValueError("Сборка неполная.")
    return {p.relative_to(folder).as_posix():hash_file(p) for p in paths}

def manifest(folder,runtime):
    data={"runtime":runtime,"files":inventory(folder,runtime)}
    (folder/MANIFEST).write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
    return data

def verify(folder):
    data=json.loads((folder/MANIFEST).read_text(encoding="utf-8"))
    if inventory(folder,data["runtime"])!=data["files"]:
        raise ValueError("Файлы сборки не совпадают с контрольными суммами.")
    return data

def prepare(source,target):
    source=Path(source).resolve();target=Path(target).resolve()
    if source==target:raise ValueError("Выбери другую установку MyAI.")
    data=verify(source)
    runtime=data["runtime"]
    if (target/runtime).exists():raise ValueError("Эта сборка уже есть в папке назначения.")
    size=sum((source/p).stat().st_size for p in data["files"])
    existing=target/"MyAI.exe"
    old_size=existing.stat().st_size if existing.is_file() else 0
    if shutil.disk_usage(target).free<size+2*old_size+16777216:
        raise OSError("Недостаточно места для обновления и резервной копии.")
    stage=Path(tempfile.mkdtemp(prefix=".myai-update-",dir=target))
    try:
        for name in data["files"]:
            dst=stage/name
            dst.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(source/name,dst)
        shutil.copyfile(source/MANIFEST,stage/MANIFEST)
        if verify(stage)!=data:raise ValueError("Копия повреждена.")
        return stage
    except Exception:
        shutil.rmtree(stage,ignore_errors=True)
        raise

def install(stage,target,replace):
    data=verify(stage)
    runtime=data["runtime"]
    if (target/runtime).exists():raise ValueError("Каталог сборки уже существует.")
    (stage/runtime).rename(target/runtime)
    try:
        replace(stage/"MyAI.exe",target/"MyAI.exe")
    except Exception:
        if not (target/"MyAI.exe").exists() or hash_file(target/"MyAI.exe")!=data["files"]["MyAI.exe"]:
            (target/runtime).rename(stage/runtime)
        raise
    os.replace(stage/MANIFEST,target/MANIFEST)

def start_helper(stage,target):
    # A separate copy of the running executable loads the existing sibling runtime.
    helper=target/("MyAI-helper-"+str(time.time_ns())+".exe")
    shutil.copyfile(sys.executable,helper)
    if hash_file(helper)!=hash_file(sys.executable):raise ValueError("Ошибка проверки помощника.")
    env=os.environ.copy();env["PYINSTALLER_RESET_ENVIRONMENT"]="1"
    subprocess.Popen([str(helper),"--install-local",stage.name],cwd=target,env=env)

def finish(target,name):
    import maintenance
    from tkinter import messagebox
    if not re.fullmatch(r"\.myai-update-[a-zA-Z0-9_-]+",name):return 1
    stage=target/name
    maintenance.ROOT=target
    maintenance.LOG=target/"logs"/"update.log"
    try:
        verify(stage)
        env=os.environ.copy();env["PYINSTALLER_RESET_ENVIRONMENT"]="1"
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
        subprocess.run([str(stage/"MyAI.exe"),"--self-test"],cwd=stage,env=env,check=True,timeout=180)
        install(stage,target,maintenance.replace_exe)
        shutil.rmtree(stage,ignore_errors=True)
        subprocess.Popen([str(target/"MyAI.exe")],cwd=target,env=env)
        return 0
    except Exception as exc:
        messagebox.showerror("Обновление MyAI",str(exc))
        return 1
