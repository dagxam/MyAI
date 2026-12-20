"""Opt-in public search. Only the current query is sent; no local context.
Results are unverified; public article text may be retained by the learning loop.
"""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode, urlparse, parse_qs, quote
from urllib.request import Request, urlopen
from html.parser import HTMLParser
from difflib import get_close_matches
from reasoning import compose, formatted, split_sentences, overlap, normalize
from difflib import SequenceMatcher

HEADERS={"User-Agent":"MyAI/1.0 (desktop research assistant; local-only learning)"}

def fetch(url, limit=2_000_000):
    with urlopen(Request(url,headers=HEADERS),timeout=10) as response:
        return response.read(limit+1)[:limit].decode("utf-8",errors="replace")

def api(url,params):
    return json.loads(fetch(url+"?"+urlencode(params)))

def wikipedia(query):
    endpoint="https://ru.wikipedia.org/w/api.php"
    data=api(endpoint,{"action":"query","list":"search","srsearch":query[:300],"srlimit":3,"format":"json","formatversion":2})
    ids=[int(p["pageid"]) for p in data.get("query",{}).get("search",[]) if p.get("pageid")]
    def article(pageid):
        data=api(endpoint,{"action":"query","pageids":pageid,"prop":"extracts|info",
                           "explaintext":1,"exsectionformat":"plain","inprop":"url",
                           "format":"json","formatversion":2})
        for p in data.get("query",{}).get("pages",[]):
            if p.get("extract"):
                return {"title":p["title"],"url":"https://ru.wikipedia.org/?curid="+str(pageid),
                        "text":p["extract"][:60000],"kind":"article"}
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures=[pool.submit(article,pageid) for pageid in ids]
        rows=[]
        for f in futures:
            try:
                row=f.result()
                if row:rows.append(row)
            except Exception:continue
    return rows

