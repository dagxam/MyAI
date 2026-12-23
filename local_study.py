"""Explicit, read-only study of user-selected local documents.

No network, shell execution, background drive scans or implicit training on
external indexed documents. The GUI grants access for a single study session.
"""
import os
import re
from pathlib import Path
from device_scan import EXT, SKIP
from vision import IMAGE_EXT

# These formats are for deliberate study only, not a broader device index.
STUDY_EXT=EXT | IMAGE_EXT | {'.py','.css','.js','.php'}

MAX_FILES = 100
MAX_BYTES = 20 * 1024 * 1024
MAX_TEXT = 2_000_000
TRAIN_CHARS = 100_000

def request(text):
    """Recognize local study requests before network study routing."""
    q = text.strip().casefold()
    if 'http://' in q or 'https://' in q or re.search(r'\b(?:в сети|в интернете|из интернета)\b', q):
        return None
    if not re.search(r'\b(?:изучи|изучить|прочитай|прочитать|обучись|научись|поучись|посмотри|учись)\b', q):
        return None
    if re.search(r'\b(?:папк\w*|компьютер\w*|диск\w*|документ\w*|файл\w*)\b', q):
        return 'folder' if re.search(r'\b(?:папк\w*|компьютер\w*|диск\w*)\b', q) else 'file'
    if re.search(r'\b(?:книг\w*|картин\w*|фото\w*|изображени\w*|скриншот\w*)\b|\.(?:pdf|docx|xlsx|txt|md|csv|png|jpg|jpeg|bmp|tiff?|webp)\b', q):
        return 'file'
    return None

def setup(c):
    c.execute("""CREATE TABLE IF NOT EXISTS local_lessons (
        path TEXT PRIMARY KEY, body TEXT NOT NULL, updated INTEGER NOT NULL
    )""")
    c.execute("CREATE TABLE IF NOT EXISTS local_lesson_skips(path TEXT PRIMARY KEY, mtime INTEGER, size INTEGER)")
    c.execute("CREATE TABLE IF NOT EXISTS local_lesson_index(path TEXT PRIMARY KEY, mtime INTEGER, size INTEGER)")

def blocked(path):
    names = [part.casefold() for part in path.parts[1:]]
    return any(n in SKIP or n.startswith('.') or
               any(s in n for s in ('password','secret','credential','парол','ключ','token'))
               for n in names)

def safe_path(path):
    raw = Path(path).absolute()
    for part in (raw, *raw.parents):
        stat = part.lstat()
        if part.is_symlink() or getattr(stat, 'st_file_attributes', 0) & 1024:
            raise ValueError('Ссылки и перенаправленные папки не изучаются.')
    p = raw.resolve(strict=True)
    if p.parent == p or blocked(p):
        raise ValueError('Выбери обычный учебный файл или папку, не весь диск и не системные данные.')
    return p

def candidates(paths, cancel):
    seen = set()
    for raw in paths:
        if cancel():
            return
        base = safe_path(raw)
        if base.is_file():
            source = (base,)
        else:
            def files():
                for folder, dirs, names in os.walk(base, followlinks=False):
                    if cancel():
                        return
                    allowed=[]
                    for d in sorted(dirs):
                        try:
                            p=safe_path(Path(folder)/d)
                            if p.is_relative_to(base):
                                allowed.append(d)
                        except (OSError,ValueError):
                            pass
                    dirs[:]=allowed
                    for n in sorted(names):
                        yield Path(folder)/n
            source = files()
        for p in source:
            if cancel():
                return
            if p.suffix.lower() not in STUDY_EXT:
                continue
            try:
                p = safe_path(p)
                if not p.is_file() or (base.is_dir() and not p.is_relative_to(base)):
                    continue
            except (OSError, ValueError):
                continue
            key = os.path.normcase(str(p))
            if key not in seen:
                seen.add(key)
                yield p

