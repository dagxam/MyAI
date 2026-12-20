"""Persistent, bounded dialogue context. No model or network dependency.

Each turn keeps its original history row and a separate resolved question.
Only the explicitly mentioned subject of an already public search can be
reused in another web query. Prior answers and private history stay local.
"""
import re
from dataclasses import dataclass
from reasoning import normalize
from understanding import analyze,context_question

PREFIX={
    "definition":"Что такое ", "location":"Где находится ",
    "purpose":"Для чего нужен ", "price":"Сколько стоит ",
    "procedure":"Как работает ", "types":"Какие виды существуют у ",
    "purchase":"Где купить ", "advantages":"Какие преимущества у ",
    "disadvantages":"Какие недостатки у ", "install":"Как установить ",
}
SHORT=(
    (r"(?:сколько стоит|какая цена|какова стоимость|цена)", "price"),
    (r"(?:где находится|где расположен[ао]?|где он находится)", "location"),
    (r"(?:для чего|для чего нужен|зачем|зачем нужен|для чего он нужен)", "purpose"),
    (r"(?:как работает|как он работает|как это работает|как она работает)", "procedure"),
    (r"(?:какие виды|какие бывают виды|виды|какие есть виды)", "types"),
    (r"(?:где купить|где его купить|где это купить)", "purchase"),
    (r"(?:какие плюсы|какие преимущества|преимущества|плюсы)", "advantages"),
    (r"(?:какие минусы|какие недостатки|недостатки|минусы)", "disadvantages"),
    (r"(?:как установить|как его установить|как это установить)", "install"),
)
REPEAT={"повтори","повтори ответ","повтори последнее сообщение","повтори предыдущий ответ","что ты сказал","что ты только что сказал","что ты ответил"}
DETAIL={"подробнее","а подробнее","расскажи подробнее","объясни подробнее","объясни простыми словами","а простыми словами","что это значит","а дальше","что дальше"}
REASON={"почему","а почему","почему ты так решил","обоснуй ответ","почему ты так ответил"}
RESET={"новая тема","сменим тему","давай сменим тему","забудь контекст","начнем новый разговор","начать новый разговор"}
NEUTRAL={"привет","приветик","здравствуй","здравствуйте","добрый день","доброе утро","добрый вечер","спасибо","спасибо большое","большое спасибо","благодарю","понятно","ок","окей","хорошо","отлично","молодец","супер"}
NO_SUBJECT={"он","она","оно","они","это","его","ее","их","ты","я","мы","вы","мой","моя","мои","твой","твоя","наш","нашему","у","не","без","или","и","что","как","где","когда","почему","сколько"}
AMBIGUOUS={"и","или","сравни","сравнение","между","оба","обе"}

@dataclass(frozen=True)
class Plan:
    kind:str
    effective:str=""
    topic:str=""
    intent:str=""
    parent:int=0
    root:int=0
    public:bool=False
    direct:str=""

def setup(c):
    c.execute("""CREATE TABLE IF NOT EXISTS dialogue_context(
        history_id INTEGER PRIMARY KEY,
        parent_id INTEGER NOT NULL DEFAULT 0,
        root_id INTEGER NOT NULL DEFAULT 0,
        effective_question TEXT NOT NULL DEFAULT '',
        topic TEXT NOT NULL DEFAULT '',
        intent TEXT NOT NULL DEFAULT '',
        kind TEXT NOT NULL,
        public_topic INTEGER NOT NULL DEFAULT 0
    )""")
    c.execute("CREATE INDEX IF NOT EXISTS dialogue_context_root ON dialogue_context(root_id)")

def subject_of(question):
    """Extract a short subject only when the request makes its role clear."""
    from privacy import sensitive
    if not question or len(question)>350 or sensitive(question):return ("","")
    raw=normalize(question)
    if raw.startswith("а "):raw=raw[2:]
    a=analyze(raw)
    words=a.subject
    # More specific shortened forms which analyze() treats as procedures.
    for pattern,intent in (
        (r"^как работает (.+)$","procedure"),(r"^как установить (.+)$","install"),
        (r"^где купить (.+)$","purchase"),(r"^какие виды существуют у (.+)$","types"),
        (r"^какие преимущества у (.+)$","advantages"),(r"^какие недостатки у (.+)$","disadvantages")
    ):
        m=re.fullmatch(pattern,raw)
        if m:
            words=tuple(m[1].split())
            a=type(a)(intent,words,())
            break
    if a.intent not in PREFIX:return ("","")
    if not 1<=len(words)<=6 or set(words)&NO_SUBJECT or set(words)&AMBIGUOUS:return ("","")
    if a.intent=="procedure" and not raw.startswith("как работает "):return ("","")
    # Keep a question about a symptom/act as a question, not as the name of an object.
    if any(w in {"находится","расположен","расположена","стоит","работает","растут","делает","используется","нужен","нужна"} for w in words):return ("","")
    return " ".join(words),a.intent

