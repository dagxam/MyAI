"""Own word-level neural language model, trained from random weights.
Growing bounded vocabulary; append-only token IDs across checkpoints.
The model is experimental, not a source of facts.
"""
from pathlib import Path
from collections import Counter
import math
import re
import numpy as np
from neural_model import atomic_save

CAPACITY, CONTEXT, EMBED, HIDDEN = 8192, 8, 24, 96
INITIAL_CAPACITY=2048
SPECIAL = ["<pad>","<unk>","<end>"]

def tokenize(text):
    return re.findall(r"[а-яёa-z0-9]+|[.,!?;:—-]",text.lower())

class WordLanguage:
    def __init__(self,path):
        self.path=Path(path); self.rng=np.random.default_rng(2026)
        self.vocab=SPECIAL.copy(); self.steps=0; self.backend="CPU"
        self.capacity=INITIAL_CAPACITY
        self.e=self.rng.normal(0,.08,(self.capacity,EMBED)).astype(np.float32)
        self.w=self.rng.normal(0,1/math.sqrt(CONTEXT*EMBED),(CONTEXT*EMBED,HIDDEN)).astype(np.float32)
        self.b=np.zeros(HIDDEN,np.float32)
        self.o=self.rng.normal(0,1/math.sqrt(HIDDEN),(HIDDEN,self.capacity)).astype(np.float32)
        self.c=np.zeros(self.capacity,np.float32)
        if self.path.is_file():
            with np.load(self.path,allow_pickle=False) as f:
                self.vocab=f["vocab"].tolist(); self.steps=int(f["steps"])
                self.backend=str(f["backend"].item()) if "backend" in f else "CPU"
                capacity=f["e"].shape[0] if f["e"].ndim==2 else 0
                if capacity not in (2048,4096,8192) or self.vocab[:3]!=SPECIAL or len(self.vocab)>capacity or len(set(self.vocab))!=len(self.vocab):
                    raise ValueError("Повреждён словарь языковой модели")
                expected={"e":(capacity,EMBED),"w":(CONTEXT*EMBED,HIDDEN),"b":(HIDDEN,),"o":(HIDDEN,capacity),"c":(capacity,)}
                for k,shape in expected.items():
                    val=f[k]
                    if val.shape!=shape or not np.isfinite(val).all():
                        raise ValueError("Повреждены веса словесной модели")
                    setattr(self,k,val.astype(np.float32))
                self.capacity=capacity
    def grow(self,needed):
        size=self.capacity
        while size<min(needed,CAPACITY):size*=2
        if size==self.capacity:return
        extra=size-self.capacity
        self.e=np.concatenate((self.e,self.rng.normal(0,.08,(extra,EMBED)).astype(np.float32)),axis=0)
        self.o=np.concatenate((self.o,self.rng.normal(0,1/math.sqrt(HIDDEN),(HIDDEN,extra)).astype(np.float32)),axis=1)
        self.c=np.pad(self.c,(0,extra))
        self.capacity=size
    def ids(self,text):
        index={w:i for i,w in enumerate(self.vocab)}
        return [index.get(w,1) for w in tokenize(text)]
    def train(self,corpus,steps=160,cancel=lambda:False,report=lambda s:None,xp=np):
        if cancel():return None
        # Pad each lesson independently. A neighbouring book or question
        # must not provide the context of the next answer's first word.
        lines=[tokenize(line) for line in corpus[:400000].splitlines() if line.strip()]
        words=[word for line in lines for word in line]
        if not words or steps<=0:return None
        known=set(self.vocab)
        new=[w for w,_ in Counter(words).most_common() if w not in known][:CAPACITY-len(self.vocab)]
        if len(self.vocab)+len(new)>self.capacity:
            self.grow(len(self.vocab)+len(new))
            report(f"Расширил словарь до {self.capacity-3} слов без потери старых весов.")
        self.vocab.extend(new)
        index={w:i for i,w in enumerate(self.vocab)}
        stream=[];positions=[]
        for line in lines:
            if not line:continue
            start=len(stream)
            stream.extend([0]*CONTEXT+[index.get(w,1) for w in line]+[2])
            positions.extend(range(start,start+len(line)+1))
        ids=np.asarray(stream,dtype=np.int32)
        positions=np.asarray(positions,dtype=np.int32)
        names=("e","w","b","o","c")
        e,w,b,o,c=[xp.asarray(getattr(self,k)).copy() for k in names]
        active=len(self.vocab)
        # Keep padding inert. Only active columns need momentum buffers.
        parameters=(e,w,b,o[:,:active],c[:active])
        velocity=[xp.zeros_like(param) for param in parameters]
        loss=None
        for i in range(steps):
            if cancel():break
            sampled=self.rng.integers(0,len(positions),size=32)
            # Explicit lessons are placed first. Make a deterministic pass
            # through their targets as well as rehearsing the entire corpus.
            sampled[:8]=(8*i+np.arange(8))%len(positions)
            at=positions[sampled]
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
            grad_e[0]=0
            gradients=(grad_e,z.T@dh,dh.sum(axis=0),h.T@prob,prob.sum(axis=0))
            for param,speed,grad in zip(parameters,velocity,gradients):
                speed*=.8
                speed+=xp.clip(grad,-1,1)
                param-=.065*speed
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
    def next_logits(self,prompt):
        """Next-token logits for decoding inside a grounded vocabulary."""
        if not self.steps:return {}
        ctx=([0]*CONTEXT+self.ids(prompt))[-CONTEXT:]
        x=self.e[np.asarray(ctx)].reshape(-1)
        h=np.tanh(x@self.w+self.b)
        logits=h@self.o[:,:len(self.vocab)]+self.c[:len(self.vocab)]
        return dict(zip(self.vocab,logits.tolist()))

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
