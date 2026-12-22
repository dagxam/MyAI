"""Text conversation routing with local profile and context, no simulated feelings."""
import re
from reasoning import normalize

GREETING_WORDS=("ассалам алейкум","салам алейкум","добрый день","доброе утро","добрый вечер",
                "здравствуйте","здравствуй","приветик","привет","превет","салам","здорово")
MOOD_QUESTION=r"(?:как дела|как у тебя дела|как твои дела|как ты|как ты поживаешь|как поживаешь|как настроение|как у тебя настроение|как жизнь|как сам|как сама|как себя чувствуешь|как у тебя все|ну как ты)"
ACTIVITY_QUESTION=r"(?:что делаешь|что ты делаешь|чем занят|чем ты занят|что нового|как работаешь|чем занимаешься|чем ты занимаешься)"
PURPOSE_QUESTIONS={"зачем ты","зачем ты нужен","зачем ты создан","зачем тебя создали","почему тебя создали",
                    "для чего ты","для чего ты нужен","для чего тебя создали","какая у тебя задача",
                    "какое у тебя назначение","какая твоя цель","зачем ты существуешь","в чем твоя задача"}
CAPABILITY_QUESTIONS={"что ты умеешь","что умеешь","что ты можешь","что можешь","твои возможности","что ты умеешь делать",
                      "чем ты можешь помочь","как ты учишься","как ты обучаешься","как ты устроен","как ты работаешь"}
WHO_QUESTIONS={"кто ты","ты кто","кто ты такой","ты кто такой","кто ты такая","ты кто такая","кто ты вообще","ты кто вообще","расскажи о себе","ты человек"}
NAME_QUESTIONS={"как тебя зовут","как тебя звать","твое имя","как твое имя","как к тебе обращаться","какое у тебя имя","тебя как зовут","тебя как звать","как тебя зовут сейчас","как тебя называют"}
IDENTITY_QUESTIONS=(WHO_QUESTIONS-{"ты человек"})|NAME_QUESTIONS
CAPABILITY_QUESTIONS|={"ты что умеешь","ты что можешь","а что ты умеешь","что ты умеешь делать","что ты умеешь"}
PURPOSE_QUESTIONS|={"ты зачем нужен","ты для чего","а зачем ты нужен","для чего ты создан"}

def _one_edit(a,b):
    if a==b:return 0
    if min(len(a),len(b))<3 or abs(len(a)-len(b))>1:return 9
    if len(a)==len(b):
        different=[i for i,(x,y) in enumerate(zip(a,b)) if x!=y]
        return 1 if len(different)==1 or (len(different)==2 and different[1]==different[0]+1 and a[different[0]]==b[different[1]] and a[different[1]]==b[different[0]]) else 9
    short,long=(a,b) if len(a)<len(b) else (b,a)
    return 1 if any(long[:i]+long[i+1:]==short for i in range(len(long))) else 9

def basic_intent(key):
    """Small reversible typo tolerance only for harmless conversational intent."""
    groups={"who":WHO_QUESTIONS-{"ты человек"},"name":NAME_QUESTIONS,
            "purpose":PURPOSE_QUESTIONS,"capability":CAPABILITY_QUESTIONS}
    key=normalize(key)
    for intent,aliases in groups.items():
        if key in aliases:return intent
    words=key.split()
    if not 2<=len(words)<=6:return None
    # Require exact roles/short words; never rewrite factual names or commands.
    # At most two one-character errors in otherwise similar complete phrases.
    matches=[]
    for intent,aliases in groups.items():
        for alias in aliases:
            target=alias.split()
            if len(words)!=len(target):continue
            distances=[_one_edit(a,b) for a,b in zip(words,target)]
            if max(distances)<=1 and sum(distances)<=min(2,len(words)-1):
                matches.append((sum(distances),intent))
    if not matches:return None
    smallest=min(n for n,_ in matches)
    best={i for n,i in matches if n==smallest}
    return next(iter(best)) if len(best)==1 else None


def basic_role_reply(key):
    intent=basic_intent(key)
    if intent=="purpose":
        return ("Я нужен, чтобы помогать тебе с вопросами и задачами.","Моя задача — учиться и помогать тебе."),("Могу изучать разрешённые материалы и запоминать твои уточнения.","Буду постепенно накапливать знания и опыт.")
    if intent=="capability":
        return ("Я учусь на разрешённых материалах и исправлениях.","Могу искать ответы в своей памяти, учиться и решать простые задачи."),("Если чего-то не знаю, уточню у тебя.","Работаю локально; интернет доступен только с разрешения.")
    return None


