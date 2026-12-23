"""Portable, from-scratch causal attention language model.
Byte tokens support any UTF-8 text without a fixed word dictionary. Checkpoints
contain only numeric arrays; the same format works on CPU and CUDA.
"""
from pathlib import Path
import math
import numpy as np
from neural_model import atomic_save

CONTEXT, WIDTH, FF, VOCAB = 96, 48, 96, 260
PAD, BOS, ANSWER, EOS = range(256, 260)
FORMAT = 1

def encode(text):
    return list(text.encode("utf-8", errors="replace"))

def decode(ids):
    return bytes(i for i in ids if 0 <= i < 256).decode("utf-8", errors="replace")

def samples(documents, pairs):
    # Keep document boundaries explicit; questions and answers are distinct.
    sequences = []
    for q, a in pairs:
        if q.strip() and a.strip():
            sequences.append([BOS]+encode(q)[-(CONTEXT//2-1):]+[ANSWER]+encode(a)+[EOS])
    for body in documents:
        if body.strip():
            sequences.append([BOS]+encode(body)+[EOS])
    return sequences

def softmax(x, xp):
    p=xp.exp(x-x.max(axis=-1,keepdims=True))
    return p/p.sum(axis=-1,keepdims=True)

class Brain:
    def __init__(self,path):
        self.path=Path(path)
        self.rng=np.random.default_rng(202612)
        self.steps=0
        self.backend="CPU"
        self.loss=None
        self.params={}
        for name,shape in (("embed",(VOCAB,WIDTH)),("pos",(CONTEXT,WIDTH)),
                ("q",(WIDTH,WIDTH)),("k",(WIDTH,WIDTH)),("v",(WIDTH,WIDTH)),
                ("proj",(WIDTH,WIDTH)),("ff",(WIDTH,FF)),("out",(FF,WIDTH)),
                ("head",(WIDTH,VOCAB))):
            self.params[name]=self.rng.normal(0,.1 if name in ("embed","pos") else 1/math.sqrt(shape[0]),shape).astype(np.float32)
        self.params["bias"]=np.zeros(VOCAB,np.float32)
        if self.path.is_file():
            with np.load(self.path,allow_pickle=False) as f:
                if int(f["format"])!=FORMAT: raise ValueError("Неподдерживаемая версия нейронного ядра")
                for name,p in self.params.items():
                    arr=f[name]
                    if arr.shape!=p.shape or not np.isfinite(arr).all():raise ValueError("Повреждены веса нейронного ядра")
                    self.params[name]=arr.astype(np.float32)
                self.steps=int(f["steps"])
                if self.steps<0:raise ValueError("Повреждён счётчик обучения")
                self.backend=str(f["backend"].item())
                self.loss=float(f["loss"])
                if not math.isfinite(self.loss):raise ValueError("Повреждена метрика обучения")

    def forward(self,ids,p,xp):
        n=ids.shape[1]
        x=p["embed"][ids]+p["pos"][:n]
        q=x@p["q"]; k=x@p["k"]; v=x@p["v"]
        scale=WIDTH**-.5
        a=softmax(xp.where(xp.tri(n,dtype=bool), (q@k.swapaxes(-1,-2))*scale,-1e9),xp)
        av=a@v
        h=x+av@p["proj"]
        ff=xp.tanh(h@p["ff"])
        z=h+ff@p["out"]
        logits=z@p["head"]+p["bias"]
        return logits,(x,q,k,v,a,av,h,ff,z)

    def gradients(self,ids,targets,p,xp):
        logits,cache=self.forward(ids,p,xp)
        x,q,k,v,a,av,h,ff,z=cache
        prob=softmax(logits,xp)
        rows=xp.arange(ids.shape[0])[:,None]
        cols=xp.arange(ids.shape[1])[None,:]
        mask=targets!=PAD
        count=xp.maximum(mask.sum(),1)
        loss=-xp.sum(xp.log(xp.maximum(prob[rows,cols,targets],1e-8))*mask)/count
        prob[rows,cols,targets]-=1
        d=prob*mask[...,None]/count
        def weight(i,j):return i.reshape(-1,i.shape[-1]).T@j.reshape(-1,j.shape[-1])
        g={"head":weight(z,d),"bias":d.sum(axis=(0,1))}
        dz=d@p["head"].T
        g["out"]=weight(ff,dz)
        df=(dz@p["out"].T)*(1-ff**2)
        g["ff"]=weight(h,df)
        dh=dz+df@p["ff"].T
        g["proj"]=weight(av,dh)
        dav=dh@p["proj"].T
        da=dav@v.swapaxes(-1,-2)
        dv=a.swapaxes(-1,-2)@dav
        ds=a*(da-(da*a).sum(axis=-1,keepdims=True))*WIDTH**-.5
        dq=ds@k; dk=ds.swapaxes(-1,-2)@q
        g["q"]=weight(x,dq);g["k"]=weight(x,dk);g["v"]=weight(x,dv)
        dx=dh+dq@p["q"].T+dk@p["k"].T+dv@p["v"].T
        g["embed"]=xp.zeros_like(p["embed"]);xp.add.at(g["embed"],ids,dx)
        g["pos"]=xp.zeros_like(p["pos"]);g["pos"][:ids.shape[1]]=dx.sum(axis=0)
        return float(loss),g

    def train(self,documents,pairs,steps=80,batch=4,cancel=lambda:False,report=lambda s:None,xp=np):
        sequences=samples(documents,pairs)
        if not sequences or cancel():return None
        # CPU and GPU both use identical portable checkpoints. Sample both
        # instruction examples and document chunks, including older material.
        # Teacher pairs precede documents. Reserve one row for systematic
        # replay so even a short new lesson is seen among hundreds of texts.
        n_pairs=sum(ANSWER in seq[:CONTEXT] for seq in sequences)
        p={k:xp.asarray(v).copy() for k,v in self.params.items()}
        completed=0
        loss=None
        for step in range(steps):
            if cancel():break
            x=np.full((batch,CONTEXT),PAD,np.int32);y=x.copy()
            for row in range(batch):
                index=step%n_pairs if row==0 and n_pairs else int(self.rng.integers(len(sequences)))
                seq=sequences[index]
                # Include the beginning, in particular the question/answer
                # separator, as well as a random window in long documents.
                start=0 if step%2==0 or row==0 else int(self.rng.integers(max(1,len(seq)-CONTEXT)))
                segment=seq[start:start+CONTEXT+1]
                n=len(segment)-1
                x[row,:n]=segment[:-1];y[row,:n]=segment[1:]
                # For instruction examples predict the answer, not the prompt.
                if index<n_pairs and ANSWER in segment:
                    y[row,:segment.index(ANSWER)]=PAD
            loss,g=self.gradients(xp.asarray(x),xp.asarray(y),p,xp)
            if not math.isfinite(loss):raise ValueError("Нестабильное обучение; прежние веса сохранены")
            norm=float(xp.sqrt(sum((a*a).sum() for a in g.values())))
            rate=.07/max(1,norm)
            for name in p:p[name]-=rate*g[name]
            completed+=1
            if (step+1)%10==0 or step+1==steps:
                report(f"Нейронное ядро: {100*(step+1)//steps}% • loss {loss:.3f}")
        if not completed:return None
        vals={k:np.asarray(v if xp is np else xp.asnumpy(v)) for k,v in p.items()}
        if not all(np.isfinite(v).all() for v in vals.values()):raise ValueError("Нестабильные веса; прежняя модель сохранена")
        backend="CPU" if xp is np else "CUDA"
        atomic_save(self.path,format=FORMAT,steps=self.steps+completed,backend=backend,loss=loss,**vals)
        self.params=vals;self.steps+=completed;self.backend=backend;self.loss=loss
        return loss

    def score(self,question,candidate):
        """Conditional improvement over an unprompted baseline, not truth."""
        if not self.steps:return 0.
        q=encode(question)[-(CONTEXT//2-1):]
        a=encode(candidate)[:CONTEXT//2]
        if not a:return 0.
        def loss(prefix):
            seq=prefix+a
            logits,_=self.forward(np.asarray([seq[:-1]],np.int32),self.params,np)
            prob=softmax(logits,np)[0,len(prefix)-1:]
            return float(-np.log(np.maximum(prob[np.arange(len(a)),a],1e-8)).mean())
        return float(np.clip(loss([BOS,ANSWER])-loss([BOS]+q+[ANSWER]),-1,1))

    def score_batch(self,question,candidates,xp=np):
        """Batched conditional scores on CPU or compatible GPU, same weights."""
        if not self.steps:return [0.]*len(candidates)
        texts=list(candidates)
        q=encode(question)[-(CONTEXT//2-1):]
        params={k:xp.asarray(v) for k,v in self.params.items()}
        out=[]
        for start in range(0,len(texts),8):
            group=texts[start:start+8]
            answers=[encode(x)[:CONTEXT//2] for x in group]
            length=max((len(a) for a in answers),default=0)
            if not length:out.extend([0.]*len(group));continue
            def batch_loss(prefix):
                n=len(prefix)+length-1
                ids=np.full((len(group),n),PAD,np.int32)
                targets=np.full((len(group),length),PAD,np.int32)
                mask=np.zeros((len(group),length),bool)
                for i,a in enumerate(answers):
                    seq=prefix+a
                    ids[i,:len(seq)-1]=seq[:-1]
                    targets[i,:len(a)]=a
                    mask[i,:len(a)]=True
                logits,_=self.forward(xp.asarray(ids),params,xp)
                prob=softmax(logits[:,len(prefix)-1:len(prefix)-1+length],xp)
                rows=xp.arange(len(group))[:,None];cols=xp.arange(length)[None,:]
                vals=-xp.log(xp.maximum(prob[rows,cols,xp.asarray(targets)],1e-8))
                m=xp.asarray(mask)
                return (vals*m).sum(axis=1)/xp.maximum(m.sum(axis=1),1)
            values=xp.clip(batch_loss([BOS,ANSWER])-batch_loss([BOS]+q+[ANSWER]),-1,1)
            out.extend(np.asarray(values if xp is np else xp.asnumpy(values),dtype=float).tolist())
        return out

    def generate(self,prompt,length=160,cancel=lambda:False):
        if not self.steps:return "Сначала обучи нейронное ядро."
        context=[BOS]+encode(prompt)[-(CONTEXT//2-1):]+[ANSWER]
        generated=[]
        for _ in range(min(length,400)):
            if cancel():break
            logits,_=self.forward(np.asarray([context[-CONTEXT:]],np.int32),self.params,np)
            logits=logits[0,-1].copy();logits[PAD:BOS+1]=-1e9;logits[ANSWER]=-1e9
            order=np.argsort(logits)[-12:]
            prob=softmax(logits[order]/.85,np).astype(np.float64);prob/=prob.sum()
            token=int(self.rng.choice(order,p=prob))
            if token==EOS:break
            generated.append(token);context.append(token)
        return decode(generated)

class GroundedRanker:
    """Let learned contextual associations refine already-relevant evidence.
    A network prediction cannot bypass lexical coverage and source checks.
    """
    def __init__(self,ranker,brain):
        self.ranker=ranker;self.brain=brain
    def scores(self,question,candidates):
        if not self.brain.steps:return self.ranker.scores(question,candidates)
        from compute_runtime import profile,rank_scores,parallel_rank_possible
        count=min(profile().candidates,len(candidates))
        texts=list(candidates)[:count]
        if parallel_rank_possible(count):
            from concurrent.futures import ThreadPoolExecutor
            # CPU performs the ordinary ranker while GPU computes learned
            # attention scores; only combine evidence-qualified candidates.
            with ThreadPoolExecutor(max_workers=1) as pool:
                job=pool.submit(rank_scores,self.brain,question,texts)
                base=self.ranker.scores(question,candidates)
                scores=job.result()
        else:
            base=self.ranker.scores(question,candidates)
            scores=rank_scores(self.brain,question,texts)
        result=np.asarray(base,dtype=float).copy()
        for i,value in enumerate(scores):result[i]+=.3*value
        return result
