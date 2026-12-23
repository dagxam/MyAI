"""Parse deliberate local drag-and-drop input; no automatic reads or visits."""
from pathlib import Path
from urllib.parse import urlparse
import re
from local_study import safe_path,STUDY_EXT

def parse(data,splitlist,plain_text=False):
    value=str(data).strip()
    if not value:raise ValueError("Нет материалов для обучения.")
    # Only a single deliberate URL, never arbitrary dragged instructions.
    if re.fullmatch(r"https?://[^\s<>]{1,1000}",value,re.I):
        p=urlparse(value)
        if p.hostname and not p.username and not p.password:return "url",value
        raise ValueError("Выбери открытую ссылку без данных для входа.")
    if plain_text:
        from clipboard_learning import validate
        return "text",validate(value)
    items=tuple(splitlist(value))
    if not items or len(items)>30:raise ValueError("За раз перетащи не более 30 файлов или папок.")
    paths=[]
    for raw in items:
        p=Path(raw)
        if not p.is_absolute():raise ValueError("Перетащи реальный файл или папку, а не произвольный текст.")
        p=safe_path(p)
        if p.is_file() and p.suffix.lower() not in STUDY_EXT:
            raise ValueError("Неподдерживаемый учебный файл: "+p.name)
        if not (p.is_dir() or p.is_file()):raise ValueError("Объект не является обычным файлом или папкой.")
        if p not in paths:paths.append(p)
    return "paths",tuple(paths)