def greeting_parts(key,assistant_name):
    """Split only a recognized greeting; leave the substantive remainder intact."""
    names=tuple(dict.fromkeys(x for x in (normalize(assistant_name),"myai") if x))
    for greeting in GREETING_WORDS:
        for form in (greeting,*(greeting+" "+n for n in names),*(n+" "+greeting for n in names)):
            if key==form:return greeting,""
            if key.startswith(form+" "):
                remainder=key[len(form)+1:]
                for name in names:
                    if remainder.startswith(name+" "):remainder=remainder[len(name)+1:]
                    if remainder.endswith(" "+name):remainder=remainder[:-len(name)-1]
                return greeting,remainder
    return "",key

def reply(c,q,data=None,previous=""):
    from phrasing import choose,preference
    changed=preference(c,q)
    if changed:return changed
    key=normalize(q)
    name=c.execute("SELECT value FROM profile_memory WHERE subject='name'").fetchone()
    address=", "+name[0] if name and len(name[0])<=40 else ""
    def say(starts,ends=("",)):
        return choose(c,q,starts,ends,data,previous)
    greeting_word,remainder=greeting_parts(key,identity_name(c))
    if greeting_word and (not remainder or re.fullmatch(MOOD_QUESTION,remainder) or re.fullmatch(ACTIVITY_QUESTION,remainder) or basic_intent(remainder) in {"who","name"} or basic_role_reply(remainder)):
        from curiosity import greeting
        starts=("Привет"+address+"!","Здравствуй"+address+"!","Приветствую"+address+"!")
        if "салам" in greeting_word:starts=("Ва алейкум ассалам"+address+"!","Салам"+address+"!")
        intro=greeting(c)
        if basic_intent(remainder) in {"who","name"}:
            response=identity(c,remainder,previous,data)
            if response:return say(tuple(g+" "+response for g in starts),(intro.strip(),) if intro else ("",))
        role=basic_role_reply(remainder)
        if role:
            openings,ends=role
            return say(tuple(g+" "+m for g in starts for m in openings),(intro.strip(),) if intro else ends)
        if re.fullmatch(MOOD_QUESTION,remainder):
            openings=tuple(g+" "+m for g in starts for m in ("Всё в порядке, готов учиться.","Я на связи и готов работать.","Готов продолжить обучение."))
            return say(openings,(intro.strip(),) if intro else ("А как ты?","Как у тебя дела?","Что нового у тебя?"))
        if re.fullmatch(ACTIVITY_QUESTION,remainder):
            openings=tuple(g+" "+m for g in starts for m in ("Сейчас общаюсь с тобой.","Готов изучать новое."))
            return say(openings,(intro.strip(),) if intro else ("Чем займёмся?","Что будем изучать?"))
        return starts[0]+intro if intro else say(starts,("О чём сегодня поговорим?","Чем займёмся?","Что хочешь обсудить?"))
    role=basic_role_reply(key)
    if role:return say(*role)
    if re.fullmatch(MOOD_QUESTION+r"(?: myai)?",key):
        return say(("Я готов работать и учиться.","Я на связи и могу продолжать обучение.","Могу продолжить наши задачи."),("А у тебя как дела?","А у тебя что нового?","А у тебя какие планы?"))
    if re.fullmatch(r"(?:спасибо(?: большое)?|большое спасибо|благодарю|спасибочки)(?: тебя| тебе)?",key):
        return say(("Пожалуйста"+address+"!","Пожалуйста"+address+", обращайся!"),("Если хочешь, продолжим.","Обращайся.",""))
    if key in {"пока","до свидания","до встречи","спокойной ночи"}:
        return say(("До встречи!","Пока"+address+"!","До следующего разговора!"),("Наш разговор сохранён.",""))
    if key in {"кто ты","расскажи о себе","как тебя зовут","твое имя","как твое имя"}:
        return say(("Я MyAI, твой локальный помощник.","Я локальный помощник MyAI."),("Запоминаю разговоры, изучаю материалы и учусь решать задачи.",))
    if key in {"можешь помочь","помоги мне","ты можешь мне помочь","мне нужна помощь","я хочу поговорить","давай поговорим","поговорим"}:
        return say(("Конечно.","Давай разберёмся.","Я на связи."),("Расскажи, что тебя интересует.","С чего начнём?","Какая перед тобой задача?"))
    if key in {"ты человек","ты живой","ты настоящий человек","ты живой человек","у тебя есть чувства","у тебя есть сознание"}:
        return say(("Я программа, а не человек.","Я локальный искусственный интеллект."),("У меня нет человеческих чувств или сознания, но я могу учиться и поддерживать разговор.",))
    if key in {"молодец","отлично","хорошо","понятно","класс","супер","отличная работа","спасибо молодец"}:
        return say(("Хорошо!","Понял.","Отлично."),("Что будем делать дальше?","Продолжим?",""))
    if key in {"что делаешь","что ты делаешь","чем занят","чем ты занят"}:
        return say(("Сейчас общаюсь с тобой.","Сейчас отвечаю на твои вопросы."),("Могу изучить новую тему или вспомнить наши задачи.","Хочешь, продолжим обучение?"))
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

