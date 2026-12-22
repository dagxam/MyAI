"""Conservative Russian dialogue and grounded retrieval, no external model."""
import ast
import operator
import re
import math
from collections import Counter
from reasoning import normalize, terms, compose, formatted, overlap
from knowledge import best_confirmed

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

def respond(q,c,data,previous="",check_confirmed=True):
    from neural_model import STARTER, passages, NeuralRanker
    key=normalize(q)
    c.execute("CREATE TABLE IF NOT EXISTS corrections (question TEXT PRIMARY KEY, answer TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS facts (name TEXT PRIMARY KEY, value TEXT)")
    known=best_confirmed(c,q) if check_confirmed else None
    if known: return known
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
    if key in {"здравствуй","здравствуйте","добрый день","доброе утро","добрый вечер","прив","превет"}: return "Привет! Чем могу помочь?"
    for question,answer in STARTER:
        if normalize(question)==key: return answer
    from calculation import reply as calculate_words
    result=calculate_words(q) or calculate(q)
    if result is not None: return result
    # Use explicit local facts only where the question contains a matching topic.
    query=q
    if key.startswith(("а когда","а где","а почему","а сколько","а что","а как","а какой","а какая")) and previous:
        query=previous+" "+q
    if not terms(query): return "Уточни, пожалуйста, о чём вопрос."
    from pathlib import PureWindowsPath
    from itertools import chain
    from study import records as study_records
    from document_index import candidates
    records=chain(((path,PureWindowsPath(path).stem,body) for path,body in candidates(c,query)),study_records(c))
    from brain import Brain, GroundedRanker
    ranker=GroundedRanker(NeuralRanker(data/"ranker.npz"),Brain(data/"brain.npz"))
    selected=compose(query,records,ranker)
    if not selected:
        # Stored facts are local and do not leave the device.
        for value, in c.execute("SELECT value FROM facts ORDER BY rowid DESC LIMIT 200"):
            if overlap(query,value)>=.85:
                return value+"\nИсточник: факт из локальной памяти."
        return "Не нашёл достаточно подходящих сведений. Уточни вопрос или добавь подтверждённый ответ."
    return "В изученных материалах:\n"+formatted(selected)+"\nНезависимая проверка не выполнена."
