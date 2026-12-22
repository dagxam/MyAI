"""Persistent local conversation and activity journal, plus reported repair outcomes.

History from older versions remains readable. Unverified answers and failed repair
attempts are experience records, never automatically promoted to facts.
"""
from datetime import datetime, timezone
import re
from reasoning import normalize, terms, overlap

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def setup(c):
    c.execute("CREATE TABLE IF NOT EXISTS history (question TEXT, answer TEXT)")
    c.execute("""CREATE TABLE IF NOT EXISTS answer_evidence (
        history_id INTEGER PRIMARY KEY, detail TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS dialogue_meta (
        history_id INTEGER PRIMARY KEY, created_at TEXT NOT NULL,
        state TEXT NOT NULL, origin TEXT NOT NULL DEFAULT '')""")
    c.execute("""CREATE TABLE IF NOT EXISTS activity_log (
        id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, activity TEXT NOT NULL,
        state TEXT NOT NULL, detail TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS profile_memory (
        subject TEXT PRIMARY KEY, value TEXT NOT NULL, created_at TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS repair_cases (
        id INTEGER PRIMARY KEY, created_at TEXT NOT NULL,
        symptom TEXT NOT NULL, device TEXT NOT NULL, action TEXT NOT NULL,
        outcome TEXT NOT NULL CHECK(outcome IN ('fixed','failed','unknown')))""")

def begin_question(c, question):
    setup(c)
    ident=c.execute("INSERT INTO history(question,answer) VALUES (?,?)",(question,"Ожидает ответа.")).lastrowid
    c.execute("INSERT INTO dialogue_meta VALUES (?,?,?,?)",(ident,now(),"pending",""))
    return ident

def finish_question(c, ident, answer, origin, state="done"):
    c.execute("UPDATE history SET answer=? WHERE rowid=?",(answer,ident))
    c.execute("UPDATE dialogue_meta SET state=?, origin=? WHERE history_id=?",(state,origin,ident))

def journal(c, activity, state, detail=""):
    setup(c)
    c.execute("INSERT INTO activity_log(created_at,activity,state,detail) VALUES (?,?,?,?)",
              (now(),activity,state,str(detail)))

def add_repair(c,symptom,device,action,outcome):
    setup(c)
    if outcome not in ("fixed","failed","unknown") or not symptom.strip() or not action.strip():
        raise ValueError("Укажи неисправность, действие и результат.")
    ident=c.execute("INSERT INTO repair_cases(created_at,symptom,device,action,outcome) VALUES (?,?,?,?,?)",
                    (now(),symptom.strip(),device.strip(),action.strip(),outcome)).lastrowid
    journal(c,"Ремонт","recorded",f"Случай №{ident}: {symptom.strip()} — {outcome}")
    return ident

OUTCOMES={"fixed":"Помогло (со слов пользователя)","failed":"Не помогло","unknown":"Результат ещё неизвестен"}
def format_case(row):
    ident,created,symptom,device,action,outcome=row
    return (f"Случай №{ident} • {created[:10]}\nНеисправность: {symptom}\n"
            f"Устройство: {device or 'не указано'}\nДействие: {action}\nРезультат: {OUTCOMES[outcome]}")

def similar_repairs(c, question):
    setup(c)
    q=terms(question)
    if not q:return []
    from repair_guide import category
    topic=category(question)
    hits=[]
    for row in c.execute("SELECT id,created_at,symptom,device,action,outcome FROM repair_cases ORDER BY id DESC"):
        symptom=row[2]
        same=normalize(symptom)==normalize(question)
        # Reuse only specific overlapping symptoms, not generic "ремонт".
        common=(q & terms(symptom))-{"ремонт","компьютер","ноутбук","проблема","помог","сделать","починить"}
        if same or (topic and category(symptom)==topic) or (len(common)>=2 and overlap(q,symptom)>=.65):
            hits.append(row)
        if len(hits)>=3:break
    return hits

