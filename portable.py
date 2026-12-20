"""Copy a complete portable MyAI installation, without deleting its source."""
import errno
import hashlib
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path

# Only disposable build/runtime caches at the installation root.
EXCLUDE={".venv","__pycache__","build","dist",".pytest_cache",".myai.instance"}
BLOCK=1024*1024

class TransferError(RuntimeError):pass
class SpaceError(TransferError):pass
class Cancelled(TransferError):pass

def request(text):
    """Recognize requests to relocate MyAI, not arbitrary files."""
    if not re.match(r"^\s*(?:пожалуйста\s+)?(?:перенеси|перемести|скопируй|перенос(?:и)?)\b",text,re.I):
        return False,None
    if not re.search(r"\b(?:себя|myai|майаи|ии|программу)\b",text,re.I):
        return False,None
    # Treat a drive/path only as a chooser hint; the UI always asks permission.
    m=re.search(r"[A-Za-z]:[\\/][^\r\n]*|\b[A-Za-z]:",text)
    hint=m[0].strip(' "\'«»') if m else None
    if hint and len(hint)==2:hint+="\\"
    return True,hint

def human(n):
    return f"{n/1024**3:.2f} ГБ" if n>=1024**3 else (f"{n/1024**2:.1f} МБ" if n>=1024**2 else f"{n/1024:.1f} КБ")

def safe_stat(p):
    s=p.lstat()
    if stat.S_ISLNK(s.st_mode) or getattr(s,"st_file_attributes",0)&1024:
        raise TransferError(f"Обнаружена ссылка или точка подключения: {p}. Перенос остановлен, чтобы не потерять данные.")
    if not (stat.S_ISDIR(s.st_mode) or stat.S_ISREG(s.st_mode)):
        raise TransferError(f"Неподдерживаемый тип файла: {p}")
    return s

def snapshot(root,cancel=lambda:False):
    files={};dirs=[]
    def visit(folder):
        if cancel():raise Cancelled("Перенос отменён.")
        for p in sorted(folder.iterdir(),key=lambda x:x.name.casefold()):
            if cancel():raise Cancelled("Перенос отменён.")
            if folder==root and p.name.lower() in EXCLUDE:continue
            s=safe_stat(p);rel=p.relative_to(root)
            if stat.S_ISDIR(s.st_mode):
                dirs.append(rel);visit(p)
            else:files[rel]=(s.st_size,s.st_mtime_ns)
    visit(root)
    return files,dirs

def target_path(source,parent):
    source=Path(source).resolve(strict=True)
    parent=Path(parent).resolve(strict=True)
    if not parent.is_dir():raise TransferError("Выбери существующую папку или диск.")
    dest=parent/"MyAI"
    if parent==source or parent.is_relative_to(source) or dest==source or source.is_relative_to(dest):
        raise TransferError("Нельзя переносить MyAI в исходную папку, внутрь неё или поверх неё.")
    if os.path.lexists(dest):
        raise TransferError(f"Папка {dest} уже существует. Выбери другое место: существующие данные не перезаписываются.")
    return source,parent,dest

def digest(p,cancel):
    h=hashlib.sha256()
    with p.open("rb") as f:
        while True:
            if cancel():raise Cancelled("Перенос отменён.")
            block=f.read(BLOCK)
            if not block:break
            h.update(block)
    return h.digest()

def transfer(root,parent,report=lambda s:None,cancel=lambda:False):
    source,parent,dest=target_path(root,parent)
    # A Git worktree pointer would keep referring to the old disk.
    if (source/".git/objects/info/alternates").exists():raise TransferError("Git использует внешнее хранилище объектов. Сначала создай обычную автономную копию репозитория.")
    if (source/".git").is_file():raise TransferError("Обнаружена внешняя рабочая папка Git. Сначала используй обычную копию репозитория.")
    if not (source/"MyAI.exe").is_file():
        raise TransferError("Не найден MyAI.exe. Сначала собери программу.")
    report("Считаю объём программы и памяти…")
    files,dirs=snapshot(source,cancel)
    size=sum(s[0] for s in files.values())
    # Allow for allocation overhead, directories, and a small free-space margin.
    needed=size+max(16*1024**2,(len(files)+len(dirs)+1)*65536)
    free=shutil.disk_usage(parent).free
    if free<needed:
        raise SpaceError(f"Недостаточно места. Нужно {human(needed)} (с запасом), свободно {human(free)}. Выбери другой диск.")
    stage=Path(tempfile.mkdtemp(prefix=".myai-transfer-",dir=parent))
    complete=False
    copied=0;last=-1;hashes={}
    try:
        for rel in dirs:
            if cancel():raise Cancelled("Перенос отменён.")
            (stage/rel).mkdir()
        for rel,expected in files.items():
            src=source/rel;dst=stage/rel
            s=safe_stat(src)
            if (s.st_size,s.st_mtime_ns)!=expected:raise TransferError("Исходные файлы изменились. Закрой другие окна MyAI и повтори перенос.")
            h=hashlib.sha256()
            with src.open("rb") as inp,dst.open("xb") as out:
                while True:
                    if cancel():raise Cancelled("Перенос отменён.")
                    block=inp.read(BLOCK)
                    if not block:break
                    out.write(block);h.update(block);copied+=len(block)
                    pct=min(100,int(100*copied/max(1,size)))
                    if pct!=last:report(f"Копирую MyAI: {pct}% — {human(copied)} / {human(size)}");last=pct
            shutil.copystat(src,dst)
            hashes[rel]=h.digest()
        report("Проверяю целостность файлов…")
        for i,(rel,h) in enumerate(hashes.items(),1):
            if digest(stage/rel,cancel)!=h or digest(source/rel,cancel)!=h:
                raise TransferError(f"Проверка целостности не пройдена: {rel}")
            if i%20==0 or i==len(hashes):report(f"Проверяю файлы: {i}/{len(hashes)}")
        current,current_dirs=snapshot(source,cancel)
        if current!=files or current_dirs!=dirs:raise TransferError("Исходная папка изменилась во время переноса. Повтори попытку.")
        if cancel():raise Cancelled("Перенос отменён.")
        if os.path.lexists(dest):raise TransferError("Папка назначения появилась во время переноса. Ничего не перезаписано.")
        stage.rename(dest)
        complete=True
        return dest
    except OSError as exc:
        if exc.errno in {errno.ENOSPC,getattr(errno,"EDQUOT",-1)} or getattr(exc,"winerror",None) in {39,112}:
            raise SpaceError("Свободное место закончилось во время копирования. Выбери другой диск.") from exc
        raise
    finally:
        if not complete:
            # Remove only the staging folder created by this operation.
            shutil.rmtree(stage,ignore_errors=True)
