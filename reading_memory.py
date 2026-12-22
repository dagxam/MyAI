"""Episodic memory of study events, separate from facts and style."""
from datetime import datetime,timezone,timedelta
from pathlib import PureWindowsPath
import re
from reasoning import normalize

def setup(c):
    c.execute("""CREATE TABLE IF NOT EXISTS reading_events(
        source TEXT PRIMARY KEY, title TEXT NOT NULL, read_at TEXT NOT NULL,
        chars INTEGER NOT NULL)""")

def record(c,source,body,now=None):
    setup(c)
    now=now or datetime.now(timezone.utc)
    title=PureWindowsPath(source).stem
    c.execute("INSERT OR REPLACE INTO reading_events VALUES (?,?,?,?)",
              (source,title,now.isoformat(timespec="seconds"),len(body)))

def materials(c):
    setup(c)
    rows={r[0]:r[1:] for r in c.execute("SELECT source,title,read_at,chars FROM reading_events")}
    from local_study import setup as setup_local
    setup_local(c)
    for path,body,updated in c.execute("SELECT path,length(body),updated FROM local_lessons"):
        if path not in rows:
            rows[path]=(PureWindowsPath(path).stem,datetime.fromtimestamp(updated/1e9,timezone.utc).isoformat(timespec="seconds"),body)
    for path,n in c.execute("SELECT path,length(body) FROM documents"):
        if path not in rows and not PureWindowsPath(path).is_absolute() and not path.startswith("/") and path!="Характеристики устройства":
            rows[path]=(PureWindowsPath(path).stem,"",n)
    return rows

def date_words(value,now=None):
    if not value:return "", ""
    try:day=datetime.fromisoformat(value).astimezone().date()
    except ValueError:return "", ""
    current=(now or datetime.now(timezone.utc)).astimezone().date()
    if day==current:return "сегодня",day.strftime("%d.%m.%Y")
    if day==current-timedelta(days=1):return "вчера",day.strftime("%d.%m.%Y")
    return day.strftime("%d.%m.%Y"),day.strftime("%d.%m.%Y")

def requested(q):
    text=q.strip().rstrip("?!. ")
    key=normalize(text)
    if key in {"какие книги ты прочитал","какие книги ты изучил","что ты прочитал","какие файлы ты прочитал","что ты уже прочитал"}:return ""
    m=re.fullmatch(r"(?:(?:ты\s+)?(?:уже\s+)?(?:читал|прочитал|изучал|изучил)|(?:когда\s+(?:ты\s+)?(?:читал|прочитал|изучил))|ты знаешь(?:\s+такую)?)\s+(?:(?:эту|такую)\s+)?(?:книгу\s+|файл\s+|материал\s+)?(.+)",text,re.I)
    if not m:return None
    target=m[1].strip(" «»\"")
    if key.startswith("ты знаешь") and "книг" not in key:return None
    return target

def reply(c,q,data=None,previous=""):
    target=requested(q)
    if target is None:return None
    rows=materials(c)
    if target=="":
        if not rows:return "Пока нет сохранённых учебных материалов. Можешь дать мне книгу или папку."
        return "Изученные материалы:\n"+"\n".join(f"• {title}"+(f" ({date_words(date)[1]})" if date else "") for title,date,_ in list(rows.values())[:15])
    wanted=normalize(PureWindowsPath(target).stem)
    exact=[(p,t,d,n) for p,(t,d,n) in rows.items() if normalize(t)==wanted]
    if not exact and len(wanted)>=5:
        exact=[(p,t,d,n) for p,(t,d,n) in rows.items() if wanted in normalize(t) or normalize(t) in wanted]
    if len(exact)>1:return "В памяти несколько похожих материалов: "+", ".join(t for _,t,_,_ in exact[:5])+". Назови точное название."
    if not exact:return "Не нахожу эту книгу среди изученных материалов. Можешь дать мне её через «Изучи книгу»."
    path,title,date,n=exact[0]
    from phrasing import choose
    relative,absolute=date_words(date)
    if relative:
        starts=(f"Да, я изучал «{title}» {relative}.",f"«{title}» попала в мою учебную память {relative}.",f"С книгой «{title}» я работал {relative}.")
        ends=(f"Сохранил полученный текст.",f"Могу искать ответы в изученном материале.","")
    else:
        starts=(f"«{title}» есть в моей учебной памяти.",f"У меня сохранён материал «{title}».")
        ends=("Точная дата изучения не сохранена.",)
    return choose(c,q,starts,ends,data,previous)

def erase_sources(c,paths):
    setup(c)
    for path in paths:c.execute("DELETE FROM reading_events WHERE source=?",(path,))
