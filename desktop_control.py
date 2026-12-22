"""Explicit, bounded opening of local folders and installed apps.

No arbitrary executables, commands, URLs or cursor injection. The animated
companion represents the double click; operating-system shell opening performs
the action. Files studied as content never reach this entry point.
"""
import os
import re
import time
from pathlib import Path
from dataclasses import dataclass

@dataclass(frozen=True)
class OpenRequest:
    kind:str
    name:str

def request(text):
    m=re.fullmatch(r"\s*(?:открой|запусти)\s+(?:(?:мне|пожалуйста)\s+)?(.+?)\s*[.!?]?",text,re.I)
    if not m:return None
    target=m[1].strip().strip('"«»')
    if not target or len(target)>260 or any(x in target for x in ("\n","\r","\x00","http://","https://")):return None
    folder=re.match(r"^(?:папку|каталог)\s*(.*)$",target,re.I)
    if folder:return OpenRequest("folder",folder[1].strip(' "«»'))
    app=re.sub(r"^(?:приложение|программу)\s+","",target,flags=re.I)
    # A browser-specific name may be introduced by the word browser.
    app=re.sub(r"^браузер\s+(?=\S)","",app,flags=re.I)
    if re.search(r"[\\/:*?<>|;&`]",app):return None
    return OpenRequest("app",app)

def key(text):
    return "".join(re.findall(r"[a-zа-я0-9]+",text.casefold().replace("ё","е")))

ALIASES={
    "яндексбраузер":{"яндексбраузер","yandexbrowser","яндекс","yandex"},
    "хром":{"хром","гуглхром","googlechrome","chrome"},
    "браузер":{"яндексбраузер","yandexbrowser","googlechrome","chrome","firefox","mozilla firefox","microsoftedge","edge"},
    "firefox":{"firefox","mozilla firefox","мозилла","файрфокс"},
    "edge":{"edge","microsoftedge","майкрософтэдж"},
    "блокнот":{"блокнот","notepad"},
    "калькулятор":{"калькулятор","calculator","calc"},
}

def names(name):
    k=key(name)
    if k=="браузер":return {key(x) for x in ALIASES[k]}
    for canonical,group in ALIASES.items():
        if canonical=="браузер":continue
        group={key(x) for x in group}
        if k in group and k!="браузер":return group
    return {k}

def safe_root(path):
    from local_study import safe_path
    p=safe_path(path)
    if not p.is_dir():raise ValueError("Это не папка.")
    return p

def folder_roots(education,allowed=()):
    home=Path.home()
    result=[]
    for p in (education,*allowed,home/"Desktop",home/"Documents",home/"Downloads"):
        try:
            resolved=safe_root(p)
            if resolved not in result:result.append(resolved)
        except (OSError,ValueError):pass
    return result

def find_folders(name,roots,cancel=lambda:False,limit=3000):
    from local_study import safe_path
    exact=Path(name)
    if exact.is_absolute():
        try:return [safe_root(exact)]
        except (OSError,ValueError):return []
    if not name or "/" in name or "\\" in name or name in (".",".."):return []
    wanted=name.casefold().strip()
    found=[];visited=0
    for root in roots:
        try:root=safe_root(root)
        except (OSError,ValueError):continue
        for current,dirs,_ in os.walk(root,followlinks=False):
            if cancel() or visited>=limit:return found
            visited+=1
            base=Path(current)
            try:
                if base.name.casefold()==wanted and base not in found:
                    found.append(safe_root(base))
                    if len(found)>=12:return found
            except (OSError,ValueError):pass
            if len(base.relative_to(root).parts)>=6:
                dirs[:]=[];continue
            allowed=[]
            for d in sorted(dirs):
                try:
                    p=safe_path(base/d)
                    if p.is_relative_to(root):allowed.append(d)
                except (ValueError,OSError):pass
            dirs[:]=allowed
    return found

def start_menu_roots():
    paths=[]
    for field in ("APPDATA","ProgramData"):
        value=os.environ.get(field)
        if value:
            p=Path(value)/"Microsoft"/"Windows"/"Start Menu"/"Programs"
            if p.is_dir():paths.append(p.resolve())
    return paths

def safe_shortcut(path,root):
    p=Path(path)
    if p.suffix.lower()!=".lnk" or not p.is_file():return False
    try:
        if p.is_symlink() or getattr(p.lstat(),"st_file_attributes",0)&1024:return False
        return p.resolve(strict=True).is_relative_to(root.resolve(strict=True))
    except OSError:return False

