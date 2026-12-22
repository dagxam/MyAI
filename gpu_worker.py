"""Separate interpreter keeps CUDA dependencies out of the frozen EXE."""
import argparse
from pathlib import Path

def cuda():
    import cupy as cp
    if cp.cuda.runtime.getDeviceCount()<1: raise RuntimeError("CUDA GPU not found")
    # Real arithmetic and scatter operation, not just device detection.
    a=cp.ones((16,16),dtype=cp.float32)
    b=a@a
    cp.add.at(b,(cp.array([0]),cp.array([0])),1)
    if float(b[0,0])!=17:raise RuntimeError("CUDA test failed")
    cp.cuda.Stream.null.synchronize()
    return cp

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--probe",action="store_true")
    parser.add_argument("--steps",type=int)
    parser.add_argument("--score-input",type=Path)
    parser.add_argument("--score-output",type=Path)
    parser.add_argument("--corpus",type=Path)
    parser.add_argument("--model",type=Path)
    parser.add_argument("--cancel",type=Path)
    parser.add_argument("--kind",choices=("words","brain"),default="words")
    args=parser.parse_args()
    try:
        cp=cuda()
        name=cp.cuda.runtime.getDeviceProperties(0)["name"]
        print("CUDA: "+(name.decode(errors="replace") if isinstance(name,bytes) else str(name)),flush=True)
        if args.probe:
            # A bounded, warmed-up representative matrix batch gives a rough
            # training backend preference; the real inference path also
            # measures end-to-end latency.
            import numpy as np,time
            a=np.ones((16,96,48),dtype=np.float32);b=np.ones((48,96),dtype=np.float32)
            x=cp.asarray(a);y=cp.asarray(b)
            for _ in range(3):a@b;x@y
            cp.cuda.Stream.null.synchronize()
            start=time.perf_counter()
            for _ in range(20):a@b
            cpu=time.perf_counter()-start
            start=time.perf_counter()
            for _ in range(20):x@y
            cp.cuda.Stream.null.synchronize()
            gpu=time.perf_counter()-start
            free,_=cp.cuda.runtime.memGetInfo()
            print("GPU training preferred: "+("yes" if gpu<cpu*.85 and free>=128*1024*1024 else "no"),flush=True)
            return 0
        if args.score_input and args.score_output:
            import json
            from brain import Brain
            payload=json.loads(args.score_input.read_text(encoding="utf-8"))
            scores=Brain(args.model).score_batch(payload["question"],payload["candidates"][:48],xp=cp)
            args.score_output.write_text(json.dumps(scores),encoding="utf-8")
            return 0
        from word_model import WordLanguage
        source=args.corpus.read_text(encoding="utf-8")
        options=dict(xp=cp,cancel=lambda:args.cancel.exists(),report=lambda s:print(s,flush=True))
        if args.steps is not None:options["steps"]=max(1,min(320,args.steps))
        if args.kind=="brain":
            import json
            from brain import Brain
            docs,pairs=json.loads(source)
            Brain(args.model).train(docs,pairs,**options)
        else:
            WordLanguage(args.model).train(source,**options)
        return 0
    except Exception as exc:
        print("CUDA unavailable: "+str(exc),flush=True)
        return 1

if __name__=="__main__":
    raise SystemExit(main())
