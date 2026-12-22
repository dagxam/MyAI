"""Explicit paste-to-learn input, with no background clipboard monitoring."""
from datetime import datetime,timezone
import hashlib
from config_learning import safe
MAX=150_000

def validate(text):
    text=str(text).strip()
    if not text:raise ValueError("Буфер обмена пуст.")
    if len(text)>MAX:raise ValueError("Текст слишком большой для одной вставки; раздели его или перетащи файл.")
    if not safe(text):raise ValueError("Текст похож на конфигурацию с секретами. Не сохраняю её.")
    return text

def save(c,text):
    text=validate(text)
    ident=hashlib.sha256(text.encode("utf-8")).hexdigest()[:14]
    source="Учебный текст из буфера "+ident+".txt"
    old=c.execute("SELECT 1 FROM documents WHERE path=?",(source,)).fetchone()
    if old:return source,False
    c.execute("INSERT INTO documents(path,body) VALUES (?,?)",(source,text))
    from reading_memory import record
    record(c,source,text)
    from coding_knowledge import sync
    sync(c)
    return source,True
