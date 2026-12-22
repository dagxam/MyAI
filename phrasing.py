"""Small compositional response planner for everyday dialogue.

Candidates are built from compatible conversational acts, then ranked by the
local learned model and recent dialogue. Facts and proofs are not rewritten.
"""
from reasoning import normalize
from pathlib import Path

def choose(c,q,openings,endings=("",),data=None,previous="",limit=12):
    from experience import setup
    setup(c)
    candidates=list(dict.fromkeys((a+(" "+b if b else "")).strip()
                                  for a in openings for b in endings))[:limit]
    if not candidates:return ""
    recent=[normalize(r[0][:600]) for r in c.execute("SELECT answer FROM history WHERE answer!='Ожидает ответа.' ORDER BY rowid DESC LIMIT 20")]
    from difflib import SequenceMatcher
    model=None;words=None
    if data is not None:
        from brain import Brain
        brain_path=Path(data)/"brain.npz"
        if brain_path.is_file():
            candidate_model=Brain(brain_path)
            if candidate_model.steps:model=candidate_model
        from word_model import WordLanguage
        word_path=Path(data)/"words.npz"
        if word_path.is_file():
            word_model=WordLanguage(word_path)
            if word_model.steps:words=word_model
    prompt=((previous[-180:]+"\n") if previous else "")+q
    from compute_runtime import rank_scores
    ranked=rank_scores(model,prompt,candidates) if model else [0.]*len(candidates)
    style=c.execute("SELECT value FROM profile_memory WHERE subject='speech.style'").fetchone()
    preference=style[0] if style else "обычно"
    def score(i):
        text=candidates[i]
        # Never choose the identical recent phrase if an alternative is
        # available. The score is a preference, not truth or confidence.
        key=normalize(text)
        similarity=max((SequenceMatcher(None,key,r).ratio() for r in recent[:5]),default=0.)
        novelty=(-3 if key in recent else 0)-1.4*similarity
        learned=ranked[i]+(.35*words.score(prompt,text) if words else 0)
        brevity=(-.012*len(text) if preference=="кратко" else .003*len(text) if preference=="подробно" else 0)
        return novelty+learned+brevity-i*.00001
    return candidates[max(range(len(candidates)),key=score)]

def preference(c,q):
    key=normalize(q)
    style=None
    if key in {"говори короче","отвечай короче","говори кратко","отвечай кратко","будь кратким","покороче"}:style="кратко"
    elif key in {"говори подробнее","отвечай подробнее","побольше подробностей","говори развернуто"}:style="подробно"
    elif key in {"говори как обычно","обычная длина ответов","верни обычные ответы"}:style="обычно"
    if style is None:return None
    from experience import now
    c.execute("INSERT OR REPLACE INTO profile_memory VALUES (?,?,?)",("speech.style",style,now()))
    return "Понял, буду выбирать "+("более короткие" if style=="кратко" else "более развёрнутые" if style=="подробно" else "обычные")+" формулировки в разговоре."


def remembered(c,q,detail,data=None,previous=""):
    """Different ways to confirm the same specific stored fact."""
    starts=("Запомнил как сообщённое тобой сведение: "+detail,
            "Сохранил в памяти: "+detail,
            "Буду учитывать твоё сообщение: "+detail)
    ends=("Буду учитывать при логических выводах.","При необходимости смогу к этому вернуться.","")
    return choose(c,q,tuple(s.rstrip(".") + "." for s in starts),ends,data,previous)
