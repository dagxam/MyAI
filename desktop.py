import os
import subprocess
import platform
import time
import sqlite3
import threading
import tkinter as tk
from tkinter import ttk
from pathlib import Path
import sys
ROOT = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
EDU = ROOT / 'education'
DATA = ROOT / 'local_data'
EDU.mkdir(exist_ok=True)
DATA.mkdir(exist_ok=True)
def db():
    c = sqlite3.connect(DATA / 'knowledge.sqlite3')
    c.execute('CREATE TABLE IF NOT EXISTS documents (path TEXT PRIMARY KEY, body TEXT)')
    c.execute('CREATE TABLE IF NOT EXISTS history (question TEXT, answer TEXT)')
    return c
def extract(p):
    ext = p.suffix.lower()
    if ext == '.pdf':
        from pypdf import PdfReader
        return '\n'.join(page.extract_text() or '' for page in PdfReader(p).pages)
    if ext == '.docx':
        from docx import Document
        d = Document(p)
        return '\n'.join([x.text for x in d.paragraphs] + [' | '.join(c.text for c in r.cells) for t in d.tables for r in t.rows])
    if ext == '.xlsx':
        from openpyxl import load_workbook
        w = load_workbook(p, read_only=True, data_only=True)
        try:
            return '\n'.join(' | '.join(str(v) if v is not None else '' for v in row) for s in w for row in s.values)
        finally:
            w.close()
    if ext in {'.txt','.md','.csv','.json','.py','.html','.css','.js','.php'}:
        return p.read_text(encoding='utf-8-sig', errors='replace')
    return None
def learn(report, device=False, cancelled=lambda: False):
    if device:
        from device_scan import scan_files
        paths = scan_files(EDU, ROOT, cancelled)
    else:
        paths = EDU.rglob('*')
    count = errors = 0
    with db() as c:
        for p in paths:
            if cancelled():
                break
            if not p.is_file() or p.is_symlink() or (not device and not p.resolve().is_relative_to(EDU.resolve())):
                continue
            try:
                if p.stat().st_size > 20 * 1024 * 1024:
                    continue
                body = extract(p)
                if body is not None and body.strip():
                    c.execute('INSERT OR REPLACE INTO documents VALUES (?,?)', (str(p.relative_to(EDU)) if p.is_relative_to(EDU) else str(p),body))
                    count += 1
            except Exception as e:
                errors += 1
                report(f'{p.name}: {e}')
    return f'Обработано: {count}. Ошибок: {errors}.'
def correct(q, a):
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS corrections (question TEXT PRIMARY KEY, answer TEXT)')
        c.execute('INSERT OR REPLACE INTO corrections VALUES (?,?)',(q.strip().lower(),a.strip()))

def answer(q):
    from neural_core import features, similarity
    words = features(q)
    best = (0,'')
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS corrections (question TEXT PRIMARY KEY, answer TEXT)')
        saved = c.execute('SELECT answer FROM corrections WHERE question=?',(q.strip().lower(),)).fetchone()
        if saved:
            c.execute('INSERT INTO history VALUES (?,?)',(q,saved[0]))
            return saved[0]
        for path, body in c.execute('SELECT path, body FROM documents'):
            for line in body.splitlines():
                score = similarity(words, features(line))
                if score > best[0]:
                    best = (score, f'{line[:1800]}\nИсточник: {path}')
        result = best[1] or 'В базе знаний пока нет подходящего материала.'
        c.execute('INSERT INTO history VALUES (?,?)',(q,result))
    return result
