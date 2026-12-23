"""Bounded local practice: generated HTML/CSS only, never arbitrary user code."""
import difflib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import quote
from PIL import ImageColor
from experience import now

PROPERTIES = {"color", "background-color", "font-size", "font-color"}
COLORS = set(ImageColor.colormap) | {"transparent"}
MAX_ATTEMPTS = 3

def setup(c):
    c.execute("""CREATE TABLE IF NOT EXISTS code_trials(
        id INTEGER PRIMARY KEY, created_at TEXT, property TEXT, value TEXT,
        outcome TEXT, detail TEXT, feedback TEXT DEFAULT '')""")
    c.execute("""CREATE TABLE IF NOT EXISTS code_artifacts(
        trial_id INTEGER PRIMARY KEY, target TEXT, html TEXT NOT NULL)""")
    c.execute("CREATE TABLE IF NOT EXISTS code_pending(slot INTEGER PRIMARY KEY CHECK(slot=1), trial_id INTEGER)")

def clear_pending(c):
    setup(c)
    c.execute("DELETE FROM code_pending")

def validate(prop, value):
    if prop not in PROPERTIES or not isinstance(value, str):
        return False
    if prop == "font-size":
        return bool(re.fullmatch(r"[0-9]{1,3}(?:px|em|rem|%)", value, re.I))
    return value.lower() in COLORS or bool(re.fullmatch(r"#(?:[0-9a-f]{3}|[0-9a-f]{4}|[0-9a-f]{6}|[0-9a-f]{8})", value, re.I))

def render(prop, value, target=None):
    """Exact generated source used for both the answer and local probe."""
    if not validate(prop,value) or target not in {None,"button"}:raise ValueError("Недопустимая учебная цель CSS")
    if prop=="font-color":
        return f'<font color="{value}">Пример текста</font>'
    element=target or ("body" if prop=="background-color" else "p")
    content='<button type="button">Пример кнопки</button>' if target=="button" else '<p>Пример текста</p>'
    return (f'<!DOCTYPE html>\n<html lang="ru">\n<head>\n  <meta charset="utf-8">\n'
            f'  <style>\n    {element} {{ {prop}: {value}; }}\n  </style>\n</head>\n'
            f'<body>\n  {content}\n</body>\n</html>')

def browser_path():
    if os.name == "nt":
        for env in ("ProgramFiles(x86)", "ProgramFiles"):
            root = os.environ.get(env)
            if root:
                for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
                    path = Path(root) / rel
                    if path.is_file():
                        return str(path)
        return None
    return next((p for name in ("chromium", "chromium-browser", "google-chrome") if (p := shutil.which(name))), None)

def browser_check(prop, value, expected=None,target=None):
    """Only trusted fixed markup and test JS; no input documents, URLs or scripts.
    Fresh disposable browser profile, normal Chromium sandbox, page CSP denies
    network resources. Browser installation/network policy itself is OS-controlled.
    """
    expected=value if expected is None else expected
    if not validate(prop, value) or not validate(prop,expected) or target not in {None,"button"} or (target and prop=="font-color"):
        return "failed", "Недопустимое значение CSS"
    browser = browser_path()
    if not browser:
        return "static", "Синтаксис проверен; браузерная проверка не выполнена: Chromium/Edge не найден"
    css = "color" if prop == "font-color" else prop
    element = target or ("body" if prop=="background-color" else "p")
    # Instrument the actual generated code, never arbitrary learned documents.
    source=render(prop,value,target)
    if prop=="font-color":
        source='<!DOCTYPE html><html><head><meta charset="utf-8"></head><body>'+source+'</body></html>'
    selector = "font" if prop == "font-color" else element
    script = """
const target=document.querySelector(SELECTOR);
if(!target){document.body.setAttribute('data-myai-test','failed');}else{
const ref=document.createElement(target.tagName);
ref.style.setProperty(PROP,VALUE);
document.body.appendChild(ref);
const actual=getComputedStyle(target).getPropertyValue(PROP);
const expected=getComputedStyle(ref).getPropertyValue(PROP);
const pass=CSS.supports(PROP,VALUE)&&!!target.textContent.trim()&&actual===expected;
document.body.setAttribute('data-myai-test',pass?'passed':'failed');
}
""".replace("SELECTOR",json.dumps(selector)).replace("PROP",json.dumps(css)).replace("VALUE",json.dumps(expected))
    # Body background reference is a div (not nested body).
    script = script.replace("document.createElement(target.tagName)", "document.createElement(target.tagName==='BODY'?'DIV':target.tagName)")
    csp = '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; script-src \'nonce-myai-local-probe\'">'
    page=source.replace("<head>","<head>"+csp,1).replace("</body>",f'<script nonce="myai-local-probe">{script}</script></body>',1)
    try:
        with tempfile.TemporaryDirectory(prefix="myai-code-check-") as directory:
            result = subprocess.run([browser, "--headless=new", "--disable-background-networking",
                "--disable-default-apps", "--disable-sync", "--disable-extensions",
                "--disable-component-update", "--no-first-run", "--no-default-browser-check",
                "--host-resolver-rules=MAP * ~NOTFOUND", "--no-proxy-server",
                "--user-data-dir="+directory, "--dump-dom", "data:text/html;charset=utf-8,"+quote(page)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=8,
                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0), check=False)
        if result.returncode == 0:
            if re.search(r'<body\b[^>]*\bdata-myai-test="passed"',result.stdout):
                return "browser", "Браузер подтвердил вычисленное свойство"
            if re.search(r'<body\b[^>]*\bdata-myai-test="failed"',result.stdout):
                return "failed", "Браузер не подтвердил ожидаемое свойство"
    except (OSError, subprocess.SubprocessError):
        pass
    return "static", "Синтаксис проверен; браузерную проверку выполнить не удалось"

