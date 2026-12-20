"""Bounded exact arithmetic from varied natural-language requests."""
import re
from fractions import Fraction

N=r"[+-]?\d{1,15}(?:[.,]\d{1,8})?"
P=r"(?:%|процент(?:ов|а)?)"
def value(s):return Fraction(s.replace(",","."))
def fmt(n):
    if n.denominator==1:return str(n.numerator)
    # Exact terminating decimal, otherwise an exact fraction.
    d=n.denominator
    while d%2==0:d//=2
    while d%5==0:d//=5
    if d==1:
        from decimal import Decimal,localcontext
        with localcontext() as c:
            c.prec=80
            return format(Decimal(n.numerator)/Decimal(n.denominator),"f").rstrip("0").rstrip(".").replace(".",",")
    return str(n.numerator)+"/"+str(n.denominator)
def reply(question):
    s=question.lower().replace("ё","е").strip().rstrip("?! .")
    s=re.sub(r"^(?:пожалуйста[, ]*|посчитай\s+|вычисли\s+|скажи\s+|сколько будет\s+|сколько составляет\s+|сколько\s+|чему равно\s+)+","",s)
    if len(s)>250:return None
    m=re.fullmatch(fr"({N})\s*{P}\s+от\s+({N})",s)
    if m:
        pct,base=map(value,m.groups());res=base*pct/100
        return f"Результат: {fmt(res)}.\nРасчёт: {fmt(base)} × {fmt(pct)} / 100 = {fmt(res)}."
    m=re.fullmatch(fr"(увеличь|увеличить|уменьши|уменьшить)\s+({N})\s+на\s+({N})\s*{P}",s)
    if m:
        action=m[1];base,pct=map(value,m.groups()[1:]);delta=base*pct/100;sign=-1 if action.startswith("уменьш") else 1;res=base+sign*delta
        return f"Результат: {fmt(res)}.\n{fmt(pct)}% от {fmt(base)} = {fmt(delta)}; {fmt(base)} {'−' if sign<0 else '+'} {fmt(delta)} = {fmt(res)}."
    m=re.fullmatch(fr"(?:какой процент составляет|какую долю в процентах составляет|сколько процентов составляет)\s+({N})\s+от\s+({N})",s)
    if m:
        a,b=map(value,m.groups())
        if b==0:return "Не удалось вычислить процент: нельзя делить на ноль."
        res=a/b*100;return f"Результат: {fmt(res)}%.\nРасчёт: {fmt(a)} / {fmt(b)} × 100 = {fmt(res)}%."
    m=re.fullmatch(fr"(?:что|какое число)\s+(больше|меньше)\s*[:,]?\s*({N})\s*(?:или|и)\s*({N})",s)
    if m:
        a,b=map(value,m.groups()[1:])
        if a==b:return f"Числа равны: {fmt(a)} = {fmt(b)}."
        ans=max(a,b) if m[1]=="больше" else min(a,b)
        return f"{fmt(ans)} {m[1]}. Сравнение: {fmt(max(a,b))} > {fmt(min(a,b))}."
    # Spoken arithmetic with exact decimal input, no arbitrary code evaluation.
    m=re.fullmatch(fr"({N})\s+(плюс|минус|умножить на|умножь на|разделить на|поделить на|деленное на)\s+({N})",s)
    if m:
        a,b=value(m[1]),value(m[3]);op=m[2]
        if op=="плюс":res=a+b;sign="+"
        elif op=="минус":res=a-b;sign="−"
        elif op.startswith("умнож"):res=a*b;sign="×"
        else:
            if b==0:return "Не удалось вычислить: нельзя делить на ноль."
            res=a/b;sign="÷"
        return f"Результат: {fmt(res)}.\nРасчёт: {fmt(a)} {sign} {fmt(b)} = {fmt(res)}."
    return None
