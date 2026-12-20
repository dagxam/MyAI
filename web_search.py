"""Explicit online search; sends only the user's search query."""
import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from html.parser import HTMLParser

class Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts=[]
    def handle_data(self,data):
        self.parts.append(data)

def wikipedia(query):
    params=urlencode({"action":"query","list":"search","srsearch":query[:300],"srlimit":4,"format":"json","utf8":1})
    req=Request("https://ru.wikipedia.org/w/api.php?"+params,headers={"User-Agent":"MyAI/0.8 (local desktop research assistant)"})
    try:
        with urlopen(req,timeout=12) as response:
            rows=json.loads(response.read(1000000))["query"]["search"]
        results=[]
        for row in rows:
            parser=Plain()
            parser.feed(row["snippet"])
            results.append(row["title"]+": "+"".join(parser.parts)+"\nhttps://ru.wikipedia.org/?curid="+str(int(row["pageid"])))
        return "Результаты поиска в Википедии (не независимая проверка):\n\n"+"\n\n".join(results) if results else "В Википедии ничего не найдено."
    except (OSError,ValueError,KeyError) as exc:
        return "Ошибка сетевого поиска: "+str(exc)


def query_from(q):
    import re
    from difflib import get_close_matches
    q=q.strip()
    if q.lower().startswith('поиск:'):
        return q[6:].strip()
    m=re.match(r'^(\S+)\s+(?:в\s+)?(?:интернете|интернет|сети|сеть|гугле)\s*(.*)$',q,re.I)
    if m and get_close_matches(m[1].lower(),['найди','поищи','ищи','посмотри','проверь','поиск'],n=1,cutoff=.55):
        return m[2].strip()
    return None

def books(query):
    params=urlencode({'q':query[:300],'fields':'title,author_name,key','limit':3})
    req=Request('https://openlibrary.org/search.json?'+params,headers={'User-Agent':'MyAI/0.9'})
    try:
        with urlopen(req,timeout=12) as response:
            rows=json.loads(response.read(1000000)).get('docs',[])
        return '\n'.join(str(r.get('title',''))+' — '+', '.join(r.get('author_name',[]))+'\nhttps://openlibrary.org/'+str(r.get('key','')).lstrip('/') for r in rows) or 'Книги не найдены.'
    except (OSError,ValueError,KeyError) as exc:
        return 'Ошибка каталога: '+str(exc)

def search(query):
    if not query.strip(): return 'Укажи тему поиска.'
    return wikipedia(query)+'\n\nДополнительная литература (Open Library, не подтверждение фактов):\n'+books(query)+'\n\nДля сохранения проверенного ответа используй «Исправить ответ».'
