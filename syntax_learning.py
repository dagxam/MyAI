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

def generate(c, data, prompt, required=()):
    """Decode a new triple one word at a time, constrained by observed roles.

    Keep subject/verb agreement. Prefer objects licensed by the same verb
    (including past tense gender inflection). Never label the result as fact.
    """
    from collections import Counter
    from pathlib import Path
    from word_model import WordLanguage
    setup(c)
    rows=c.execute("SELECT DISTINCT subject,verb,object FROM syntax_examples ORDER BY rowid DESC LIMIT 300").fetchall()
    if not rows:return None
    def family(verb):
        return re.sub(r"л[аои]?$","л",verb)
    need=Counter(normalize(w) for w in required)
    known=set(c.execute("SELECT DISTINCT subject,verb,object FROM syntax_examples"))
    # Collect legal continuations, without building or ranking finished replies.
    transitions={}
    for s,v,old in rows:
        for _,other,obj in rows:
            if old==obj or s==obj or (s,v,obj) in known or family(v)!=family(other):continue
            if need and need-Counter(map(normalize,(s,v,obj))):continue
            for prefix,token in (((),s),((s,),v),((s,v),obj)):
                transitions.setdefault(prefix,set()).add(token)
    if not transitions:return None
    path=Path(data)/"words.npz" if data else None
    model=WordLanguage(path) if path and path.is_file() else None
    generated=()
    for _ in range(3):
        options=transitions[generated]
        logits=model.next_logits(prompt+" "+" ".join(generated)) if model and len(options)>1 else {}
        token=max(sorted(options),key=lambda w:logits.get(w,-100.))
        generated+=token,
    return " ".join(generated).capitalize()+"."

def handle(c,q,data=None,previous=""):
    bare=re.fullmatch(r"\s*(?:новое слово|учи слово|запомни слово)\s*[: ]\s*([а-яёa-z][а-яёa-z0-9-]{1,39})[.! ]*",q,re.I)
    if bare:
        from curiosity import get,put
        from privacy import sensitive
        if sensitive(q):return "Не сохраняю возможные личные данные.",False
        if get(c,"learning.pending_question"):
            return "Для отдельного определения напиши «Новое слово: "+bare[1]+" — значение».",False
        put(c,"learning.pending_question","Что такое "+bare[1]+"?")
        return "Что означает «"+bare[1]+"»? Напиши «Ответ: …» или дай пример.",False
    definition=re.fullmatch(r"\s*(?:новое слово|учи слово|запомни слово)\s*[: ]\s*([а-яёa-z][а-яёa-z0-9-]{1,39})\s*[—–:=]\s*(.{2,800})",q,re.I|re.S)
    if definition:
        from privacy import sensitive
        from knowledge import approve
        word,meaning=definition.groups()
        if sensitive(q):return "Не сохраняю учебный пример, похожий на личные данные или секрет.",False
        from curiosity import get,clear
        from understanding import analyze
        pending=get(c,"learning.pending_question")
        if pending and analyze(pending)==analyze("Что такое "+word):
            clear(c,"learning.pending_question")
        approve(c,"Что такое "+word+"?",word.capitalize()+" — "+meaning.strip().rstrip(".")+".")
        return "Изучил слово «"+word+"». Покажи ещё пример его употребления: «Учебное предложение: …».",True
    m=re.fullmatch(r"\s*(?:учебное предложение|научись предложению|запомни предложение)\s*:\s*(.+)",q,re.I|re.S)
    if m:
        from privacy import sensitive
        if sensitive(m[1]):return "Не буду сохранять учебное предложение с возможными личными данными.",False
        if not teach(c,m[1]):return "Пока учусь на простых предложениях из трёх слов: кто, что сделал и с каким предметом. Например, «Мама мыла раму».",False
        return "Сохранил учебную структуру и слова. Попробуй «Составь новое предложение».",True
    key=normalize(q)
    if re.fullmatch(r"(?:создай|составь|напиши|придумай|сделай|построй) (?:мне )?(?:новое )?приложение (?:из|или|с) (?:изученн\w*|выученн\w*|знаком\w*) слов\w*",key):
        return "Ты имеешь в виду составить предложение из изученных слов или создать компьютерное приложение? Уточни, пожалуйста.",False
    requested=re.fullmatch(r"(?:составь|придумай|построй|создай|напиши|сделай) (?:мне )?(?:новое )?предложение из слов ([а-я]+ [а-я]+ [а-я]+)",key)
    if requested:
        words=requested[1].split()
        found=generate(c,data,q,words)
        if found:return "Новое учебное предложение: "+found+" Это языковой пример, а не утверждение о реальном событии.",False
        return "Какие из этих слов называют действие и предмет? Покажи похожее учебное предложение с тем же глаголом и другим предметом.",False
    m=re.fullmatch(r"(?:составь|придумай|построй|создай|напиши|сделай) (?:мне )?(?:новое )?предложение(?: (?:со словом|из слов) ([а-я]+)| из (?:изученных|выученных|знакомых|своих|известных|изученного|выученного) (?:слов|слова)| из (?:тех|изученных) слов которые (?:ты )?знаешь)?",key)
    if not m:return None,False
    word=m[1].casefold() if m[1] else None
    chosen=generate(c,data,q,[word] if word else ())
    if not chosen:
        rows=c.execute("SELECT DISTINCT subject,verb,object FROM syntax_examples ORDER BY rowid DESC LIMIT 300").fetchall()
        compatible=[r for r in rows if not word or word in r]
        if compatible:
            from phrasing import choose
            examples=[sub.capitalize()+" "+verb+" "+obj+"." for sub,verb,obj in compatible[:12]]
            known=choose(c,q,examples,data=data,previous=previous)
            return "Пока могу повторить изученный пример: "+known+" Дай другой пример, и я попробую составить новый вариант.",False
        if word:
            return "Пока не умею употреблять слово «"+word+"» в предложении. Покажи, что оно означает и как используется: «Новое слово: "+word+" — значение» и «Учебное предложение: …».",False
        return "Мне пока не хватает совместимых примеров. Дай ещё одно учебное предложение с другим предметом, например «Учебное предложение: Папа мыл посуду».",False
    return "Новое учебное предложение: "+chosen+" Это языковой пример, а не утверждение о реальном событии.",False

def training_examples(c):
    setup(c)
    for s,v,o in c.execute("SELECT DISTINCT subject,verb,object FROM syntax_examples WHERE source='teacher' ORDER BY rowid DESC LIMIT 200"):
        sentence=s.capitalize()+" "+v+" "+o+"."
        yield "Учебное предложение из выученных слов: "+s+" "+v+" "+o,sentence
