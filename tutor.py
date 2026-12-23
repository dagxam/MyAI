"""One local, read-only retry of a taught question. Never redispatch commands."""
import re
from reasoning import normalize
from understanding import analyze


def definition_reply(c, question, previous):
    """Only accept a declarative, explicitly named definition after asking."""
    from curiosity import get
    pending = get(c, "learning.pending_question")
    if not pending or get(c, "learning.pending_premise") or get(c, "learning.pending_conflict"):
        return None
    word_request = re.fullmatch(r"(?:новое слово|учи слово|запомни слово) (\w+)",normalize(previous))
    follows = normalize(previous)==normalize(pending) or (word_request and normalize(pending)=="что такое "+word_request[1])
    if not follows:
        from conversation import greeting_parts,identity_name
        greeting,rest=greeting_parts(normalize(previous),identity_name(c))
        follows=greeting and rest==normalize(pending)
    if not follows or len(question) > 800 or "?" in question:
        return None
    parsed = analyze(pending)
    if parsed.intent != "definition" or parsed.negative:
        return None
    match = re.fullmatch(r"([^\n:!?]{2,100}?)\s+(?:[—–-]\s*(?:это\s+)?|это\s+|означает\s+)([^\n]{2,})", question.strip(), re.I)
    if not match or normalize(match[1]) != " ".join(parsed.subject):
        return None
    if re.match(r"^(?:не знаю|не уверен|наверное|может быть|возможно)\b", match[2], re.I):
        return None
    return match[1] + " — " + match[2].strip().rstrip(".") + "."


def concise(answer):
    body = answer.split("\nИсточник:", 1)[0].strip()
    if len(body) <= 360:
        return body
    ends = [m.end() for m in re.finditer(r"[.!?](?=\s|$)", body[:361])]
    if not ends:
        return "Какую часть длинного ответа разобрать? Могу показать источник целиком."
    return body[:ends[-1]]


def conflict(c, question):
    from reflection import pending_conflict
    parsed = analyze(question)
    if parsed.intent == "definition":
        question = "Что такое " + " ".join(parsed.subject)
        from reflection import decisions
        from mind import node
        subject=node(" ".join(parsed.subject))
        denied=[key for key,choice in decisions(c).items() if key[:2]==(subject,"type") and not choice[0]]
        if denied:
            from mind import query
            current=query(c,question)
            if current and current.startswith("Надёжный вывод не получен"):
                return "Прежнее определение отклонено. Как теперь определить «"+" ".join(parsed.subject)+"»?"
    if pending_conflict(c, question):
        from mind import query
        return query(c, question)
    return None


def purpose(c, question):
    """Project an explicit goal from a taught definition, never infer a use
    from a category alone. Only a single unqualified purpose is supported."""
    from knowledge import best_confirmed
    parsed = analyze(question)
    if parsed.intent != "purpose" or len(parsed.subject) != 1 or parsed.negative:
        return None
    subject = parsed.subject[0]
    definition = "Что такое " + subject
    if conflict(c, definition):
        return None
    evidence = best_confirmed(c, definition)
    if not evidence:
        return None
    body = evidence.split("\nИсточник:", 1)[0].strip().rstrip(".")
    match = re.fullmatch(r"([а-яёa-z0-9-]+)\s+(?:[—–-]\s+(?:это\s+)?|это\s+)"
                         r"([а-яёa-z -]{2,80}?)\s+для\s+([а-яёa-z0-9 -]{2,100})", body, re.I)
    if (not match or normalize(match[1]) != subject or
            re.search(r"\b(?:не|кроме|без|иногда|обычно|возможно|предположительно|или|если|может)\b", body, re.I)
            or normalize(body).split().count("для") != 1):
        return None
    return "Для " + match[3] + ".", evidence


def retry(c, question, ident):
    from mind import query,contextual
    from reflection import verify_arithmetic
    from knowledge import best_confirmed
    from dialogue_context import plan, remember
    answer = (verify_arithmetic(c, question) or conflict(c, question) or
              query(c, question) or contextual(c, question, "") or best_confirmed(c, question))
    if not answer:
        return "Какое ещё условие нужно проверить для вопроса «" + question[:160] + "»?"
    c.execute("INSERT OR REPLACE INTO answer_evidence VALUES (?,?)", (ident, answer))
    remember(c, ident, plan(c, ident, question), "local")
    return concise(answer).split("\n\nОснование:",1)[0]
