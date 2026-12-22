"""User-requested episodic notes; an archived answer is not a verified fact."""
import re
from reasoning import normalize,terms,overlap
from experience import now,recent_questions

def setup(c):
    c.execute("""CREATE TABLE IF NOT EXISTS remembered_notes(
        id INTEGER PRIMARY KEY, created_at TEXT, question TEXT, answer TEXT,
        origin TEXT, explicit INTEGER)""")

def recall(c,query):
    setup(c)
    rows=c.execute("SELECT created_at,question,answer,origin FROM remembered_notes ORDER BY id DESC LIMIT 100").fetchall()
    if not rows:return "У меня пока нет отдельно сохранённых памятных записей."
    if query:
        rows=[r for r in rows if overlap(query,r[1]+" "+r[2])>=.55]
        if not rows:return None
    return "Вот что ты просил сохранить:\n"+"\n\n".join(f"• {d[:10]}: {q}\n{a[:900]}\n"+("Сведения могут требовать проверки." if origin not in ("user","desktop") else "Сообщено или сохранено по твоей просьбе.") for d,q,a,origin in rows[:6])

def handle(c,q,exclude,data=None,previous=""):
    from phrasing import choose
    from privacy import sensitive
    key=normalize(q)
    if key in {"покажи памятные записи","что я просил запомнить","что ты запомнил из разговора","напомни что я просил запомнить"}:
        return recall(c,None),False
    m=re.fullmatch(r"напомни (?:что я просил запомнить про|сохраненное про|памятную запись про) (.+)",key)
    if m:return recall(c,m[1]) or "Не нашёл сохранённой записи по этой теме.",False
    if key in {"запомни это действие","запомни последнее действие","запомни как ты это сделал"}:
        from desktop_control import confirm_last
        label=confirm_last(c)
        if label:
            return choose(c,q,("Запомнил это действие: "+label+".","Сохранил способ открыть "+label+".","Этот полезный опыт теперь есть в моей памяти: "+label+"."),("В следующий раз проверю сохранённый путь.","Смогу вернуться к нему позже.",""),data,previous),True
        return "Не нашёл недавно выполненного действия. Сначала скажи, какое нужно сделать или запомнить.",False
    explicit=re.fullmatch(r"\s*запомни\s*:\s*(.+)",q,re.I|re.S)
    if explicit:
        detail=explicit[1].strip()
        if sensitive(detail):return "Не буду сохранять возможные секретные данные.",False
        setup(c)
        c.execute("INSERT INTO remembered_notes(created_at,question,answer,origin,explicit) VALUES (?,?,?,?,1)",(now(),"Сообщено пользователем",detail,"user"))
        return choose(c,q,("Запомнил: "+detail,"Сохранил твою запись: "+detail,"Буду помнить: "+detail),("Могу вернуться к ней позже.","","В памяти сохранилось."),data,previous),True
    if key in {"запомни это","запомни вот это","запомни наш разговор","сохрани это в памяти","не забудь это"}:
        rows=recent_questions(c,exclude=exclude,limit=5)
        for _,old,answer,date,state,origin in rows:
            if state not in ("done","legacy") or not old or not answer or normalize(old) in {"запомни это","запомни вот это"}:continue
            if sensitive(old) or sensitive(answer):return "В предыдущем сообщении могут быть личные данные; не буду добавлять его в отдельную учебную запись.",False
            setup(c)
            c.execute("INSERT INTO remembered_notes(created_at,question,answer,origin,explicit) VALUES (?,?,?,?,0)",(now(),old,answer,origin))
            return choose(c,q,("Запомнил предыдущий разговор.","Сохранил этот эпизод нашей переписки.","Эта запись теперь в отдельной памяти."),("Сможешь спросить, что ты просил запомнить.","Если понадобится, вернусь к нему.",""),data,previous),False
        return "Что именно нужно запомнить? Напиши текст после «Запомни:».",False
    return None,False

def training_examples(c):
    setup(c)
    from privacy import sensitive
    for q,a in c.execute("SELECT question,answer FROM remembered_notes WHERE explicit=1 ORDER BY id DESC LIMIT 100"):
        if sensitive(a):continue
        yield "Что пользователь попросил сохранить в памяти? "+a,"Пользователь сообщил: "+a+". Это его памятная запись."
