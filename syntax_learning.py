"""Learn a tiny compositional Russian phrase pattern from local examples.

This beginner learner keeps an observed subject+verb pair intact to preserve
agreement and learns object slots from other examples. New combinations are
language exercises, never facts or instructions.
"""
import re
from reasoning import normalize
from datetime import datetime,timezone

WORD=r"[а-яё]{2,32}"
# Narrow, deliberately conservative first grammar; no inventing meaning.
VERB=re.compile(r".+(?:ла|ло|ли|л|ает|яет|ует|ит|ет|ают|яют|уют|ят|ют)$",re.I)
STOP={"что","если","когда","как","где","почему","нет","не","вот","это","там","он","она","они","мы","вы","я","ты"}
def parse(text):
    m=re.fullmatch(rf"\s*({WORD})\s+({WORD})\s+({WORD})[.!?]?\s*",text,re.I)
    if not m:return None
    s,v,o=(x.casefold() for x in m.groups())
    if not VERB.fullmatch(v) or s in STOP or o in STOP or s==o:return None
    return s,v,o

def setup(c):
    c.execute("""CREATE TABLE IF NOT EXISTS syntax_examples (
        subject TEXT,verb TEXT,object TEXT,source TEXT,
        PRIMARY KEY(subject,verb,object,source))""")

def teach(c,text,source="teacher"):
    parsed=parse(text)
    if not parsed:return False
    setup(c)
    c.execute("INSERT OR IGNORE INTO syntax_examples VALUES (?,?,?,?)",(*parsed,source))
    return True

def sync(c,documents,pairs):
    setup(c)
    c.execute("DELETE FROM syntax_examples WHERE source='corpus'")
    from presence import learn as learn_presence
    learn_presence(c,documents)
    count=0
    for body in (*documents,*(a for _,a in pairs)):
        for sentence in re.split(r"(?<=[.!?])\s+|\n+",body):
            if teach(c,sentence,"corpus"):count+=1
            if count>=2000:return count
    return count

def sample(c,word=None):
    setup(c)
    rows=c.execute("SELECT DISTINCT subject,verb,object FROM syntax_examples ORDER BY rowid DESC LIMIT 300").fetchall()
    known=set(rows)
    new=[]
    for subject,verb,obj in rows:
        for _,other_verb,other_obj in rows:
            if other_obj==obj or (subject,verb,other_obj) in known:continue
            if word and word not in (subject,verb,other_obj):continue
            # This is only language practice; object swapping does not prove a
            # real-world event. Prefer objects seen with the same verb.
            sentence=subject.capitalize()+" "+verb+" "+other_obj+"."
            new.append((sentence,other_verb==verb))
            if len(new)>=100:break
        if len(new)>=100:break
    # Swapping positions need not change meaning, and does not teach a new
    # object slot or the case that a changed role would require.
    return list(dict.fromkeys(new))

def handle(c,q,data=None,previous=""):
    m=re.fullmatch(r"\s*(?:учебное предложение|научись предложению|запомни предложение)\s*:\s*(.+)",q,re.I|re.S)
    if m:
        from privacy import sensitive
        if sensitive(m[1]):return "Не буду сохранять учебное предложение с возможными личными данными.",False
        if not teach(c,m[1]):return "Пока учусь на простых предложениях из трёх слов: кто, что сделал и с каким предметом. Например, «Мама мыла раму».",False
        return "Сохранил учебную структуру и слова. Попробуй «Составь новое предложение».",True
    m=re.fullmatch(r"\s*(?:составь|придумай|построй)\s+(?:новое\s+)?предложение(?:\s+(?:со словом|из слов)\s+([а-яё]+))?\s*[.!?]?",q,re.I)
    if not m:return None,False
    word=m[1].casefold() if m[1] else None
    candidates=sample(c,word)
    if not candidates:return "Мне пока не хватает совместимых примеров. Дай ещё одно учебное предложение с другим предметом, например «Учебное предложение: Папа мыл посуду».",False
    # Prefer structurally grounded compositions; model chooses expression among
    # comparable candidates using its actual learned vocabulary and weights.
    best=[text for text,same in candidates if same] or [text for text,_ in candidates]
    from phrasing import choose
    chosen=choose(c,q,best[:12],data=data,previous=previous)
    return "Новое учебное предложение: "+chosen+" Это языковой пример, а не утверждение о реальном событии.",False

def training_examples(c):
    setup(c)
    for s,v,o in c.execute("SELECT DISTINCT subject,verb,object FROM syntax_examples WHERE source='teacher' LIMIT 200"):
        sentence=s.capitalize()+" "+v+" "+o+"."
        yield "Учебное предложение из выученных слов: "+s+" "+v+" "+o,sentence
