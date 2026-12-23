"""Small, grounded answer composer; never treats text as executable instructions."""
import re
from functools import lru_cache
from difflib import SequenceMatcher
from collections import Counter

STOP = set("что как где когда кто какой какая какие каких чем почему зачем значит можно нужно знаешь это ты вы мне пожалуйста расскажи скажи про о об в на и для из по у с ли же он она они его ее их а то какое каком каких находится быть есть был была будет такое такой сколько можешь информация узнать объясни подробно".split())

def normalize(text):
    return " ".join(re.findall(r"[а-яa-z0-9]+", text.lower().replace("ё","е")))

def terms(text):
    return set(w for w in normalize(text).split() if w not in STOP and len(w)>1)

@lru_cache(maxsize=16384)
def trigrams(word):
    padded="^"+word+"$"
    return {padded[i:i+3] for i in range(len(padded)-2)}

@lru_cache(maxsize=32768)
def token_similarity(a,b):
    if a==b:return 1.
    # Recognize simple case/adjective endings on whole Russian words, without
    # reducing unrelated words to a fixed-length prefix.
    def stem(w):
        if not re.fullmatch(r"[а-я]+",w):return w
        for ending in ("ыми","ими","ого","ему","ому","ая","яя","ую","юю","ой","ей","ые","ие","ых","их","ом","ем","ами","ями","а","я","у","ю","ы","и","е","о"):
            if w.endswith(ending) and len(w)-len(ending)>=4:return w[:-len(ending)]
        return w
    if stem(a)==stem(b) and len(stem(a))>=4:return .88
    if min(len(a),len(b))<4 or abs(len(a)-len(b))>3:return 0.
    ga,gb=trigrams(a),trigrams(b)
    dice=2*len(ga&gb)/max(1,len(ga)+len(gb))
    edit=SequenceMatcher(None,a,b).ratio()
    score=.55*dice+.45*edit
    # Similar prefixes alone are insufficient; one plausible inflection or typo.
    return min(.89,score+.08) if score>=.69 and edit>=.8 else 0.

def overlap(query, candidate):
    q=terms(query) if isinstance(query,str) else set(query)
    c=terms(candidate)
    exact=q&c
    remaining=c-exact
    pairs=sorted(((token_similarity(a,b),a,b) for a in q-exact for b in remaining),reverse=True)
    total=float(len(exact));used=set();used_q=set()
    for score,a,b in pairs:
        if score<=0:break
        if a not in used_q and b not in used:
            total+=score;used_q.add(a);used.add(b)
    return total/max(1,len(q))

def split_sentences(body):
    for line in re.split(r"\n+|(?<=[.!?])\s+(?=[А-ЯA-ZЁ0-9«])",body):
        line=re.sub(r"\[\d+\]", "", line).strip()
        if 10<=len(line)<=800 and len(terms(line))>=2:
            yield line

def definition_sentence(question,line):
    """Conservative concise definition composed from literal subject + predicate.
    Do not turn a location, uncertain statement or unrelated name into a definition.
    """
    from understanding import analyze
    a=analyze(question)
    if a.intent!="definition" or not a.subject or a.negative:return None
    words=list(re.finditer(r"[а-яёa-z0-9]+",line,re.I))
    n=len(a.subject)
    if len(words)<=n or tuple(normalize(" ".join(w[0] for w in words[:n])).split())!=a.subject:return None
    if line[:words[0].start()].strip(' «"'):return None
    subject=line[words[0].start():words[n-1].end()]
    tail=line[words[n-1].end():].strip()
    if re.match(r"^(?:[—–-]\s*|это\s+|явля(?:ется|ются)\s+)",tail,re.I):
        match=re.match(r"^(?:([—–-])\s*(?:это\s+)?|(это)\s+|(явля(?:ется|ются))\s+)(.+)$",tail,re.I)
        if not match:return None
        pred=match[4]
        connector=match[3] or "—"
    else:
        return None
    pred=pred.strip().rstrip(".")
    # Keep meaning-changing qualifications. Trim a following noun apposition,
    # e.g. "столица России, город федерального значения", not "объект, который …".
    if re.search(r"\b(?:не|возможно|вероятно|предположительно|может|если)\b",pred,re.I):return None
    if "," in pred:
        first,rest=pred.split(",",1)
        if re.match(r"\s*(?:город|центр|страна|регион|столица|населенный пункт|населённый пункт|организация|учреждение|устройство|система|процесс|вещество|элемент|программа)\b",rest,re.I):
            pred=first.strip()
    if not pred or len(pred)>240 or len(pred.split())>32:return None
    return f"{subject} {connector} {pred}."

