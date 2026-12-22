"""Small multi-language syntax notebook. This is data extraction, not execution."""
import ast
import json
import re
from pathlib import PureWindowsPath
from reasoning import normalize

LANGS={"html":"HTML","css":"CSS","python":"Python","питон":"Python","пайтон":"Python","json":"JSON","javascript":"JavaScript","js":"JavaScript","php":"PHP"}
def setup(c):
    c.execute("""CREATE TABLE IF NOT EXISTS learned_syntax(
        language TEXT,structure TEXT,example TEXT,source TEXT,
        PRIMARY KEY(language,structure,example,source))""")

def extract(source,body):
    result=[]
    def add(lang,structure,example):result.append((lang,structure,str(example).strip()[:250]))
    def html_example(text):
        for m in re.finditer(r"<([a-z][a-z0-9]{0,24})(?:\s+[^<>]{0,100})?>",text,re.I):
            tag=m[1].casefold()
            if tag in {"script","iframe","object","embed"} or not re.search(r"</"+re.escape(tag)+r"\s*>",text,re.I):continue
            add("HTML","парный тег "+tag,"<"+tag+">…</"+tag+">")
        if re.search(r"<!doctype\s+html",text,re.I):add("HTML","объявление документа","<!DOCTYPE html>")
        for m in re.finditer(r"<([a-z][a-z0-9]{0,24})\s+([a-z][\w-]{0,22})\s*=",text,re.I):
            if m[1].casefold()!="script" and not m[2].casefold().startswith("on"):
                add("HTML","атрибут "+m[2].casefold(),"<"+m[1]+ " "+ m[2]+'="…">')
        for m in re.finditer(r"([a-z.#][\w .#:-]{0,50})\s*\{\s*([a-z-]+)\s*:",text,re.I):
            add("CSS","селектор и декларация",m[1].strip()+" { "+m[2]+": …; }")
    def py_example(text):
        try:tree=ast.parse(text)
        except (SyntaxError,ValueError,RecursionError):return
        lines=text.splitlines()
        for node in ast.walk(tree):
            if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.If,ast.For,ast.While,ast.Assign,ast.Return)):
                snippet=lines[node.lineno-1].strip()
                add("Python",type(node).__name__,snippet[:200])
                if len(result)>=120:return
    def json_example(text):
        try:value=json.loads(text)
        except (ValueError,TypeError,RecursionError):return
        if isinstance(value,dict):add("JSON","объект и пары ключ-значение",'{"ключ": "значение"}')
        if isinstance(value,list):add("JSON","массив",'["элемент"]')
    ext=PureWindowsPath(source).suffix.casefold()
    html_example(body)
    if ext==".py":py_example(body)
    if ext==".json":json_example(body.split("Исходный текст конфигурации (данные):\n")[-1])
    if source.startswith("Учебный текст из буфера ") and ext==".txt":
        if body.lstrip().startswith(("{","[")):json_example(body)
        elif re.search(r"^\s*(?:(?:async\s+)?def\s+\w+\s*\(|(?:if|for|while)\s+[^\n]+:|[a-zA-Z_]\w*\s*=(?!=))",body,re.M):py_example(body)
    for m in re.finditer(r"```(python|py|json|html|css)\s*\n(.*?)```",body,re.I|re.S):
        lang,code=m[1].casefold(),m[2]
        if lang in ("python","py"):py_example(code)
        elif lang=="json":json_example(code)
        else:html_example(code)
    return list(dict.fromkeys(result))[:120]

def describe(c,q):
    key=normalize(q)
    if not re.search(r"\b(?:из чего состоит|что ты знаешь о|покажи изученные конструкции|как устроен|как составляют)\b",key):return None
    language=next((v for k,v in LANGS.items() if k in key.split()),None)
    if not language:return None
    from coding_knowledge import sync
    sync(c)
    rows=c.execute("SELECT structure,example,source FROM learned_syntax WHERE language=? LIMIT 8",(language,)).fetchall()
    if not rows:return f"Пока не нашёл изученных примеров синтаксиса {language}. Дай учебник или вставь несколько примеров; я сохраню их структуру."
    return f"Из изученных материалов {language} я выделил такие конструкции:\n"+"\n".join(f"• {structure}: {example} [{source}]" for structure,example,source in rows)+"\nЭто изученные образцы структуры, а не знание всего языка."
