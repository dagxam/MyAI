"""Bounded evidence checking and teacher-guided conflict resolution.

The language model is not a judge of truth. Deterministic calculations and
explicit graph proofs are checked first; unresolved claims stay disputed.
"""
import json
import re
from reasoning import normalize,terms

def setup(c):
    c.execute("""CREATE TABLE IF NOT EXISTS resolved_claims (
        subject TEXT, relation TEXT, object TEXT, positive INTEGER,
        explanation TEXT NOT NULL, PRIMARY KEY(subject,relation,object)
    )""")

def decisions(c):
    setup(c)
    return {(a,r,b):(p,t) for a,r,b,p,t in c.execute("SELECT subject,relation,object,positive,explanation FROM resolved_claims")}

def pending_conflict(c,question=None):
    """Pick a genuine direct conflict; prefer the current topic if supplied."""
    from mind import opposite,parse,node
    chosen=decisions(c)
    rows=c.execute("""SELECT subject,relation,object,positive,text,source FROM mind_claims
        WHERE relation NOT LIKE 'order_%' ORDER BY rowid DESC LIMIT 1800""").fetchall()
    versions={}
    for a,r,b,p,text,source in rows:
        versions.setdefault((a,r,b,p),(text,source))
    question_key=normalize(question or "")
    exact=None
    for prefix in ("верно ли что ", "правда ли что ", "следует ли что ", "верно ли ", "правда ли ", "следует ли "):
        if question_key.startswith(prefix):
            exact=parse(question_key[len(prefix):],plain=True)
            break
    if exact is None and question:
        exact=parse(question.strip().rstrip("?!."),plain=False)
    type_target=node(question_key[len("является ли "):]) if question_key.startswith("является ли ") else ""
    scopes=(("location",r"(?:где находится|где расположен[ао]?) (.+)"),
            ("type",r"(?:к какому типу относится|что такое|к чему относится|чем является) (.+)"),
            ("part",r"(?:в состав чего входит|частью чего является) (.+)"))
    scope=next(((node(m[1]),rel) for rel,pat in scopes if (m:=re.fullmatch(pat,question_key))),None)
    candidates=[]
    for key,(text,source) in versions.items():
        if not key[3] or key[:3] in chosen or opposite(key) not in versions:
            continue
        negative,negative_source=versions[opposite(key)]
        if question and not ((exact and exact[0][:3]==key[:3]) or
                (type_target and key[1]=="type" and type_target==key[0]+" "+key[2]) or
                (scope and key[:2]==scope)):
            continue
        candidates.append((key,text,source,negative,negative_source))
    return candidates[0] if candidates else None

def ask_conflict(c,question=None):
    from curiosity import get,put,clear
    from privacy import sensitive
    pending=get(c,"learning.pending_question")
    if pending:return None  # Do not silently replace another unanswered lesson.
    conflict=pending_conflict(c,question)
    if not conflict:return None
    key,positive,ps,negative,ns=conflict
    if sensitive(positive) or sensitive(negative):return None
    # Paths may contain confidential names. Show them locally but never send.
    q="Верно ли, что "+positive+"?"
    clear(c,"learning.pending_premise")
    put(c,"learning.pending_question",q)
    put(c,"learning.pending_conflict",json.dumps([list(key),positive,negative],ensure_ascii=False))
    return (f"Я нашёл две противоречащие версии:\n1. {positive} [{ps}]\n2. {negative} [{ns}]\n"
            "Не могу самостоятельно установить, какая верна. Напиши «Ответ: 1» или «Ответ: 2» (можно добавить объяснение).")