def main():
    root = tk.Tk()
    root.title('MyAI 0.5 — локальная база знаний')
    root.geometry('1050x720')
    root.minsize(720,420)
    root.configure(bg='#111827')
    style = ttk.Style(root)
    style.theme_use('clam')
    style.configure('TButton', padding=10, background='#26364d', foreground='white', font=('Segoe UI',10))
    style.configure('TFrame', background='#111827')
    style.configure('TLabel', background='#111827', foreground='#cbd5e1')
    style.map('TButton', background=[('active','#37547a')])
    tk.Label(root,text='MyAI  /  0.5 ALPHA',bg='#111827',fg='#93c5fd',font=('Segoe UI',22,'bold')).pack(anchor='w',padx=24,pady=16)
    bar = ttk.Frame(root)
    bar.pack(fill='x',padx=24)
    status = tk.StringVar(value='Готов к работе')
    chat = tk.Text(root,bg='#1f2937',fg='white',font=('Segoe UI',12),wrap='word',state='disabled',padx=16,pady=16)
    def log(s):
        chat.configure(state='normal')
        chat.insert('end',s+'\n\n')
        chat.see('end')
        chat.configure(state='disabled')
    def start():
        button.configure(state='disabled')
        status.set('Изучаю документы...')
        def work():
            try:
                result=learn(lambda s: root.after(0,log,s))
            except Exception as e:
                result=str(e)
            root.after(0,finish,result)
        threading.Thread(target=work,daemon=True).start()
    def finish(result):
        status.set(result)
        button.configure(state='normal')
    button=ttk.Button(bar,text='Обучиться',command=start)
    button.pack(side='left')
    ttk.Button(bar,text='Открыть папку обучения',command=lambda:os.startfile(EDU)).pack(side='left',padx=8)
    ttk.Label(bar,textvariable=status).pack(side='left',padx=8)
    footer=ttk.Frame(root)
    footer.pack(side='bottom',fill='x',padx=24,pady=(0,8))
    ttk.Label(footer,text='MyAI 0.4 Alpha').pack(side='left')
    def update_app():
        from tkinter import messagebox
        if not (ROOT / 'update.bat').is_file():
            messagebox.showerror('Обновление','Не найден update.bat в папке проекта.')
            return
        if messagebox.askyesno('Обновление','Закрыть MyAI и загрузить обновление из GitHub?'):
            try:
                subprocess.Popen(['cmd.exe','/d','/c','update.bat'],cwd=str(ROOT),creationflags=subprocess.CREATE_NEW_CONSOLE)
            except OSError as e:
                messagebox.showerror('Обновление',str(e))
                return
            root.destroy()
    ttk.Button(footer,text='Обновить',command=update_app).pack(side='right')
    bottom=ttk.Frame(root)
    bottom.pack(side='bottom',fill='x',padx=24,pady=(0,20))
    chat.pack(fill='both',expand=True,padx=24,pady=16)
    entry=ttk.Entry(bottom,font=('Segoe UI',12))
    entry.pack(side='left',fill='x',expand=True)
    last_question = None
    last_answer = ''
    def send(event=None):
        nonlocal last_question, last_answer
        q=entry.get().strip()
        if q:
            entry.delete(0,'end')
            log('Вы: '+q)
            last_question = q
            last_answer = answer(q)
            log('MyAI: '+last_answer)
    ttk.Button(bottom,text='Отправить',command=send).pack(side='right',padx=8)
    def edit_answer():
        from tkinter import simpledialog
        if not last_question:
            return
        a = simpledialog.askstring('Обучение на исправлении','Правильный ответ:',parent=root)
        if a and a.strip():
            correct(last_question,a)
            log('Исправление сохранено: '+a)
    ttk.Button(bottom,text='Исправить',command=edit_answer).pack(side='right')
    entry.bind('<Return>',send)
    auto = tk.BooleanVar(value=False)
    busy = False
    stop_scan = threading.Event()
    def toggle_auto():
        from tkinter import messagebox
        if auto.get():
            if not messagebox.askyesno('Самообучение','Разрешить локальное чтение документов на доступных фиксированных дисках? Содержимое будет сохранено в локальной базе MyAI.'):
                auto.set(False)
                return
            stop_scan.clear()
            scan_auto()
        else:
            stop_scan.set()
    def scan_auto():
        nonlocal busy
        if not auto.get() or busy:
            return
        busy = True
        status.set('Изучаю устройство...')
        def worker():
            try:
                with db() as c:
                    info = f'Операционная система: {platform.system()} {platform.release()}\nАрхитектура: {platform.machine()}\nПроцессор: {platform.processor() or "Не определён"}\nЛогических процессоров: {os.cpu_count()}'
                    c.execute('INSERT OR REPLACE INTO documents VALUES (?,?)', ('Характеристики устройства',info))
                result = learn(lambda s: None, device=True, cancelled=stop_scan.is_set)
            except Exception as e:
                result = str(e)
            root.after(0, done_auto, result)
        threading.Thread(target=worker,daemon=True).start()
    def done_auto(result):
        nonlocal busy
        busy = False
        status.set(result)
        if auto.get():
            root.after(300000, scan_auto)
    ttk.Checkbutton(bar,text='Самообучение',variable=auto,command=toggle_auto).pack(side='left',padx=8)
    log('Локальная база знаний. Самообучение изучает разрешённые документы на фиксированных дисках и сведения об устройстве. Нейросеть и голос пока не подключены.')
    root.mainloop()
if __name__ == '__main__':
    main()