def identity_name(c):
    row=c.execute("SELECT value FROM profile_memory WHERE subject='assistant_name'").fetchone()
    return row[0] if row else "MyAI"

def identity(c,q,previous="",data=None):
    """Resolve speaker roles and local profile facts before online lookup."""
    from experience import now
    text=q.strip().rstrip(".! ").strip()
    key=normalize(text)
    name=identity_name(c)
    def read(subject):
        row=c.execute("SELECT value FROM profile_memory WHERE subject=?",(subject,)).fetchone()
        return row[0] if row else None
    def write(subject,value):
        c.execute("INSERT OR REPLACE INTO profile_memory VALUES (?,?,?)",(subject,value,now()))
    def forget(subject):
        c.execute("DELETE FROM profile_memory WHERE subject=?",(subject,))
    custom=read("assistant_name")
    user=read("name")
    intent=basic_intent(key)
    if intent=="who":
        from phrasing import choose
        return choose(c,q,(f"Меня зовут {name}. Я твой локальный помощник.",f"Я {name}, твой обучаемый помощник."),("",),data,previous)
    if intent=="name":
        from phrasing import choose
        return choose(c,q,(f"Меня зовут {name}.",f"Моё имя — {name}."),("",),data,previous)
    role=basic_role_reply(key)
    if role:
        from phrasing import choose
        return choose(c,q,*role,data,previous)
    if key in {"забудь свое имя","сбрось свое имя","верни имя myai","забудь как я тебя назвал"}:
        forget("assistant_name")
        return "Снова буду представляться как MyAI. Старые сообщения остались в истории."
    if key in {"забудь мое имя","забудь как меня зовут"}:
        forget("name")
        return "Убрал твоё имя из профиля. Старые сообщения остались в истории."
    if key in {"как нас зовут","как зовут нас обоих","как зовут тебя и меня","как зовут меня и тебя"}:
        return "Меня зовут "+name+(". Тебя зовут "+user+"." if user else ". А как зовут тебя?")
    if key in {"почему тебя так зовут","кто дал тебе имя","кто тебя так назвал","кто тебя назвал","откуда у тебя имя","почему у тебя такое имя"} or (
        key in {"почему","а почему"} and normalize(previous) in {"как тебя зовут","твое имя","у тебя есть имя","кто ты"}):
        return ("Ты дал мне имя "+name+" в нашем разговоре." if custom else "MyAI — название программы. Ты можешь выбрать мне другое имя.")
    if key in {"а тебя","а ты","а твое","а у тебя"} and re.search(r"\b(?:имя|зовут|звать)\b",normalize(previous)):
        return "Меня зовут "+name+"."
    if key in {"а меня","а мое","а у меня"} and re.search(r"\b(?:имя|зовут|звать)\b",normalize(previous)):
        return "Тебя зовут "+user+"." if user else "Пока я не знаю твоего имени. Как тебя зовут?"
    if key in {"как меня зовут","ты помнишь мое имя","какое у меня имя","помнишь как меня зовут"}:
        return "Тебя зовут "+user+"." if user else "Пока я не знаю твоего имени. Как тебя зовут?"
    if re.fullmatch(r"(?:скажи |а )?(?:у тебя е(?:с|сс)?ть имя|есть ли у тебя имя|есть у тебя имя|у тебя имя есть|у тебя есть свое имя|у тебя есть какое нибудь имя)",key):
        return ("Да, меня зовут "+name+"." if custom else "Можешь звать меня MyAI. Личного имени у меня пока нет. Как хочешь меня назвать?")
    if key in {"кто ты","расскажи о себе","как тебя зовут","как тебя звать","как тебя теперь зовут","как теперь тебя зовут","как мне тебя называть","как тебя называть","как твое имя","какое у тебя имя","твое имя","ты помнишь свое имя","как я тебя назвал","какое имя я тебе дал","как тебя зовут сейчас","помнишь как тебя зовут"}:
        return "Меня зовут "+name+(". Я твой локальный помощник." if key in {"кто ты","расскажи о себе"} else ".")
    if key in {"привет "+normalize(name),"здравствуй "+normalize(name),normalize(name)+" привет"}:
        from phrasing import choose
        address=", "+user if user else ""
        return choose(c,q,("Привет"+address+"!","Здравствуй"+address+"!"),("Чем займёмся?","Что хочешь обсудить?","Какую задачу разберём?"),data,previous)
    if key in {"хочу дать тебе имя","давай я дам тебе имя","можно я дам тебе имя","я хочу дать тебе имя","хочу тебя переименовать"}:
        return "Какое имя ты хочешь мне дать? Напиши «Твоё имя будет …»."
    assign=re.fullmatch(r"(?:запомни[, ]+(?:что )?)?(?:тво[её] (?:новое )?имя(?: теперь)?(?: будет)?|(?:теперь )?тебя (?:теперь )?(?:будут звать|будет звать|зовут|звать)|(?:я )?буду (?:тебя звать|звать тебя|называть тебя)|назову тебя|давай (?:назов[её]м тебя|тебя будут звать)|переименуй себя в|пусть тебя зовут)\s*[:=—-]?\s+(.+)",text,re.I)
    if assign:
        value=assign[1].strip(' «»"')
        if "?" in text or normalize(value).startswith(("или ","как ","какое ")):
            return ("Да, меня зовут "+name+"." if normalize(value)==normalize(name) else "Сейчас меня зовут "+name+". Хочешь поменять имя? Напиши «Твоё имя будет …».")
        if not re.fullmatch(r"[а-яёa-z][а-яёa-z0-9-]{0,23}(?: [а-яёa-z][а-яёa-z0-9-]{0,23}){0,2}",value,re.I) or normalize(value).split()[0] in {"не","как","какое","будет","теперь","будешь","будут","должен","буду","можешь","уже","умеешь"}:
            return "Какое имя мне запомнить? Напиши, например, «Твоё имя будет Арсен»."
        if normalize(value)==normalize(name):return "Да, меня уже зовут "+name+"."
        write("assistant_name",value)
        return "Договорились"+(", "+user if user else "")+"! Теперь меня зовут "+value+"."
    comparison=re.fullmatch(r"(?:у нас одинаков(?:ый|ая|ое|ые)|совпадают ли наши|сравни наши) (.+)",key)
    if comparison:
        field=comparison[1]
        left,right=read("user."+field),read("assistant."+field)
        if not left or not right:return "Для сравнения нужны оба значения. Уточни, что записать для каждого из нас."
        same=left.casefold()==right.casefold()
        return ("Да, у нас совпадает значение — "+left+"." if same else "Значения разные. У тебя — "+left+", у меня — "+right+".")
    removal=re.fullmatch(r"забудь (мой|моя|мое|мои|твой|твоя|твое|твои|свой|своя|свое|свои) (.+)",key)
    if removal:
        subject=("user." if removal[1].startswith("м") else "assistant.")+removal[2]
        if read(subject):
            forget(subject)
            return "Убрал значение из профиля. История сохранилась."
    # User-defined properties belong to separate speaker profiles.
    m=re.fullmatch(r"(мо[йяеё]|мои|тво[йяеё]|твои)\s+([а-яёa-z -]{2,45}?)\s*(?:[:=—]|\s+-\s+)\s*([^?!\n]{1,120})",text,re.I)
    if m:
        who="user" if m[1].lower().startswith("м") else "assistant"
        field=normalize(m[2])
        if field in {"имя","видеокарта","модель ноутбука"} or not field:return None
        from privacy import sensitive
        if sensitive(text):return "Не буду добавлять возможный секрет в профиль."
        write(who+"."+field,m[3].strip())
        return "Запомнил. "+m[1].capitalize()+" "+m[2]+" — "+m[3]+"."
    m=re.fullmatch(r"(?:како[йея]|какие|назови|напомни) (мо[йяе]|мои|тво[йяе]|твои) (.+)",key)
    if m:
        field=m[2]
        if field in {"имя","видеокарта","модель ноутбука"}:return None
        own=m[1].startswith("т")
        value=read(("assistant." if own else "user.")+field)
        label=("Мо"+m[1][3:] if own else "Тво"+m[1][2:])
        if value:return label+" "+field+" — "+value+"."
        return "Пока у меня нет таких данных. Можешь написать «"+m[1]+" "+field+" — …»."
    return None
