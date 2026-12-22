"""Own word-level neural language model, trained from random weights.
Fixed max vocabulary; append-only token IDs across checkpoints.
The model is experimental, not a source of facts.
"""
from pathlib import Path
from collections import Counter
import math
import re
import numpy as np
from neural_model import atomic_save

CAPACITY, CONTEXT, EMBED, HIDDEN = 2048, 8, 24, 96
SPECIAL = ["<pad>","<unk>","<end>"]

def tokenize(text):
    return re.findall(r"[а-яёa-z0-9]+|[.,!?;:—-]",text.lower())

class WordLanguage:
    def __init__(self,path):
        self.path=Path(path); self.rng=np.random.default_rng(2026)
        self.vocab=SPECIAL.copy(); self.steps=0; self.backend="CPU"
        self.e=self.rng.normal(0,.08,(CAPACITY,EMBED)).astype(np.float32)
        self.w=self.rng.normal(0,1/math.sqrt(CONTEXT*EMBED),(CONTEXT*EMBED,HIDDEN)).astype(np.float32)
        self.b=np.zeros(HIDDEN,np.float32)
        self.o=self.rng.normal(0,1/math.sqrt(HIDDEN),(HIDDEN,CAPACITY)).astype(np.float32)
        self.c=np.zeros(CAPACITY,np.float32)
        if self.path.is_file():
            with np.load(self.path,allow_pickle=False) as f:
                self.vocab=f["vocab"].tolist(); self.steps=int(f["steps"])
                self.backend=str(f["backend"].item()) if "backend" in f else "CPU"
                if self.vocab[:3]!=SPECIAL or len(self.vocab)>CAPACITY or len(set(self.vocab))!=len(self.vocab):
                    raise ValueError("Повреждён словарь языковой модели")
                for k in ("e","w","b","o","c"):
                    val=f[k]
                    if val.shape!=getattr(self,k).shape or not np.isfinite(val).all():
                        raise ValueError("Повреждены веса словесной модели")
                    setattr(self,k,val.astype(np.float32))
    def ids(self,text):
        index={w:i for i,w in enumerate(self.vocab)}
        return [index.get(w,1) for w in tokenize(text)]
    def train(self,corpus,steps=160,cancel=lambda:False,report=lambda s:None,xp=np):
        if cancel():return None
        words=tokenize(corpus[:400000])
        if len(words)<CONTEXT+1:return None
        known=set(self.vocab)
        self.vocab.extend(w for w,_ in Counter(words).most_common(CAPACITY) if w not in known)
        self.vocab=self.vocab[:CAPACITY]
        index={w:i for i,w in enumerate(self.vocab)}
        ids=np.asarray([index.get(w,1) for w in words],dtype=np.int32)
        names=("e","w","b","o","c")
        e,w,b,o,c=[xp.asarray(getattr(self,k)).copy() for k in names]
        active=len(self.vocab)
        loss=None
        for i in range(steps):
            if cancel():break
            at=self.rng.integers(0,len(ids)-CONTEXT,size=32)
            x=xp.asarray(ids[at[:,None]+np.arange(CONTEXT)])
            y=xp.asarray(ids[at+CONTEXT])
            z=e[x].reshape(len(x),-1)
            h=xp.tanh(z@w+b)
            logits=h@o[:,:active]+c[:active]
            prob=xp.exp(logits-logits.max(axis=1,keepdims=True))
            prob/=prob.sum(axis=1,keepdims=True)
            rows=xp.arange(len(y))
            loss=float(-xp.log(xp.maximum(prob[rows,y],1e-8)).mean())
            prob[rows,y]-=1
            prob/=len(y)
            dh=(prob@o[:,:active].T)*(1-h*h)
            de=(dh@w.T).reshape(len(x),CONTEXT,EMBED)
            grad_e=xp.zeros_like(e)
            xp.add.at(grad_e,x,de)
            lr=.095
            for param,grad in ((e,grad_e),(w,z.T@dh),(b,dh.sum(axis=0)),(o[:,:active],h.T@prob),(c[:active],prob.sum(axis=0))):
                param-=lr*xp.clip(grad,-1,1)
            self.steps+=1
            if (i+1)%10==0 or i+1==steps:
                report(f"Словесная модель: {100*(i+1)//steps}%, loss {loss:.3f}")
        if loss is not None:
            vals=[np.asarray(a if xp is np else xp.asnumpy(a)) for a in (e,w,b,o,c)]
            if not all(np.isfinite(a).all() for a in vals):raise ValueError("Нестабильное обучение; прежние веса сохранены")
            self.backend="CPU" if xp is np else "CUDA"
            for k,a in zip(names,vals):setattr(self,k,a)
            atomic_save(self.path,steps=self.steps,vocab=np.asarray(self.vocab),backend=self.backend,**dict(zip(names,vals)))
        return loss
    def score(self,prompt,candidate):
        """Learned word-sequence preference; not a factuality estimate."""
        if not self.steps:return 0.0
        index={w:i for i,w in enumerate(self.vocab)}
        tokens=tokenize(candidate)
        if not tokens:return -1.0
        ctx=([0]*CONTEXT+self.ids(prompt))[-CONTEXT:]
        known=0;total=0.
        for token in tokens[:80]:
            value=index.get(token,1)
            if value!=1:
                x=self.e[np.asarray(ctx[-CONTEXT:])].reshape(-1)
                h=np.tanh(x@self.w+self.b)
                logits=h@self.o[:,:len(self.vocab)]+self.c[:len(self.vocab)]
                maxv=float(logits.max())
                total+=float(logits[value]-maxv-np.log(np.exp(logits-maxv).sum()))
                known+=1
            ctx.append(value)
        coverage=known/min(80,len(tokens))
        return float(np.clip(coverage-.5+(total/max(1,known))/10.,-1.,1.))

    def generate(self,prompt,length=35):
        if not self.steps:return "Сначала обучи словесную модель."
        available=len(self.vocab)
        ctx=([0]*CONTEXT+self.ids(prompt))[-CONTEXT:]
        generated=[]
        for _ in range(min(length,80)):
            x=self.e[np.asarray(ctx[-CONTEXT:])].reshape(-1)
            h=np.tanh(x@self.w+self.b)
            logits=h@self.o[:,:available]+self.c[:available]
            logits[:3]=-1e8
            order=np.argsort(logits)[-min(5,available-3):]
            logits=logits[order]/.65
            p=np.exp(logits-logits.max()).astype(np.float64);p/=p.sum()
            token=int(self.rng.choice(order,p=p))
            ctx.append(token);generated.append(self.vocab[token])
        return re.sub(r"\s+([.,!?;:])",r"\1"," ".join(generated))
