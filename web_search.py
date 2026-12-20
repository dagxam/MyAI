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

def search(query):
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
