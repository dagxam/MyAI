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
    if online:
        return "Не нашёл достаточно надёжных сведений для решения задачи «"+question[:180]+"». Можно попробовать уточнить цель или изучить документацию по конкретному инструменту."
    return "Не нашёл достаточно сведений для задачи «"+question[:180]+"». Включи сеть, и я попробую найти материалы и сохранить полезный опыт."
