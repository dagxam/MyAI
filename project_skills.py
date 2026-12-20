"""Bounded practical skills. All generated files stay in the local projects folder.
PHP is a parameterized local generator; web documents are not executable plugins.
"""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from study import ready,setup,now,PHP_DOCS
from topic_catalog import HTML_DOCS,ANIMATION_DOCS,classify,ANIMATION_CODE
from html import escape

def requested(q):
    text=q.strip()
    return bool(re.match(r"^(?:пожалуйста\s+)?(?:создай|сделай|напиши|разработай|сгенерируй)\b",text,re.I)
                and re.search(r"\b(?:php|пхп|html|css)\b",text,re.I)
                and re.search(r"\b(?:страниц\w*|сайт\w*|index\.php|index\.html|файл\w*|бегущ\w*|двига\w*)\b",text,re.I))

def literal(text):
    # PHP single-quoted strings only interpret backslash and single quote.
    return "'"+text.replace("\\","\\\\").replace("'","\\'")+"'"

def parameters(q):
    title=re.search(r"(?:название|заголовок)\s*[:=]\s*(.+?)(?=\s+текст\s*[:=]|$)",q,re.I|re.S)
    desc=re.search(r"(?:текст|описание)\s*[:=]\s*(.+)$",q,re.I|re.S)
    quoted=re.findall(r'«([^»]+)»|"([^"]+)"',q)
    items=[a or b for a,b in quoted]
    title=(title[1].strip(' "«».,') if title else items[0] if items else "Мой сайт")[:120]
    body=(desc[1].strip(' "«»') if desc else items[1] if len(items)>1 else "Добро пожаловать! Здесь можно разместить информацию о вашем проекте.")[:3000]
    dark=bool(re.search(r"темн(?:ая|ый|ую|ом)|тёмн(?:ая|ый|ую|ом)",q,re.I))
    return title or "Мой сайт",body,dark

def build_page(title,body,dark=False):
    bg,fg,card,muted,accent=("#101827","#f8fafc","#1e293b","#b9c9dd","#93c5fd") if dark else ("#f0f5fb","#172554","#ffffff","#52657c","#2563eb")
    return """<?php
declare(strict_types=1);
$title = """+literal(title)+""";
$body = """+literal(body)+""";
function e(string $value): string {
    return htmlspecialchars($value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}
?><!doctype html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title><?= e($title) ?></title>
<style>
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;
font-family:system-ui,-apple-system,'Segoe UI',sans-serif;
background:"""+bg+""";color:"""+fg+"""}
main{width:min(760px,100%);background:"""+card+""";padding:clamp(28px,6vw,64px);
border-radius:24px;box-shadow:0 18px 60px #12345618}
h1{font-size:clamp(2rem,6vw,3.8rem);line-height:1.12;letter-spacing:-.04em;margin:0 0 24px;color:"""+accent+"""}
p{font-size:1.12rem;line-height:1.7;color:"""+muted+""";white-space:pre-wrap;overflow-wrap:anywhere}
</style>
</head>
<body>
<main>
<h1><?= e($title) ?></h1>
<p><?= e($body) ?></p>
</main>
</body>
</html>
"""

def create(c,root,q):
    setup(c)
    if not re.search(r"\b(?:php|пхп)\b",q,re.I):
        return create_html(c,root,q)
    if not ready(c):
        return "Сначала дай мне изучить PHP. Напиши «Обучись в сети: как создать страницу на PHP», а затем повтори просьбу."
    if re.search(r"\b(?:регистрац\w*|авторизац\w*|mysql|баз[аыуе] данн\w*|админк\w*|корзин\w*|оплат\w*|логин\w*|форм[аыу] обратной связи)\b",q,re.I):
        return "Я пока умею создавать простые PHP-страницы. Для регистрации, базы данных, платежей и других сложных функций ещё нужны отдельные проверенные навыки."
    title,body,dark=parameters(q)
    root=Path(root).resolve()
    projects=root/"projects"
    if projects.is_symlink():raise ValueError("Папка projects является ссылкой; выбери обычную папку.")
    projects.mkdir(exist_ok=True)
    if projects.resolve().parent!=root:raise ValueError("Недопустимый путь проекта.")
    folder=Path(tempfile.mkdtemp(prefix="php-page-",dir=projects))
    page=folder/"index.php";page.write_text(build_page(title,body,dark),encoding="utf-8")
    validation="Синтаксис PHP не проверен: интерпретатор не найден."
    php=shutil.which("php")
    if php:
        try:
            result=subprocess.run([php,"-n","-l",str(page)],capture_output=True,encoding="utf-8",errors="replace",timeout=15)
            validation="PHP: синтаксическая проверка пройдена." if result.returncode==0 else "PHP: проверка не пройдена. "+(result.stdout+result.stderr)[:500]
        except (OSError,subprocess.TimeoutExpired):validation="PHP: проверка недоступна."
    (folder/"README.txt").write_text("Простая PHP-страница.\nФайл index.php содержит заголовок, текст, HTML и CSS.\n"
    "Если PHP установлен, запустите в папке проекта php -S 127.0.0.1:8000 и откройте http://127.0.0.1:8000/ .\n"
    "Сервер автоматически не запускается.\n"+validation+"\nИсточники изучения:\n"+"\n".join(x[1] for x in PHP_DOCS),encoding="utf-8")
    rel=str(folder.relative_to(root))
    c.execute("INSERT INTO created_projects(created_at,kind,title,path,validation) VALUES (?,?,?,?,?)",(now(),"php_page",title,rel,validation))
    return f"Готово! Я создал страницу «{title}».\n\nФайл: {page}\n{validation}\n\nВ папке проекта есть инструкция запуска. Я ничего не запускал и не изменял файлы других проектов."

