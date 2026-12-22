"""Separate approved knowledge and unverified search result cache."""
import json
from datetime import datetime, timezone
from reasoning import normalize
from understanding import equivalent

def setup(c):
    c.execute("CREATE TABLE IF NOT EXISTS approved_knowledge (question TEXT PRIMARY KEY, answer TEXT NOT NULL, sources TEXT NOT NULL, confirmed_at TEXT NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS online_cache (question TEXT PRIMARY KEY, results TEXT NOT NULL, fetched_at TEXT NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS corrections (question TEXT PRIMARY KEY, answer TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS facts (name TEXT PRIMARY KEY, value TEXT)")

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def cache(c, question, records):
    setup(c)
    c.execute("INSERT OR REPLACE INTO online_cache VALUES (?,?,?)",(normalize(question),json.dumps(records,ensure_ascii=False),now()))

def approve(c, question, answer, sources=()):
    setup(c)
    key=normalize(question)
    if not key or not answer.strip(): raise ValueError("Вопрос и ответ обязательны")
    c.execute("INSERT OR REPLACE INTO approved_knowledge VALUES (?,?,?,?)",(key,answer.strip(),json.dumps(list(sources),ensure_ascii=False),now()))

def best_confirmed(c,question):
    setup(c)
    key=normalize(question)
    matches=[]
    for table in ("corrections","approved_knowledge"):
        cols="question,answer" if table=="corrections" else "question,answer,sources"
        for row in c.execute("SELECT "+cols+" FROM "+table+" ORDER BY rowid DESC LIMIT 2000"):
            old,answer=row[:2]
            score=equivalent(question,old)
            if not score:continue
            # Explicit correction takes precedence.
            matches.append((score,table=="corrections",answer,json.loads(row[2]) if len(row)>2 else []))
    if not matches:return None
    _,correction,answer,sources=max(matches,key=lambda r:(r[0],r[1]))
    label="Исправление пользователя" if correction else "Знание подтверждено пользователем"
    return answer+"\nИсточник: "+label+("\n"+"\n".join(sources) if sources else "")

def training_pairs(c):
    setup(c)
    # Corrections replace previously approved versions of the same question.
    pairs={}
    for table in ("corrections","approved_knowledge"):
        for q,a in c.execute("SELECT question,answer FROM "+table+" ORDER BY rowid DESC LIMIT 250"):
            pairs.setdefault(normalize(q),(q,a))
    # Confirmed successful *reported* cases are examples of past experience,
    # not universal solutions. Failed cases remain searchable in the journal.
    from experience import setup as setup_experience
    setup_experience(c)
    for symptom,device,action in c.execute("SELECT symptom,device,action FROM repair_cases WHERE outcome='fixed' ORDER BY id DESC LIMIT 100"):
        question="Какой прошлый опыт ремонта: "+symptom
        answer=f"Пользователь сообщил, что на устройстве {device or 'не указано'} помогло: {action}. Это результат конкретного случая."
        pairs.setdefault(normalize(question),(question,answer))
    from coding_knowledge import training_examples as code_examples
    for q,a in code_examples(c):
        pairs.setdefault(normalize(q),(q,a))
    from game_learning import training_examples as game_examples
    for q,a in game_examples(c):
        pairs.setdefault(normalize(q),(q,a))
    from remembered import training_examples as note_examples
    for q,a in note_examples(c):
        pairs.setdefault(normalize(q),(q,a))
    from syntax_learning import training_examples as syntax_examples
    for q,a in syntax_examples(c):
        pairs.setdefault(normalize(q),(q,a))
    from desktop_control import training_examples as desktop_examples
    for q,a in desktop_examples(c):
        pairs.setdefault(normalize(q),(q,a))
    from mind import training_examples
    for q,a in training_examples(c):
        pairs.setdefault(normalize(q),(q,a))
    return list(pairs.values())

def stats(c):
    setup(c)
    from experience import setup as setup_experience
    setup_experience(c)
    return {k:c.execute("SELECT count(*) FROM "+v).fetchone()[0] for k,v in (
      ("Документы","documents"),("Сохранённые факты","facts"),("Исправления","corrections"),("Подтверждённые знания","approved_knowledge"),("Сетевые запросы (кеш, не обучение)","online_cache"),("Диалоги","history"),("Действия в журнале","activity_log"),("Случаи ремонта","repair_cases"),("Сообщённые сведения о пользователе","profile_memory"))}
