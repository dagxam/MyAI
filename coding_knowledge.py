"""Small learned coding skills from explicit documents and pasted examples.

Never executes source code or embeds arbitrary learned values in generated
code. It requires a recorded example of the requested CSS/HTML mechanism.
"""
from pathlib import Path
import re
from reasoning import normalize
from experience import now

PROPS={"color":"цвет текста","background-color":"цвет фона страницы","font-size":"размер текста"}
COLOR_STEMS={"красн":"red","син":"blue","зелен":"green","черн":"black","бел":"white","желт":"yellow",
             "фиолетов":"purple","оранжев":"orange","розов":"pink","сер":"gray","коричнев":"brown",
             "бежев":"beige","голуб":"skyblue","бирюзов":"turquoise","золот":"gold","прозрачн":"transparent"}
COLOR_END=r"(?:ый|ий|ой|ая|яя|ое|ее|ые|ие|ую|юю|ого|его|ому|ему|ым|им|ыми|ими|ых|их|ом|ем|ей)"
SAFE_COLOR=r"(?:#[0-9a-f]{3,8}|[a-z]{3,20})"
def setup(c):
    c.execute("""CREATE TABLE IF NOT EXISTS learned_code(
        property TEXT,example TEXT,source TEXT,PRIMARY KEY(property,source,example))""")

def extract_examples(body):
    found=[]
    for prop in PROPS:
        pattern=rf"(?<![\w-]){re.escape(prop)}\s*:\s*([^;}}\n<]{{1,60}})"
        for m in re.finditer(pattern,body,re.I):
            value=m[1].strip().rstrip(chr(32)+chr(34)+chr(39))
            if prop in ("color","background-color") and not re.fullmatch(SAFE_COLOR,value,re.I):continue
            if prop=="font-size" and not re.fullmatch(r"\d{1,3}(?:px|em|rem|%)",value,re.I):continue
            found.append((prop,value))
            if len(found)>100:break
    for m in re.finditer(r"""<font\s+[^>]*\bcolor\s*=\s*["']?([#\w]+)""",body,re.I):
        if re.fullmatch(SAFE_COLOR,m[1],re.I):found.append(("font-color",m[1]))
    # Explicit educational description without unsafe execution.
    if re.search(r"\bfont\s+color\b.{0,80}(?:цвет текста|цвет шрифта)",body,re.I):
        found.append(("font-color","red"))
    return list(dict.fromkeys(found))

def sync(c):
    setup(c)
    c.execute("DELETE FROM learned_code")
    from pathlib import PureWindowsPath
    rows=[(path,body) for path,body in c.execute("SELECT path,substr(body,1,160000) FROM documents LIMIT 120") if not PureWindowsPath(path).is_absolute() and not path.startswith("/")]
    from local_study import setup as local_setup
    local_setup(c)
    rows.extend(c.execute("SELECT path,substr(body,1,160000) FROM local_lessons LIMIT 100"))
    from study import setup as study_setup
    study_setup(c)
    rows.extend(c.execute("SELECT url,substr(body,1,80000) FROM study_materials WHERE kind IN ('official','article') LIMIT 100"))
    from code_syntax import setup as syntax_setup,extract as syntax_extract
    syntax_setup(c);c.execute("DELETE FROM learned_syntax")
    for source,body in rows:
        for language,structure,example in syntax_extract(source,body):
            c.execute("INSERT OR IGNORE INTO learned_syntax VALUES (?,?,?,?)",(language,structure,example,source))
        for prop,value in extract_examples(body):
            c.execute("INSERT OR IGNORE INTO learned_code VALUES (?,?,?)",(prop,value,source))

def requested(q):
    text=normalize(q)
    if not re.search(r"\b(?:создай|сделай|напиши|сгенерируй)\b",text):return None
    button=bool(re.search(r"\bкнопк[а-я]*\b",text))
    if not button and not re.search(r"\b(?:html|css|код|страницу)\b",text):return None
    if re.search(r"\b(?:фон|фона|цвет страницы|background color)\b",text):return "background-color"
    if re.search(r"\b(?:цвет текста|цвет шрифта|цвет букв|color)\b",text):return "color"
    if re.search(r"\b(?:размер текста|размер шрифта|font size)\b",text):return "font-size"
    if button:return "background-color"
    return None