def record(c, prop, value, outcome, detail, target=None):
    setup(c)
    row=c.execute("INSERT INTO code_trials(created_at,property,value,outcome,detail) VALUES (?,?,?,?,?)",
              (now(),prop,value,outcome,detail))
    if outcome in {"browser","static"}:
        html=render(prop,value,target)
        c.execute("INSERT INTO code_artifacts VALUES (?,?,?)",(row.lastrowid,target,html))
        c.execute("INSERT OR REPLACE INTO code_pending VALUES(1,?)",(row.lastrowid,))
    else:clear_pending(c)

def practice(c, prop, value, alternatives=(), explicit=False, report=lambda s:None, cancelled=lambda:False,target=None):
    """Try a bounded set, never change an explicit requested value silently."""
    setup(c)
    candidates=[value]
    if not explicit:
        if prop != "font-size" and not validate(prop,value) and value.isalpha():
            candidates.extend(difflib.get_close_matches(value.lower(), sorted(COLORS), n=1, cutoff=.75))
        candidates.extend(alternatives)
    rejected=[] 
    for candidate in list(dict.fromkeys(candidates))[:MAX_ATTEMPTS]:
        if cancelled():
            return None, "Проверка отменена.", rejected
        report("Проверяю учебный пример: "+prop+": "+candidate)
        if not validate(prop,candidate):
            outcome,detail="failed","Недопустимое значение CSS"
        else:
            opts={}
            if explicit:opts["expected"]=value
            if target:opts["target"]=target
            outcome,detail=browser_check(prop,candidate,**opts)
        if cancelled():return None,"Проверка отменена.",rejected
        record(c,prop,candidate,outcome,detail,target)
        if outcome != "failed":
            return candidate, detail, rejected
        rejected.append(candidate)
    return None,"Не удалось подтвердить результат. Подскажи правильное значение или дай рабочий пример.",rejected

def verified(c):
    """Only return the saved source of the actual successful probe."""
    setup(c)
    row=c.execute("""SELECT a.html,t.feedback FROM code_artifacts a
        JOIN code_trials t ON t.id=a.trial_id
        WHERE t.outcome='browser' AND t.feedback!='incorrect'
        AND NOT EXISTS (SELECT 1 FROM code_trials newer WHERE newer.id>t.id
            AND newer.property=t.property AND newer.value=t.value
            AND (newer.feedback='incorrect' OR newer.outcome='failed'))
        ORDER BY t.id DESC LIMIT 1""").fetchone()
    if not row:return "Пока нет кода, подтверждённого локальным браузером."
    return ("Браузер и пользователь подтвердили пример." if row[1]=="correct" else
            "Браузер подтвердил свойство.")+"\n"+row[0]

def preferred(c, prop, examples):
    setup(c)
    seen={v:(outcome,feedback) for v,outcome,feedback in c.execute(
        "SELECT value,outcome,feedback FROM code_trials WHERE property=? ORDER BY id", (prop,))}
    def rank(v):
        outcome,feedback=seen.get(v,("",""))
        return 0 if feedback=="incorrect" or outcome=="failed" else 3 if outcome=="browser" or feedback=="correct" else 2 if outcome=="static" else 1
    remembered=[v for v,(outcome,feedback) in seen.items()
                if validate(prop,v) and outcome in {"browser","static"} and feedback!="incorrect"]
    return sorted(list(dict.fromkeys([*examples,*remembered])),key=rank,reverse=True)

def rejected_values(c,prop):
    setup(c)
    last={v:f for v,f in c.execute("SELECT value,feedback FROM code_trials WHERE property=? ORDER BY id",(prop,))}
    return {v for v,f in last.items() if f=="incorrect"}

def feedback(c, q):
    key = q.strip().lower().rstrip(".!")
    if key not in {"код верный","код правильный","код неверный","код неправильный","код не работает","код работает"}:
        return None
    setup(c)
    row=c.execute("SELECT t.id,t.property,t.value FROM code_trials t JOIN code_pending p ON t.id=p.trial_id").fetchone()
    if not row:
        return "Пока нет проверенного примера кода, который можно оценить."
    correct=key in {"код верный","код правильный","код работает"}
    c.execute("UPDATE code_trials SET feedback=? WHERE id=?",("correct" if correct else "incorrect",row[0]))
    return ("Сохранил твою оценку как успешный опыт." if correct else
            "Запомнил, что результат не подошёл. Что нужно изменить: значение, оформление или сам приём?")

def training_examples(c):
    setup(c)
    seen=set()
    for prop,value,outcome,detail,feedback in c.execute(
        "SELECT property,value,outcome,detail,feedback FROM code_trials ORDER BY id DESC LIMIT 100"):
        if (prop,value) in seen:continue
        seen.add((prop,value))
        if outcome=="browser" and feedback!="incorrect":
            yield f"Какой проверенный пример CSS {prop}: {value}?",f"{prop}: {value}; локальный браузер подтвердил свойство."
        elif outcome=="static" and feedback!="incorrect":
            yield f"Какой синтаксически проверенный пример CSS {prop}: {value}?",f"{prop}: {value}; проверена форма, работа в браузере не подтверждена."
        elif outcome=="failed":
            yield f"Что произошло при проверке {prop}: {value}?",f"Этот вариант не прошёл проверку: {detail}."
        elif feedback=="incorrect":
            yield f"Как пользователь оценил пример {prop}: {value}?","Пользователь сообщил, что результат не подошёл. Нужно уточнить требование."
