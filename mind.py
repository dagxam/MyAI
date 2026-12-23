"""Local symbolic learning, bounded inference and revision of unanswered tasks.

All conclusions retain their premises and provenance. No external model, code
execution, unrestricted tool calls or automatic promotion of conjectures.
"""
import re
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import PureWindowsPath
from reasoning import normalize

LIMIT=1800
MAX_DERIVED=2500
MAX_DEPTH=4
RELATIONS={"type":"является","location":"находится в","part":"входит в состав",
           "order_age":"старше","order_size":"больше","order_height":"выше"}
TRANSITIVE={"type","location","part"}

def setup(c):
    c.execute("""CREATE TABLE IF NOT EXISTS mind_claims(
      subject TEXT, relation TEXT, object TEXT, positive INTEGER,
      text TEXT, source TEXT, kind TEXT,
      PRIMARY KEY(subject,relation,object,positive,source))""")
    c.execute("""CREATE TABLE IF NOT EXISTS mind_rules(
      premise TEXT, conclusion TEXT, text TEXT, source TEXT,
      PRIMARY KEY(premise,conclusion,source))""")
    c.execute("""CREATE TABLE IF NOT EXISTS mind_reviews(
      history_id INTEGER PRIMARY KEY, question TEXT, state TEXT,
      result TEXT, checked_at TEXT)""")

def stamp():return datetime.now(timezone.utc).isoformat(timespec="seconds")

# Small, conservative Russian inflection normalizer. Latin names and digits
# remain unchanged; no fuzzy similarity is used for logical comparisons.
def node(text):
    words=[]
    for w in normalize(text).split():
        if re.fullmatch(r"[а-я]+",w) and len(w)>=4:
            for ending in ("иями","ами","ями","ого","ему","ому","ыми","ими","им","иях","ях","ах","ом","ем","ою","ею","ый","ий","ая","яя","ое","ее","ые","ие","ых","их","ую","юю","ов","ев","ам","ям","ой","ей","а","я","у","ю","о","е","ы","и","ь"):
                if w.endswith(ending) and len(w)-len(ending)>=3:
                    w=w[:-len(ending)];break
        words.append(w)
    return " ".join(words)

PATTERNS=[
    ("part",r"^(.+?)\s+(не\s+)?(?:входит в состав|является частью)\s+(.+)$"),
    ("type",r"^(.+?)\s+(не\s+)?(?:является|относится к)\s+(.+)$"),
    ("location",r"^(.+?)\s+(не\s+)?(?:находится в(?:о)?|расположен(?:а|о)? в(?:о)?)\s+(.+)$"),
    ("type",r"^([а-яёa-z][а-яёa-z0-9-]{1,39})\s+(?:[—–-]\s+(?:это\s+)?|это\s+)(не\s+)?(.+)$"),
    ("type",r"^(.+?)\s+[—–-]\s+это\s+(.+)$"),
]
UNCERTAIN=re.compile(r"\b(?:возможно|вероятно|может быть|может|предположительно|не всегда|иногда|обычно|например|если|должен|должна)\b",re.I)
def parse(text,plain=False):
    """Return a signed relation and original wording; clauses remain literal."""
    s=text.strip().rstrip(".! ").strip()
    if not s or len(s)>260 or "?" in s or "\n" in s or UNCERTAIN.search(s):return None
    if normalize(s).split()[:1] and normalize(s).split()[0] in {"кто","что","какой","какая","какие","какое","когда","где","почему","зачем","сколько","как","является","следует","верно","правда"}:return None
    from ordering import claim as comparison
    compared=comparison(s)
    if compared:return compared
    for relation,regex in PATTERNS:
        m=re.fullmatch(regex,s,re.I)
        if not m:continue
        if len(m.groups())==3:a,neg,b=m.groups()
        else:a,b=m.groups();neg=None
        if not (1<=len(normalize(a).split())<=10 and 1<=len(normalize(b).split())<=10):continue
        if re.search(r"[,;:!?]",a+b) or re.search(r"\b(?:и|или|но|не)\b",a+b,re.I):continue
        if relation=="location" and re.search(r"\b(?:состояни\w*|режим\w*|процесс\w*|опасност\w*|ремонт\w*)\b",b,re.I):continue
        key=(node(a),relation,node(b),0 if neg else 1)
        if key[0] and key[2] and key[0]!=key[2]:return key,s
    # Explicitly taught conditional clauses can be literal propositions. They
    # are not generalized or converted into executable commands.
    if plain and len(normalize(s).split())>=2 and not re.search(r"[;!?]",s):
        return (normalize(s),"statement","",1),s
    return None