def goal_value(q,prop):
    """Derive the requested result from the task, never from a learned example."""
    from code_practice import COLORS as css_names,validate
    text=normalize(q)
    if re.search(r"\b(?:не|кроме|без)\b",text):
        return None,"Уточни, какой именно результат нужен, а не только какой исключить."
    if prop=="font-size":
        values=re.findall(r"(?<![\w.,])\d+(?:[.,]\d+)?\s*(?:rem|em|px|pt|%)",q,re.I)
        values=["".join(s.lower().split()) for s in values]
        hint="Уточни размер шрифта, например 16px."
    else:
        hexes=re.findall(r"#[\w]+",q)
        values=list(hexes)
        # Do not interpret 'тёмно-синий' as the unqualified 'синий'.
        if re.search(r"\b(?:светло|темно|ярко|бледно)[ -]",q.casefold().replace("ё","е")):
            return None,"Уточни оттенок: укажи CSS-название или HEX-код."
        for token in re.findall(r"(?<![#\w])[a-zа-яё]+\b",q.casefold().replace("ё","е")):
            if token in css_names:values.append(token)
            else:
                values.extend(v for stem,v in COLOR_STEMS.items() if re.fullmatch(stem+COLOR_END,token))
        hint="Уточни желаемый цвет: можешь написать CSS-название или HEX-код."
    values=list(dict.fromkeys(v.lower() for v in values))
    if len(values)==1 and validate(prop,values[0]):return values[0],""
    if values:return None,hint
    # An example is a valid default only when the user asks us to pick it.
    if re.search(r"\b(?:по образцу|как в примере|любо[йеую]+|на твой выбор|используй изученный пример|как в учебнике)\b",text):
        return None,""
    return None,hint

def generate(c,q,report=lambda s:None,cancelled=lambda:False):
    from code_practice import practice, preferred, feedback, render, clear_pending, rejected_values
    if normalize(q) in {"покажи проверенный код","покажи проверенный пример html"}:
        from code_practice import verified
        return verified(c)
    evaluation=feedback(c,q)
    if evaluation is not None:return evaluation
    prop=requested(q)
    if prop is None:return None
    clear_pending(c)
    setup(c);sync(c)
    rows=c.execute("SELECT property,example,source FROM learned_code WHERE property=? ORDER BY rowid DESC LIMIT 5",(prop,)).fetchall()
    target="button" if re.search(r"\bкнопк[а-я]*\b",normalize(q)) else None
    if not rows and prop=="color" and not target:
        rows=c.execute("SELECT property,example,source FROM learned_code WHERE property='font-color' ORDER BY rowid DESC LIMIT 5").fetchall()
    if not rows:return "Мне пока не хватает изученного примера для «"+PROPS[prop]+"». Вставь учебный фрагмент HTML/CSS, где показан этот приём, и я попробую применить его."
    value,clarification=goal_value(q,prop)
    if clarification:return clarification
    ranked=preferred(c,rows[0][0],[r[1] for r in rows])
    if value is None:
        blocked=rejected_values(c,rows[0][0])
        ranked=[v for v in ranked if v not in blocked]
        if not ranked:return "Предыдущий вариант не подошёл. Подскажи нужное значение или дай другой учебный пример."
    learned,_,source=next((r for r in rows if r[1]==ranked[0]),rows[0])
    explicit=value is not None
    value=value or ranked[0]
    if prop!="font-size" and not re.fullmatch(SAFE_COLOR,value,re.I):return "Уточни безопасное CSS-значение цвета."
    value,verification,rejected=practice(c,learned,value,ranked,explicit,report,cancelled,target)
    if value is None:return verification
    correction=("Исправил неудачный пример: "+", ".join(rejected)+" → "+value+".\n") if rejected else ""
    footer="\n"+correction+verification+". Оценить результат: «код верный» или «код неверный»."
    code=render(learned,value,target)
    if learned=="font-color":
        return "Использую изученный HTML-атрибут font color (устаревший приём).\n"+code+"\nИсточник учебного примера: "+source+footer
    return f"Применил изученный приём {prop} ({PROPS[prop]}) к новому HTML-примеру:\n\n"+code+"\nИсточник учебного приёма: "+source+footer

def training_examples(c):
    setup(c)
    for prop,example,source in c.execute("SELECT property,example,source FROM learned_code LIMIT 150"):
        label=PROPS.get(prop,"цвет текста через устаревший атрибут")
        yield f"Какой изученный приём используется для «{label}»?",f"Учебный пример: {prop}: {example}. Это изученный способ, источник должен быть проверен."
    from code_practice import training_examples as practice_examples
    yield from practice_examples(c)
    from code_syntax import setup as syntax_setup
    syntax_setup(c)
    for language,structure,example in c.execute("SELECT language,structure,example FROM learned_syntax LIMIT 150"):
        yield f"Как выглядит изученная конструкция {language}: {structure}?",example