def last_focus(c,exclude):
    """Return one recent active topic; never skip over a different substantive turn."""
    setup(c)
    rows=c.execute("""SELECT h.rowid,h.question,h.answer,coalesce(m.state,'legacy'),coalesce(m.origin,''),
        d.parent_id,d.root_id,d.effective_question,d.topic,d.intent,d.kind,d.public_topic
        FROM history h LEFT JOIN dialogue_meta m ON m.history_id=h.rowid
        LEFT JOIN dialogue_context d ON d.history_id=h.rowid
        WHERE h.rowid<>? ORDER BY h.rowid DESC LIMIT 20""",(exclude,))
    for ident,q,a,state,origin,parent,root,effective,topic,intent,kind,public in rows:
        if state not in {"done","legacy"}:continue
        if kind=="neutral" or (kind is None and normalize(q) in NEUTRAL):continue
        if kind=="reset":return None
        if kind is not None:
            return (ident,effective,topic,intent,root or ident,bool(public),a,origin) if effective or topic else None
        # Older installations have no context rows. Only infer explicit,
        # non-sensitive local subjects; don't infer past network permission.
        if origin in {"conversation","memory","project","transfer","error"}:return None
        t,i=subject_of(q)
        return (ident,q,t,i,ident,False,a,origin)
    return None

def previous_answer(c,exclude):
    from experience import recent_questions
    for ident,q,a,date,state,origin in recent_questions(c,exclude,limit=15):
        if state not in {"done","legacy"}:continue
        row=c.execute("SELECT kind, effective_question FROM dialogue_context WHERE history_id=?",(ident,)).fetchone()
        if row and row[0]=="reset":return None
        if row and row[0] in {"repeat","item","neutral"}:continue
        if row is None and normalize(q) in NEUTRAL:continue
        return ident,(row[1] if row and row[1] else q),a
    return None

def numbered(answer,index):
    # Only extract a real numbered item from the previous answer. Do not
    # generate a new item or interpret its content as an instruction.
    rows=list(re.finditer(r"(?m)^\s*(\d{1,2})[.)]\s+(.+)$",answer))
    if not rows:return None
    for n,m in enumerate(rows):
        if int(m[1])==index:
            end=rows[n+1].start() if n+1<len(rows) else len(answer)
            body=answer[m.start():end].strip()
            # Preserve the fact that this is a quotation, not newly checked.
            return body[:1800]
    return None

def plan(c,ident,question,explicit_query=None):
    setup(c)
    raw=normalize(question)
    key=raw[2:] if raw.startswith("а ") else raw
    if raw in RESET:
        return Plan("reset",direct="Хорошо, начнём новую тему. Старые разговоры и изученные знания сохранены.")
    if raw in NEUTRAL:return Plan("neutral")
    focus=last_focus(c,ident)
    if explicit_query is not None:
        t,i=subject_of(explicit_query)
        return Plan("new",explicit_query,t,i,root=ident)
    if raw in REPEAT:
        prior=previous_answer(c,ident)
        if prior:
            # Repeat the actual text without labeling it as newly verified.
            anchor=focus or (prior[0],prior[1],"","",prior[0],False,prior[2],"")
            return Plan("repeat",prior[1],anchor[2],anchor[3],prior[0],anchor[4],anchor[5],"Мой предыдущий ответ:\n"+prior[2])
        return Plan("clarify",direct="Пока нет предыдущего ответа, который можно повторить.")
    item=re.fullmatch(r"(?:повтори|покажи|объясни)?\s*(?:пункт\s*)?(первый|второй|третий|четвертый|пятый|[1-9]\d?)(?:\s*пункт)?",key)
    if item and ("пункт" in key or key.startswith(("повтори ","покажи ","объясни "))):
        prior=previous_answer(c,ident)
        if prior:
            index={"первый":1,"второй":2,"третий":3,"четвертый":4,"пятый":5}.get(item[1],item[1])
            text=numbered(prior[2],int(index))
            if text:
                anchor=focus or (prior[0],prior[1],"","",prior[0],False,prior[2],"")
                return Plan("item",prior[1],anchor[2],anchor[3],prior[0],anchor[4],anchor[5],"В предыдущем ответе этот пункт был таким:\n"+text)
        return Plan("clarify",direct="Не нашёл такого нумерованного пункта в предыдущем ответе. Укажи, что именно нужно пояснить.")
    if raw in REASON:
        return Plan("reason",focus[1] if focus else "",focus[2] if focus else "",focus[3] if focus else "",focus[0] if focus else 0,focus[4] if focus else 0,focus[5] if focus else False)
    if raw in DETAIL:
        if focus and focus[1]:
            return Plan("detail",focus[1],focus[2],focus[3],focus[0],focus[4],focus[5])
        return Plan("clarify",direct="Какую тему нужно объяснить подробнее? Назови её, пожалуйста.")
    # An explicit new subject is never silently merged with old history.
    t,i=subject_of(question)
    if t:
        effective=re.sub(r"^[Аа]\s+","",question.strip()) if raw.startswith("а ") else question
        return Plan("new",effective,t,i,root=ident)
    kind=None
    for regex,intent in SHORT:
        if re.fullmatch(regex,key):
            kind=intent;break
    reference=bool(re.match(r"^(?:как|где|когда|почему|зачем|сколько|для чего|что)\b",key) and re.search(r"\b(?:он|она|оно|они|его|ее|их|этого|этой|это)\b",key))
    if kind or reference:
        if not focus or not focus[2]:
            return Plan("clarify",direct="О каком именно предмете речь? Назови его, чтобы я не перепутал тему.")
        parent,effective,topic,intent,root,public,_,_=focus
        if kind:
            rewritten=PREFIX[kind]+topic
        else:
            rewritten=context_question(key,PREFIX.get(intent,"Что такое ")+topic)
            if not rewritten:
                return Plan("clarify",direct="Уточни, какой вопрос о предыдущей теме тебя интересует.",parent=parent,root=root)
        from understanding import analyze
        return Plan("followup",rewritten,topic,kind or analyze(rewritten).intent,parent,root,public)
    if key in {"он","она","оно","они","это","его","ее","их","сколько","какой","какая","какие","а","второй","первый"}:
        return Plan("clarify",direct="Уточни, какой предмет или пункт ты имеешь в виду.")
    # "А HDD?" after a definition/price/purpose is a new entity with the
    # previous question type, never a request about the previous entity.
    if raw.startswith("а ") and question.rstrip().endswith("?") and focus and focus[3] in {"definition","price","purpose","location"}:
        words=key.split()
        if 1<=len(words)<=4 and not set(words)&(NO_SUBJECT|AMBIGUOUS|{"правда","да","нет","почему","зачем","можно","будет","дальше","подробнее","сам","тебя","меня"}):
            return Plan("switch",PREFIX[focus[3]]+key,key,focus[3],focus[0],ident,False)
    return Plan("new",question,"","",root=ident)

