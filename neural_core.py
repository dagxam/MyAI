"""Local character n-gram retrieval; not a generative neural model."""
import re
import math
from collections import Counter

STOP = {'как','какой','какая','какие','что','где','когда','кто','кому','чем','это','или','для','при','над','под','его','она','они','все','был','быть'}
def features(text):
    result = Counter()
    for word in re.findall(r'[^\W\d_]+',text.lower().replace('ё','е')):
        if word in STOP or len(word)<3:
            continue
        result['w:'+word] += 2
        for i in range(len(word)-2):
            result['g:'+word[i:i+3]] += 1
    return result

def similarity(a,b):
    if not a or not b:
        return 0
    score = sum(v*b.get(k,0) for k,v in a.items())
    norm = math.sqrt(sum(v*v for v in a.values())*sum(v*v for v in b.values()))
    value = score/norm
    return value if value >= 0.16 else 0