def resolve(c,answer,pending):
    from curiosity import get,clear
    from knowledge import approve
    raw=get(c,"learning.pending_conflict")
    if not raw:return None
    key,positive,negative=json.loads(raw)
    match=re.match(r"^(1|2|да|нет)(?:\b|$)[\s:,.—-]*(.*)$",answer.strip(),re.I|re.S)
    if not match:
        # Accept the actual selected statement, not an arbitrary yes/no to
        # another question. Keep the question pending otherwise.
        if normalize(answer)==normalize(positive):choice=1
        elif normalize(answer)==normalize(negative):choice=0
        else:return "Уточни, пожалуйста: «Ответ: 1» или «Ответ: 2», затем при желании объяснение."
        explanation=answer
    else:
        choice=int(match[1].casefold() in ("1","да"))
        explanation=match[2].strip()
    selected=positive if choice else negative
    setup(c)
    c.execute("INSERT OR REPLACE INTO resolved_claims VALUES (?,?,?,?,?)",(*key[:3],choice,explanation))
    # Keep both historical statements; only the chosen premise becomes active.
    from mind import save_claim
    save_claim(c,((*key[:3],choice),selected),"Уточнение пользователя","user")
    approve(c,pending,selected+(". Объяснение: "+explanation if explanation else ""))
    clear(c,"learning.pending_conflict")
    clear(c,"learning.pending_question")
    return "Спасибо, я сохранил твой выбор как учебный пример: "+selected+". Пересчитаю связанные выводы."

def revoke_confirmation(c,atom):
    """Revoke just the teacher's signed answer, not the underlying documents or chat."""
    from mind import parse
    deleted=0
    for question,answer in c.execute("SELECT question,answer FROM approved_knowledge WHERE question LIKE 'верно ли что %'").fetchall():
        target=parse(question.removeprefix("верно ли что "),plain=True)
        text=answer.split(". Объяснение:",1)[0].strip()
        selected=parse(text,plain=True)
        denied=text.startswith("Пользователь не подтвердил: ")
        if denied:
            given=parse(text[len("Пользователь не подтвердил: "):],plain=True)
            selected=((*given[0][:3],1-given[0][3]),text) if given else None
        if target and target[0][:3]==atom[:3] and selected and selected[0]==atom:
            deleted+=c.execute("DELETE FROM approved_knowledge WHERE question=?",(question,)).rowcount
            c.execute("DELETE FROM mind_claims WHERE kind='confirmed' AND source=?",("Подтверждённое знание: "+question,))
    return deleted

def resolve_premise(c,answer,pending):
    from curiosity import clear,get
    raw=get(c,"learning.pending_premise")
    if not raw:return None
    match=re.match(r"^(да|нет)(?:\b|$)[\s:,.—-]*(.*)$",answer.strip(),re.I|re.S)
    if not match:return "Уточни, пожалуйста, верно ли условие: «Ответ: да» или «Ответ: нет»."
    key,premise=json.loads(raw)
    from mind import opposite,save_claim
    from knowledge import approve
    key=tuple(key)
    correct=match[1].casefold()=="да"
    selected=key if correct else opposite(key)
    text=premise if correct else "Пользователь не подтвердил: "+premise
    save_claim(c,(selected,text),"Уточнение пользователя","user")
    approve(c,pending,text+(". Объяснение: "+match[2] if match[2] else ""))
    clear(c,"learning.pending_premise")
    clear(c,"learning.pending_question")
    return "Спасибо, я сохранил уточнение как учебный пример: "+text+". Пересчитаю связанный вывод."

def ask_gap(c,question):
    from curiosity import get,put
    from privacy import sensitive
    from understanding import analyze
    intent=analyze(question)
    meaningful=terms(question)
    if sensitive(question) or len(question)>300 or not meaningful or (len(meaningful)<2 and intent.intent not in {"definition","location","person","purpose","cause"}):
        return ""
    old=get(c,"learning.pending_question")
    if old and normalize(old)!=normalize(question) and not (
            get(c,"learning.pending_conflict") or get(c,"learning.pending_premise")):
        # Earlier unresolved turns remain in history for curiosity.ask. Explicit
        # premise/conflict requests may only be changed by resolving/skipping them.
        old=None
    if old:
        # Keep previous evidence requests instead of teaching the wrong answer.
        if normalize(old)==normalize(question):
            return "\n\nЭтот вопрос ещё открыт. Если знаешь ответ, напиши «Ответ: …»."
        return "\n\nСейчас «Ответ» относится к вопросу «"+old+"». Можно написать «Пропусти вопрос»."
    from mind import parse,closure,missing_atoms,render,opposite
    goal_text=re.sub(r"^(?:верно ли|правда ли|следует ли)\s*,?\s*(?:что\s+)?","",question.strip().rstrip("?"),flags=re.I)
    goal=parse(goal_text,plain=True)
    if goal:
        proofs,valid,_=closure(c)
        missing=missing_atoms(c,goal[0],proofs,valid)
        if missing:
            atom=missing[0]
            # Do not silently override an existing known conflict.
            if atom not in proofs and opposite(atom) not in proofs:
                premise=render(atom)
                if not sensitive(premise):
                    put(c,"learning.pending_question","Верно ли, что "+premise+"?")
                    put(c,"learning.pending_goal",question)
                    put(c,"learning.pending_premise",json.dumps([list(atom),premise],ensure_ascii=False))
                    return "\n\nУточни одно звено: верно ли, что "+premise+"? Напиши «Ответ: да» или «Ответ: нет», при желании объясни."
    put(c,"learning.pending_question",question)
    if intent.intent=="definition" and intent.subject:
        topic=" ".join(intent.subject)
        return "\nНапиши «"+topic.capitalize()+" — …» или «Ответ: …»."
    return "\nДля обучения напиши «Ответ: …» с объяснением."