def save_claim(c,claim,source,kind):
    key,wording=claim
    c.execute("INSERT OR REPLACE INTO mind_claims VALUES (?,?,?,?,?,?,?)",(*key,wording,source,kind))

def save_rule(c,premise,conclusion,wording):
    import json
    a,b=premise[0],conclusion[0]
    c.execute("INSERT OR REPLACE INTO mind_rules VALUES (?,?,?,?)",(json.dumps(a,ensure_ascii=False),json.dumps(b,ensure_ascii=False),wording,"Пользователь"))
    # Rule text is not a fact. Neither side is asserted by adding the rule.

def opposite(key):return (*key[:3],1-key[3])

@dataclass
class Proof:
    text:str
    evidence:tuple
    dependencies:frozenset
    depth:int=0
    support:tuple=()

def render(key):
    a,rel,b,pos=key
    if rel=="statement":return a
    return f"{a} {'не ' if not pos else ''}{RELATIONS[rel]} {b}"

def conditions(atom):
    if atom[1]=="statement" and " и " in atom[0]:
        parts=[parse(x,plain=True) for x in atom[0].split(" и ")]
        if 2<=len(parts)<=6 and all(parts):
            return [x[0] for x in parts]
    return [atom]

def missing_atoms(c,goal,proofs,valid):
    import json
    options=[]
    for a,b in c.execute("SELECT premise,conclusion FROM mind_rules LIMIT 500"):
        if tuple(json.loads(b))!=goal:continue
        required=conditions(tuple(json.loads(a)))
        missing=[k for k in required if k not in proofs or not valid(proofs[k])]
        if missing:options.append(missing)
    return min(options,key=len) if options else []

def missing_conditions(c,goal,proofs,valid):
    missing=missing_atoms(c,goal,proofs,valid)
    if missing:
        return "Пока не могу подтвердить вывод. По одному из правил нужно ещё проверить " + " и ".join(map(render,missing))+". Уточни это или напиши «Факт: …»."

def contextual(c,q,previous):
    text=q.strip().rstrip("?!. ")
    if normalize(text) in {"почему","а почему","почему ты так решил","обоснуй ответ"} and previous:
        result=query(c,previous) or query(c,"Следует ли, что "+previous.rstrip("?")+"?")
        if result:return "По предыдущему вопросу я опираюсь на такие сведения.\n"+result
    # Hypotheses live only in a savepoint. Never store them as real facts.
    m=re.fullmatch(r"(?:что (?:будет|следует|получится),? если|предположим,? что)\s+(.+)",text,re.I)
    if m:
        parts=m[1].split(", ")
        claims=[parse(x,plain=True) for x in re.split(r"\s+и\s+",parts[0],flags=re.I)]
        if len(parts)>1 or len(claims)>6 or not all(claims):return "Уточни условия через «и», например «Что будет, если питание поступает и кабель подключен?»"
        before=closure(c)[0]
        c.execute("SAVEPOINT hypothesis")
        try:
            for claim in claims:save_claim(c,claim,"Предположение","user")
            proofs,valid,_=closure(c)
            if any(not valid(proofs[k]) for k,_ in claims if k in proofs):
                return "Предположение противоречит сохранённым сведениям. Уточни, какое условие верно."
            results=[p for k,p in proofs.items() if k not in before and p.depth and valid(p)]
            if results:return "При таком предположении возможно следующее.\n"+"\n".join(explain(p) for p in results[:4])
            return "Для этих условий у меня нет новых выводов. Какая связь между условием и результатом тебе известна?"
        finally:
            c.execute("ROLLBACK TO hypothesis")
            c.execute("RELEASE hypothesis")
    if text and not re.search(r"\b(?:если|правило|факт|запомни|забудь)\b",text,re.I):
        atom=parse(text,plain=True)
        if atom and atom[0][1]=="statement" and q.strip().endswith("?"):
            return query(c,"Следует ли, что "+text+"?")