def find_apps(name,roots=None,cancel=lambda:False):
    roots=start_menu_roots() if roots is None else list(roots)
    wanted=names(name)
    result=[]
    for root in roots:
        try:root=Path(root).resolve(strict=True)
        except OSError:continue
        seen=0
        for folder,dirs,files in os.walk(root,followlinks=False):
            if cancel() or seen>=2000:break
            seen+=1
            safe=[]
            for d in dirs:
                p=Path(folder)/d
                try:
                    if not p.is_symlink() and not getattr(p.lstat(),"st_file_attributes",0)&1024:safe.append(d)
                except OSError:pass
            dirs[:]=safe
            for file in sorted(files):
                p=Path(folder)/file
                if key(p.stem) in wanted and safe_shortcut(p,root) and p not in result:result.append(p)
                if len(result)>=12:return result
    return result

def open_target(path,kind,roots=(),cancel=lambda:False,animate_seconds=1.8,expected_hash=None):
    """Wait for the visual double click, then open a verified local target."""
    path=Path(path)
    deadline=time.monotonic()+max(0,animate_seconds)
    while time.monotonic()<deadline:
        if cancel():return "Открытие остановлено."
        time.sleep(.05)
    if cancel():return "Открытие остановлено."
    if kind=="folder":
        path=safe_root(path)
        # Exact paths were explicitly confirmed; named searches stay within
        # their approved roots.
        if roots and not any(path.is_relative_to(Path(r).resolve()) for r in roots):
            raise ValueError("Папка находится вне разрешённой области.")
    elif kind=="app":
        if not any(safe_shortcut(path,r) for r in roots):raise ValueError("Ярлык приложения больше не доступен.")
        if expected_hash is not None and shortcut_hash(path)!=expected_hash:raise ValueError("Ярлык изменился. Найди и подтверди его заново.")
    else:raise ValueError("Неизвестный вид действия.")
    if not hasattr(os,"startfile"):return "Открытие папок и приложений доступно в Windows."
    os.startfile(str(path))
    return ("Windows приняла команду открыть папку: " if kind=="folder" else "Windows приняла команду запустить приложение: ")+(str(path) if kind=="folder" else path.stem)

# These are suggested vendor homepages, not installer URLs. Unknown results
# are never automatically opened, downloaded, or trusted as official.
VENDOR_PAGES={
    "яндексбраузер":"https://browser.yandex.ru/",
    "хром":"https://www.google.com/chrome/",
    "firefox":"https://www.mozilla.org/firefox/",
    "edge":"https://www.microsoft.com/edge",
}
def vendor_page(name):
    group=names(name)
    if key(name)=="браузер":return None
    for canonical,url in VENDOR_PAGES.items():
        if key(canonical) in group:return url
    return None

def suggest_sites(name,cancel=lambda:False):
    from web_search import duckduckgo,bing_rss,private_query
    if cancel() or private_query(name):return []
    query=name[:100]+" официальный сайт приложения"
    rows=[]
    try:rows=duckduckgo(query)
    except Exception:pass
    if not rows and not cancel():
        try:rows=bing_rss(query)
        except Exception:pass
    from urllib.parse import urlparse
    output=[]
    for row in rows:
        try:
            url=row.get("url","")
            parts=urlparse(url)
            if parts.scheme=="https" and parts.hostname and not parts.username and not parts.password:
                output.append((str(row.get("title",""))[:100],url))
        except ValueError:pass
        if len(output)>=5:break
    return output

def setup(c):
    c.execute("""CREATE TABLE IF NOT EXISTS desktop_targets(
        kind TEXT,name TEXT,path TEXT,mtime INTEGER,size INTEGER,
        PRIMARY KEY(kind,name))""")
    columns={r[1] for r in c.execute("PRAGMA table_info(desktop_targets)")}
    if "fingerprint" not in columns:c.execute("ALTER TABLE desktop_targets ADD COLUMN fingerprint TEXT")
    c.execute("""CREATE TABLE IF NOT EXISTS desktop_actions(
        id INTEGER PRIMARY KEY, created_at TEXT, phrase TEXT, kind TEXT,
        name TEXT, path TEXT, outcome TEXT)""")

def shortcut_hash(path):
    import hashlib
    p=Path(path)
    if p.stat().st_size>2*1024*1024:raise ValueError("Слишком большой ярлык.")
    return hashlib.sha256(p.read_bytes()).hexdigest()

def remember(c,request,path,phrase=None):
    setup(c)
    stat=Path(path).stat()
    aliases={key(request.name)}
    if request.kind=="app":aliases.add(key(Path(path).stem))
    digest=shortcut_hash(path) if request.kind=="app" else None
    for alias in aliases:
        c.execute("INSERT OR REPLACE INTO desktop_targets(kind,name,path,mtime,size,fingerprint) VALUES (?,?,?,?,?,?)",
                  (request.kind,alias,str(path),stat.st_mtime_ns,stat.st_size,digest))
    outcome(c,request,phrase or "Открой "+request.name,path,"accepted")

