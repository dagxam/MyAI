import os
os.environ.setdefault('OPENBLAS_NUM_THREADS','2')
os.environ.setdefault('OMP_NUM_THREADS','2')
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
                    c.commit()
            except Exception as e:
                errors += 1
                report(f'{p.name}: {e}')
    return f'Обработано: {count}. Ошибок: {errors}.'
def correct(q, a):
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS corrections (question TEXT PRIMARY KEY, answer TEXT)')
        c.execute('INSERT OR REPLACE INTO corrections VALUES (?,?)',(q.strip().lower(),a.strip()))

def train(report, cancelled=lambda:False):
    from neural_model import train_models
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS corrections (question TEXT PRIMARY KEY, answer TEXT)')
        corrections=c.execute('SELECT question,answer FROM corrections ORDER BY rowid DESC LIMIT 250').fetchall()
        # Explicit training materials only. Wide disk scans remain searchable,
        # but their contents are not incorporated into model weights automatically.
        docs=[]
        total=0
        for path, body in c.execute('SELECT path,substr(body,1,16000) FROM documents ORDER BY rowid DESC'):
            if Path(path).is_absolute() or path=="Характеристики устройства":
                continue
            docs.append(body)
            total+=len(body)
            if total>=240000 or len(docs)>=100: break
    return train_models(DATA,docs,corrections,report,cancelled)

def answer(q, previous="", online=False):
    from dialogue import respond
    with db() as c:
        from web_search import query_from, search
        query=query_from(q)
        result=respond(q,c,DATA,previous) if query is None else 'Для поиска включи сеть.'
        if online and (query is not None or result.startswith('Не нашёл достаточно')):
            result=search(query or q)
        c.execute('INSERT INTO history VALUES (?,?)',(q,result))
        return result