NUM=r"[+-]?\d{1,15}(?:[.,]\d{1,8})?"
EXPR=rf"{NUM}\s*(?:[+*/×÷−-]|плюс|минус|умножить на|разделить на)\s*{NUM}"
def arithmetic(question):
    """Parse only bounded numeric expressions, using exact fractions."""
    from calculation import value,fmt
    s=question.strip().lower().rstrip("?! .")
    s=re.sub(r"^(?:сколько будет|сколько|посчитай|вычисли|чему равно)\s+","",s)
    m=re.fullmatch(rf"({NUM})\s*([+*/×÷−-]|плюс|минус|умножить на|разделить на)\s*({NUM})",s)
    if not m:return None
    a,b=value(m[1]),value(m[3])
    op={"+":"+","плюс":"+","-":"-","−":"-","минус":"-","*":"*","×":"*","умножить на":"*","/":"/","÷":"/","разделить на":"/"}[m[2]]
    if op=="/" and not b:return (a,op,b,None)
    res={"+":lambda:a+b,"-":lambda:a-b,"*":lambda:a*b,"/":lambda:a/b}[op]()
    return a,op,b,res

EQUATION=re.compile(rf"(?<![\d+*/×÷−-])({EXPR})\s*(?:=|равно)\s*({NUM})(?![\d+*/×÷−-]|[.,]\d)",re.I)


def clean_arithmetic(body):
    """Exclude demonstrably false equalities from language training, keeping evidence intact."""
    from calculation import value
    def checked(m):
        parsed=arithmetic(m[1])
        return m[0] if parsed and parsed[3]==value(m[2]) else " "
    return EQUATION.sub(checked,body)


def verify_arithmetic(c,question):
    from calculation import value,fmt
    direct=EQUATION.fullmatch(question.strip().rstrip(".?! "))
    parsed=arithmetic(direct[1] if direct else question)
    if parsed is None:return None
    a,op,b,res=parsed
    if res is None:return "Не удалось вычислить: деление на ноль не определено."
    expression=f"{fmt(a)} {op} {fmt(b)}"
    versions=[(value(direct[2]),"сообщение")] if direct else []
    from study import setup as study_setup
    study_setup(c)
    for source,body in c.execute("""SELECT path,substr(body,1,60000) FROM documents
        UNION ALL SELECT url,substr(body,1,60000) FROM study_materials WHERE kind IN ('official','article') LIMIT 100"""):
        for m in EQUATION.finditer(body):
            candidate=arithmetic(m[1])
            if candidate and candidate[:3]==(a,op,b):
                claimed=value(m[2])
                # Repetition of the correct answer must not hide a later conflict.
                if claimed!=res and (claimed,source) not in versions:
                    versions.append((claimed,source))
                if len(versions)>=8:break
        if len(versions)>=8:break
    result=f"Результат: {fmt(res)}.\nРасчёт: {expression} = {fmt(res)}."
    wrong=[(v,s) for v,s in versions if v!=res]
    if wrong:
        result+="\nНашёл противоречие с расчётом: "+", ".join(f"{fmt(v)} [{s}]" for v,s in wrong)+". Эти версии неверны для данного выражения."
    return result
