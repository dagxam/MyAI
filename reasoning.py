"""Small, grounded answer composer; never treats text as executable instructions."""
import re
from difflib import SequenceMatcher
from collections import Counter

STOP = set("что как где когда кто какой какая какие каких чем почему зачем значит можно нужно знаешь это ты вы мне пожалуйста расскажи скажи про о об в на и для из по у с ли же он она они его ее их а то какое каком каких находится быть есть был была будет такое такой сколько можешь информация узнать объясни подробно".split())

def normalize(text):
    return " ".join(re.findall(r"[а-яa-z0-9]+", text.lower().replace("ё","е")))

def terms(text):
    return set(w[:5] if len(w)>5 else w for w in normalize(text).split() if w not in STOP and len(w)>1)

def overlap(query, candidate):
    """Match inflections and an occasional typo, not unrelated short words."""
    q=terms(query) if isinstance(query,str) else query
    c=terms(candidate)
    exact=q & c
    fuzzy=0
    used=set(exact)
    for word in q-exact:
        if len(word)<4: continue
        options=[(SequenceMatcher(None,word,x).ratio(),x) for x in c-used if len(x)>=4 and abs(len(word)-len(x))<=1]
        if options:
            score, match=max(options)
            if score>=.8:
                fuzzy+=.75
                used.add(match)
    return (len(exact)+fuzzy)/max(1,len(q))

def split_sentences(body):
    for line in re.split(r"\n+|(?<=[.!?])\s+(?=[А-ЯA-ZЁ0-9«])",body):
        line=re.sub(r"\[\d+\]", "", line).strip()
        if 10<=len(line)<=800 and len(terms(line))>=2:
            yield line

def compose(question, records, ranker=None, limit=3):
    """records = (source, title, body). Rank relevant sentences + adjacent
    sentences, remove near duplicates, retain source references. No new facts."""
    q=terms(question)
    if not q: return []
    pool=[]
    procedural=bool(re.search(r"\bкак\s+(?:созда\w*|сдела\w*|настро\w*|откры\w*|установ\w*|исправ\w*|добав\w*|удал\w*)",normalize(question)))
    focus=q-terms("так создать сделать настроить открыть установить исправить добавить удалить страница сайт файл программа html css windows пк компьютер")
    for source,title,body in records:
        sentences=list(split_sentences(body[:100000]))
        title_score=overlap(q,title)
        direct=[overlap(q,s) for s in sentences]
        for j,s in enumerate(sentences):
            own=direct[j]
            context=max(direct[max(0,j-1):j+2],default=0)
            # Topic of titled web article can establish subject; unrelated local
            # documents cannot win just from a common grammatical word.
            contextual=title_score if title else 0
            coverage=max(own, .65*own+.35*context, .55*contextual+.45*own)
            if procedural and focus and overlap(focus,s)<.6:continue
            if coverage>=.54 and (own>0 or contextual>=.95):
                score=coverage+.07*own+.04*contextual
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
