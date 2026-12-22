"""Small neural networks trained locally from random weights (NumPy, CPU).
No pretrained model, cloud service or downloaded weights.
"""
from pathlib import Path
import math
import os
import re
import zlib
import numpy as np

DIM, HIDDEN = 512, 64
CONTEXT, EMBED, LM_HIDDEN = 24, 16, 96
CHARS = "\n " + "абвгдеёжзийклмнопрстуфхцчшщъыьэюя" + "abcdefghijklmnopqrstuvwxyz" + "0123456789.,!?;:-—()«»/\""
VOCAB = len(CHARS)
CHAR_IDS = {c: i for i,c in enumerate(CHARS)}
STARTER = [
    ("привет", "Привет! Я MyAI, локальный помощник."),
    ("как тебя зовут", "Меня зовут MyAI."),
    ("кто ты", "Я локальный помощник MyAI."),
    ("как ты учишься", "Я тренирую собственные нейронные сети на учебных материалах и исправлениях."),
    ("где хранятся знания", "Знания хранятся в локальной базе данных."),
    ("ты знаешь всё", "Нет. Я могу ошибаться и не знать ответа."),
    ("спасибо", "Пожалуйста!"),
    ("привет как ты", "Привет! Я на связи и готов учиться. Как ты?"),
    ("добрый вечер как твои дела", "Добрый вечер! Готов продолжать наши задачи."),
    ("как твое имя", "Меня зовут MyAI, если ты ещё не выбрал другое имя."),
    ("кто ты", "Я локальный искусственный помощник, а не человек."),
    ("зачем ты", "Моя задача — учиться, искать знания и помогать пользователю."),
    ("для чего ты нужен", "Я помогаю с вопросами, изучаю разрешённые материалы и запоминаю опыт."),
    ("что ты умеешь", "Могу учиться на объяснениях, искать в памяти, проверять простые выводы и уточнять неизвестное."),
    ("если ты не знаешь ответ", "Я признаю, что знаний не хватает, и задам уточняющий вопрос."),
    ("как ты работаешь", "Я использую локальные обучаемые модели и проверяемые связи между знаниями."),
    ("почему", "Какой именно вывод нужно объяснить?"),
    ("почему ты спрашиваешь", "Мне не хватает сведений, чтобы уверенно ответить. Твоё уточнение поможет."),
    ("пока", "До встречи!"),
    ("давай поговорим", "Давай. О чём хочешь поговорить?"),
    ("как добавить документы", "Помести документы в папку education и нажми «Обучиться»."),
]
STOP = set("как какой какая какие каких что где когда кто кому чем это или для при над под его она они все был быть находится находится есть скажи расскажи пожалуйста мне".split())

def tokens(text):
    return [w for w in re.findall(r"[^\W\d_]+|\d+",text.lower().replace("ё","е")) if len(w)>1 and w not in STOP]

def vector(text):
    x = np.zeros(DIM, dtype=np.float32)
    for w in tokens(text):
        for feature in ["w:"+w] + ["g:"+w[i:i+3] for i in range(len(w)-2)]:
            x[zlib.crc32(feature.encode("utf-8")) % DIM] += 1
    return x / max(float(np.linalg.norm(x)), 1.0)

def passages(text):
    for line in re.split(r"\n+|(?<=[.!?])\s+", text):
        line = line.strip()
        if not line:
            continue
        while len(line)>700:
            cut = line.rfind(" ",0,700)
            if cut<100: cut=700
            yield line[:cut]
            line=line[cut:].strip()
        if line: yield line

def softmax(x):
    e = np.exp(x - x.max(axis=-1,keepdims=True))
    return e / e.sum(axis=-1,keepdims=True)

def atomic_save(path, **arrays):
    path = Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("wb") as stream:
        np.savez_compressed(stream, **arrays)
    os.replace(tmp,path)

class NeuralRanker:
    def __init__(self, path):
        self.path = Path(path)
        self.rng = np.random.default_rng(42)
        self.w = self.rng.normal(0,0.07,(DIM,HIDDEN)).astype(np.float32)
        self.steps=0
        if self.path.is_file():
            with np.load(self.path,allow_pickle=False) as f:
                w=f["w"]
                if w.shape != self.w.shape or not np.isfinite(w).all(): raise ValueError("Повреждён файл ранжировщика")
                self.w=w.astype(np.float32)
                self.steps=int(f["steps"])
    def encode(self,x):
        raw=np.tanh(x @ self.w)
        norms=np.maximum(np.linalg.norm(raw,axis=1,keepdims=True),1e-6)
        return raw/norms, raw, norms
    def train(self,pairs,steps=80,cancel=lambda:False,report=lambda s:None):
        if len(pairs)<2: return None
        q=np.stack([vector(p[0]) for p in pairs]); a=np.stack([vector(p[1]) for p in pairs])
        usable=(np.linalg.norm(q,axis=1)>0)&(np.linalg.norm(a,axis=1)>0)
        q,a=q[usable],a[usable]
        if len(q)<2: return None
        loss=None
        for step in range(steps):
            if cancel(): break
            idx=self.rng.choice(len(q),size=min(16,len(q)),replace=False)
            x,y=q[idx],a[idx]
            u,ur,un=self.encode(x); v,vr,vn=self.encode(y)
            prob=softmax(6*(u@v.T))
            n=len(idx); loss=float(-np.log(np.maximum(prob[np.arange(n),np.arange(n)],1e-8)).mean())
            d=prob.copy(); d[np.arange(n),np.arange(n)]-=1; d*=6/n
            gu=d@v; gv=d.T@u
            gu=(gu-u*(gu*u).sum(axis=1,keepdims=True))/un*(1-ur**2)
            gv=(gv-v*(gv*v).sum(axis=1,keepdims=True))/vn*(1-vr**2)
            grad=x.T@gu+y.T@gv
            self.w-=0.08*np.clip(grad,-1,1)
            self.steps+=1
            if (step+1)%20==0: report(f"Нейронное ранжирование: {100*(step+1)//steps}%, loss {loss:.3f}")
        if loss is not None and np.isfinite(self.w).all(): atomic_save(self.path,w=self.w,steps=self.steps)
        return loss
    def scores(self,question,candidates):
        if not self.steps or not candidates: return np.zeros(len(candidates))
        q=self.encode(vector(question)[None,:])[0][0]
        a=self.encode(np.stack([vector(x) for x in candidates]))[0]
        return a@q

