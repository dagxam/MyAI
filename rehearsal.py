"""Bounded local spaced rehearsal, not a measure of consciousness or truth."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import math

HOURS=6

def setup(c):
    c.execute("""CREATE TABLE IF NOT EXISTS rehearsal_state(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), count INTEGER NOT NULL,
        last_completed TEXT NOT NULL, last_result TEXT NOT NULL
    )""")

def current(c):
    setup(c)
    return c.execute("SELECT count,last_completed,last_result FROM rehearsal_state WHERE singleton=1").fetchone()

def due(c,now=None):
    row=current(c)
    if row is None:return True
    now=now or datetime.now(timezone.utc)
    try:previous=datetime.fromisoformat(row[1])
    except ValueError:return True
    if previous.tzinfo is None:previous=previous.replace(tzinfo=timezone.utc)
    return now-previous>=timedelta(hours=HOURS)

def phase(c):
    row=current(c)
    return row[0] if row else 0

def complete(c,result,now=None):
    now=now or datetime.now(timezone.utc)
    c.execute("INSERT OR REPLACE INTO rehearsal_state VALUES (1,?,?,?)",
              (phase(c)+1,now.isoformat(timespec="seconds"),result))

def sample_text(body,budget,phase=0):
    """Cover different sections of long books on successive rehearsals."""
    if len(body)<=budget:return [body]
    n=min(8,max(1,budget//1000))
    size=budget//n
    if phase==0:
        offsets=[round(i*(len(body)-size)/max(1,n-1)) for i in range(n)]
    else:
        # Deterministic low-discrepancy sweep within equal sections; repeat
        # can explore middle pages not in the original sample, no random I/O.
        f=(phase*.6180339887498949)%1
        segment=len(body)//n
        offsets=[min(len(body)-size,i*segment+int(max(0,segment-size)*f)) for i in range(n)]
    return [body[start:start+size] for start in offsets]

def diagnostic(data,pairs,limit=20):
    """Compare model preference for known answers to unrelated known examples.

    This is rehearsal of existing training examples, not held-out accuracy and
    not a truth score. Do not invent false labels or promote guessed answers.
    """
    from brain import Brain
    model=Brain(Path(data)/"brain.npz")
    if not model.steps:return 0,0
    pairs=[(q,a) for q,a in pairs if q and a][:limit]
    if len(pairs)<2:return 0,0
    checked=correct=0
    for i,(q,a) in enumerate(pairs):
        negative=next((other for j,(_,other) in enumerate(pairs) if j!=i and other!=a),None)
        if negative is None:continue
        pos,neg=model.score(q,a),model.score(q,negative)
        if math.isfinite(pos) and math.isfinite(neg):
            checked+=1
            correct+=pos>neg
    return correct,checked
