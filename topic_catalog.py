"""Small curated learning routes and original offline practical explanations."""
import re
from reasoning import normalize

HTML_DOCS=(
    ("MDN — структура HTML","https://developer.mozilla.org/en-US/docs/Learn_web_development/Getting_started/Your_first_website/Creating_the_content",("html","element")),
    ("MDN — оформление CSS","https://developer.mozilla.org/en-US/docs/Learn_web_development/Core/Styling_basics/Getting_started",("css","html")),
)
ANIMATION_DOCS=(
    ("MDN — CSS-анимации","https://developer.mozilla.org/en-US/docs/Web/CSS/Guides/Animations/Using",("animation","keyframes")),
)
SHORTCUT_DOCS=(
    ("Microsoft — ярлыки рабочего стола","https://support.microsoft.com/en-au/windows/experience/personalization/customize-the-desktop-icons-in-windows",("shortcut","desktop")),
)
DOCS=HTML_DOCS+ANIMATION_DOCS+SHORTCUT_DOCS

def classify(text):
    key=normalize(text)
    if re.search(r"\bярлык\w*\b|\bярлыч\w*\b",key) and re.search(r"\b(?:рабоч\w* стол\w*|windows|виндовс|пк|ссылк\w*)\b",key):return "shortcut"
    if re.search(r"\b(?:бегущ\w*|двига\w*|движ\w*|анимац\w*|прокруч\w*|marquee|keyframes)\b",key) and re.search(r"\b(?:строк\w*|текст\w*|html|css)\b",key):return "animation"
    if not re.search(r"\b(?:php|пхп)\b",key) and re.search(r"\b(?:html|css)\b",key) and (re.search(r"\b(?:страниц\w*|сайт\w*|дизайн\w*|верст\w*|оформ\w*|основ\w*)\b",key) or key in {"html","css","html css"}):return "html"
    return None

def curriculum(topic):
    return {"shortcut":SHORTCUT_DOCS,"animation":ANIMATION_DOCS,"html":HTML_DOCS}.get(classify(topic),())

def corrected(text):
    # A conservative dictionary of known joined/misspelled search words;
    # no blanket fuzzy substitutions of people's names or arbitrary text.
    for pattern,replacement in ((r"\bкакот[кп]?рыть\b","как открыть"),(r"\bкакзоздать\b|\bкаксоздать\b","как создать"),(r"\bстрокка\b","строка"),(r"\bдвигающююся\b","двигающуюся"),(r"\bярлк\b","ярлык"),(r"\bоткртыть\b","открыть")):
        text=re.sub(pattern,replacement,text,flags=re.I)
    return text

def search_hint(text):
    route=classify(text)
    if route:return {"shortcut":"Windows создать ярлык рабочего стола","animation":"CSS анимация бегущая строка keyframes","html":"HTML CSS создание веб страницы"}[route]
    text=corrected(text)
    words=re.findall(r"[а-яёa-z0-9+#.-]+",text.lower())
    skip=set("так как каким образом можно нужно мне пожалуйста примеру например создать сделать открыть научиться узнать что такое расскажи объясни".split())
    simplified=" ".join(w for w in words if w not in skip)
    return simplified if len(simplified)>=3 else text

ANIMATION_CODE="""<div class="ticker"><span>Бегущая строка</span></div>
<style>
.ticker { overflow: hidden; }
.ticker span { display: inline-block; padding-left: 100%; white-space: nowrap;
  animation: ticker 12s linear infinite; }
@keyframes ticker {
  from { transform: translateX(0); }
  to { transform: translateX(-100%); }
}
.ticker:hover span, .ticker:focus-within span { animation-play-state: paused; }
@media (prefers-reduced-motion: reduce) {
  .ticker span { animation: none; padding-left: 0; white-space: normal; }
}
</style>"""

def guide(text):
    route=classify(text)
    if route=="shortcut":
        return ("Чтобы создать ярлык на рабочем столе Windows:\n"
                "1. Щёлкни правой кнопкой мыши по свободному месту рабочего стола.\n"
                "2. Выбери «Создать» → «Ярлык».\n"
                "3. Укажи адрес сайта или путь к файлу (например, к MyAI.exe). Нажми «Далее».\n"
                "4. Введи название и нажми «Готово».\n\n"
                "Для файла можно также открыть его расположение, нажать правой кнопкой → «Показать дополнительные параметры» → «Отправить» → «Рабочий стол (создать ярлык)».\n\nИсточник: "+SHORTCUT_DOCS[0][1])
    if route=="animation":
        return ("Сделать движущуюся строку можно через CSS-анимацию. Вот готовый пример: вставь его в HTML внутри body.\n\n"
                +ANIMATION_CODE+"\n\nЧисло 12s задаёт длительность движения: меньше — быстрее. Для пользователей, отключивших анимации, текст останется неподвижным.\nИсточник: "+ANIMATION_DOCS[0][1])
    if route=="html":
        return ("HTML определяет содержание страницы, CSS — оформление. Создай папку сайта, в ней два файла: index.html и style.css.\n\n"
                "index.html:\n<!doctype html>\n<html lang=\"ru\"><head><meta charset=\"utf-8\"><title>Мой сайт</title><link rel=\"stylesheet\" href=\"style.css\"></head><body><h1>Мой сайт</h1><p>Добро пожаловать!</p></body></html>\n\n"
                "style.css:\nbody { font-family: system-ui; margin: 40px; background: #f0f5fb; color: #172554; }\nh1 { color: #2563eb; }\n\nОткрой index.html в браузере. Для изменения дизайна редактируй style.css.\nИсточники: "+"\n".join(d[1] for d in HTML_DOCS))
    return None
