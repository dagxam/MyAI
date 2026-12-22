"""Small, persistent teacher dialogue. Ask about genuine gaps, never invent
observations or silently turn arbitrary chat into confirmed training labels."""
import re
from reasoning import normalize,terms
from experience import now,recent_questions
from privacy import sensitive
from knowledge import best_confirmed,approve

def get(c,key):
    row=c.execute("SELECT value FROM profile_memory WHERE subject=?",(key,)).fetchone()
    return row[0] if row else None

def put(c,key,value):
    c.execute("INSERT OR REPLACE INTO profile_memory VALUES (?,?,?)",(key,value,now()))

def clear(c,key):
    c.execute("DELETE FROM profile_memory WHERE subject=?",(key,))

def ask(c,exclude=0):
    pending=get(c,"learning.pending_question")
    raw_premise=get(c,"learning.pending_premise")
    if pending and raw_premise:
        import json
        from mind import closure,opposite
        atom=tuple(json.loads(raw_premise)[0])
        proofs,valid,_=closure(c)
        if any(k in proofs and valid(proofs[k]) for k in (atom,opposite(atom))):
            clear(c,"learning.pending_premise");clear(c,"learning.pending_question");pending=None
    if pending:
        raw=get(c,"learning.pending_conflict")
        if raw:
            import json
            _,positive,negative=json.loads(raw)
            return "Какое утверждение верно?\n1. "+positive+"\n2. "+negative+"\nНапиши «Ответ: 1» или «Ответ: 2» и объяснение."
        if get(c,"learning.pending_premise"):return pending+"\nНапиши «Ответ: да» или «Ответ: нет»."
        return "У меня ещё есть вопрос: "+pending+"\nЕсли знаешь ответ, напиши «Ответ: …»."
    from reflection import ask_conflict
    conflict=ask_conflict(c)
    if conflict:return conflict
    # Missing information about the assistant is not guessed.
    if not get(c,"assistant_name"):
        return "Какое имя ты хочешь мне дать? Напиши «Твоё имя будет …»."
    if not get(c,"name"):
        return "Как тебя зовут? Напиши «Меня зовут …»."
    seen=set()
    for _,q,_,_,state,origin in recent_questions(c,exclude=exclude,limit=60):
        key=normalize(q)
        if state!="done" or origin not in ("unresolved","web_failed") or len(terms(q))<2 or key in seen or sensitive(q):continue
        seen.add(key)
        if len(q)>300 or best_confirmed(c,q):continue
        put(c,"learning.pending_question",q)
        return "Хочу разобраться в вопросе: "+q+"\nЕсли знаешь ответ, напиши «Ответ: …»."
    return "Какую тему мне стоит изучить следующей? Можешь добавить учебник в education или написать «Обучись …»."

def interact(c,q,exclude=0):
    key=normalize(q)
    if key in {"задай мне вопрос","задай вопрос","спроси меня","что хочешь узнать","чему тебя научить","что ты хочешь узнать","хочешь что нибудь узнать"}:
        return ask(c,exclude)
    if key in {"пропусти вопрос","отмени учебный вопрос","не хочу отвечать"} and get(c,"learning.pending_question"):
        clear(c,"learning.pending_question");clear(c,"learning.pending_conflict");clear(c,"learning.pending_premise");return "Хорошо, не буду настаивать."
    m=re.match(r"^\s*ответ\s*:\s*(.+)$",q,re.I|re.S)
    pending=get(c,"learning.pending_question")
    if m and pending:
        answer=m[1].strip()
        if sensitive(answer):return "Это может содержать личные данные; не буду сохранять такое как учебный пример."
        if len(answer)>4000:return "Ответ слишком длинный. Лучше добавь материал в education."
        from reflection import resolve,resolve_premise
        resolved=resolve(c,answer,pending) or resolve_premise(c,answer,pending)
        if resolved:return resolved
        approve(c,pending,answer)
        clear(c,"learning.pending_question")
        return "Спасибо, я сохранил твой ответ как учебный пример. Теперь могу тренировать на нём нейронное ядро."
    return None

def greeting(c):
    # A single initiative per installation; never repeat on every greeting.
    if get(c,"learning.introduced"):return ""
    put(c,"learning.introduced","yes")
    if not get(c,"assistant_name"):
        return " Какое имя ты хочешь мне дать? Напиши «Твоё имя будет …»."
    if not get(c,"name"):
        return " Как тебя зовут? Напиши «Меня зовут …»."
    return ""
