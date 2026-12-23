"""Portable, bounded turn-based game learning. Rules are data, never code.

Two reusable engines are included: word chains and counting races. New names,
lexicons and numeric rules can be taught without editing the program.
"""
import json
import re
from reasoning import normalize
from experience import now
from privacy import sensitive
from phrasing import choose

CITY_SEED=("Москва","Архангельск","Казань","Новосибирск","Калуга","Астрахань","Нижний Новгород","Дербент","Тверь","Рязань","Нальчик","Киров","Владимир","Ростов","Вологда","Анапа","Сочи","Иркутск","Краснодар","Рига","Алматы","Ярославль","Липецк","Курск")

def setup(c):
    c.execute("""CREATE TABLE IF NOT EXISTS game_rules(
        name TEXT PRIMARY KEY,title TEXT,rules TEXT,spec TEXT,confirmed INTEGER)""")
    c.execute("""CREATE TABLE IF NOT EXISTS game_words(
        game TEXT,word TEXT,source TEXT,PRIMARY KEY(game,word))""")
    c.execute("""CREATE TABLE IF NOT EXISTS game_sessions(
        id INTEGER PRIMARY KEY,name TEXT,state TEXT,outcome TEXT,updated TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS game_moves(
        game_id INTEGER,turn INTEGER,actor TEXT,move TEXT,PRIMARY KEY(game_id,turn))""")

def spec_for(title,rules):
    t=normalize(rules)
    if "последн" in t and "букв" in t and ("начина" in t or "перв" in t):
        return {"mode":"chain","category":"city" if "город" in t or normalize(title)=="города" else "word"}
    # A finite counting race: a goal and a legal range are mandatory.
    span=re.search(r"\b(?:от 1 до|прибавлять 1 (?:\d+ )?до) (\d{1,2})\b",t)
    # "от 1 до 3 ... цель 17": the upper bound of a move is not the goal.
    without_range=t[:span.start()]+" "+t[span.end():] if span else t
    target=re.search(r"\b(?:до|достиг(?:нуть|ает|ший)|достичь|цель) (\d{1,3})\b",without_range)
    if re.search(r"\b(?:проигр\w*|не|нельзя|кроме|только)\b",t):return None
    if target and span and ("прибав" in t or "плюс" in t) and ("выигр" in t or "побед" in t):
        n,k=int(target[1]),int(span[1])
        if 2<=n<=300 and 1<=k<=min(n,20):return {"mode":"count","target":n,"max":k}
    return None

def teach(c,title,rules,confirmed=True):
    setup(c);name=normalize(title)
    spec=spec_for(title,rules)
    if not name or len(name)>90 or len(rules)>4000 or sensitive(title+rules):return None
    prior=c.execute("SELECT spec,confirmed FROM game_rules WHERE name=?",(name,)).fetchone()
    if prior and prior[1]:
        if not spec or not confirmed:return None
        if json.loads(prior[0])!=spec:
            # Changing from a chain to a race cannot reinterpret the old board.
            c.execute("UPDATE game_sessions SET outcome='stopped' WHERE name=? AND outcome='active'",(name,))
    c.execute("INSERT OR REPLACE INTO game_rules VALUES (?,?,?,?,?)",
              (name,title,rules,json.dumps(spec,ensure_ascii=False),int(confirmed and bool(spec))))
    return spec

def seed(c):
    setup(c)
    if not c.execute("SELECT 1 FROM game_rules WHERE name='города'").fetchone():
        rules="Каждый следующий город начинается с последней буквы предыдущего города. Повторять нельзя."
        teach(c,"Города",rules)
        for word in CITY_SEED:add_word(c,"города",word,"начальные учебные примеры")

def add_word(c,name,word,source="user"):
    clean=word.strip()
    if not re.fullmatch(r"[а-яёa-z][а-яёa-z -]{1,60}",clean,re.I) or sensitive(clean):return False
    c.execute("INSERT OR IGNORE INTO game_words VALUES (?,?,?)",(name,clean,source))
    return True

def last_letter(word):
    key=normalize(word).replace(" ","")
    return key.rstrip("ьъы")[-1:] or key[-1:]

def active(c):
    return c.execute("SELECT id,name,state FROM game_sessions WHERE outcome='active' ORDER BY id DESC LIMIT 1").fetchone()

def log_move(c,ident,actor,move):
    turn=c.execute("SELECT coalesce(max(turn),0)+1 FROM game_moves WHERE game_id=?",(ident,)).fetchone()[0]
    c.execute("INSERT INTO game_moves VALUES (?,?,?,?)",(ident,turn,actor,str(move)))

def store(c,ident,state,outcome="active"):
    c.execute("UPDATE game_sessions SET state=?,outcome=?,updated=? WHERE id=?",(json.dumps(state,ensure_ascii=False),outcome,now(),ident))