def repair_context(c,question):
    rows=similar_repairs(c,question)
    if not rows:return None
    return ("В журнале есть похожий опыт. Проверь, совпадает ли устройство и причина.\n\n"
            +"\n\n".join(format_case(row) for row in rows)
            +"\n\nПрошлый результат не гарантирует, что это решение подойдёт сейчас.")

def recent_questions(c,exclude=0,topic="",limit=8):
    setup(c)
    rows=[]
    for ident,q,a,date,state,origin in c.execute(
        """SELECT h.rowid,h.question,h.answer,coalesce(m.created_at,''),coalesce(m.state,'legacy'),coalesce(m.origin,'')
           FROM history h LEFT JOIN dialogue_meta m ON m.history_id=h.rowid
           WHERE h.rowid<>? ORDER BY h.rowid DESC""",(exclude,)):
        if topic and not (normalize(topic) in normalize(q) or (len(terms(topic))>=2 and overlap(topic,q)>=.8)):
            continue
        rows.append((ident,q,a,date,state,origin))
        if len(rows)>=limit:break
    return rows

def recalled_answer(c,question,exclude=0):
    # Reuse previous source-based answers when current knowledge is missing.
    # Return only the original saved answer, never a recursively nested recall.
    from dialogue_context import setup as setup_context
    setup_context(c)
    rows=c.execute("""SELECT h.rowid,coalesce(nullif(d.effective_question,''),h.question),h.answer,coalesce(m.created_at,''),coalesce(m.state,'legacy'),coalesce(m.origin,'')
                      FROM history h LEFT JOIN dialogue_meta m ON m.history_id=h.rowid
                      LEFT JOIN dialogue_context d ON d.history_id=h.rowid
                      WHERE h.rowid<>? AND (m.origin IN ('web','documents') OR m.history_id IS NULL) AND coalesce(d.kind,'')!='reset' 
                      ORDER BY h.rowid DESC""",(exclude,))
    for ident,q,a,date,state,origin in rows:
        from understanding import equivalent
        if equivalent(q,question)<.88 or state not in ("done","legacy"):continue
        if origin=="recall" or not a:continue
        if origin not in ("web","documents") and not a.startswith(("По найденным материалам:","В изученных материалах:")):continue
        if "Характеристики устройства" in a:continue
        date=date[:10] if date else "дата не сохранена"
        return f"Вспомнил предыдущий ответ ({date}). Сведения могли устареть и требуют проверки.\n\n{a}"
    return None


def profile_reply(c,question):
    """Recognize a small set of explicit, first-person factual statements."""
    key=normalize(question)
    patterns=[
        ("name",r"^(?:меня зовут|мо[её] имя)\s*[:—-]?\s+([^?!\n]{1,70})$","имя"),
        ("laptop",r"^(?:модель моего ноутбука|мой ноутбук модели)\s*[:—-]?\s+([^?!\n]{1,100})$","модель ноутбука"),
        ("gpu",r"^(?:моя видеокарта|у меня видеокарта)\s*[:—-]?\s+([^?!\n]{1,100})$","видеокарту"),
    ]
    for subject,pattern,label in patterns:
        m=re.fullmatch(pattern,question.strip(),re.I)
        if m:
            value=m[1].strip().rstrip(".")
            if value and not re.search(r"\b(?:не работает|сломал[а-я]*|тормозит|зависает|не знаю|не понимаю|какая)\b",value,re.I):
                c.execute("INSERT OR REPLACE INTO profile_memory VALUES (?,?,?)",(subject,value,now()))
                return "Запомнил "+label+": "+value+"."
    keys={
        "как меня зовут":"name","какое у меня имя":"name","ты помнишь мое имя":"name",
        "какая у меня модель ноутбука":"laptop","какой у меня ноутбук":"laptop","модель моего ноутбука":"laptop",
        "какая у меня видеокарта":"gpu","какая видеокарта у меня":"gpu","какую видеокарту я имею":"gpu",
    }
    subject=keys.get(key)
    if subject:
        row=c.execute("SELECT value,created_at FROM profile_memory WHERE subject=?",(subject,)).fetchone()
        if row:return f"Ты сообщил: {row[0]}. Запись от {row[1][:10]}. Если данные изменились, сообщи новые."
        return "Пока ты не сообщал мне эти данные явно."
    return None