def list_projects(c,root):
    setup(c)
    rows=c.execute("SELECT title,path,validation,kind FROM created_projects ORDER BY id DESC LIMIT 10").fetchall()
    if not rows:return "У меня пока нет созданных проектов."
    return "Вот мои проекты:\n"+"\n".join(f"• {title} — {Path(root)/path/('index.php' if kind=='php_page' else 'index.html')}\n  {validation}" for title,path,validation,kind in rows)

def create_html(c,root,q):
    animated=classify(q)=="animation"
    skill="css_animation" if animated else "html_page"
    if not ready(c,skill):
        return "Сначала напиши «Учись: "+("бегущая строка HTML CSS" if animated else "как создать страницу HTML CSS")+"» при включённой сети, затем повтори просьбу."
    if re.search(r"\b(?:регистрац\w*|авторизац\w*|mysql|админк\w*|корзин\w*|оплат\w*|логин\w*)\b",q,re.I):
        return "Пока могу создать простую HTML-страницу. Для серверных функций ещё нужны отдельные навыки."
    title,body,dark=parameters(q)
    root=Path(root).resolve()
    projects=root/"projects"
    if projects.is_symlink():raise ValueError("Папка projects является ссылкой.")
    projects.mkdir(exist_ok=True)
    if projects.resolve().parent!=root:raise ValueError("Недопустимый путь проекта.")
    folder=Path(tempfile.mkdtemp(prefix="html-page-",dir=projects))
    css="*{box-sizing:border-box}body{font-family:system-ui;min-height:100vh;display:grid;place-items:center;margin:0;padding:24px;background:"+("#101827;color:#f8fafc" if dark else "#f0f5fb;color:#172554")+"}main{width:min(760px,100%);padding:32px;border-radius:20px;background:"+("#1e293b" if dark else "white")+"}h1{font-size:clamp(2rem,6vw,3rem)}p{line-height:1.6;overflow-wrap:anywhere;white-space:pre-wrap}"
    content="<h1>"+escape(title)+"</h1><p>"+escape(body)+"</p>"
    if animated:
        content+=ANIMATION_CODE.split("<style>")[0].replace("Бегущая строка",escape(body))
        css+="\n"+ANIMATION_CODE.split("<style>",1)[1].split("</style>",1)[0]
    page=folder/"index.html"
    page.write_text('<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>'+escape(title)+'</title><link rel="stylesheet" href="style.css"></head><body><main>'+content+'</main></body></html>',encoding="utf-8")
    (folder/"style.css").write_text(css,encoding="utf-8")
    validation="Созданы HTML и CSS; визуальный просмотр в браузере не выполнялся."
    (folder/"README.txt").write_text("Открой index.html в браузере.\n"+validation+"\nИсточники:\n"+"\n".join(d[1] for d in (ANIMATION_DOCS if animated else HTML_DOCS)),encoding="utf-8")
    c.execute("INSERT INTO created_projects(created_at,kind,title,path,validation) VALUES (?,?,?,?,?)",(now(),skill,title,str(folder.relative_to(root)),validation))
    return f"Готово! Создал HTML-проект «{title}».\nФайл: {page}\nCSS: {folder/'style.css'}\n{validation}"