def choose_word(c,name,state,data):
    used=set(state.get("used",[]));letter=last_letter(state.get("last",""))
    words=[w for w, in c.execute("SELECT word FROM game_words WHERE game=? LIMIT 2000",(name,))]
    legal=[w for w in words if normalize(w) not in used and (not letter or normalize(w).startswith(letter))]
    if not legal:return None
    # Prefer moves with few known opponent replies, and use earlier wins as
    # positive experience (without pretending unfamiliar words are invalid).
    scores={}
    for move,outcome in c.execute("""SELECT m.move,s.outcome FROM game_moves m JOIN game_sessions s ON s.id=m.game_id
        WHERE s.name=? AND m.actor='assistant' AND s.outcome IN ('win','loss') LIMIT 1000""",(name,)):
        scores[normalize(move)]=scores.get(normalize(move),0)+(1 if outcome=="win" else -1)
    def score(w):
        nxt=last_letter(w)
        possible=sum(normalize(x) not in used and x!=w and normalize(x).startswith(nxt) for x in words)
        return scores.get(normalize(w),0)*.2-possible*.1
    legal.sort(key=score,reverse=True)
    return choose(c,"Игровой ход: "+state.get("last",""),legal[:8],data=data)

def assistant_turn(c,ident,name,state,spec,data=None):
    if spec["mode"]=="chain":
        word=choose_word(c,name,state,data)
        if not word:
            store(c,ident,state,"loss")
            return "Пока не нашёл допустимого слова в своей игровой памяти. Ты выиграл этот раунд. Можешь научить меня ещё словам."
        state["last"]=word;state["used"].append(normalize(word))
        log_move(c,ident,"assistant",word);store(c,ident,state)
        return f"Мой ход: {word}. Тебе слово на «{last_letter(word).upper()}»."
    total=state["total"];remaining=spec["target"]-total;k=spec["max"]
    # Backward strategy derived from supplied rules, not a stored answer.
    amount=min(remaining,remaining%(k+1) or 1)
    total+=amount;state["total"]=total
    log_move(c,ident,"assistant",amount)
    store(c,ident,state,"win" if total==spec["target"] else "active")
    return f"Прибавляю {amount}, теперь {total}." +(" Достиг цели — я выиграл." if total==spec["target"] else f" Твой ход: от 1 до {k}.")

def start(c,title,data):
    seed(c);name=normalize(title)
    row=c.execute("SELECT spec,confirmed FROM game_rules WHERE name=?",(name,)).fetchone()
    if not row or not row[1]:
        return "Пока не знаю законченных правил игры «"+title+"». Научи меня: «Правила игры "+title+": …»; если это цепочка слов, добавь слова, а для числовой игры укажи цель, допустимый ход и победителя.",False
    spec=json.loads(row[0])
    c.execute("UPDATE game_sessions SET outcome='stopped' WHERE outcome='active'")
    state={"used":[],"last":""} if spec["mode"]=="chain" else {"total":0}
    ident=c.execute("INSERT INTO game_sessions(name,state,outcome,updated) VALUES (?,?,?,?)",(name,json.dumps(state),"active",now())).lastrowid
    intro=f"Начинаем «{title}» по изученным правилам. "
    if spec["mode"]=="chain":
        if not c.execute("SELECT 1 FROM game_words WHERE game=?",(name,)).fetchone():
            store(c,ident,state,"stopped")
            return intro+"Мне пока нужны слова. Напиши «Слова игры "+title+": слово, слово…».",False
        return intro+assistant_turn(c,ident,name,state,spec,data),False
    return intro+f"Счёт 0. Цель {spec['target']}; прибавлять от 1 до {spec['max']}. Напиши «Ход: 1» или другое допустимое число.",False