def concise_definition(question, formatted_answer):
    if not formatted_answer.startswith("В изученных материалах:"):return None
    content=formatted_answer.split("Источники:",1)[0].split(":",1)[1]
    content=re.sub(r"\[\d+\]","",content)
    for line in split_sentences(content):
        concise=definition_sentence(question,line)
        if concise:return "По изученному материалу: "+concise
    return None

def compact_grounded_answer(question,answer):
    """Show the supported reply, keeping the full evidence for an explicit request."""
    prefix=next((x for x in ("В изученных материалах:","По найденным материалам:") if answer.startswith(x)),None)
    if not prefix or "\n\nИсточники:" not in answer:return None
    content=answer.split("\n\nИсточники:",1)[0][len(prefix):]
    content=re.sub(r"\[\d+\]","",content)
    content=re.sub(r"\s+"," ",content).strip()
    if not content:return None
    if len(content)>360:
        # Keep whole claims. A cut before a negation could reverse the meaning.
        ends=[m.end() for m in re.finditer(r"[.!?](?=\s|$)",content[:361])]
        content=content[:ends[-1]] if ends else "Длинный фрагмент. Попроси показать источники или уточни вопрос."
    if prefix=="В изученных материалах:":
        concise=concise_definition(question,answer)
        if concise:return concise
        return "По изученным материалам: "+content
    # Public retrieval remains attributed and explicitly unverified.
    return "По найденным материалам: "+content+"\nСведения не проверены независимо."

def compose(question, records, ranker=None, limit=3):
    """records = (source, title, body). Rank relevant sentences + adjacent
    sentences, remove near duplicates, retain source references. No new facts."""
    from understanding import analyze,supports
    parsed=analyze(question)
    intent=parsed.intent
    q=terms(re.sub(r"^как работает\s+", "", normalize(question)))
    if intent=="definition":q=terms(" ".join(parsed.subject))
    if not q: return []
    pool=[]
    procedural=bool(re.search(r"\bкак\s+(?:созда\w*|сдела\w*|настро\w*|откры\w*|установ\w*|исправ\w*|добав\w*|удал\w*)",normalize(question)))
    focus=q-terms("так создать сделать настроить открыть установить исправить добавить удалить страница сайт файл программа html css windows пк компьютер")
    for source,title,body in records:
        sentences=list(split_sentences(body[:100000]))
        title_score=overlap(q,title)
        direct=[overlap(q,s) for s in sentences]
        for j,s in enumerate(sentences):
            if not supports(intent,s):continue
            own=direct[j]
            context=max(direct[max(0,j-1):j+2],default=0)
            # Topic of titled web article can establish subject; unrelated local
            # documents cannot win just from a common grammatical word.
            contextual=title_score if title else 0
            coverage=max(own, .65*own+.35*context, .55*contextual+.45*own)
            if procedural and focus and overlap(focus,s)<.6:continue
            if coverage>=(.70 if len(q)==1 else .58) and (own>0 or contextual>=.95):
                score=coverage+.07*own+.04*contextual+(.6 if intent=="definition" and definition_sentence(question,s) else 0)
                pool.append((score,source,s))
        if len(pool)>160:
            pool=sorted(pool,reverse=True)[:80]
    pool=sorted(pool,reverse=True)[:60]
    if ranker and pool:
        neural=ranker.scores(question,[p[2] for p in pool])
        pool=sorted([(s+.045*float(n),src,line) for (s,src,line),n in zip(pool,neural)],reverse=True)
    chosen=[]
    for _,src,line in pool:
        if any(SequenceMatcher(None,normalize(line),normalize(old)).ratio()>.72 for _,old in chosen):
            continue
        if sum(1 for source,_ in chosen if source==src)>=2: continue
        chosen.append((src,line))
        if len(chosen)>=limit: break
    return chosen

def formatted(lines):
    sources=[]
    pieces=[]
    for src,line in lines:
        if src not in sources: sources.append(src)
        if line[-1] not in ".!?": line+="."
        pieces.append(f"{line} [{sources.index(src)+1}]")
    return " ".join(pieces)+"\n\nИсточники:\n"+"\n".join(f"[{i}] {s}" for i,s in enumerate(sources,1))

def agreement(lines):
    """Only detect near-identical statements across different hosts.
    Similar wording is not proof; do not infer truth from repetition."""
    from urllib.parse import urlparse
    for i,(src,a) in enumerate(lines):
        for other,b in lines[i+1:]:
            first=urlparse(src).hostname; second=urlparse(other).hostname
            if first and second and first!=second and SequenceMatcher(None,normalize(a),normalize(b)).ratio()>.72:
                return True
    return False
