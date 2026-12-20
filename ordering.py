"""Reason over explicit comparative facts using bounded graph traversal."""
import re
from collections import defaultdict,deque
from reasoning import normalize

WORDS={
    "старше":("order_age",1),"младше":("order_age",-1),
    "больше":("order_size",1),"меньше":("order_size",-1),
    "выше":("order_height",1),"ниже":("order_height",-1),
}
LABELS={"order_age":"старше","order_size":"больше","order_height":"выше"}

def pair(text):
    from mind import node
    m=re.fullmatch(r"(.+?)\s+(не\s+)?("+"|".join(WORDS)+r")\s+(.+)",text.strip().rstrip(".!? "),re.I)
    if not m:return None
    a,neg,word,b=m.groups()
    for x in (a,b):
        if not re.fullmatch(r"[а-яёa-z0-9][а-яёa-z0-9 -]{0,48}",x,re.I) or not 1<=len(normalize(x).split())<=4:return None
        if set(normalize(x).split()) & {"и","или","но","если","возможно","почему","где","кто","что","как","сколько","на","чем","примерно","может","обычно","должен","не"}:return None
    rel,direction=WORDS[word.lower()]
    if direction<0:a,b=b,a
    if any(re.fullmatch(r"\d+(?:[.,]\d+)?",x) for x in (a,b)):return None
    x,y=node(a),node(b)
    if x==y:return None
    return (x,rel,y,0 if neg else 1),a,b

def claim(text):
    parsed=pair(text)
    return (parsed[0],text.strip().rstrip(".!? ")) if parsed else None

def query(c,question):
    from mind import node
    s=question.strip().rstrip(".!? ")
    choose=re.fullmatch(r"(?:кто|что|какой из них)\s+("+"|".join(WORDS)+r")\s*[:,]?\s*(.+?)\s+или\s+(.+)",s,re.I)
    if choose:
        word,a,b=choose.groups()
        parsed=pair(a+" "+word+" "+b)
    else:
        text=re.sub(r"^(?:правда ли|верно ли|следует ли)\s*,?\s*(?:что\s+)?","",s,flags=re.I)
        if not question.rstrip().endswith("?") and text==s:return None
        parsed=pair(text)
    if not parsed:return None
    (start,relation,end,positive),a,b=parsed
    # Numeric comparisons are handled by the calculator, not facts.
    if all(re.fullmatch(r"[+-]?\d+(?:[.,]\d+)?",x) for x in (a,b)):return None
    rows=c.execute("SELECT subject,object,positive,text,source FROM mind_claims WHERE relation=? LIMIT 1200",(relation,)).fetchall()
    edges=defaultdict(list);negative=set()
    for x,y,p,t,src in rows:
        if p:edges[x].append((y,t+" ["+src+"]"))
        else:negative.add((x,y))
    def path(origin,dest):
        queue=deque([(origin,[])])
        used={origin}
        while queue and len(used)<=1200:
            here,chain=queue.popleft()
            if len(chain)>=6:continue
            for other,evidence in edges[here]:
                if other==dest:return chain+[(here,other,evidence)]
                if other not in used:used.add(other);queue.append((other,chain+[(here,other,evidence)]))
        return None
    fwd,back=path(start,end),path(end,start)
    def invalid(chain):
        if not chain:return False
        nodes=[chain[0][0]]+[y for _,y,_ in chain]
        return any((x,y) in negative or path(y,x) for i,x in enumerate(nodes) for y in nodes[i+1:])
    if fwd and back or invalid(fwd) or invalid(back):
        return "В исходных сведениях о сравнении есть противоречие. Уточни, какие утверждения верны."
    known=fwd or back
    if not known:
        if not choose and (start,end) in negative:
            return ("Нет" if positive else "Да")+", согласно сохранённому отрицательному утверждению о паре «"+a+"» и «"+b+"»."
        return "Не хватает сведений для сравнения «"+a+"» и «"+b+"». Сообщи их отношение или промежуточную связь; я попробую сделать вывод."
    left,right=(a,b) if fwd else (b,a)
    prefix="" if choose else ("Да, при данных предпосылках. " if bool(fwd)==bool(positive) else "Нет, согласно имеющимся предпосылкам. ")
    label="Логический вывод" if len(known)>1 else "Сведения в памяти"
    evidence="\n".join("• "+t for _,_,t in known)
    return f"{prefix}{label}: из пары «{a}» и «{b}» {LABELS[relation]} — {left}.\n\nОснование:\n{evidence}\n\nВывод зависит от исходных сведений."