class TinyLanguage:
    """Character-level next-token MLP with a learned embedding and hidden layer."""
    def __init__(self,path):
        self.path=Path(path); self.rng=np.random.default_rng(123)
        self.e=self.rng.normal(0,.1,(VOCAB,EMBED)).astype(np.float32)
        self.w=self.rng.normal(0,1/math.sqrt(CONTEXT*EMBED),(CONTEXT*EMBED,LM_HIDDEN)).astype(np.float32)
        self.b=np.zeros(LM_HIDDEN,dtype=np.float32)
        self.o=self.rng.normal(0,1/math.sqrt(LM_HIDDEN),(LM_HIDDEN,VOCAB)).astype(np.float32)
        self.c=np.zeros(VOCAB,dtype=np.float32); self.steps=0
        if self.path.is_file():
            with np.load(self.path,allow_pickle=False) as f:
                for key in ("e","w","b","o","c"):
                    val=f[key]
                    if val.shape!=getattr(self,key).shape or not np.isfinite(val).all(): raise ValueError("Повреждён файл языковой модели")
                    setattr(self,key,val.astype(np.float32))
                self.steps=int(f["steps"])
    @staticmethod
    def ids(text):
        return np.array([CHAR_IDS.get(ch,1) for ch in text.lower()],dtype=np.int32)
    def forward(self,x):
        z=self.e[x].reshape(len(x),-1)
        h=np.tanh(z@self.w+self.b)
        return z,h,h@self.o+self.c
    def train(self,corpus,steps=100,cancel=lambda:False,report=lambda s:None):
        ids=self.ids(corpus[:240000])
        if len(ids)<=CONTEXT: return None
        loss=None
        for i in range(steps):
            if cancel(): break
            at=self.rng.integers(0,len(ids)-CONTEXT,size=24)
            x=ids[at[:,None]+np.arange(CONTEXT)]
            y=ids[at+CONTEXT]; z,h,out=self.forward(x)
            p=softmax(out); n=len(y); loss=float(-np.log(np.maximum(p[np.arange(n),y],1e-8)).mean())
            p[np.arange(n),y]-=1; p/=n
            dh=(p@self.o.T)*(1-h*h)
            de=(dh@self.w.T).reshape(n,CONTEXT,EMBED)
            grad_e=np.zeros_like(self.e); np.add.at(grad_e,x,de)
            lr=.07
            for param,grad in ((self.e,grad_e),(self.w,z.T@dh),(self.b,dh.sum(axis=0)),(self.o,h.T@p),(self.c,p.sum(axis=0))):
                param-=lr*np.clip(grad,-1,1)
            self.steps+=1
            if (i+1)%25==0: report(f"Языковая модель: {100*(i+1)//steps}%, loss {loss:.3f}")
        arrays={k:getattr(self,k) for k in ("e","w","b","o","c")}
        if loss is not None and all(np.isfinite(v).all() for v in arrays.values()): atomic_save(self.path,steps=self.steps,**arrays)
        return loss
    def generate(self,prompt,length=160):
        if not self.steps: return "Сначала обучи языковую модель."
        ctx=list(self.ids((" "*CONTEXT+prompt)[-CONTEXT:]))
        result=[]
        for _ in range(min(length,300)):
            _,_,out=self.forward(np.array([ctx[-CONTEXT:]],dtype=np.int32))
            p=softmax(out[0]/.8).astype(np.float64); p/=p.sum()
            k=int(self.rng.choice(VOCAB,p=p))
            result.append(CHARS[k]); ctx.append(k)
        return "".join(result)

def train_models(data, docs, corrections, report=lambda s:None,cancel=lambda:False):
    pairs=list(STARTER)+[(q,a) for q,a in corrections if q and a]
    corpus=[]
    for body in docs:
        for chunk in passages(body):
            words=tokens(chunk)
            if len(words)>=3:
                # A partial phrase is a synthetic query, not verified QA.
                for part in (words[:5], words[-5:]):
                    pairs.append((" ".join(part),chunk))
                corpus.append(chunk)
            if len(pairs)>=900: break
        if len(pairs)>=900: break
    corpus.extend("вопрос: "+q+"\nответ: "+a for q,a in pairs[:900])
    ranker=NeuralRanker(Path(data)/"ranker.npz")
    lm=TinyLanguage(Path(data)/"language.npz")
    from compute_runtime import profile
    plan=profile()
    ranker.train(pairs,steps=plan.rank_steps,cancel=cancel,report=report)
    if not cancel(): lm.train("\n".join(corpus),steps=plan.char_steps,cancel=cancel,report=report)
    return f"CPU • шаги ранжирования: {ranker.steps} • языковой модели: {lm.steps}"