def handle(c,q,data=None):
    setup(c)
    m=re.fullmatch(r"\s*правила игры\s+([^:\n]{1,90})\s*:\s*(.+)",q,re.I|re.S)
    if m:
        if sensitive(m[1]+m[2]):return "Не буду сохранять правила с возможными секретными данными.",False
        spec=teach(c,m[1].strip(),m[2].strip())
        if not spec:return "Пока не понял, как проверить допустимый ход и победу. Уточни эти правила. Я не стану угадывать.",False
        return "Изучил правила игры «"+m[1].strip()+"». Можешь сказать «Сыграем в "+m[1].strip()+"».",True
    m=re.fullmatch(r"\s*(?:слова игры|города игры)\s+([^:\n]{1,90})\s*:\s*(.+)",q,re.I|re.S)
    if m:
        name=normalize(m[1]);count=sum(add_word(c,name,w) for w in re.split(r"[,;\n]+",m[2])[:100])
        return f"Сохранил {count} учебных слов для «{m[1].strip()}».",bool(count)
    m=re.fullmatch(r"\s*(?:давай сыграем в|сыграем в|играй в|поиграем в|начни игру)\s+(.+?)\s*[.!?]?",q,re.I)
    if m:return start(c,m[1].strip(),data)
    if normalize(q) in {"закончи игру","останови игру","хватит играть"}:
        row=active(c)
        if row:store(c,row[0],json.loads(row[2]),"stopped")
        return "Игра остановлена. Сохранил сыгранные ходы.",False
    m=re.fullmatch(r"\s*(?:ход|мой ход)\s*:\s*(.+)",q,re.I)
    if not m:return None,False
    row=active(c)
    if not row:return "Нет активной игры. Напиши «Сыграем в …».",False
    ident,name,raw=row;state=json.loads(raw)
    spec=json.loads(c.execute("SELECT spec FROM game_rules WHERE name=?",(name,)).fetchone()[0])
    word=m[1].strip()
    if spec["mode"]=="chain":
        k=normalize(word);letter=last_letter(state["last"])
        if not k.startswith(letter) or k in state["used"]:
            return f"Этот ход не подходит: нужно новое слово на «{letter.upper()}».",False
        if not any(normalize(w)==k for w, in c.execute("SELECT word FROM game_words WHERE game=?",(name,))):
            return "Этого слова нет в моей проверенной игровой памяти. Если оно допустимо, добавь его командой «Слова игры "+name+": "+word+"», затем повтори ход.",False
        state["last"]=word;state["used"].append(k)
        log_move(c,ident,"user",word)
    else:
        if not re.fullmatch(r"[0-9]{1,3}",word) or not 1<=int(word)<=spec["max"] or state["total"]+int(word)>spec["target"]:
            return "Недопустимый ход. Необходимо прибавить число в разрешённом диапазоне и не превысить цель.",False
        state["total"]+=int(word);log_move(c,ident,"user",word)
        if state["total"]==spec["target"]:
            store(c,ident,state,"loss");return "Ты достиг цели и выиграл. Сохранил опыт партии.",True
    return assistant_turn(c,ident,name,state,spec,data),True

def requested(q):
    m=re.fullmatch(r"\s*(?:изучи игру|научись игре|научись играть в|изучи как играть в)\s+(.+?)\s*[.!?]?",q,re.I)
    return m[1].strip() if m else None

def find_rules(c,title):
    seed(c)
    old=c.execute("SELECT title,rules,confirmed FROM game_rules WHERE name=?",(normalize(title),)).fetchone()
    if old and old[2]:return "Я уже изучил правила «"+old[0]+"»: "+old[1].rstrip(".")+". Можем сыграть."
    from study import records
    sources=[(p,body) for p,body in c.execute("SELECT path,substr(body,1,60000) FROM documents LIMIT 80")]
    sources.extend((source,body) for source,_,body in records(c))
    for source,body in sources:
        if normalize(title) not in normalize(body[:16000]) and normalize(title) not in normalize(source):continue
        spec=spec_for(title,body)
        if spec:
            summary=(("Каждый город начинается с последней буквы предыдущего; повторять нельзя." if spec["category"]=="city" else "Каждое слово начинается с последней буквы предыдущего; повторять нельзя.") if spec["mode"]=="chain" else
                f"Цель — достичь {spec['target']}, за ход прибавлять от 1 до {spec['max']}, выигрывает достигший цели.")
            teach(c,title,summary,False)
            return "Нашёл возможные правила в материале «"+source+"»: "+summary+" Подтверди или уточни: «Правила игры "+title+": "+summary+"»."
    return None

def training_examples(c):
    setup(c)
    for title,rules in c.execute("SELECT title,rules FROM game_rules WHERE confirmed=1 LIMIT 100"):
        yield "Какие правила игры "+title+"?",rules

    for name,word in c.execute("SELECT game,word FROM game_words WHERE source='user' ORDER BY rowid DESC LIMIT 200"):
        yield "Какое слово добавлено в игру "+name+"? "+word,word
    for ident,title,outcome in c.execute("SELECT id,name,outcome FROM game_sessions WHERE outcome IN ('win','loss') ORDER BY id DESC LIMIT 50"):
        moves=c.execute("SELECT actor,move FROM game_moves WHERE game_id=? ORDER BY turn LIMIT 20",(ident,)).fetchall()
        if moves:yield "Как закончилась учебная партия игры "+title+"?",("Мои сохранённые ходы: "+", ".join(move for actor,move in moves if actor=="assistant")+". Итог партии: "+("победа" if outcome=="win" else "проигрыш")+". Это опыт конкретной партии.")
