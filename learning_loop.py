"""Bounded learning loop: research evidence, retain it, then train existing models."""
from privacy import sensitive

def learn_from_search(c, question, records, candidate, sources=None):
    # Never promote unverified web text to confirmed facts or executable skills.
    if not candidate or not records or sensitive(question):
        return 0
    from study import save
    from reasoning import normalize
    key=normalize(question)
    allowed=set(sources) if sources is not None else None
    rows=[r for r in records if r.get("kind")=="article" and len(r.get("text",""))>=100
          and (allowed is None or r.get("url") in allowed)]
    if not rows:
        return 0
    from study import setup
    setup(c)
    before=dict(c.execute("SELECT url,body FROM study_materials WHERE topic_key=?",(key,)))
    save(c,question,rows)
    after=dict(c.execute("SELECT url,body FROM study_materials WHERE topic_key=?",(key,)))
    return sum(before.get(url)!=body for url,body in after.items())

def next_step(question, online, previous=""):
    if sensitive(question):
        return "Не нашёл достаточно сведений для ответа. Эта задача может содержать личные данные. Могу работать с ней локально, без отправки в интернет."
    from understanding import analyze
    intent=analyze(question)
    topic=" ".join(intent.subject)[:100]
    if intent.intent=="definition" and topic:
        return "Что означает «"+topic+"»? Можешь дать определение или показать учебный текст?"
    if intent.intent=="location" and topic:
        return "Не нашёл место для «"+topic+"». Где именно искать и в каком источнике это указано?"
    if online:
        return "Какой источник поможет проверить «"+question[:160]+"»?"
    return "Что мне нужно знать, чтобы ответить на «"+question[:160]+"»? Можешь привести пример?"
