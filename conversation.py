"""Text conversation routing with local profile and context, no simulated feelings."""
import re
from reasoning import normalize

def reply(c,q):
    key=normalize(q)
    name=c.execute("SELECT value FROM profile_memory WHERE subject='name'").fetchone()
    address=", "+name[0] if name and len(name[0])<=40 else ""
    if re.fullmatch(r"(?:привет|приветик|здравствуй|здравствуйте|добрый день|доброе утро|добрый вечер|салам|салам алейкум|ассалам алейкум|превет)(?: myai)?",key):
        return "Привет"+address+"! О чём сегодня поговорим?"
    if re.fullmatch(r"(?:как дела|как у тебя дела|как ты|как поживаешь|как настроение|как жизнь|как сам)(?: myai)?",key):
        return "Я готов работать и учиться. А у тебя как дела?"
    if re.fullmatch(r"(?:спасибо(?: большое)?|большое спасибо|благодарю|спасибочки)(?: тебя| тебе)?",key):
        return "Пожалуйста"+address+"! Если хочешь, продолжим."
    if key in {"пока","до свидания","до встречи","спокойной ночи"}:return "До встречи! Наш разговор сохранён."
    if key in {"кто ты","расскажи о себе","как тебя зовут","твое имя","как твое имя"}:
        return "Я MyAI, твой локальный помощник. Запоминаю наши разговоры, изучаю материалы и учусь решать задачи."
    if key in {"можешь помочь","помоги мне","ты можешь мне помочь","мне нужна помощь","я хочу поговорить","давай поговорим","поговорим"}:
        return "Конечно. Расскажи, что тебя интересует или какая задача перед тобой."
    if key in {"ты человек","ты живой","ты настоящий человек","ты живой человек","у тебя есть чувства","у тебя есть сознание"}:
        return "Я программа, которая учится и сохраняет опыт. У меня нет человеческих чувств или сознания, но я могу поддерживать текстовый разговор."
    if key in {"молодец","отлично","хорошо","понятно","класс","супер","отличная работа","спасибо молодец"}:
        return "Хорошо! Что будем делать дальше?"
    if key in {"что делаешь","что ты делаешь","чем занят","чем ты занят"}:
        return "Сейчас общаюсь с тобой. Могу изучить новую тему, вспомнить наши прошлые задачи или помочь с проектом."
    return None

def followup(q):
    return normalize(q) in {"расскажи подробнее","подробнее","а подробнее","объясни подробнее","объясни простыми словами","а простыми словами","что это значит","а дальше","что дальше","как это сделать","а как это сделать","почему","а почему"}

def prior_topic(c,exclude):
    from experience import recent_questions
    for _,q,a,date,state,origin in recent_questions(c,exclude=exclude,limit=15):
        if state not in {"done","legacy"} or origin in {"memory","conversation","recall","error","project"} or followup(q):continue
        from study import request_topic
        topic=request_topic(q) if origin=="study" else q
        if topic:return topic
    return None