def remember(c,ident,p,origin,public_search=False):
    setup(c)
    if p.kind=="neutral" or origin=="conversation":
        kind="neutral"
    elif p.kind in {"repeat","item","detail","followup","switch","reason","reset","clarify"}:
        kind=p.kind
    elif origin in {"memory","transfer","project","study"} and not p.topic:
        kind="reset"
    else:
        kind=p.kind
    from privacy import sensitive
    if sensitive(p.effective) or sensitive(p.topic):
        kind="reset"
    c.execute("INSERT OR REPLACE INTO dialogue_context VALUES (?,?,?,?,?,?,?,?)",
        (ident,p.parent,p.root or ident,p.effective if kind!="reset" else "",p.topic if kind!="reset" else "",p.intent if kind!="reset" else "",kind,int(bool(p.topic and (p.public or public_search) and kind not in {"reset","clarify"}))))

def effective_latest(c,question):
    """A correction or approval of a contextual question belongs to its subject."""
    setup(c)
    row=c.execute("""SELECT h.question,d.effective_question,d.kind FROM history h
        JOIN dialogue_context d ON d.history_id=h.rowid
        JOIN dialogue_meta m ON m.history_id=h.rowid WHERE m.state='done'
        ORDER BY h.rowid DESC LIMIT 1""").fetchone()
    if row and normalize(row[0])==normalize(question) and row[1] and row[2] in {"followup","switch","detail","new"}:
        return row[1]
    return question

def erase(c,ident=None):
    """Remove context derived from a deleted turn, including descendants."""
    setup(c)
    if ident is None:
        c.execute("DELETE FROM dialogue_context");return
    rows=c.execute("""WITH RECURSIVE affected(id) AS (
        SELECT ? UNION SELECT d.history_id FROM dialogue_context d JOIN affected a
        ON d.parent_id=a.id WHERE d.history_id<>a.id
        ) SELECT history_id,effective_question FROM dialogue_context
        WHERE history_id IN (SELECT id FROM affected) OR root_id=?""",(ident,ident)).fetchall()
    for history_id,effective in rows:
        c.execute("DELETE FROM mind_reviews WHERE history_id=?",(history_id,))
        if effective:c.execute("DELETE FROM online_cache WHERE question=?",(normalize(effective),))
        c.execute("UPDATE dialogue_context SET parent_id=0,root_id=0,effective_question='',topic='',intent='',kind='reset',public_topic=0 WHERE history_id=?",(history_id,))
    c.execute("DELETE FROM dialogue_context WHERE history_id=?",(ident,))
