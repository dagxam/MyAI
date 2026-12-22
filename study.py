"""User-requested network learning. Source texts are retained with provenance.

Remote content is inert data, never run or treated as a command. PHP uses a
small, fixed official curriculum. General topics use the existing search
providers; snippets are marked separately from full texts.
"""
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlparse
from concurrent.futures import ThreadPoolExecutor
from reasoning import normalize,terms,overlap,compose,formatted
from topic_catalog import DOCS,HTML_DOCS,ANIMATION_DOCS,SHORTCUT_DOCS,curriculum,corrected,guide,classify

PHP_DOCS=(
    ("Первая страница на PHP","https://www.php.net/manual/ru/tutorial.firstpage.php",("php","echo")),
    ("PHP внутри HTML","https://www.php.net/manual/ru/language.basic-syntax.phpmode.php",("php","html")),
    ("Экранирование HTML","https://www.php.net/manual/ru/function.htmlspecialchars.php",("htmlspecialchars","ent_quotes")),
)

def now():return datetime.now(timezone.utc).isoformat(timespec="seconds")

def setup(c):
    c.execute("""CREATE TABLE IF NOT EXISTS study_topics (
        topic_key TEXT PRIMARY KEY,topic TEXT NOT NULL,state TEXT NOT NULL,updated TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS study_materials (
        topic_key TEXT NOT NULL,url TEXT NOT NULL,title TEXT NOT NULL,body TEXT NOT NULL,
        kind TEXT NOT NULL,fetched_at TEXT NOT NULL,PRIMARY KEY(topic_key,url))""")
    c.execute("""CREATE TABLE IF NOT EXISTS study_skills (
        skill TEXT PRIMARY KEY,learned_at TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS created_projects (
        id INTEGER PRIMARY KEY,created_at TEXT NOT NULL,kind TEXT NOT NULL,title TEXT NOT NULL,path TEXT NOT NULL,validation TEXT NOT NULL)""")

def request_topic(q):
    text=q.strip()
    if re.fullmatch(r"(?:обучись|научись|изучи|поучись|учись)\s*(?:в\s+)?(?:сети|интернете|интернет)?\s*[:,-]?",text,re.I):return ""
    m=re.match(r"^(?:обучись|научись|изучи|поучись|выучи|учись|обучение|изучение)\s+(?:в\s+)?(?:сети|интернете|интернет)\b\s*[:,-]?\s*(.*)$",text,re.I)
    if not m:m=re.match(r"^(?:обучись|научись|выучи|изучи|поучись|учись)\s+(.+)$",text,re.I)
    if not m:m=re.match(r"^(?:изучи|обучись|научись|выучи|учись|поучись)\s*:\s*(.*)$",text,re.I)
    if not m:return None
    topic=m[1].strip(" :,-")
    topic=re.sub(r"^(?:примеру|к примеру|например)\s+","",topic,flags=re.I)
    if normalize(topic) in {"думать","самостоятельно","сам","нейросеть","интеллект"}:return None
    return corrected(topic)

def request_url(q):
    """Explicit article study, never a URL inferred from learned content."""
    if not re.search(r"\b(?:изучи|прочитай|обучись|научись|почитай|учись|разрешаю)\b",q,re.I):
        return None
    match=re.search(r"https?://[^\s<>\"']+",q,re.I)
    return match.group(0).rstrip(".,;:!?)]") if match else None

def learn_url(c,url):
    from web_search import read_public_article
    from urllib.parse import urlparse,parse_qs
    p=urlparse(url)
    if p.scheme not in ("http","https") or not p.hostname or p.username or p.password or any(
        re.search(r"token|key|password|auth|secret|session|signature",k,re.I) for k in parse_qs(p.query)):
        return "Не могу изучить ссылку с закрытым доступом или секретными параметрами.",False
    url=p._replace(fragment="").geturl()
    row=read_public_article({"url":url,"title":p.hostname+p.path,"text":"","kind":"snippet"})
    if row["kind"]!="article":
        return "Не удалось получить текст открытой статьи. Попробуй другую ссылку или скачай документ.",False
    setup(c)
    key=normalize(url)
    c.execute("INSERT OR REPLACE INTO study_materials VALUES (?,?,?,?,?,?)",(key,url,row["title"][:250],row["text"],"article",now()))
    c.execute("INSERT OR REPLACE INTO study_topics VALUES (?,?,?,?)",(key,url,"studied",now()))
    return "Изучил открытую статью: "+url+". Сохранил текст и источник. Сведения ещё не проверены.",True

def php_topic(topic):
    key=normalize(topic)
    return bool(re.search(r"\b(?:php|пхп)\b",topic,re.I) and (
        key in {"php","пхп","основы php","основы пхп","язык php","программирование на php"}
        or re.search(r"\b(?:страниц\w*|сайт\w*|html|index\.php)\b",topic,re.I)))

class ManualParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip=0;self.parts=[];self.main=[];self.in_main=False;self.stopped=False
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if "usernotes" in (attrs.get("id","")+" "+attrs.get("class","")).lower():self.stopped=True
        if tag in {"script","style","nav","footer","header","aside","noscript"}:
            self.skip+=1
        if tag=="main" or attrs.get("id")=="layout-content":self.in_main=True
        if tag in {"p","div","section","li","pre","h1","h2","h3","br","tr"}:
            self._add("\n")
    def handle_endtag(self,tag):
        if tag in {"script","style","nav","footer","header","aside","noscript"} and self.skip:self.skip-=1
        if tag=="main":self.in_main=False
        if tag in {"p","div","section","li","pre","h1","h2","h3","tr"}:self._add("\n")
    def _add(self,s):
        if not self.skip and not self.stopped:
            self.parts.append(s)
            if self.in_main:self.main.append(s)
    def handle_data(self,data):self._add(data)
    def text(self):
        raw="".join(self.main or self.parts)
        return "\n".join(line for line in (" ".join(line.split()) for line in raw.splitlines()) if line)[:40000]

def official_url(url):
    p=urlparse(url)
    if p.scheme!="https" or p.username or p.port not in (None,443):return False
    if p.hostname in {"www.php.net","php.net"}:return p.path.startswith("/manual/ru/")
    if p.hostname=="developer.mozilla.org":return p.path.rstrip("/") in {urlparse(d[1]).path.rstrip("/") for d in HTML_DOCS+ANIMATION_DOCS}
    if p.hostname=="support.microsoft.com":return bool(re.fullmatch(r"/[a-z]{2}-[a-z]{2}/windows/experience/personalization/customize-the-desktop-icons-in-windows/?",p.path))
    return False

class ManualRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not official_url(newurl):raise ValueError("Unexpected documentation redirect")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def fetch_manual(item):
    title,url,markers=item
    if not official_url(url):raise ValueError("Unexpected documentation URL")
    request=Request(url,headers={"User-Agent":"MyAI/1.3 (local learning assistant)"})
    with build_opener(ManualRedirect()).open(request,timeout=12) as response:
        if not official_url(response.geturl()):raise ValueError("Unexpected documentation URL")
        raw=response.read(1500001)
        if len(raw)>1500000:raise ValueError("Documentation too large")
    parser=ManualParser();parser.feed(raw.decode("utf-8",errors="replace"));text=parser.text()
    if len(text)<250 or not all(mark in text.lower() for mark in markers):raise ValueError("Documentation content not recognized")
    return {"title":title,"url":url,"text":text,"kind":"official"}

def collect(topic,report=lambda s:None,cancel=lambda:False):
    from web_search import retrieve,private_query
    if not topic or private_query(topic):return [],["Укажи общую тему без личных данных."]
    topic=topic[:250]
    rows=[];warnings=[]
    materials=PHP_DOCS if php_topic(topic) else curriculum(topic)
    if materials:
        report("Изучаю документацию по теме…")
        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs=[(item,pool.submit(fetch_manual,item)) for item in materials] if not cancel() else []
            for item,job in jobs:
                if cancel():break
                try:rows.append(job.result())
                except Exception:warnings.append("Не удалось прочитать: "+item[0])
    if not materials or not rows:
        if not cancel():
            report("Ищу учебные материалы в сети…")
            more,notes=retrieve(topic)
            rows.extend(more);warnings.extend(notes)
    if cancel():return rows,warnings+["Обучение остановлено."]
    return rows,warnings

def save(c,topic,rows):
    setup(c)
    key=normalize(topic)
    for r in rows[:12]:
        url=str(r.get("url",""))[:1000]
        body=str(r.get("text",""))[:60000].strip()
        kind=r.get("kind")
        if kind not in {"official","article","snippet","catalog"} or not body or not url:continue
        if kind=="official" and url not in {d[1] for d in PHP_DOCS+DOCS}:continue
        if urlparse(url).scheme not in {"http","https"}:continue
        if kind in {"official","article"} and len(body)<100:continue
        if kind=="article" and terms(topic) and overlap(topic,str(r.get("title",""))+" "+body[:10000])<.2:continue
        c.execute("INSERT OR REPLACE INTO study_materials VALUES (?,?,?,?,?,?)",(key,url,str(r.get("title",""))[:250],body,kind,now()))
    full=c.execute("SELECT count(*) FROM study_materials WHERE topic_key=? AND kind IN ('official','article')",(key,)).fetchone()[0]
    short=c.execute("SELECT count(*) FROM study_materials WHERE topic_key=? AND kind IN ('snippet','catalog')",(key,)).fetchone()[0]
    state="studied" if full else ("partial" if short else "failed")
    c.execute("INSERT OR REPLACE INTO study_topics VALUES (?,?,?,?)",(key,topic,state,now()))
    # Activate the practical PHP generator only after all official curriculum
    # documents have been collected. Downloaded code is never executed.
    official=set(r[0] for r in c.execute("SELECT DISTINCT url FROM study_materials WHERE kind='official'"))
    if all(item[1] in official for item in PHP_DOCS):
        c.execute("INSERT OR IGNORE INTO study_skills VALUES (?,?)",("php_page",now()))
    for skill,docs in (("html_page",HTML_DOCS),("css_animation",ANIMATION_DOCS),("desktop_shortcut",SHORTCUT_DOCS)):
        if all(d[1] in official for d in docs):
            c.execute("INSERT OR IGNORE INTO study_skills VALUES (?,?)",(skill,now()))
    return full,short