def recalled(c,request,roots):
    setup(c)
    row=c.execute("SELECT path,mtime,size,fingerprint FROM desktop_targets WHERE kind=? AND name=?",
                  (request.kind,key(request.name))).fetchone()
    if not row and request.kind=="app" and key(request.name)!="браузер":
        rows=c.execute("SELECT name,path,mtime,size,fingerprint FROM desktop_targets WHERE kind='app'").fetchall()
        found={tuple(r[1:]) for r in rows if r[0] in names(request.name)}
        if len(found)==1:row=found.pop()
    if not row:return None
    p=Path(row[0])
    try:
        if request.kind=="app":
            if not any(safe_shortcut(p,r) for r in roots):return None
            stat=p.stat()
            if (stat.st_mtime_ns,stat.st_size)!=tuple(row[1:3]) or row[3]!=shortcut_hash(p):return None
        else:
            p=safe_root(p)
            if not any(p.is_relative_to(Path(r).resolve()) for r in roots):return None
        return p
    except (OSError,ValueError):return None

def outcome(c,request,phrase,path,status):
    from experience import now
    setup(c)
    c.execute("INSERT INTO desktop_actions(created_at,phrase,kind,name,path,outcome) VALUES (?,?,?,?,?,?)",
              (now(),phrase[:300],request.kind,request.name[:260],str(path or ""),status))

def confirm_last(c):
    setup(c)
    row=c.execute("SELECT id,name FROM desktop_actions WHERE outcome IN ('accepted','remembered') ORDER BY id DESC LIMIT 1").fetchone()
    if not row:return None
    c.execute("UPDATE desktop_actions SET outcome='remembered' WHERE id=?",(row[0],))
    return row[1]

def report_wrong(c):
    setup(c)
    row=c.execute("SELECT id,kind,name,path,created_at FROM desktop_actions WHERE outcome IN ('accepted','remembered') ORDER BY id DESC LIMIT 1").fetchone()
    if not row:return None
    ident,kind,name,path,created=row
    from datetime import datetime,timezone,timedelta
    try:
        if datetime.now(timezone.utc)-datetime.fromisoformat(created)>timedelta(minutes=15):return None
    except (ValueError,TypeError):return None
    c.execute("UPDATE desktop_actions SET outcome='user_reported_failure' WHERE id=?",(ident,))
    c.execute("DELETE FROM desktop_targets WHERE kind=? AND path=?",(kind,path))
    return "Понял: последнее открытие «"+name+"» не удалось. Убрал этот путь из памяти быстрых действий и при следующей команде поищу заново."

def describe(c,question):
    m=re.fullmatch(r"\s*(?:как (?:открыть|запустить)|где находится ярлык)\s+(.+?)\s*[?!.]?",question,re.I)
    if not m:return None
    req=request("Открой "+m[1])
    if not req:return None
    setup(c)
    rows=c.execute("SELECT name,path,outcome FROM desktop_actions WHERE kind=? ORDER BY id DESC LIMIT 100",(req.kind,)).fetchall()
    wanted=names(req.name) if req.kind=="app" else {key(req.name)}
    for name,path,status in rows:
        if key(name) not in wanted:continue
        if status not in ("accepted","remembered"):return "Последняя попытка открыть «"+name+"» не подтверждена. Попробуем найти его заново."
        return ("Ранее Windows приняла команду открыть «"+name+"». Изученный путь: "+path+
                ". Перед повтором я проверю, доступен ли он; запускать буду только по новой явной команде.")
    return None

def training_examples(c):
    """Learn the user's phrasing and the safe action pattern, not raw paths."""
    from privacy import sensitive
    setup(c)
    seen=set()
    for phrase,kind,name,path,status in c.execute("SELECT phrase,kind,name,path,outcome FROM desktop_actions ORDER BY id DESC LIMIT 100"):
        k=(kind,key(name))
        if k in seen:continue
        seen.add(k)
        if status not in ("accepted","remembered") or sensitive(name) or sensitive(phrase):continue
        action="открытие папки" if kind=="folder" else "запуск установленного приложения"
        yield phrase,("Это запрос на "+action+" «"+name+"». Ранее Windows приняла эту команду. "+
                      "Проверить сохранённый путь или ярлык и действовать только по прямому разрешению пользователя.")

def erase(c):
    setup(c);c.execute("DELETE FROM desktop_targets");c.execute("DELETE FROM desktop_actions")
