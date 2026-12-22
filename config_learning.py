"""Read-only, conservative config text extraction. Never execute config."""
import re
import json
from pathlib import Path
CONFIG_EXT={".json",".ini",".cfg",".conf",".yaml",".yml",".toml",".xml"}
SECRET=re.compile(r"""(?ix)
    -----BEGIN\s+(?:[A-Z ]+\s+)?PRIVATE\s+KEY----- |
    (?:^|[\s"'\[{,])(?:password|passwd|passphrase|api[ _-]?key|
    access[ _-]?token|refresh[ _-]?token|client[ _-]?secret|private[ _-]?key|
    secret|token|authorization|пароль|секрет|токен)["']?\s*[:=]\s*["']?[^\s,}\]"']+
""")
def safe(text):
    return not bool(SECRET.search(text))
def extract(path):
    p=Path(path);body=p.read_text(encoding="utf-8-sig",errors="replace")
    if not safe(body):raise ValueError("Конфигурация может содержать секретные значения; не сохраняю её.")
    values=[]
    if p.suffix.lower()==".json":
        try:
            def walk(value,prefix="",depth=0):
                if depth>8 or len(values)>=500:return
                if isinstance(value,dict):
                    for k,v in value.items():walk(v,(prefix+"." if prefix else "")+str(k)[:80],depth+1)
                elif isinstance(value,list):
                    for i,v in enumerate(value[:20]):walk(v,prefix+f"[{i}]",depth+1)
                elif prefix:
                    values.append((prefix,json.dumps(value,ensure_ascii=False)[:180]))
            walk(json.loads(body))
        except (ValueError,TypeError,RecursionError):pass
    else:
        section=""
        for line in body.splitlines()[:3000]:
            line=line.strip()
            if re.fullmatch(r"\[[\w. -]{1,80}\]",line):section=line[1:-1]
            m=re.fullmatch(r"([\w.-]{1,80})\s*[:=]\s*([^#;\n]{1,180})",line)
            if m:
                label=(section+"." if section else "")+m[1]
                values.append((label,m[2].strip()))
                if len(values)>=500:break
    formatted=[f"Параметр {k} в конфигурации {p.name} имеет значение {v}." for k,v in values]
    return ("\n".join(formatted)+"\n\nИсходный текст конфигурации (данные):\n"+body) if formatted else body