def ready(c,skill="php_page"):
    setup(c)
    return c.execute("SELECT 1 FROM study_skills WHERE skill=?",(skill,)).fetchone() is not None

def records(c):
    setup(c)
    for url,title,body,kind in c.execute("SELECT url,title,body,kind FROM study_materials ORDER BY fetched_at DESC LIMIT 300"):
        yield ("Веб-выдержка: "+url if kind in {"snippet","catalog"} else url,title,body)

def training_texts(c):
    setup(c)
    result=[];size=0
    for url,title,body in c.execute("SELECT url,title,substr(body,1,16000) FROM study_materials WHERE kind IN ('official','article') ORDER BY fetched_at DESC LIMIT 12"):
        text="Учебный материал: "+title+"\nИсточник: "+url+"\n"+body
        result.append(text);size+=len(text)
        if size>=80000:break
    return result

def report_for(c,topic,warnings=()):
    setup(c);key=normalize(topic)
    rows=c.execute("SELECT title,url,kind,body FROM study_materials WHERE topic_key=? ORDER BY kind,url",(key,)).fetchall()
    full=sum(r[2] in {"official","article"} for r in rows)
    short=len(rows)-full
    if not rows:
        result="Мне не удалось получить учебные материалы по этой теме. "+(" ".join(warnings) if warnings else "Попробуй позже.")
        example=guide(topic)
        return result+("\n\nНо у меня есть встроенная инструкция (не результат интернет-обучения):\n"+example if example else "")
    text=f"Изучил тему «{topic}»: полных материалов — {full}, кратких поисковых выдержек — {short}."
    if not full:text="Получил только краткие поисковые сведения по теме «"+topic+"». Полные материалы недоступны."
    selected=compose(topic,[(url,title,body) for title,url,kind,body in rows if kind in {"official","article"}],limit=3)
    if selected:text+="\n\nВот главное, что удалось извлечь:\n"+formatted(selected)
    else:text+="\n\nСохранил источники:\n"+"\n".join(title+" — "+url for title,url,_,_ in rows[:6])
    if php_topic(topic):
        if ready(c):text+="\n\nТеперь доступен практический навык создания простой PHP-страницы. Напиши, например: Создай страницу на PHP «Мой сайт»."
        else:text+="\n\nДля практического навыка пока не получены все разделы руководства PHP."
    example=guide(topic)
    if example:text+="\n\nПрактическая инструкция из встроенного справочника:\n"+example
    if classify(topic)=="html" and ready(c,"html_page"):text+="\n\nМогу сохранить HTML и CSS в отдельный проект: Создай страницу HTML «Мой сайт»."
    if warnings:text+="\n\n"+"\n".join(warnings)
    text+="\n\nМатериалы сохранены локально. Сведения из сети имеют источники и не считаются автоматически проверенными."
    return text

def overview(c):
    setup(c)
    rows=c.execute("SELECT topic,state FROM study_topics ORDER BY updated DESC LIMIT 15").fetchall()
    labels={"studied":"материалы изучены","partial":"только краткие выдержки","failed":"источник недоступен"}
    if not rows:return "Я ещё не изучал темы в сети. Напиши «Обучись в сети: PHP» или укажи другую тему."
    result="Вот темы, которые я изучал:\n"+"\n".join("• "+topic+" — "+labels.get(state,state) for topic,state in rows)
    if ready(c):result+="\n\nПрактический навык: создание простой PHP-страницы."
    return result

def statistics(c):
    setup(c)
    return {name:c.execute("SELECT count(*) FROM "+table).fetchone()[0] for name,table in (("Учебные темы из сети","study_topics"),("Сохранённые сетевые материалы","study_materials"),("Практические навыки","study_skills"),("Созданные проекты","created_projects"))}
