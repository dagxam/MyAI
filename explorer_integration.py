"""Opt-in per-user Explorer menu and local handoff to the running MyAI.

The registry command never contains user-provided executable paths. File and folder
arguments are data, and the receiving GUI confirms access before training.
"""
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

KEY=r"Software\Classes\Directory\shell\MyAI.Study"
FILE_KEY=r"Software\Classes\*\shell\MyAI.Study"
KEYS=(KEY,FILE_KEY)
MARKER="MyAI desktop study v1"
MAX_PENDING=20

def command(executable=None,script=None):
    executable=str(executable or sys.executable)
    args=[executable]
    if script is not None:args.append(str(script))
    args.append("--study-folder")
    return subprocess.list2cmdline(args)+' "%1"'

def expected_command():
    return command(script=None if getattr(sys,"frozen",False) else Path(__file__).with_name("desktop.py"))

def _refresh():
    # Windows 11 commonly exposes classic shell verbs under "Show more options".
    # Notify Explorer to refresh its association cache.
    try:
        import ctypes
        ctypes.windll.shell32.SHChangeNotify(0x08000000,0,None,None)
    except (AttributeError,OSError):pass

def _owner(winreg,path):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,path) as key:
            try:return winreg.QueryValueEx(key,"MyAIOwner")[0]
            except FileNotFoundError:return ""
    except FileNotFoundError:return None

def _exact(winreg,path):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,path) as key:
            if winreg.QueryValueEx(key,"MyAIOwner")[0]!=MARKER:return False
            with winreg.OpenKey(key,"command") as sub:
                return winreg.QueryValueEx(sub,"")[0]==expected_command()
    except OSError:return False

def install():
    if os.name!="nt":raise OSError("Контекстное меню Проводника доступно только в Windows.")
    import winreg
    cmd=expected_command()
    # Check every key before modifying either, so an unrelated verb is untouched.
    for path in KEYS:
        if _owner(winreg,path) not in (None,MARKER):
            raise OSError("Пункт с таким именем уже принадлежит другой программе.")
    for path in KEYS:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,path,0,winreg.KEY_WRITE) as key:
            winreg.SetValueEx(key,"",0,winreg.REG_SZ,"Изучить с MyAI")
            winreg.SetValueEx(key,"MyAIOwner",0,winreg.REG_SZ,MARKER)
            winreg.SetValueEx(key,"MultiSelectModel",0,winreg.REG_SZ,"Single")
            with winreg.CreateKeyEx(key,"command",0,winreg.KEY_WRITE) as sub:
                winreg.SetValueEx(sub,"",0,winreg.REG_SZ,cmd)
    _refresh()
    return cmd

def installed():
    if os.name!="nt":return False
    import winreg
    return all(_exact(winreg,path) for path in KEYS)

def remove():
    if os.name!="nt":return False
    import winreg
    removed=False
    # Delete only our own exact registered command, including legacy folder-only installation.
    for path in KEYS:
        if not _exact(winreg,path):continue
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER,path+r"\command")
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER,path)
        removed=True
    if removed:_refresh()
    return removed

def inbox(data):
    p=Path(data)/"explorer_inbox"
    p.mkdir(parents=True,exist_ok=True)
    if p.is_symlink() or getattr(p.lstat(),"st_file_attributes",0)&1024:
        raise OSError("Небезопасная папка очереди.")
    return p

def enqueue(data,folder):
    p=Path(folder)
    if not p.is_absolute() or not (p.is_dir() or p.is_file()):raise ValueError("Выбери существующий файл или папку.")
    queue=inbox(data)
    if len(list(queue.glob("*.json")))>=MAX_PENDING:raise OSError("Очередь уже заполнена.")
    ident=uuid.uuid4().hex
    temp=queue/(ident+".tmp")
    target=queue/(ident+".json")
    temp.write_text(json.dumps({"folder":str(p),"created":time.time()},ensure_ascii=False),encoding="utf-8")
    os.replace(temp,target)
    return True

def pop(data):
    import re
    queue=inbox(data)
    def order(p):
        try:return p.lstat().st_mtime_ns
        except OSError:return 0
    for path in sorted(queue.glob("*.json"),key=order):
        if not re.fullmatch(r"[a-f0-9]{32}\.json",path.name):continue
        try:
            if path.is_symlink() or getattr(path.lstat(),"st_file_attributes",0)&1024 or path.stat().st_size>8192:continue
            item=json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(item,dict) or not isinstance(item.get("folder"),str):continue
            age=time.time()-float(item.get("created",0))
            folder=Path(item["folder"])
            if not 0<=age<=300 or not folder.is_absolute() or not (folder.is_dir() or folder.is_file()):continue
            return str(folder)
        except (OSError,ValueError,TypeError):continue
        finally:
            try:path.unlink()
            except OSError:pass
    return None