def main():
    from tkinter import messagebox, simpledialog
    import queue
    root=tk.Tk()
    root.title('MyAI 0.9 Alpha — локальная нейросеть')
    root.geometry('1100x720')
    root.minsize(760,470)
    root.configure(bg='#101827')
    root.columnconfigure(1,weight=1)
    root.rowconfigure(0,weight=1)
    style=ttk.Style(root)
    style.theme_use('clam')
    style.configure('TButton',padding=9,background='#25364d',foreground='#e5edf8',borderwidth=0,font=('Segoe UI',10))
    style.map('TButton',background=[('active','#395a81'),('disabled','#1d2939')],foreground=[('disabled','#718096')])
    style.configure('Accent.TButton',background='#2563eb',foreground='white')
    style.configure('TFrame',background='#101827')
    style.configure('TLabel',background='#101827',foreground='#c7d4e5')
    style.configure('TCheckbutton',background='#101827',foreground='#c7d4e5')
    left=tk.Frame(root,bg='#152235',width=240)
    left.grid(row=0,column=0,sticky='nsew')
    left.grid_propagate(False)
    tk.Label(left,text='MyAI',font=('Segoe UI',27,'bold'),bg='#152235',fg='#f1f5ff').pack(anchor='w',padx=20,pady=(24,0))
    tk.Label(left,text='Локальный интеллект',font=('Segoe UI',10),bg='#152235',fg='#a3b6d2').pack(anchor='w',padx=20,pady=(2,22))
    panel=ttk.Frame(root,padding=18)
    panel.grid(row=0,column=1,sticky='nsew')
    panel.rowconfigure(1,weight=1)
    panel.columnconfigure(0,weight=1)
    title=tk.Label(panel,text='Общение',bg='#101827',fg='#f1f5ff',font=('Segoe UI',20,'bold'))
    title.grid(row=0,column=0,sticky='w',pady=(0,12))
    chatframe=tk.Frame(panel,bg='#1c293d')
    chatframe.grid(row=1,column=0,sticky='nsew')
    chatframe.rowconfigure(0,weight=1); chatframe.columnconfigure(0,weight=1)
    chat=tk.Text(chatframe,bg='#1c293d',fg='#e8f0fa',font=('Segoe UI',12),wrap='word',state='disabled',padx=18,pady=16,borderwidth=0,highlightthickness=0)
    chat.grid(row=0,column=0,sticky='nsew')
    scrollbar=ttk.Scrollbar(chatframe,command=chat.yview)
    scrollbar.grid(row=0,column=1,sticky='ns')
    chat.configure(yscrollcommand=scrollbar.set)
    chat.tag_configure('user',foreground='#80b6ff')
    chat.tag_configure('status',foreground='#9fb4d0')
    def log(s,tag=None):
        chat.configure(state='normal')
        chat.insert('end',s+'\n\n',tag or '')
        chat.see('end')
        chat.configure(state='disabled')
    messages=queue.Queue()
    busy=False
    auto_job=None
    stop_scan=threading.Event()
    status=tk.StringVar(value='Готов к работе')
    auto=tk.BooleanVar(value=False)
    network=tk.BooleanVar(value=False)
    progress=tk.DoubleVar(value=0)
    last_question=None
    worker_thread=None
    closing=False
    def report(s):
        messages.put(('report',str(s)))
    def launch(label,fn,done=None):
        nonlocal busy,worker_thread
        if busy:
            status.set('Сначала дождись завершения текущей задачи.')
            return False
        busy=True
        progress.set(0)
        status.set(label)
        stop_scan.clear()
        buttons_state('disabled')
        def work():
            try: messages.put(('done',(fn(),done,None)))
            except Exception as e: messages.put(('done',(None,done,str(e))))
        worker_thread=threading.Thread(target=work,daemon=True)
        worker_thread.start()
        return True
    def poll():
        nonlocal busy
        if closing:
            return
        try:
            while True:
                typ,payload=messages.get_nowait()
                if typ=='report':
                    status.set(payload)
                    import re
                    match=re.search(r'(\d+)%',payload)
                    if match:
                        value=int(match.group(1))
                        progress.set(value/2 if 'ранжирование' in payload else 50+value/2)
                else:
                    value,done,error=payload
                    busy=False
                    buttons_state('normal')
                    if error:
                        status.set('Ошибка: '+error)
                        log('Ошибка: '+error,'status')
                    elif done:
                        done(value)
                    else:
                        status.set(str(value))
                        log(str(value),'status')
                    schedule_auto()
        except queue.Empty:
            pass
        root.after(100,poll)
    def open_education():
        os.startfile(str(EDU))
    def learn_and_train():
        report(learn(report,cancelled=stop_scan.is_set))
        if stop_scan.is_set(): return 'Обучение остановлено.'
        report('Обучаю нейросети на CPU…')
        return train(report,stop_scan.is_set)
    def device_cycle():
        with db() as c:
            info=f'Операционная система: {platform.system()} {platform.release()}\nАрхитектура: {platform.machine()}\nПроцессор: {platform.processor() or "Не определён"}\nЛогических процессоров: {os.cpu_count()}'
            c.execute('INSERT OR REPLACE INTO documents VALUES (?,?)',('Характеристики устройства',info))
        return learn(report,device=True,cancelled=stop_scan.is_set)
    def schedule_auto():
        nonlocal auto_job
        if auto_job is not None:
            root.after_cancel(auto_job); auto_job=None
        if auto.get() and not busy and not closing:
            auto_job=root.after(300000,run_auto)
    def run_auto():
        nonlocal auto_job
        auto_job=None
        if auto.get() and not busy:
            launch('Сканирую локальные документы…',device_cycle)
        elif auto.get():
            schedule_auto()
    def toggle_auto():
        if auto.get():
            if not messagebox.askyesno('Самообучение','Разрешить чтение поддерживаемых документов на фиксированных дисках? Содержимое хранится локально. Автоматическое сканирование не обучает веса на личных файлах.'):
                auto.set(False); return
            if busy: schedule_auto()
            else: run_auto()
        else:
            if busy: stop_scan.set()
            schedule_auto()
    def stop():
        auto.set(False)
        stop_scan.set()
        schedule_auto()
        status.set('Остановка после текущей операции…' if busy else 'Остановлено')
    def sidebar(label,command,accent=False):
        b=ttk.Button(left,text=label,command=command,style='Accent.TButton' if accent else 'TButton')
        b.pack(fill='x',padx=16,pady=4)
        return b
    learnbtn=sidebar('Обучиться',lambda:launch('Изучаю папку education…',learn_and_train),True)
    trainbtn=sidebar('Тренировать нейросеть',lambda:launch('Обучаю нейросети…',lambda:train(report,stop_scan.is_set)))
    sidebar('Папка обучения',open_education)
    ttk.Checkbutton(left,text='Самообучение',variable=auto,command=toggle_auto).pack(anchor='w',padx=16,pady=(14,4))
    sidebar('Остановить',stop)
    def toggle_network():
        if network.get() and not messagebox.askyesno('Сеть','Разрешить отправку текущего вопроса в Википедию и Open Library, если нужен сетевой поиск? Документы и память не отправляются.'):
            network.set(False)
        netbtn.configure(text='Сеть: ВКЛ' if network.get() else 'Сеть: ВЫКЛ',style='Online.TButton' if network.get() else 'Offline.TButton')
    def switch_network():
        network.set(not network.get())
        toggle_network()
    style.configure('Online.TButton',background='#15803d',foreground='white')
    style.configure('Offline.TButton',background='#b91c1c',foreground='white')
    netbtn=sidebar('Сеть: ВЫКЛ',switch_network)
    netbtn.configure(style='Offline.TButton')
    ttk.Label(left,text='Прогресс обучения').pack(anchor='w',padx=16,pady=(8,0))
    ttk.Progressbar(left,variable=progress,maximum=100).pack(fill='x',padx=16,pady=4)
    percent=tk.StringVar(value='0%')
    progress.trace_add('write',lambda *_:percent.set(f'{progress.get():.0f}%'))
    ttk.Label(left,textvariable=percent).pack(anchor='center')
    tk.Label(left,text='Нейросети: CPU\nМодели обучаются с нуля',justify='left',bg='#152235',fg='#9fb4d0',font=('Segoe UI',10)).pack(side='bottom',anchor='w',padx=18,pady=16)
    bottom=ttk.Frame(panel)
    bottom.grid(row=2,column=0,sticky='ew',pady=(12,0))
    bottom.columnconfigure(0,weight=1)
    entry=ttk.Entry(bottom,font=('Segoe UI',12))
    entry.grid(row=0,column=0,sticky='ew',ipady=8,padx=(0,8))
    def send(event=None):
        nonlocal last_question
        q=entry.get().strip()
        if not q or busy: return
        old=last_question or ""
        online=network.get()
        if launch('Ищу подтверждённый ответ…',lambda:answer(q,old,online),lambda a:(log('MyAI: '+a),status.set('Готов к работе'))):
            last_question=q
            entry.delete(0,'end')
            log('Вы: '+q,'user')
    sendbtn=ttk.Button(bottom,text='Отправить',command=send,style='Accent.TButton')
    sendbtn.grid(row=0,column=1,sticky='e')
    entry.bind('<Return>',send)
    actions=ttk.Frame(panel)
    actions.grid(row=3,column=0,sticky='ew',pady=(8,0))
    def edit_answer():
        if busy or not last_question: return
        a=simpledialog.askstring('Обучение на исправлении','Правильный ответ:',parent=root)
        if a and a.strip():
            correct(last_question,a)
            log('Исправление сохранено: '+a,'status')
            launch('Обучаю нейросети на исправлениях…',lambda:train(report,stop_scan.is_set))
    editbtn=ttk.Button(actions,text='Исправить ответ',command=edit_answer)
    editbtn.pack(side='left')
    def experimental():
        if busy: return
        prompt=entry.get().strip() or last_question or 'myai'
        def generate():
            from neural_model import TinyLanguage
            return TinyLanguage(DATA/'language.npz').generate(prompt)
        launch('Генерирую экспериментальный текст…',generate,lambda a:(log('Эксперимент (не фактологический ответ): '+a,'status'),status.set('Готов к работе')))
    genbtn=ttk.Button(actions,text='Тест языковой модели',command=experimental)
    genbtn.pack(side='left',padx=8)
    footer=ttk.Frame(panel)
    footer.grid(row=4,column=0,sticky='ew',pady=(10,0))
    ttk.Label(footer,text='MyAI 0.9 Alpha').pack(side='left')
    ttk.Label(footer,textvariable=status,wraplength=390).pack(side='left',padx=12)
    def update_app():
        if busy:
            messagebox.showinfo('Обновление','Дождись завершения обучения или останови его.')
            return
        if not (ROOT/'update.bat').is_file():
            messagebox.showerror('Обновление','Не найден update.bat.')
            return
        if messagebox.askyesno('Обновление','Закрыть MyAI и загрузить обновление из GitHub?'):
            try:
                env=os.environ.copy()
                env['PYINSTALLER_RESET_ENVIRONMENT']='1'
                if os.name=='nt' and getattr(sys,'frozen',False):
                    import ctypes
                    ctypes.windll.kernel32.SetDllDirectoryW(None)
                subprocess.Popen(['cmd.exe','/d','/c','update.bat'],cwd=str(ROOT),creationflags=subprocess.CREATE_NEW_CONSOLE,env=env)
            except OSError as e:
                messagebox.showerror('Обновление',str(e)); return
            close()
    updatebtn=ttk.Button(footer,text='Обновить',command=update_app)
    updatebtn.pack(side='right')
    activebuttons=(learnbtn,trainbtn,sendbtn,editbtn,genbtn,updatebtn,netbtn)
    def buttons_state(state):
        for b in activebuttons: b.configure(state=state)
    def close():
        nonlocal closing
        if busy:
            if messagebox.askyesno('Завершение','Остановить текущую задачу? Дождись сохранения прогресса.'):
                stop()
            return
        closing=True
        root.destroy()
    root.protocol('WM_DELETE_WINDOW',close)
    log('Готов. Добавь учебные материалы и нажми «Обучиться». Нейросети обучаются с нуля на CPU. Ответы основаны на локальных источниках. Генерация экспериментальная.','status')
    try:
        with db() as c:
            recent=c.execute('SELECT question,answer FROM history ORDER BY rowid DESC LIMIT 10').fetchall()
        for q,a in reversed(recent):
            log('Вы: '+q,'user'); log('MyAI: '+a)
        if recent: last_question=recent[0][0]
    except Exception as e: log('Не удалось восстановить историю: '+str(e),'status')
    poll()
    entry.focus_set()
    root.mainloop()
def self_test():
    """Noninteractive smoke test for the staged frozen executable."""
    try:
        import tempfile
        import numpy
        import pypdf
        import docx
        import openpyxl
        from neural_model import NeuralRanker, TinyLanguage
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)
            rank=NeuralRanker(path/'ranker.npz')
            lm=TinyLanguage(path/'language.npz')
            assert rank.w.size and lm.w.size
        root=tk.Tk()
        root.withdraw()
        root.update_idletasks()
        root.destroy()
        return 0
    except Exception:
        import traceback
        (ROOT/'self_test.log').write_text(traceback.format_exc(),encoding='utf-8')
        return 1

if __name__ == '__main__':
    if '--self-test' in sys.argv:
        sys.exit(self_test())
    main()
