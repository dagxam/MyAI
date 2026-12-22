"""Local photo annotations and a small example-based scene memory.

Only exact files can recall person annotations. Scene suggestions compare
coarse whole-image colours, not faces or biometric features. No person is
identified from a new photo, and no inferred label is silently confirmed.
"""
import hashlib
import json
import re
from pathlib import Path
import numpy as np
from vision import IMAGE_EXT,MAX_PIXELS
from curiosity import get,put,clear
from privacy import sensitive

def setup(c):
    c.execute("""CREATE TABLE IF NOT EXISTS photo_memory(
        digest TEXT PRIMARY KEY, label TEXT NOT NULL, kind TEXT NOT NULL,
        features TEXT, name TEXT NOT NULL)""")

def request(q):
    text=q.casefold()
    if 'http://' in text or 'https://' in text or "прочитай" in text or "текст" in text:return False
    return bool(re.search(r"\b(?:фото|фотографи\w*|фоток|фотку|снимок|снимк\w*|картин\w*|изображени\w*)\b",text) and
                re.search(r"\b(?:кто|что|где|изучи|распознай|посмотри|запомни|покажи|узнай)\b",text))

def features(path):
    from PIL import Image,ImageOps
    path=Path(path)
    if path.suffix.casefold() not in IMAGE_EXT or path.stat().st_size>20*1024*1024:
        raise ValueError("Выбери обычное изображение до 20 МБ.")
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    with Image.open(path) as pic:
        if pic.width*pic.height>MAX_PIXELS:raise ValueError("Изображение слишком большое.")
        pic=ImageOps.exif_transpose(pic).convert("RGB")
        # Global colour/spatial layout on a coarse grid; deliberately no face
        # detection, facial landmarks, embeddings or biometric comparisons.
        small=np.asarray(pic.resize((4,4),Image.Resampling.BOX),dtype=np.float32)/255
        return digest,small.reshape(-1).tolist()

def inspect(c,path):
    setup(c)
    digest,vector=features(path)
    known=c.execute("SELECT label,kind FROM photo_memory WHERE digest=?",(digest,)).fetchone()
    if known:
        return "Это тот же изученный файл. Ты подписал его так: "+known[0]+"."
    vec=np.asarray(vector)
    labels={}
    for label,kind,raw in c.execute("SELECT label,kind,features FROM photo_memory WHERE kind IN ('место','предмет') AND features IS NOT NULL LIMIT 500"):
        try:distance=float(np.sqrt(np.mean((vec-np.asarray(json.loads(raw)))**2)))
        except (ValueError,TypeError):continue
        labels.setdefault((kind,label),[]).append(distance)
    scores=sorted((sorted(distances)[1],kind,label) for (kind,label),distances in labels.items() if len(distances)>=2)
    hint=""
    if scores and scores[0][0]<.16 and (len(scores)==1 or scores[1][0]-scores[0][0]>.05):
        hint="По общим цветам и расположению деталей снимок похож на изученные примеры «"+scores[0][2]+"». Это лишь предположение. "
    put(c,"photo.pending",json.dumps([digest,Path(path).name,vector],ensure_ascii=False))
    return hint+"Что изображено на снимке? Напиши «Место: …», «Предмет: …», «Человек: …» или «Описание фото: …». Я не угадываю имя человека; запоминаю только твою подпись."

def interact(c,q):
    pending=get(c,"photo.pending")
    if not pending:return None
    if q.strip().casefold() in {"пропусти фото","отмени изучение фото"}:
        clear(c,"photo.pending");return "Хорошо, не сохраняю подпись к этому фото."
    m=re.match(r"^\s*(место|предмет|человек|описание фото)\s*:\s*(.+)$",q,re.I|re.S)
    if not m:return None
    kind,label=m[1].casefold(),m[2].strip()
    if len(label)>500 or sensitive(label):return "Не буду сохранять секретные данные. Дай короткую безопасную подпись."
    digest,name,vector=json.loads(pending)
    setup(c)
    # Person annotations are linked only to the exact file; no facial feature
    # vector is retained or used for recognizing people in other images.
    c.execute("INSERT OR REPLACE INTO photo_memory VALUES (?,?,?,?,?)",
              (digest,label,kind,json.dumps(vector) if kind in {"место","предмет"} else None,name))
    clear(c,"photo.pending")
    # Keep user-confirmed text for local reasoning. A person label stays in
    # the exact-file annotation memory rather than training unknown faces.
    if kind!="человек":
        from knowledge import approve
        approve(c,"Что изображено на учебном фото "+digest[:12]+"?",label)
        return "Спасибо, я сохранил подпись как учебный пример: "+label+"."
    return "Запомнил твою подпись к этому конкретному снимку: "+label+"."

def erase(c):
    setup(c)
    count=c.execute("DELETE FROM photo_memory").rowcount
    c.execute("DELETE FROM approved_knowledge WHERE question LIKE 'что изображено на учебном фото %'")
    clear(c,"photo.pending")
    return count