def closure(c):
    """Forward chaining with explicit negation and bounded relation composition."""
    import json
    setup(c)
    proofs={}
    labels={}
    # Prefer user premises over extracted document premises if equal, while
    # keeping positive and negative claims distinct.
    rows=c.execute("""SELECT subject,relation,object,positive,text,source,kind FROM mind_claims
                       ORDER BY CASE kind WHEN 'user' THEN 0 WHEN 'confirmed' THEN 1 ELSE 2 END,rowid DESC LIMIT ?""",(LIMIT,))
    from reflection import decisions
    choices=decisions(c)
    for a,r,b,p,t,src,kind in rows:
        chosen=choices.get((a,r,b))
        if chosen and p!=chosen[0]:continue
        key=(a,r,b,p)
        if chosen and src=="Уточнение пользователя":kind="confirmed"
        evidence=f"{t} [{src}]"
        support=(key,kind,src)
        previous=proofs.get(key)
        if previous is None:
            proofs[key]=Proof(t,(evidence,),frozenset({key}),0,(support,))
        elif support not in previous.support and len(previous.support)<8:
            previous.evidence=(*previous.evidence,evidence)
            previous.support=(*previous.support,support)
        for rel,pattern in PATTERNS:
            if rel!=r:continue
            match=re.fullmatch(pattern,t,re.I)
            if match:
                labels.setdefault(a,match[1]);labels.setdefault(b,match.groups()[-1]);break
    rules=[]
    for raw_a,raw_b,wording,source in c.execute("SELECT premise,conclusion,text,source FROM mind_rules LIMIT 500"):
        a,b=tuple(json.loads(raw_a)),tuple(json.loads(raw_b))
        rules.append((a,b,f"Правило: {wording} [{source}]"))
    def valid(p):
        return not any(opposite(x) in proofs for x in p.dependencies)
    def add(key,parts,extra=None):
        if key in proofs or len(proofs)>=LIMIT+MAX_DERIVED:return False
        depth=max(p.depth for p in parts)+1
        if depth>MAX_DEPTH or any(not valid(p) for p in parts):return False
        evidence=tuple(dict.fromkeys(e for p in parts for e in p.evidence))
        if extra:evidence=(*evidence,extra)
        deps=frozenset({key}).union(*(p.dependencies for p in parts))
        if key[1]=="statement":text=key[0]
        else:
            a,r,b,pos=key
            text=f"{labels.get(a,a)} {'не ' if not pos else ''}{RELATIONS[r]} {labels.get(b,b)}"
        support=tuple(dict.fromkeys(item for p in parts for item in p.support))
        proofs[key]=Proof(text,evidence,deps,depth,support)
        return True
    for _ in range(MAX_DEPTH):
        changed=False
        graph=defaultdict(list)
        snapshot=list(proofs.items())
        for (a,r,b,p),proof in snapshot:
            if p==1 and r in TRANSITIVE and valid(proof):graph[(r,a)].append((b,proof))
        attempts=0
        for (a,r,b,p),first in snapshot:
            if attempts>=20000 or len(proofs)>=LIMIT+MAX_DERIVED:break
            if p!=1 or r not in TRANSITIVE or not valid(first):continue
            for dest,second in graph.get((r,b),()):
                attempts+=1
                if attempts>=20000 or len(proofs)>=LIMIT+MAX_DERIVED:break
                if a!=dest:changed=add((a,r,dest,1),(first,second)) or changed
        for a,b,wording in rules:
            required=conditions(a)
            if all(k in proofs and valid(proofs[k]) for k in required):
                changed=add(b,tuple(proofs[k] for k in required),wording) or changed
        if not changed:break
    return proofs,valid,labels

def confidence(p):
    """A transparent evidence grade, never an invented probability."""
    categories=defaultdict(set)
    sources=defaultdict(set)
    for key,kind,source in p.support:
        categories[key].add(kind)
        sources[key].add(source)
    if not categories:return "Оснований пока недостаточно."
    confirmed=all(kinds & {"user","confirmed"} for kinds in categories.values())
    if p.depth:
        return ("Условный вывод: все исходные утверждения сообщены или подтверждены пользователем."
                if confirmed else "Условный вывод: часть предпосылок взята из непроверенных материалов.")
    if confirmed:return "Основание подтверждено пользователем, но не проверено независимо."
    if max(map(len,sources.values()))>1:return "Утверждение встречается в нескольких источниках; это не доказывает их независимость или достоверность."
    return "Основание — один непроверенный источник."