def collect(c, paths, extract, report=lambda s:None, cancel=lambda:False, processed=None):
    setup(c)
    import time
    added=unchanged=skipped=errors=total=0
    limited=False
    attempted=0
    if processed is None:processed=set()
    for p in candidates(paths,cancel):
        key=os.path.normcase(str(p))
        if key in processed:continue
        if attempted >= MAX_FILES or total >= MAX_TEXT:
            limited=True
            break
        try:
            stat=p.stat()
            signature=(stat.st_mtime_ns,stat.st_size)
            if c.execute("SELECT mtime,size FROM local_lesson_index WHERE path=?",(str(p),)).fetchone()==signature:
                unchanged+=1
                processed.add(key)
                continue
            # Persist only the signature for permanently skipped material.
            # Otherwise 500 oversized files at the start starve the next file.
            if c.execute("SELECT mtime,size FROM local_lesson_skips WHERE path=?",(str(p),)).fetchone()==signature:
                skipped+=1
                processed.add(key)
                continue
            def skip_signature():
                c.execute("INSERT OR REPLACE INTO local_lesson_skips VALUES (?,?,?)",(str(p),*signature))
                c.commit()
            attempted+=1
            processed.add(key)
            if stat.st_size > MAX_BYTES:
                skip_signature()
                skipped+=1
                continue
            old=c.execute("SELECT body FROM local_lessons WHERE path=?",(str(p),)).fetchone()
            text=extract(p)
            if cancel():break
            if not text or not text.strip():
                if p.suffix.lower() in IMAGE_EXT:report("Текст не распознан: "+p.name+" (проверь качество изображения и установленные языки OCR).")
                skipped+=1
                continue
            # One more guard against accidentally memorizing credentials. It is
            # not a comprehensive personal-data detector; GUI warns accordingly.
            from config_learning import safe as safe_material
            if not safe_material(text):
                skip_signature()
                skipped+=1
                continue
            if len(text)>MAX_TEXT:
                skip_signature()
                skipped+=1
                report("Документ превышает безопасный предел: "+p.name)
                continue
            if len(text)>MAX_TEXT-total:
                # Continue with this entire document in the next bounded batch.
                processed.discard(key)
                limited=True
                break
            total+=len(text)
            c.execute("DELETE FROM local_lesson_skips WHERE path=?",(str(p),))
            c.execute("INSERT OR REPLACE INTO local_lesson_index VALUES (?,?,?)",(str(p),*signature))
            from reading_memory import record as record_read
            record_read(c,str(p),text)
            if old and old[0]==text:
                unchanged+=1
                continue
            c.execute("INSERT OR REPLACE INTO local_lessons VALUES (?,?,?)",(str(p),text,time.time_ns()))
            # Keep source searchable; ordinary scans may update the search
            # index but cannot replace the explicitly approved training copy.
            c.execute("INSERT INTO documents(path,body) VALUES (?,?) ON CONFLICT(path) DO UPDATE SET body=excluded.body",(str(p),text))
            c.commit()
            added+=1
            report(f'Изученных документов: {added}; символов: {total}')
        except Exception:
            errors+=1
    return added,unchanged,skipped,errors,limited


def collect_batches(c,paths,extract,report=lambda s:None,cancel=lambda:False,max_batches=5):
    """Continue the same approved scope in bounded portions, without rereading
    unchanged/failed files or treating a partial document as a complete lesson.
    """
    totals=[0,0,0,0]
    processed=set();limited=False
    for n in range(max_batches):
        if cancel():break
        report(f"Изучаю материалы — порция {n+1}")
        counts=collect(c,paths,extract,report,cancel,processed)
        for i,k in enumerate(counts[:4]):totals[i]+=k
        limited=counts[4]
        if not limited or cancel():break
        # A batch cannot be retried forever if no new path progressed.
        if not any(counts[:4]):break
    return (*totals,bool(limited))

def training_texts(c,phase=0):
    """Sample across long books, within the portable models' corpus budget."""
    setup(c)
    count=c.execute("SELECT count(*) FROM local_lessons").fetchone()[0]
    if not count:return []
    offset=(phase % ((count+99)//100))*100
    rows=c.execute("SELECT path,body FROM local_lessons ORDER BY updated DESC,path LIMIT 100 OFFSET ?",(offset,))
    budget=max(1000,TRAIN_CHARS//min(100,count-offset))
    from rehearsal import sample_text
    result=[]
    for path,body in rows:
        result.extend(sample_text(body,budget,phase))
    return result
