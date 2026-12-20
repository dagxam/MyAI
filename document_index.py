"""Incremental SQLite FTS5 trigram index with a conservative scan fallback."""
import sqlite3
from reasoning import terms,normalize

def setup(c):
    try:
        c.execute("PRAGMA recursive_triggers=ON")
        exists=c.execute("SELECT 1 FROM sqlite_master WHERE name='documents_fts'").fetchone()
        if not exists:
            c.execute("CREATE VIRTUAL TABLE documents_fts USING fts5(path,body,content='documents',content_rowid='rowid',tokenize='trigram')")
        c.execute("""CREATE TRIGGER IF NOT EXISTS documents_fts_insert AFTER INSERT ON documents BEGIN
            INSERT INTO documents_fts(rowid,path,body) VALUES(new.rowid,new.path,new.body); END""")
        c.execute("""CREATE TRIGGER IF NOT EXISTS documents_fts_delete AFTER DELETE ON documents BEGIN
            INSERT INTO documents_fts(documents_fts,rowid,path,body) VALUES('delete',old.rowid,old.path,old.body); END""")
        c.execute("""CREATE TRIGGER IF NOT EXISTS documents_fts_update AFTER UPDATE ON documents BEGIN
            INSERT INTO documents_fts(documents_fts,rowid,path,body) VALUES('delete',old.rowid,old.path,old.body);
            INSERT INTO documents_fts(rowid,path,body) VALUES(new.rowid,new.path,new.body); END""")
        if not exists:c.execute("INSERT INTO documents_fts(documents_fts) VALUES('rebuild')")
        return True
    except sqlite3.OperationalError as exc:
        if "no such module" not in str(exc) and "no such tokenizer" not in str(exc):raise
        return False

def candidates(c,query,limit=80):
    words=terms(query)
    grams=set()
    for word in sorted(words):
        grams.update(word[i:i+3] for i in range(len(word)-2))
    if grams and setup(c):
        expression=" OR ".join('"'+g+'"' for g in sorted(grams)[:96])
        rows=c.execute("""SELECT d.path,d.body FROM documents_fts
           JOIN documents d ON d.rowid=documents_fts.rowid
           WHERE documents_fts MATCH ? ORDER BY bm25(documents_fts) LIMIT ?""",(expression,limit))
        yield from rows
    else:
        yield from c.execute("SELECT path,body FROM documents")