def explain(p):
    evidence="\n".join(f"• {v}" for v in p.evidence[:10])
    return f"{'Логический вывод' if p.depth else 'Сведения в памяти'}: {p.text}.\n\nОснование:\n{evidence}\n\nОценка основания: {confidence(p)}\nВывод зависит от исходных сведений; их достоверность не подтверждается самим рассуждением."

def query(c,q,graph=None):
    """Return a supported logical answer, or None to allow normal retrieval."""
    from ordering import query as compare
    result=compare(c,q)
    if result is not None:return result
    key=normalize(q)
    yes=re.match(r"^(?:следует ли|верно ли|правда ли)(?:\s*,?\s*что)?\s+(.+)",q.strip().rstrip("?"),re.I)
    if yes:parsed=parse(yes[1].lstrip(" ,:"),plain=True)
    else:
        yes=re.match(r"^является ли\s+(.+?)\s+(.+)$",q.strip().rstrip("?"),re.I)
        # Identify subject by known nodes, not by guessing a multiword boundary.
        parsed=None
    search=None
    if not parsed:
        for rel,pattern in (("location",r"^(?:где находится|где расположен[ао]?)\s+(.+)$"),("type",r"^(?:к какому типу относится|что такое|к чему относится|чем является)\s+(.+)$"),("part",r"^(?:в состав чего входит|частью чего является)\s+(.+)$")):
            m=re.fullmatch(pattern,key)
            if m:search=(node(m[1]),rel);break
        if not search and q.rstrip().endswith("?") and not yes:
            parsed=parse(q.strip().rstrip("?"),plain=False)
    overview=key in {"сделай выводы","какие выводы ты сделал","какие выводы","покажи выводы","что ты вывел","что следует из фактов"}
    if not (parsed or search or yes or overview):return None
    proofs,valid,labels=graph or closure(c)
    if yes and not parsed and not search:
        tail=normalize(q).removeprefix("является ли ")
        candidates=[k for k in proofs if k[1]=="type" and node(tail)==k[0]+" "+k[2]]
        if candidates:parsed=((*candidates[0][:3],1),q)
    if parsed:
        atom=parsed[0]
        if atom in proofs and opposite(atom) in proofs:
            return "В исходных сведениях есть противоречие. Нужна проверка обеих версий:\n"+explain(proofs[atom])+"\n\n"+explain(proofs[opposite(atom)])
        if atom in proofs and valid(proofs[atom]):return "Да, при данных предпосылках.\n"+explain(proofs[atom])
        if opposite(atom) in proofs and valid(proofs[opposite(atom)]):return "Нет, согласно имеющимся предпосылкам.\n"+explain(proofs[opposite(atom)])
        if atom in proofs or opposite(atom) in proofs:return "Вывод заблокирован: в цепочке есть противоречивые исходные сведения."
        return missing_conditions(c,atom,proofs,valid)
    if search:
        rows=[p for k,p in proofs.items() if k[:2]==search and k[3]==1 and valid(p)]
        contradictions=[k for k in proofs if k[:2]==search and k[3]==1 and opposite(k) in proofs]
        if contradictions:
            return "Найдены противоречивые сведения. Уточни, какой источник верен.\n"+explain(proofs[contradictions[0]])+"\n\n"+explain(proofs[opposite(contradictions[0])])
        if rows:return "\n\n".join(explain(p) for p in sorted(rows,key=lambda x:x.depth,reverse=True)[:3])
        if any(k[:2]==search for k in proofs):return "Надёжный вывод не получен: есть противоречие или отрицательное сведение."
        return None
    if overview:
        results=[p for p in proofs.values() if p.depth and valid(p)]
        return "\n\n".join(explain(p) for p in results[:5]) if results else "Пока нет новых логических выводов. Добавь связанные факты или условные правила."
    return None

