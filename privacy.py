"""Local history controls. Separate from explicitly learned knowledge and weights."""
from datetime import datetime,timezone,timedelta
from pathlib import Path
import json,re

def setup(c):
    c.execute("CREATE TABLE IF NOT EXISTS privacy_settings(name TEXT PRIMARY KEY,value TEXT NOT NULL)")
    c.execute("PRAGMA secure_delete=ON")

def get(c,name,default):
    setup(c)
    row=c.execute("SELECT value FROM privacy_settings WHERE name=?",(name,)).fetchone()
    return json.loads(row[0]) if row else default

def set_value(c,name,value):
    setup(c)
    c.execute("INSERT OR REPLACE INTO privacy_settings VALUES (?,?)",(name,json.dumps(value,ensure_ascii=False)))

def sensitive(text):
    from web_search import private_query
    return private_query(text) or bool(re.search(r"\b(?:секретн\w*|api\s*key|токен|пин-код|cvv|сvc|банковск\w* карт\w*|приватн\w* ключ\w*)\b",text,re.I))

def list_history(c,limit=500):
    return c.execute("""SELECT h.rowid,coalesce(m.created_at,''),h.question,h.answer
        FROM history h LEFT JOIN dialogue_meta m ON m.history_id=h.rowid ORDER BY h.rowid DESC LIMIT ?""",(limit,)).fetchall()

def delete_history(c,ids=None):
    # Also delete derived review drafts and matching unverified search cache.
    from reasoning import normalize
    from dialogue_context import erase
    from experience import setup as setup_experience
    setup_experience(c)
    if ids is None:
        erase(c)
        c.execute("DELETE FROM profile_memory WHERE subject LIKE 'learning.pending_%'")
        count=c.execute("SELECT count(*) FROM history").fetchone()[0]
        for table in ("history","dialogue_meta","answer_evidence","mind_reviews","online_cache"):
            c.execute("DELETE FROM "+table)
        return count
    ids=tuple(dict.fromkeys(int(i) for i in ids))
    count=0
    for ident in ids:
        row=c.execute("SELECT question FROM history WHERE rowid=?",(ident,)).fetchone()
        if not row:continue
        erase(c,ident)
        c.execute("DELETE FROM history WHERE rowid=?",(ident,))
        c.execute("DELETE FROM dialogue_meta WHERE history_id=?",(ident,))
        c.execute("DELETE FROM answer_evidence WHERE history_id=?",(ident,))
        c.execute("DELETE FROM mind_reviews WHERE history_id=?",(ident,))
        c.execute("DELETE FROM online_cache WHERE question=?",(normalize(row[0]),))
        count+=1
    return count

def retain(c,days=None):
    if days is not None:
        if days not in (0,7,30,90,365):raise ValueError("Недопустимый срок хранения.")
        set_value(c,"retention_days",days)
    days=get(c,"retention_days",0)
    if not days:return 0
    now=datetime.now(timezone.utc)
    # Legacy records have no real date; count from migration, never invent a date.
    c.execute("""INSERT OR IGNORE INTO dialogue_meta(history_id,created_at,state,origin)
        SELECT rowid,?,'legacy','' FROM history""",(now.isoformat(timespec="seconds"),))
    cutoff=(now-timedelta(days=days)).isoformat(timespec="seconds")
    ids=[r[0] for r in c.execute("SELECT history_id FROM dialogue_meta WHERE created_at<?",(cutoff,))]
    deleted=delete_history(c,ids)
    c.execute("DELETE FROM online_cache WHERE fetched_at<?",(cutoff,))
    c.execute("DELETE FROM activity_log WHERE created_at<?",(cutoff,))
    return deleted

def folders(c):
    return [Path(p) for p in get(c,"scan_folders",[]) if isinstance(p,str)]

def validate_folder(path):
    p=Path(path).resolve(strict=True)
    if not p.is_dir() or p.parent==p:raise ValueError("Выбери обычную папку, а не весь диск.")
    return p

def save_folders(c,paths):
    resolved=list(dict.fromkeys(str(validate_folder(p)) for p in paths))
    set_value(c,"scan_folders",resolved)


def purge_external(c):
    """Remove indexed external files (not the files themselves)."""
    from pathlib import PureWindowsPath
    paths=[r[0] for r in c.execute("SELECT path FROM documents")
           if PureWindowsPath(r[0]).is_absolute() or r[0].startswith("/")]
    indexed=bool(c.execute("SELECT 1 FROM sqlite_master WHERE name='file_index'").fetchone())
    for path in paths:
        c.execute("DELETE FROM documents WHERE path=?",(path,))
        if indexed:c.execute("DELETE FROM file_index WHERE path=?",(path,))
    from local_study import setup as setup_local
    setup_local(c)
    c.execute("DELETE FROM local_lessons")
    c.execute("DELETE FROM local_lesson_index")
    c.execute("DELETE FROM local_lesson_skips")
    from reading_memory import erase_sources
    erase_sources(c,paths)
    # Drafts may quote a deleted source. Confirmed facts/history are separate.
    c.execute("DELETE FROM mind_reviews")
    from mind import sync
    sync(c)
    from coding_knowledge import sync as rebuild_code
    rebuild_code(c)
    # Older grammar examples did not retain individual source IDs. Clear the
    # derived cache; the next training pass rebuilds it from retained inputs.
    from syntax_learning import setup as setup_syntax
    setup_syntax(c)
    c.execute("DELETE FROM syntax_examples WHERE source='corpus'")
    from presence import setup as setup_presence
    setup_presence(c)
    c.execute("DELETE FROM presence_phrases")
    return len(paths)