class SearchHTML(HTMLParser):
    """DuckDuckGo HTML results; public articles are read separately."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows=[]; self.capture=None; self.parts=[]; self.href=""
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs); classes=attrs.get("class","").split()
        if tag=="a" and "result__a" in classes:
            self.capture="title"; self.parts=[]; self.href=attrs.get("href","")
        elif tag in ("a","div") and "result__snippet" in classes:
            self.capture="snippet"; self.parts=[]
    def handle_data(self,data):
        if self.capture:self.parts.append(data)
    def handle_endtag(self,tag):
        if (self.capture=="title" and tag=="a") or (self.capture=="snippet" and tag in ("a","div")):
            value=" ".join("".join(self.parts).split())
            if self.capture=="title":
                url=self.href
                if url.startswith("//"):url="https:"+url
                parts=urlparse(url)
                if parts.hostname in ("duckduckgo.com","www.duckduckgo.com") and parts.path.startswith("/l/"):
                    url=parse_qs(parts.query).get("uddg",[""])[0]
                parts=urlparse(url)
                if parts.scheme in ("https","http") and parts.hostname and not parts.username:
                    self.rows.append({"title":value,"url":url,"text":"","kind":"snippet"})
            elif self.rows:self.rows[-1]["text"]=value
            self.capture=None; self.parts=[]

class ArticleHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active=None
        self.parts=[]
        self.rows=[]
        self.skip=0
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style","nav","footer","header","aside"):
            self.skip+=1
        if not self.skip and tag in ("p","h1","h2","h3","li"):
            self.active=tag
            self.parts=[]
    def handle_data(self,data):
        if self.active and not self.skip:
            self.parts.append(data)
    def handle_endtag(self,tag):
        if tag in ("script","style","nav","footer","header","aside"):
            self.skip=max(0,self.skip-1)
        if tag==self.active:
            value=" ".join(" ".join(self.parts).split())
            if len(value)>=45:
                self.rows.append(value)
            self.active=None

def public_url(url):
    import socket, ipaddress
    p=urlparse(url)
    if p.scheme not in ("http","https") or not p.hostname or p.username or p.password or p.port not in (None,80,443):
        return False
    try:
        addresses=socket.getaddrinfo(p.hostname,p.port or (443 if p.scheme=="https" else 80),type=socket.SOCK_STREAM)
        return bool(addresses) and all(ipaddress.ip_address(a[4][0]).is_global for a in addresses)
    except (OSError,ValueError):
        return False

def read_public_article(row):
    from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler
    class PublicRedirect(HTTPRedirectHandler):
        def redirect_request(self,req,fp,code,msg,headers,newurl):
            if not public_url(newurl):
                raise ValueError("Non-public redirect")
            return super().redirect_request(req,fp,code,msg,headers,newurl)
    try:
        if not public_url(row["url"]):
            return row
        opener=build_opener(ProxyHandler({}),PublicRedirect())
        with opener.open(Request(row["url"],headers=HEADERS),timeout=7) as response:
            if response.headers.get_content_type()!="text/html":
                return row
            parser=ArticleHTML()
            parser.feed(response.read(700000).decode(response.headers.get_content_charset() or "utf-8",errors="replace"))
        body="\n".join(dict.fromkeys(parser.rows))[:40000]
        if len(body)>=350:
            return dict(row,text=body,kind="article")
    except Exception:
        pass
    return row

def general_web(query):
    parser=SearchHTML()
    parser.feed(fetch("https://html.duckduckgo.com/html/?"+urlencode({"q":query[:300],"kl":"ru-ru"})))
    rows=[r for r in parser.rows if r["text"]][:6]
    with ThreadPoolExecutor(max_workers=4) as pool:
        expanded=list(pool.map(read_public_article,rows[:4]))
    return expanded+rows[4:]

def books(query):
    data=api("https://openlibrary.org/search.json",{"q":query[:300],"fields":"title,author_name,key","limit":3})
    return [{"title":r.get("title",""),"text":str(r.get("title",""))+" — "+", ".join(r.get("author_name",[])),
             "url":"https://openlibrary.org/"+str(r.get("key","")).lstrip("/"),"kind":"catalog"} for r in data.get("docs",[]) if r.get("title") and r.get("key")]

def query_from(q):
    q=q.strip()
    if q.lower().startswith("поиск:"): return q[6:].strip()
    m=re.match(r"^(\S+)\s+(?:в\s+)?(?:интернете|интернет|сети|сеть|гугле)\s*(.*)$",q,re.I)
    if m and get_close_matches(m[1].lower(),["найди","поищи","ищи","посмотри","проверь","поиск"],n=1,cutoff=.55): return m[2].strip()
    return None

def private_query(q):
    return bool(re.search(r"[\w.+-]+@[\w.-]+\.[a-zа-я]{2,}|[A-Za-z]:[\\/]|(?:\+?\d[\s().-]*){10,}|\b(?:пароль|паспорт|снилс|личн\w* данн\w*|мой адрес|моя фамилия|api\s*key|токен|пин-код|cvv|приватн\w* ключ\w*|банковск\w* карт\w*)\b",q,re.I))

def retrieve(query):
    if private_query(query):return [],["Запрос с личными данными не отправлен."]
    from topic_catalog import corrected,search_hint
    original=corrected(query)
    records,warnings=_retrieve_once(original)
    if not records:
        retry=search_hint(original)
        if retry.casefold()!=original.casefold() and not private_query(retry):
            more,notes=_retrieve_once(retry)
            if more:return more,["Повторный поиск: "+retry]+notes
            warnings+=["Повторный поиск: "+retry]+notes
    return records,list(dict.fromkeys(warnings))

def _retrieve_once(query):
    providers=[("Веб-поиск",general_web),("Википедия",wikipedia)]
    if re.search(r"\b(книг\w*|литератур\w*|автор\w*|роман\w*)\b",query,re.I):
        providers.append(("Open Library",books))
    records=[]; warnings=[]
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures=[(name,pool.submit(fn,query)) for name,fn in providers]
        for name,f in futures:
            try:
                rows=f.result()
                if not rows:warnings.append(name+": нет результатов.")
                records.extend(rows)
            except Exception:
                warnings.append(name+": источник недоступен.")
    return records,warnings

def search(query, ranker=None):
    """Return display, candidate answer, sources, raw records."""
    if not query.strip():return "Укажи тему поиска.","",[],[]
    if private_query(query):return "Похожий на личные данные запрос не отправлен в сеть. Уточни общую тему.","",[],[]
    records,warnings=retrieve(query)
    factual=[(r["url"],r["title"],r["text"]) for r in records if r["kind"]!="catalog"]
    chosen=compose(query,factual,ranker,limit=4)
    if chosen:
        candidate=formatted(chosen).split("\n\nИсточники:",1)[0]
        sources=list(dict.fromkeys(src for src,_ in chosen))
        display="По найденным материалам:\n"+formatted(chosen)
        # Similar published wording is not necessarily independent confirmation.
        hosts={urlparse(s).hostname for s in sources}
        similar=False
        for src,line in chosen:
            for r in records:
                if r["kind"]=="catalog" or urlparse(r["url"]).hostname==urlparse(src).hostname:continue
                for other in split_sentences(r["text"][:15000]):
                    if SequenceMatcher(None,normalize(line),normalize(other)).ratio()>.82:
                        similar=True;break
                if similar:break
            if similar:break
        display+=f"\n\nВ ответе использовано сайтов: {len(hosts)}."
        if similar:display+=" На разных сайтах найдены похожие формулировки; это не доказывает независимость источников."
        display+="\n\nСведения не проверены независимо. Веб-выдержки могут быть неполными; сверь источники."
    else:
        candidate=""; sources=[]
        display="Не удалось составить достаточно обоснованный ответ по найденным материалам."
    extras=[r for r in records if r["url"] not in sources][:5]
    if extras:display+="\n\nДругие результаты:\n"+"\n".join(r["title"]+" — "+r["url"] for r in extras)
    if warnings:display+="\n\n"+"\n".join(warnings)
    if candidate:display+="\n\nЕсли проверил информацию, нажми «Подтвердить знание»."
    return display, candidate, sources, records