def interact(c,q,data=None,previous=""):
    setup(c)
    text=q.strip()
    forget=re.fullmatch(r"(?:забудь|отмени)\s+факт\s*:\s*(.+)",text,re.I)
    if forget:
        item=parse(forget[1],plain=True)
        if not item:return "Укажи именно то утверждение, которое нужно отозвать."
        deleted=c.execute("DELETE FROM mind_claims WHERE subject=? AND relation=? AND object=? AND positive=? AND kind='user'",item[0]).rowcount
        from reflection import setup as setup_reflection,revoke_confirmation
        setup_reflection(c)
        deleted+=c.execute("DELETE FROM resolved_claims WHERE subject=? AND relation=? AND object=? AND positive=?",item[0]).rowcount
        deleted+=revoke_confirmation(c,item[0])
        deleted+=c.execute("DELETE FROM facts WHERE name=?",(normalize(item[1]),)).rowcount
        return "Утверждение отозвано. Будущие выводы будут пересчитаны; запись диалога сохранена." if deleted else "Такого утверждения пользователя в логической памяти нет."
    rule=re.fullmatch(r"(?:правило\s*:\s*)?если\s+(.+?),\s*то\s+(.+)",text,re.I)
    if rule and not text.endswith("?"):
        a,b=parse(rule[1],plain=True),parse(rule[2],plain=True)
        if a and b:
            save_rule(c,a,b,re.sub(r"^правило\s*:\s*","",text,flags=re.I))
            return "Условное правило сохранено. Буду применять его только при наличии указанной предпосылки."
    explicit=re.match(r"^(?:факт\s*:\s*|запомни,?\s+что\s*,?\s*)(.+)$",text,re.I)
    claim=parse(explicit[1] if explicit else text,plain=bool(explicit)) if not text.endswith("?") else None
    if claim:
        save_claim(c,claim,"Сообщено пользователем","user")
        if explicit:c.execute("INSERT OR REPLACE INTO facts VALUES (?,?)",(normalize(claim[1]),claim[1]))
        from phrasing import remembered
        return remembered(c,q,claim[1],data,previous)
    return query(c,q)

def sync(c):
    """Rebuild only extracted claims. Personal disk scans are not inputs."""
    setup(c)
    c.execute("DELETE FROM mind_claims WHERE kind IN ('document','confirmed')")
    from reasoning import split_sentences
    count=0
    sources=[]
    from rehearsal import sample_text
    def add_book(path,body):
        for segment in sample_text(body,60000):
            if len(body)>60000:
                # A cut-off first or last sentence cannot establish a fact.
                first=re.search(r"[.!?\n]",segment)
                start=0 if body.startswith(segment) else (first.end() if first else len(segment))
                last=max(segment.rfind("."),segment.rfind("!"),segment.rfind("?"),segment.rfind("\n"))
                end=len(segment) if body.endswith(segment) else last+1
                segment=segment[start:end]
            if segment:sources.append((segment,"Документ: "+path,"document"))
    for path,body in c.execute("SELECT path,body FROM documents ORDER BY rowid DESC LIMIT 300"):
        if PureWindowsPath(path).is_absolute() or path.startswith("/") or path=="Характеристики устройства":continue
        add_book(path,body)
    from local_study import setup as setup_local
    setup_local(c)
    for path,body in c.execute("SELECT path,body FROM local_lessons ORDER BY updated DESC LIMIT 100"):
        add_book(path,body)
    from study import setup as setup_study
    setup_study(c)
    for url,body in c.execute("SELECT url,substr(body,1,40000) FROM study_materials WHERE kind IN ('official','article') ORDER BY fetched_at DESC LIMIT 50"):
        sources.append((body,"Сетевой источник (не проверен): "+url,"document"))
    from understanding import analyze
    corrected=set()
    for table in ("corrections","approved_knowledge"):
        for question,answer in c.execute("SELECT question,answer FROM "+table+" ORDER BY rowid DESC LIMIT 250"):
            identity=analyze(question)
            if identity in corrected:continue
            if table=="corrections":corrected.add(identity)
            sources.append((answer,"Подтверждённое знание: "+question,"confirmed"))
    seen=set()
    for body,source,kind in sorted(sources,key=lambda item:item[2]!="confirmed"):
        for sentence in split_sentences(body):
            claim=parse(sentence)
            if claim and (claim[0],source) not in seen:
                seen.add((claim[0],source))
                save_claim(c,claim,source,kind);count+=1
                if count>=LIMIT-200:return count
    return count

