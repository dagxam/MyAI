"""Conservative Russian dialogue and grounded retrieval, no external model."""
import ast
import operator
import re
import math
from collections import Counter

def normalize(s):
    return " ".join(re.findall(r"[а-яa-z0-9]+",s.lower().replace("ё","е")))

STOP=set("что как где когда кто какой какая какие чем это ты вы мне пожалуйста расскажи скажи про о об в на и для из по у с ли же он она они его ее их а то".split())
def terms(s):
    return {w[:5] if len(w)>5 else w for w in normalize(s).split() if w not in STOP and len(w)>1}

def calculate(q):
    s=re.sub(r"^(сколько будет|сколько|посчитай|вычисли)\s+","",q.lower().strip()).rstrip("?").strip()
    s=s.replace("×","*").replace("÷","/").replace(",",".")
    if len(s)>100 or not re.fullmatch(r"[0-9.+*/() \-]+",s) or not re.search(r"[+*/-]",s): return None
    ops={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv}
    def visit(node):
        if isinstance(node,ast.Constant) and type(node.value) in (int,float): v=node.value
        elif isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)): v=visit(node.operand)*(-1 if isinstance(node.op,ast.USub) else 1)
        elif isinstance(node,ast.BinOp) and type(node.op) in ops: v=ops[type(node.op)](visit(node.left),visit(node.right))
        else: raise ValueError()
        if abs(v)>1e100 or not math.isfinite(v): raise ValueError()
        return v
    try: return "Результат: "+str(visit(ast.parse(s,mode="eval").body))
    except (ValueError,SyntaxError,ArithmeticError): return "Не удалось вычислить выражение. Проверь числа и операции."

def respond(q,c,data,previous=""):
    from neural_model import STARTER, passages, NeuralRanker
    key=normalize(q)
    c.execute("CREATE TABLE IF NOT EXISTS corrections (question TEXT PRIMARY KEY, answer TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS facts (name TEXT PRIMARY KEY, value TEXT)")
    for question,answer in c.execute("SELECT question,answer FROM corrections ORDER BY rowid DESC"):
        if normalize(question)==key: return answer+"\nИсточник: подтверждённое исправление."
    if key.startswith("запомни что ") and len(q)<1000:
        fact=re.sub(r"^запомни\s+что\s*[,]?\s*","",q,flags=re.I).strip()
        c.execute("INSERT OR REPLACE INTO facts VALUES (?,?)",(normalize(fact),fact))
        return "Сохранил в локальной памяти: "+fact
    if key in {"что ты запомнил","что ты помнишь","что ты знаешь обо мне"}:
        rows=c.execute("SELECT value FROM facts ORDER BY rowid DESC LIMIT 20").fetchall()
        return "Сохранённые факты:\n"+"\n".join(x[0] for x in rows) if rows else "Пока нет явно сохранённых фактов."
    if key in {"что умеешь ты","что ты умеешь","что ты можешь","твои возможности","что умеешь","что можешь"}:
        return "Я MyAI. Могу искать сведения в изученных документах, считать арифметические выражения, сохранять факты и учиться на твоих исправлениях. Свободное рассуждение пока ограничено."
    if key in {"как дела","как у тебя дела","как поживаешь"}: return "Работаю. Чем могу помочь?"
    for question,answer in STARTER:
        if normalize(question)==key: return answer
    result=calculate(q)
    if result is not None: return result
    query=terms(q)
    if key.startswith(("а когда","а где","а почему","а сколько","а что")) and previous: query |= terms(previous)
    if not query: return "Уточни, пожалуйста, о чём вопрос."
    candidates=[]
    for path,body in c.execute("SELECT path,body FROM documents"):
        for line in passages(body):
            words=terms(line)
            overlap=len(query & words)
            coverage=overlap/len(query)
            if overlap and coverage>=0.6:
                candidates.append((coverage+0.1*overlap/max(len(words),1),path,line))
        if len(candidates)>200: candidates=sorted(candidates,reverse=True)[:30]
    if not candidates: return "Не нашёл достаточно подходящих сведений. Уточни вопрос или добавь подтверждённый ответ."
    candidates=sorted(candidates,reverse=True)[:20]
    ranker=NeuralRanker(data/"ranker.npz")
    scores=ranker.scores(q,[x[2] for x in candidates])
    i=max(range(len(candidates)),key=lambda i:candidates[i][0]+0.08*float(scores[i]))
    _,path,line=candidates[i]
    return "В изученном материале указано: "+line+"\nИсточник: "+path+"\nНезависимая проверка не выполнена."