def memory_command(c,question,exclude=0):
    setup(c)
    key=normalize(question)
    profile=profile_reply(c,question)
    if profile is not None:return profile
    if key in {"что мы делали","что ты делал","покажи журнал","журнал действий","что ты сделал","история действий"}:
        rows=c.execute("SELECT created_at,activity,state,detail FROM activity_log ORDER BY id DESC LIMIT 10").fetchall()
        labels={"started":"Начато","done":"Завершено","failed":"Ошибка","cancelled":"Остановлено","recorded":"Записано"}
        return "Последние действия:\n"+"\n".join(f"{d[:10]} • {n} • {labels.get(s,s)} • {v}" for d,n,s,v in rows) if rows else "Журнал действий пока пуст."
    if key in {"покажи опыт ремонта","опыт ремонта","что мы ремонтировали","журнал ремонта","что помогло при ремонте"}:
        rows=c.execute("SELECT id,created_at,symptom,device,action,outcome FROM repair_cases ORDER BY id DESC LIMIT 6").fetchall()
        return "\n\n".join(format_case(row) for row in rows) if rows else "Опыт ремонта пока не записан. Нажми «Опыт ремонта» и сохрани результат."
    prefixes=("что я спрашивал про ","что я спрашивал о ","что я говорил про ","что я говорил о ","что я рассказывал про ","что я рассказывал о ","вспомни про ","вспомни о ","вспомни ")
    topic=next((key[len(p):] for p in prefixes if key.startswith(p)),"")
    previous=key in {"прошлый вопрос","предыдущий вопрос","что я спрашивал","что я спрашивал раньше","последний вопрос","что я спросил","покажи историю","история диалогов","что мы обсуждали","что я тебе говорил","что я говорил раньше"}
    if previous or topic:
        rows=recent_questions(c,exclude,topic=topic,limit=1 if key in {"прошлый вопрос","предыдущий вопрос","последний вопрос","что я спросил"} else 6)
        if not rows:return "Не нашёл такого разговора в памяти."
        return "Из истории диалогов (это архив, сведения могут быть устаревшими):\n\n"+"\n\n".join(
            f"{date[:10] or 'Дата не сохранена'}\nВы: {q}\nMyAI: {a[:1600]}" for _,q,a,date,_,_ in rows)
    # Natural feedback immediately after a repair question. Require an
    # actual described action and a recent recognizable symptom.
    feedback=re.match(r"^(не помогло|помогло)\s*:\s*(.+)$",question.strip(),re.I|re.S)
    if feedback:
        from repair_guide import category
        previous=recent_questions(c,exclude=exclude,limit=1)
        if previous and (category(previous[0][1]) or previous[0][5]=="repair"):
            status="failed" if feedback[1].lower().startswith("не") else "fixed"
            ident=add_repair(c,previous[0][1],"",feedback[2],status)
            return f"Результат ремонта №{ident} сохранён. Устройство не указано."
        return "Не удалось связать результат с предыдущей неисправностью. Используй «Опыт ремонта», чтобы указать подробности."
    # Explicit, unambiguous shorthand for recording a repair result in chat.
    match=re.match(r"^опыт\s*:\s*(.*?)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*$",question,re.I|re.S)
    if match:
        symptom,device,action,result=match.groups()
        status={"помогло":"fixed","не помогло":"failed","неизвестно":"unknown"}.get(normalize(result))
        if not status or not symptom.strip() or not action.strip():
            return "Формат: опыт: неисправность | устройство | действие | помогло/не помогло/неизвестно."
        ident=add_repair(c,symptom,device,action,status)
        return f"Опыт ремонта №{ident} сохранён. Я смогу вспомнить его при похожей неисправности."
    if question.lower().startswith("опыт:"):
        return "Формат: опыт: неисправность | устройство | действие | помогло/не помогло/неизвестно."
    return None