def statistics(c):
    setup(c)
    proofs,valid,_=closure(c)
    return {"Исходные утверждения":c.execute("SELECT count(*) FROM mind_claims").fetchone()[0],
            "Условные правила":c.execute("SELECT count(*) FROM mind_rules").fetchone()[0],
            "Логические выводы":sum(p.depth>0 and valid(p) for p in proofs.values()),
            "Противоречивые пары":sum(1 for k in proofs if k[3] and opposite(k) in proofs),
            "Повторно разобранные вопросы":c.execute("SELECT count(*) FROM mind_reviews").fetchone()[0],
            "Найденные новые ответы":c.execute("SELECT count(*) FROM mind_reviews WHERE state='candidate'").fetchone()[0]}

def review(c,data,report=lambda s:None,cancel=lambda:False,limit=12):
    """Retry unresolved old questions against newly learned facts and documents.
    Keep new answers as drafts; never answer a new user message automatically.
    """
    from dialogue import respond
    from web_search import query_from
    graph=closure(c)
    from dialogue_context import setup as setup_context
    setup_context(c)
    rows=c.execute("""SELECT h.rowid,coalesce(nullif(d.effective_question,''),h.question) FROM history h
        LEFT JOIN dialogue_meta m ON m.history_id=h.rowid
        LEFT JOIN dialogue_context d ON d.history_id=h.rowid
        LEFT JOIN mind_reviews r ON r.history_id=h.rowid
        WHERE (m.origin IN ('unresolved','web_failed') OR h.answer LIKE 'Не нашёл достаточно%'
               OR h.answer LIKE 'Для задачи «%мне пока не хватает знаний.%'
               OR h.answer LIKE 'Я пока не нашёл надёжного решения для задачи «%'
               OR h.answer LIKE 'Эта задача может содержать личные данные. Могу работать с ней локально,%')
        AND coalesce(d.kind,'')!='reset'
        ORDER BY coalesce(r.checked_at,''),h.rowid DESC LIMIT ?""",(limit,)).fetchall()
    checked=found=0
    for ident,q in rows:
        if cancel():break
        report("Повторно изучаю вопрос: "+q[:100])
        # Do not silently use the internet or send stored context.
        topic=query_from(q)
        text=topic if topic is not None else q
        logical=query(c,text,graph)
        result=logical if logical else respond(text,c,data)
        useful=(result.startswith(("Да, при данных","Нет, согласно","Логический вывод:","Сведения в памяти:","В изученных материалах:","Результат:"))
                or "Источник: Знание подтверждено пользователем" in result
                or "Источник: Исправление пользователя" in result)
        c.execute("INSERT OR REPLACE INTO mind_reviews VALUES (?,?,?,?,?)",
                  (ident,q,"candidate" if useful else "unresolved",result if useful else "",stamp()))
        checked+=1
        found+=bool(useful)
    return checked,found

def review_report(c):
    setup(c)
    rows=c.execute("SELECT question,state,result,checked_at FROM mind_reviews ORDER BY state='candidate' DESC,checked_at DESC LIMIT 8").fetchall()
    if not rows:return "Пока нет повторно разобранных вопросов. Нажми «Развивать интеллект»."
    return "\n\n".join(f"Вопрос: {q} • Проверено {date[:10]}\n"+("Новый возможный ответ (требует проверки):\n"+a[:1800] if state=="candidate" else "Ответ ещё не найден.") for q,state,a,date in rows)

def training_examples(c):
    """Teach actual user-supplied premises and rules as attributed examples.
    Unsupported or unconfirmed derived conclusions never enter the weights as facts.
    """
    setup(c)
    from reflection import decisions
    from knowledge import rejected
    choices=decisions(c)
    examples=[]
    for subject,relation,wording in c.execute("SELECT subject,relation,text FROM mind_claims WHERE kind='user' ORDER BY rowid DESC LIMIT 150"):
        if rejected(wording,choices):continue
        examples.append(("Какое исходное сведение сообщил пользователь: "+wording,
                         "Пользователь сообщил: "+wording+". Это исходное утверждение."))
    for wording, in c.execute("SELECT text FROM mind_rules ORDER BY rowid DESC LIMIT 50"):
        examples.append(("Какое условное правило сообщил пользователь: "+wording,
                         "Условное правило: "+wording+". Применяется при наличии предпосылки."))
    return examples
