"""Read-only, bounded study of safe Windows component metadata.

No arbitrary traversal of Windows, registry hives, passwords, user profiles,
or executable contents; GetFileVersionInfo reads PE resources without loading
or executing the component.
"""
import os
import platform
from pathlib import Path
from reasoning import normalize

ROOT_ROLES={
    "System32":"Основные системные библиотеки и 64-битные программы Windows",
    "SysWOW64":"Совместимость с 32-битными программами на 64-битной Windows",
    "WinSxS":"Хранилище компонентов Windows для обслуживания и обновления",
    "Fonts":"Системная папка шрифтов",
    "Help":"Системные справочные материалы",
}
COMPONENTS={
    "explorer.exe":"Проводник Windows, оболочка рабочего стола и файлов",
    "System32/kernel32.dll":"Базовые Win32 API для процессов, памяти и файлов",
    "System32/kernelbase.dll":"Реализация части базовых API Windows",
    "System32/user32.dll":"API окон, сообщений и пользовательского ввода",
    "System32/gdi32.dll":"Графические API Windows",
    "System32/ntdll.dll":"Низкоуровневый интерфейс системных служб",
    "System32/shell32.dll":"API оболочки Windows",
    "System32/comdlg32.dll":"Общие диалоги Windows",
    "System32/advapi32.dll":"Расширенные API Windows",
    "System32/ole32.dll":"Объектная модель COM",
    "System32/ws2_32.dll":"Сетевые сокеты Windows",
    "System32/version.dll":"API сведений о версиях файлов",
    "System32/notepad.exe":"Текстовый редактор Windows",
    "System32/calc.exe":"Калькулятор Windows",
    "System32/mspaint.exe":"Графический редактор Windows",
    "System32/taskmgr.exe":"Диспетчер задач Windows",
    "SysWOW64/kernel32.dll":"32-битная системная библиотека базового Win32 API",
    "SysWOW64/user32.dll":"32-битная библиотека интерфейса окон",
}
PREFIX="Windows — изученные компоненты: "

def request(q):
    key=normalize(q)
    return key in {"изучи windows","изучи виндовс","изучи систему windows","изучи системные файлы windows","изучи системные компоненты windows","обучись windows","изучи системные файлы"}

def system_root():
    if os.name!="nt":return None
    raw=os.environ.get("SystemRoot")
    if not raw:return None
    try:
        p=Path(raw).resolve(strict=True)
        return p if p.is_dir() else None
    except OSError:return None

def in_system(path,root=None):
    root=root or system_root()
    if root is None:return False
    try:return Path(path).resolve(strict=True).is_relative_to(Path(root).resolve(strict=True))
    except OSError:return False

def safe_component(path,root):
    try:
        p=Path(path)
        root=Path(root).resolve(strict=True)
        if not p.resolve(strict=True).is_relative_to(root):return False
        for item in (p,*p.parents):
            if item==root:break
            if item.is_symlink() or getattr(item.lstat(),"st_file_attributes",0)&1024:return False
        return p.is_file()
    except OSError:return False

def file_metadata(path):
    if os.name!="nt":return {}
    import ctypes
    from ctypes import wintypes
    lib=ctypes.WinDLL("version",use_last_error=True)
    lib.GetFileVersionInfoSizeW.argtypes=[wintypes.LPCWSTR,ctypes.POINTER(wintypes.DWORD)]
    lib.GetFileVersionInfoSizeW.restype=wintypes.DWORD
    lib.GetFileVersionInfoW.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p]
    lib.GetFileVersionInfoW.restype=wintypes.BOOL
    lib.VerQueryValueW.argtypes=[ctypes.c_void_p,wintypes.LPCWSTR,ctypes.POINTER(ctypes.c_void_p),ctypes.POINTER(wintypes.UINT)]
    lib.VerQueryValueW.restype=wintypes.BOOL
    size=lib.GetFileVersionInfoSizeW(str(path),None)
    if not 0<size<=2_000_000:return {}
    buf=ctypes.create_string_buffer(size)
    if not lib.GetFileVersionInfoW(str(path),0,size,buf):return {}
    ptr=ctypes.c_void_p();length=wintypes.UINT()
    languages=["040904B0","040904E4"]
    if lib.VerQueryValueW(buf,r"\VarFileInfo\Translation",ctypes.byref(ptr),ctypes.byref(length)) and ptr.value and 4<=length.value<=256:
        words=ctypes.cast(ptr,ctypes.POINTER(ctypes.c_ushort))
        languages=[f"{words[i]:04X}{words[i+1]:04X}" for i in range(0,length.value//2-1,2)]+languages
    result={}
    for field in ("FileDescription","FileVersion","ProductName"):
        for code in dict.fromkeys(languages):
            ptr=ctypes.c_void_p();length=wintypes.UINT()
            if lib.VerQueryValueW(buf,"\\StringFileInfo\\"+code+"\\"+field,ctypes.byref(ptr),ctypes.byref(length)) and ptr.value and 0<length.value<=512:
                result[field]=ctypes.wstring_at(ptr.value,length.value).strip("\x00 ")[:200]
                break
    return result

def collect(root,selected=None,report=lambda s:None,cancel=lambda:False,metadata=file_metadata):
    root=Path(root).resolve(strict=True)
    selected=Path(selected or root).resolve(strict=True)
    if not selected.is_relative_to(root) or not selected.is_dir():
        raise ValueError("Выбранная папка не относится к Windows.")
    if selected!=root and selected not in {root/name for name in ROOT_ROLES}:
        raise ValueError("Эта системная область не разрешена для автоматического изучения.")
    records={}
    if selected==root:
        version=platform.win32_ver()
        records["Снимок системы"]="ОС Windows. Версия: "+(version[0] or platform.release())+". Сборка: "+(version[1] or "не определена")+". Архитектура: "+platform.machine()+". Это сведения последнего изученного компьютера."
    for name,role in ROOT_ROLES.items():
        p=root/name
        if cancel():return records
        if (selected==root or selected==p) and p.is_dir() and not p.is_symlink() and not getattr(p.lstat(),"st_file_attributes",0)&1024:
            records[name]=f"Папка Windows {name} существует. Встроенное справочное описание назначения: {role}."
    for rel,role in COMPONENTS.items():
        if cancel():break
        p=root/rel
        if not p.is_relative_to(selected) or not safe_component(p,root):continue
        try:
            values=metadata(p) or {}
            text=f"Системный компонент Windows {p.name}. Относительный путь: {rel}.\nВстроенное справочное описание: {role}."
            for field,label in (("FileDescription","Описание из ресурса файла"),("FileVersion","Версия компонента"),("ProductName","Продукт")):
                if values.get(field):text+=f"\n{label}: {str(values[field])[:200]}."
            records[rel]=text
            report("Изучаю метаданные компонента "+p.name+"…")
        except (OSError,ValueError):continue
    return records

def save(c,records,selected_root=True):
    # On a new complete system snapshot don't retain stale components from a
    # previous computer. Selected-folder studies update only those entries.
    if selected_root:c.execute("DELETE FROM documents WHERE path LIKE ?",(PREFIX+"%",))
    for title,text in records.items():
        c.execute("INSERT OR REPLACE INTO documents VALUES (?,?)",(PREFIX+title,text))
    return len(records)
