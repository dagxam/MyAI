import os
os.environ.setdefault('OPENBLAS_NUM_THREADS',str(max(1,min(4,(os.cpu_count() or 2)//2))))
os.environ.setdefault('OMP_NUM_THREADS',os.environ['OPENBLAS_NUM_THREADS'])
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
class ClosingConnection(sqlite3.Connection):
    # sqlite3.Connection's default context manager commits but never closes.
    # Windows refuses to delete or move a database with an open connection.
    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            return super().__exit__(exc_type, exc_val, exc_tb)
        finally:
            self.close()

def db():
    c = sqlite3.connect(DATA / 'knowledge.sqlite3',factory=ClosingConnection)
    c.execute('CREATE TABLE IF NOT EXISTS documents (path TEXT PRIMARY KEY, body TEXT)')
    c.execute('CREATE TABLE IF NOT EXISTS history (question TEXT, answer TEXT)')
    from knowledge import setup
    from experience import setup as setup_experience
    setup(c)
    setup_experience(c)
    from dialogue_context import setup as setup_context
    setup_context(c)
    from mind import setup as setup_mind
    setup_mind(c)
    from study import setup as setup_study
    setup_study(c)
    from privacy import setup as setup_privacy
    from document_index import setup as setup_index
    setup_privacy(c);setup_index(c)
    from local_study import setup as setup_local
    setup_local(c)
    return c
def recorded_activity(name):
    """Keep start and outcome in the local journal even if an operation fails."""
    from functools import wraps
    def decorate(fn):
        @wraps(fn)
        def run(*args,**kwargs):
            from experience import journal
            with db() as c: journal(c,name,'started')
            try:
                result=fn(*args,**kwargs)
            except Exception as exc:
                with db() as c: journal(c,name,'failed',str(exc))
                raise
            with db() as c:
                detail=str(result or '')
                state='cancelled' if 'остановлен' in detail.lower() else 'done'
                journal(c,name,state,detail)
            return result
        return run
    return decorate

def extract(p):
    ext = p.suffix.lower()
    from vision import IMAGE_EXT,extract as image_text
    if ext in IMAGE_EXT:return image_text(p)
    from config_learning import CONFIG_EXT,extract as config_text
    if ext in CONFIG_EXT:return config_text(p)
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
    if ext in {'.html','.htm'}:
        from study import ManualParser
        raw=p.read_text(encoding='utf-8-sig',errors='replace')
        parser=ManualParser();parser.feed(raw)
        return parser.text()+"\n\nИсходная разметка (не выполняется):\n"+raw
    if ext in {'.txt','.md','.csv','.json','.py','.css','.js','.php'}:
        return p.read_text(encoding='utf-8-sig', errors='replace')
    return None
@recorded_activity("Индексирование документов")
def learn(report, device=False, cancelled=lambda: False):
    if device:
        from device_scan import scan_files
        from privacy import folders
        with db() as c: selected=folders(c)
        paths = scan_files(EDU, ROOT, cancelled,selected)
    else:
        paths = EDU.rglob('*')
    count = errors = skipped = 0
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS file_index (path TEXT PRIMARY KEY, mtime INTEGER, size INTEGER)')
        for p in paths:
            if cancelled():
                break
            if not p.is_file() or p.is_symlink() or (not device and not p.resolve().is_relative_to(EDU.resolve())):
                continue
            try:
                stat=p.stat()
                if stat.st_size > 20 * 1024 * 1024:
                    continue
                key=str(p.relative_to(EDU)) if p.is_relative_to(EDU) else str(p)
                old=c.execute('SELECT mtime,size FROM file_index WHERE path=?',(key,)).fetchone()
                if old==(stat.st_mtime_ns,stat.st_size):
                    skipped+=1
                    continue
                body = extract(p)
                if body is not None and body.strip():
                    from config_learning import safe as safe_material
                    if not safe_material(body):
                        skipped+=1;report("Пропускаю материал с возможными секретами: "+p.name);continue
                    c.execute('INSERT INTO documents(path,body) VALUES (?,?) ON CONFLICT(path) DO UPDATE SET body=excluded.body',(key,body))
                    c.execute('INSERT OR REPLACE INTO file_index VALUES (?,?,?)',(key,stat.st_mtime_ns,stat.st_size))
                    if not Path(key).is_absolute():
                        from reading_memory import record as record_read
                        record_read(c,key,body)
                    count += 1
                    if count%10==0:report(f'Новых или изменённых документов: {count}')
                    c.commit()
            except Exception as e:
                errors += 1
                report(f'{p.name}: {e}')
        if not cancelled():
            from mind import sync
            sync(c)
    return f'Новых/изменённых: {count}; без изменений: {skipped}; ошибок: {errors}.'+(' Сканирование остановлено.' if cancelled() else '')
@recorded_activity("Исправление ответа")
def correct(q, a):
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS corrections (question TEXT PRIMARY KEY, answer TEXT)')
        from dialogue_context import effective_latest
        q=effective_latest(c,q)
        c.execute('INSERT OR REPLACE INTO corrections VALUES (?,?)',(q.strip().lower(),a.strip()))
    return 'Исправлено: '+q

@recorded_activity("Проверка логических связей")
def develop(report, cancelled=lambda:False):
    from mind import sync,review,statistics
    if cancelled():return "Развитие остановлено."
    report("Обновляю связи между изученными фактами…")
    with db() as c:
        sync(c)
        from compute_runtime import profile
        checked,found=review(c,DATA,report,cancelled,limit=profile().review_limit)
        stats=statistics(c)
        from reflection import ask_conflict
        clarification=ask_conflict(c) or ""
    if cancelled():return "Развитие остановлено. Выполненная проверка сохранена."
    return (f"Проверка завершена. Исходных утверждений: {stats['Исходные утверждения']}; "
            f"логических выводов: {stats['Логические выводы']}; "
            f"противоречивых пар: {stats['Противоречивые пары']}. "
            f"Проверено прежних вопросов: {checked}; новых возможных ответов: {found}. "
            "Спроси «Покажи новые ответы» или «Сделай выводы»."+(("\n\n"+clarification) if clarification else ""))

@recorded_activity("Обучение нейросетей")
def train(report, cancelled=lambda:False, only_changed=False, rehearsal=False):
    from neural_model import train_models, STARTER
    from training_backend import train_words, train_brain
    from knowledge import training_pairs
    development=develop(report,cancelled)
    report(development)
    if cancelled():return "Обучение остановлено."
    with db() as c:
        corrections=training_pairs(c)
        # Explicit training materials only. Wide disk scans remain searchable,
        # but their contents are not incorporated into model weights automatically.
        from study import training_texts
        from local_study import training_texts as local_texts
        from rehearsal import phase
        rotation=phase(c) if rehearsal else 0
        # Do not let a rotating rehearsal change the ordinary corpus revision.
        ordinary_docs=local_texts(c)+training_texts(c)
        docs=(local_texts(c,rotation+1)+training_texts(c)) if rehearsal else list(ordinary_docs)
        total=sum(len(text) for text in docs)
        from rehearsal import sample_text
        for path, body in c.execute('SELECT path,body FROM documents ORDER BY rowid DESC'):
            if Path(path).is_absolute() or path=="Характеристики устройства":
                continue
            ordinary=sample_text(body,16000)
            chunks=sample_text(body,16000,rotation+1) if rehearsal else ordinary
            docs.extend(chunks)
            ordinary_docs.extend(ordinary)
            total+=sum(map(len,chunks))
            if total>=240000 or len(docs)>=100: break
    with db() as c:
        from syntax_learning import sync as sync_syntax
        sync_syntax(c,docs,corrections)
        from coding_knowledge import sync as sync_code
        sync_code(c)
        corrections=training_pairs(c)
    import hashlib,json
    revision=hashlib.sha256(json.dumps([STARTER,ordinary_docs,corrections],ensure_ascii=False).encode('utf-8')).hexdigest()
    marker=DATA/'training_revision.txt'
    if only_changed and not rehearsal and marker.is_file() and (DATA/'words.npz').is_file() and (DATA/'brain.npz').is_file() and marker.read_text(encoding='utf-8')==revision:
        return 'Новых учебных данных нет. Память актуальна.'+(('\n\n'+development.split('\n\n',1)[1]) if '\n\nЯ нашёл' in development else '')
    from reflection import clean_arithmetic
    docs=[clean_arithmetic(d) for d in docs]
    status=train_models(DATA,docs,corrections,report,cancelled)
    if cancelled():return 'Обучение остановлено. Выполненные шаги сохранены.'
    corpus="\n".join("вопрос: "+q+" ответ: "+a for q,a in corrections+STARTER)+"\n"+"\n".join(docs)
    words=train_words(ROOT,DATA,corpus,report,cancelled)
    if cancelled():return 'Обучение остановлено. Выполненные шаги сохранены.'
    brain=train_brain(ROOT,DATA,docs,corrections+STARTER,report,cancelled)
    if cancelled():return 'Обучение остановлено. Выполненные шаги сохранены.'
    marker.write_text(revision,encoding='utf-8')
    if rehearsal:
        from rehearsal import diagnostic,complete
        good,checked=diagnostic(DATA,corrections)
        result=f'Повторение: различил {good}/{checked} знакомых учебных ответов (не проверка истинности).' if checked else 'Повторил доступные материалы; пока мало подтверждённых примеров для сравнения.'
        with db() as c:complete(c,result)
        status+=' • '+result
    status+=f" • нейронное ядро внимания: {brain.steps} шагов, {brain.backend}, loss {brain.loss:.3f}"
    return status+f" • словесная модель: {words.steps} шагов, {len(words.vocab)-3} слов, {words.backend}"+(("\n\n"+development.split("\n\n",1)[1]) if "\n\nЯ нашёл" in development else "")


@recorded_activity("Обучение по локальным материалам")
def study_local(paths,report,cancelled,train_even_if_empty=False,rehearse=False):
    from local_study import collect_batches
    with db() as c:
        added,old,skipped,errors,limited=collect_batches(c,paths,extract,report,cancelled)
    result=f"Изучено новых/изменённых материалов: {added}; ранее изученных (без изменений): {old}; пропущено: {skipped}; ошибок: {errors}."
    if limited:result+="\nДостигнут предел непрерывной задачи. Повтори изучение этой же папки: я продолжу с оставшихся материалов."
    if cancelled():return result+"\nОбучение остановлено."
    if added or old or train_even_if_empty:
        report("Обновляю знания и обучаю нейросети на разрешённых материалах…")
        result+="\n"+train(report,cancelled,only_changed=True,rehearsal=rehearse)
    else:result+="\nНет доступных учебных текстов."
    return result

@recorded_activity("Изучение Windows")
def study_windows(report,cancelled,selected=None):
    from windows_study import system_root,collect,save
    root=system_root()
    if root is None:return "Системное изучение Windows доступно на компьютере с Windows."
    try:records=collect(root,selected,report,cancelled)
    except (OSError,ValueError) as exc:return str(exc)
    if cancelled():return "Изучение Windows остановлено."
    if not records:return "Не удалось получить безопасные сведения из выбранной системной папки."
    with db() as c:
        count=save(c,records,selected_root=(selected is None or Path(selected).resolve()==root))
    report("Обновляю учебные знания о Windows…")
    result=train(report,cancelled,only_changed=True)
    return f"Изучил безопасные сведения о Windows: {count} записей. Системные файлы не изменялись.\n"+result

@recorded_activity("Изучение темы в сети")
def study_online(topic,report,cancelled):
    from study import collect,save,report_for
    from web_search import private_query
    if not topic or private_query(topic):return "Укажи общую тему без личных данных."
    rows,warnings=collect(topic,report,cancelled)
    with db() as c:
        full,short=save(c,topic,rows)
        result=report_for(c,topic,warnings)
    if cancelled():return result+"\nОбучение остановлено."
    if full:
        try:
            report("Материалы сохранены. Обучаю локальные модели…")
            trained=train(report,cancelled,only_changed=True)
            result+="\n\n"+trained
        except Exception as exc:
            result+="\n\nМатериалы сохранены, но тренировка моделей не завершена: "+str(exc)
    return result

def answer(q, previous="", online=False, details=False, report=lambda s:None, cancelled=lambda:False):
    from dialogue import respond
    from web_search import query_from, search
    from knowledge import cache,best_confirmed
    from mind import interact as mind_interact,review_report,statistics as mind_statistics,contextual
    from reasoning import normalize
    from neural_model import NeuralRanker
    from brain import Brain,GroundedRanker
    from experience import begin_question,finish_question,memory_command,repair_context,recalled_answer,recent_questions
    from repair_guide import reply as repair_reply
    from study import request_topic,overview
    from project_skills import requested as project_requested,create as create_project,list_projects
    from portable import request as transfer_request
    from conversation import reply as conversational_reply,identity
    from topic_catalog import guide as practical_guide
    from dialogue_context import plan,remember,previous_answer
    # The original message stays in history; a contextual rewrite is separate.
    with db() as c:
        from privacy import retain
        retain(c)
        ident=begin_question(c,q)
        if not previous:
            prior=recent_questions(c,exclude=ident,limit=1)
            previous=prior[0][1] if prior else ""
    learned=0
    retry_questions=[]
    report('Анализирую запрос и проверяю контекст разговора…')
    try:
        explicit_query=query_from(q)
        if transfer_request(q)[0]:
            result="Я могу перенести всю установку на другой диск. В окне MyAI нажми «Перенести MyAI» и выбери папку назначения."
            with db() as c:
                finish_question(c,ident,result,"transfer")
                remember(c,ident,plan(c,ident,q),"transfer")
            return (result,"",[]) if details else result
        from study import request_url,learn_url
        direct_url=request_url(q)
        if direct_url:
            if not online:result="Включи «Сеть», чтобы я мог изучить открытую статью."
            elif cancelled():result="Обучение остановлено."
            else:
                with db() as c:result,read=learn_url(c,direct_url)
                if read and not cancelled():result+="\n"+train(report,cancelled,only_changed=True)
            with db() as c:finish_question(c,ident,result,"study")
            return (result,"",[]) if details else result
        from windows_study import request as windows_request
        if windows_request(q):
            result="Изучение системных компонентов запускается через «Изучить Windows» после явного разрешения в приложении."
            with db() as c:finish_question(c,ident,result,"study")
            return (result,"",[]) if details else result
        from game_learning import handle as game_handle,requested as game_request,find_rules
        with db() as c:
            game_result,game_learn=game_handle(c,q,DATA)
            if game_result:finish_question(c,ident,game_result,"game")
        if game_result:
            # Train on explicitly taught rules/words now; played outcomes
            # enter rehearsal without expensive retraining on every move.
            if game_learn and normalize(q).startswith(("правила игры ","слова игры ","города игры ")) and not cancelled():train(report,cancelled,only_changed=True)
            return (game_result,"",[]) if details else game_result
        game_title=game_request(q)
        if game_title:
            with db() as c:game_result=find_rules(c,game_title)
            if not game_result and online and not cancelled():
                study_online("правила игры "+game_title,report,cancelled)
                with db() as c:game_result=find_rules(c,game_title)
            if not game_result:game_result="Пока не знаю правил игры «"+game_title+"». Покажи учебные материалы или напиши «Правила игры "+game_title+": …». Если разрешена сеть, смогу изучить открытые сведения."
            with db() as c:finish_question(c,ident,game_result,"game")
            return (game_result,"",[]) if details else game_result
        from remembered import handle as memory_handle
        with db() as c:
            saved_note,learn_note=memory_handle(c,q,ident,DATA,previous)
            if saved_note:finish_question(c,ident,saved_note,"memory")
        if saved_note:
            if learn_note and not cancelled():train(report,cancelled,only_changed=True)
            return (saved_note,"",[]) if details else saved_note
        from reading_memory import reply as reading_reply
        with db() as c:
            reading_answer=reading_reply(c,q,DATA,previous)
            if reading_answer:finish_question(c,ident,reading_answer,"memory")
        if reading_answer:return (reading_answer,"",[]) if details else reading_answer
        from syntax_learning import handle as syntax_handle
        with db() as c:
            language_result,new_language=syntax_handle(c,q,DATA,previous)
            if language_result:finish_question(c,ident,language_result,"language")
        if language_result:
            if new_language and not cancelled():train(report,cancelled,only_changed=True)
            return (language_result,"",[]) if details else language_result
        from desktop_control import describe,report_wrong
        with db() as c:
            known_action=report_wrong(c) if normalize(q) in {"это не та программа","это не та папка","не открылось","не запустилось"} else describe(c,q)
            if known_action:
                finish_question(c,ident,known_action,"desktop")
        if known_action:return (known_action,"",[]) if details else known_action
        from desktop_control import request as open_request
        if open_request(q):
            result="Открытие папок и приложений выполняется только в окне MyAI по явной команде пользователя."
            with db() as c:finish_question(c,ident,result,"desktop")
            return (result,"",[]) if details else result
        if normalize(q) in {"повтори изученное","повтори знания","проверь себя"}:
            result=train(report,cancelled,rehearsal=True)
            with db() as c:finish_question(c,ident,result,"study")
            return (result,"",[]) if details else result
        from photo_memory import request as photo_request
        from local_study import request as local_request
        if photo_request(q) or local_request(q):
            result="Выбери фото, учебную книгу или папку в приложении MyAI. Я не открываю внешние файлы без явного выбора."
            with db() as c:
                finish_question(c,ident,result,"study")
            return (result,"",[]) if details else result
        topic=request_topic(q)
        if topic is not None:
            if not topic:result="Назови тему, которую нужно изучить. Например: обучись в сети, как создать страницу на PHP."
            elif not online:result="Включи кнопку «Сеть», затем повтори просьбу. Я изучу доступные материалы по этой теме."
            else:result=study_online(topic,report,cancelled)
            with db() as c:
                finish_question(c,ident,result,"study")
                remember(c,ident,plan(c,ident,"Что такое "+topic if topic else q),"study")
            return (result,"",[]) if details else result
        with db() as c:
            from privacy import sensitive
            from conversation import greeting_parts,identity_name
            from understanding import analyze
            hello,remainder=greeting_parts(normalize(q),identity_name(c))
            # Only strip a greeting for a factual question. Never execute a
            # command or broaden a permission based on the stripped text.
            factual=hello and analyze(remainder).intent in {"definition","location","price","purpose","cause"}
            context=plan(c,ident,remainder if factual else q,explicit_query)
            contextual_turn=context.kind in {"followup","switch","detail"}
            actual=context.effective if (contextual_turn or (context.kind=="new" and explicit_query is None)) and context.effective else q
            if contextual_turn:
                report("Учитываю предыдущую тему: "+context.topic[:100])
            public_search=False
            candidate=""; sources=[]; origin="memory"
            # Identity and memory commands always use the message as written.
            from curiosity import interact as curiosity_interact
            from photo_memory import interact as photo_interact
            result=photo_interact(c,q) or identity(c,q,previous,DATA) or curiosity_interact(c,q,exclude=ident,previous=previous,on_learn=retry_questions.append) or memory_command(c,q,exclude=ident)
            if result is None and (normalize(q) in {"покажи источники","источники","покажи источник","откуда ты это знаешь","откуда такое знание"} or context.kind=="detail"):
                prior=previous_answer(c,ident)
                evidence=c.execute("SELECT detail FROM answer_evidence WHERE history_id=?",(prior[0],)).fetchone() if prior else None
                if evidence:
                    result=evidence[0];origin="conversation" if context.kind!="detail" else "context"
                elif normalize(q) in {"покажи источники","источники","покажи источник","откуда ты это знаешь","откуда такое знание"}:
                    result=prior[2] if prior and ("Источники:" in prior[2] or "Основание:" in prior[2] or "Источник:" in prior[2]) else "Не сохранил отдельные источники для предыдущего ответа."
                    origin="conversation"
            if result is None and context.direct:
                result=context.direct;origin="context"
            key=normalize(q)
            if result is None and key in {"что ты изучил","что ты изучил в сети","что ты выучил","что ты узнал","чему ты научился","изученные темы","мои навыки","твои навыки","что ты научился делать"}:
                result=overview(c);origin="study"
            if result is None and key in {"мои проекты","покажи проекты","где проекты","что ты создал","созданные страницы"}:
                result=list_projects(c,ROOT);origin="project"
            # Never execute an action inferred from an ambiguous follow-up.
            if result is None:
                from coding_knowledge import generate as generate_learned_code
                from code_syntax import describe as describe_syntax
                from code_practice import setup as setup_practice
                setup_practice(c)
                prior_trials=c.execute("SELECT count(*) FROM code_trials").fetchone()[0]
                learned_code=describe_syntax(c,q) or generate_learned_code(c,q,report,cancelled)
                if learned_code:
                    result=learned_code;origin="practical"
                    if (c.execute("SELECT count(*) FROM code_trials").fetchone()[0]>prior_trials
                            or q.strip().lower().rstrip(".!") in {"код верный","код правильный","код неверный","код неправильный","код не работает","код работает"}):
                        learned=1
            if result is None and project_requested(q):
                result=create_project(c,ROOT,q);origin="project"
                from experience import journal
                journal(c,"Практический навык PHP","done" if result.startswith("Готово!") else "recorded",q)
            if result is None:
                import re
                if re.match(r"^(?:создай|напиши|сделай|разработай) (?:мне )?(?:новое )?(?:приложение|программу)\b",key):
                    result="Какое приложение тебе нужно и что оно должно делать? Пока я умею создавать простые страницы по изученным примерам. Если для задачи не хватает навыка, дай мне учебный код или объяснение."
                    origin="practical"
            if result is None and key in {"покажи новые ответы","новые ответы","какие вопросы ты еще не решил","что ты еще не знаешь","неотвеченные вопросы"}:
                result=review_report(c)
            if result is None and key in {"как ты развиваешься","как ты думаешь","статистика интеллекта","что ты умеешь выводить"}:
                result="Локальное логическое ядро:\n"+"\n".join(f"{n}: {v}" for n,v in mind_statistics(c).items())
            if result is None and explicit_query is None:
                from reflection import verify_arithmetic
                computed=verify_arithmetic(c,q)
                if computed is not None:result=computed;origin="logic";candidate=computed
            if result is None and explicit_query is None:
                from tutor import conflict
                dispute=conflict(c,actual)
                if dispute:
                    result=dispute
                    origin="unresolved" if dispute.startswith("Прежнее определение отклонено") else "logic"
            if result is None and explicit_query is None:
                confirmed=best_confirmed(c,actual)
                if not confirmed:
                    from tutor import purpose
                    projection=purpose(c,actual)
                    if projection:
                        result,evidence=projection
                        c.execute("INSERT OR REPLACE INTO answer_evidence VALUES (?,?)",(ident,evidence))
                        origin="local";candidate=result
                if confirmed:
                    result=confirmed;candidate=confirmed;origin="local"
                else:
                    conversation=conversational_reply(c,q,DATA,previous) if result is None else None
                    if conversation:
                        result=conversation;origin="conversation"
                    if result is None:
                        practical=practical_guide(actual)
                        if practical:
                            result=practical;origin="practical"
                    inferred=(contextual(c,q,(context.effective if context.kind=="reason" else previous)) or mind_interact(c,actual,DATA,previous)) if result is None else None
                    if inferred:
                        result=inferred;origin="logic"
                        if result.startswith(("Да, при данных","Нет, согласно","Логический вывод:","Сведения в памяти:")):candidate=result
            if result is None and context.kind=="reason":
                prior=previous_answer(c,ident)
                if prior and "Расчёт:" in prior[2]:
                    result="Вот расчёт из предыдущего ответа:\n"+prior[2]
                elif prior:
                    result="Какой именно вывод из предыдущего ответа нужно обосновать? Уточни утверждение, и я проверю его основания."
                else:
                    result="Какой вывод нужно объяснить?"
                origin="context"
            if result is None:
                if explicit_query is None:report("Ищу ответ среди своих знаний…")
                result=respond(actual,c,DATA,previous,check_confirmed=contextual_turn) if explicit_query is None else 'Для поиска включи сеть.'
                unknown=result.startswith('Не нашёл достаточно')
                origin="documents" if result.startswith('В изученных материалах:') else "local"
                if unknown and context.kind=="detail":
                    prior=previous_answer(c,ident)
                    remembered=recalled_answer(c,actual,exclude=ident)
                    if remembered:
                        result="Продолжим тему «"+(context.topic or actual)+"».\n"+remembered;unknown=False;origin="recall"
                    elif prior and prior[2] and not prior[2].startswith(("Не нашёл","Не удалось","Понимаю")):
                        result="Вот что уже известно по этой теме:\n"+prior[2]+"\n\nКакой момент разобрать подробнее?";unknown=False;origin="context"
                guide=repair_reply(actual) if explicit_query is None and unknown else None
                past=repair_context(c,actual) if explicit_query is None else None
                if unknown and (guide or past):
                    result="\n\n".join(x for x in (guide,past) if x);origin="repair"
                elif online and (explicit_query is not None or unknown):
                    query=explicit_query if explicit_query is not None else actual
                    # A topic switch only uses the new subject written by the
                    # user. Other follow-ups may search only an already-public
                    # topic, not a local project, prior answer or private folder.
                    contextual_private=contextual_turn and context.kind!="switch" and not context.public
                    if contextual_private:
                        remembered=recalled_answer(c,actual,exclude=ident)
                        result=remembered or "Понимаю, что речь идёт о предыдущей теме. В локальных знаниях ответа нет. Напиши вопрос с названием предмета, и смогу поискать сведения."
                        origin="recall" if remembered else "unresolved"
                    elif sensitive(q) or sensitive(query):
                        result,candidate,sources,records="Запрос может содержать личные данные. Не отправляю его в сеть. Уточни публичную тему.","",[],[]
                        origin="web_failed"
                    else:
                        report("Анализирую вопрос и ищу подходящие источники…")
                        result,candidate,sources,records=search(query,GroundedRanker(NeuralRanker(DATA/"ranker.npz"),Brain(DATA/"brain.npz")))
                        public_search=bool(records)
                        if records:cache(c,actual,records)
                        from learning_loop import learn_from_search
                        learned=learn_from_search(c,query,records,candidate,sources)
                        origin="web" if candidate else "web_failed"
                        if not candidate:
                            recalled=recalled_answer(c,actual,exclude=ident)
                            if recalled:
                                result+="\n\n"+recalled;origin="recall"
                elif unknown or explicit_query is not None:
                    recalled=recalled_answer(c,actual,exclude=ident)
                    if recalled:
                        result=recalled;origin="recall"
                elif explicit_query is None and origin!='recall' and not result.startswith(('Уточни,','Сохранил')):
                    candidate=result
                    if past:result+="\n\n"+past
            if result and origin=="logic" and ("противоречие" in result.lower() or "противоречивые" in result.lower()):
                from reflection import ask_conflict
                parsed=analyze(actual)
                scope="Что такое "+" ".join(parsed.subject) if parsed.intent=="definition" else actual
                clarification=ask_conflict(c,scope)
                if clarification:result+="\n\n"+clarification;candidate="";origin="unresolved"
            if result.startswith('Не нашёл достаточно'):
                from learning_loop import next_step
                result=next_step(actual,online,previous);origin='unresolved'
            if (origin in ("unresolved","web_failed") or (origin=="logic" and result.startswith(("Пока не могу подтвердить","Не хватает сведений","Вывод заблокирован")))) and "Ответ: " not in result:
                from reflection import ask_gap
                result+=ask_gap(c,actual)
            if retry_questions:learned=1
            if result.startswith("Спасибо, я сохранил") and "учебный пример" in result and q.strip().lower().startswith(("ответ","место:","предмет:","описание фото:")):
                learned=1
            style=c.execute("SELECT value FROM profile_memory WHERE subject='speech.style'").fetchone()
            if origin in {"documents","web"} and context.kind!="detail" and (not style or style[0]!="подробно"):
                from reasoning import compact_grounded_answer
                shortened=compact_grounded_answer(actual,result)
                if shortened:
                    c.execute("INSERT OR REPLACE INTO answer_evidence VALUES (?,?)",(ident,result))
                    # The verified candidate remains complete for explicit confirmation.
                    result=shortened
            if origin=="logic" and context.kind!="detail" and ("Основание:" in result or "Расчёт:" in result):
                c.execute("INSERT OR REPLACE INTO answer_evidence VALUES (?,?)",(ident,result))
                if (not style or style[0]!="подробно") and result.startswith("Сведения в памяти:"):
                    result=result.split("\n\nОснование:",1)[0]
            if origin=="local" and "\nИсточник:" in result and context.kind!="detail" and (not style or style[0]!="подробно"):
                from tutor import concise
                c.execute("INSERT OR REPLACE INTO answer_evidence VALUES (?,?)",(ident,result))
                result=concise(result)
            finish_question(c,ident,result,origin)
            remember(c,ident,context,origin,public_search)
        if learned:
            try:
                if not cancelled():
                    report("Обновляю модели на новых примерах…")
                    train(report,cancelled,only_changed=True)
                if cancelled():
                    result+="\nОбучение остановлено."
                elif retry_questions:
                    from tutor import retry
                    with db() as c:
                        result+="\nПроверяю снова. "+retry(c,retry_questions[0],ident)
                elif origin=="web":
                    result+="\nМатериал сохранён для обучения. Сведения требуют проверки."
            except Exception as exc:
                result+="\nМатериалы сохранены, тренировку завершить не удалось. "+str(exc)
            with db() as c:finish_question(c,ident,result,origin)
        return (result,candidate,sources) if details else result
    except Exception as exc:
        with db() as c:
            finish_question(c,ident,"Ошибка обработки: "+str(exc),"error",state="failed")
        raise

def record_repair(symptom,device,action,outcome):
    from experience import add_repair
    with db() as c:return add_repair(c,symptom,device,action,outcome)

def knowledge_report():
    from knowledge import stats
    from neural_model import NeuralRanker,TinyLanguage
    from word_model import WordLanguage
    from mind import statistics as mind_statistics
    from study import statistics as study_statistics
    with db() as c:
        counts=stats(c)
        counts.update(mind_statistics(c))
        counts.update(study_statistics(c))
        from rehearsal import current
        practice=current(c)
        counts["Сеансов повторения"]=practice[0] if practice else 0
    rank=NeuralRanker(DATA/'ranker.npz')
    char=TinyLanguage(DATA/'language.npz')
    words=WordLanguage(DATA/'words.npz')
    from brain import Brain
    brain=Brain(DATA/'brain.npz')
    from quality import report as quality_report
    from compute_runtime import report as compute_report
    return compute_report()+"\n\n"+quality_report(DATA)+"\n\n"+"\n".join(f"{key}: {value}" for key,value in counts.items())+(("\nПоследнее повторение: "+practice[2]) if practice else "")+f"\n\nШаги ранжирования: {rank.steps}\nШаги символьной модели: {char.steps}\nШаги словесной модели: {words.steps}\nСловарь: {len(words.vocab)-3} слов\nПоследняя запись словесной модели: {words.backend}\nЯдро внимания: {brain.steps} шагов; {brain.backend}; loss {brain.loss if brain.loss is not None else 'нет обучения'}\n\nПроцент обучения показывает выполнение текущей задачи, не общий интеллект."
    
def main(initial_folder=None):
    from instance_lock import InstanceLock
    lock=InstanceLock(ROOT/".myai.instance")
    if not lock.acquire():
        if initial_folder:
            from explorer_integration import enqueue
            try:enqueue(DATA,initial_folder)
            except (OSError,ValueError) as exc:
                from tkinter import messagebox
                messagebox.showwarning("MyAI",str(exc))
        else:
            from tkinter import messagebox
            messagebox.showwarning("MyAI","Эта установка MyAI уже запущена.")
        return
    try:_main(initial_folder)
    finally:lock.release()

def _main(initial_folder=None):
    from tkinter import messagebox, simpledialog, filedialog
    import queue
    root=tk.Tk()
    from compute_runtime import configure as configure_compute
    configure_compute(ROOT)
    dnd_ready=False
    try:
        from tkinterdnd2 import TkinterDnD
        TkinterDnD.require(root)
        dnd_ready=True
    except (ImportError,RuntimeError,tk.TclError):
        pass
    if getattr(sys,"frozen",False):
        def cleanup_helpers():
            import re
            for item in ROOT.glob("MyAI-helper-*.exe"):
                if re.fullmatch(r"MyAI-helper-[0-9]{18,22}\.exe",item.name):
                    try:item.unlink()
                    except OSError:pass
        root.after(5000,cleanup_helpers)
    from privacy import retain
    with db() as c:retain(c)
    root.title('MyAI 2.8 Alpha — локальная нейросеть')
    root.geometry('1160x760')
    root.minsize(940,640)
    root.columnconfigure(1,weight=1)
    root.rowconfigure(0,weight=1)
    from ui_theme import apply as apply_theme,sidebar as build_sidebar,section as theme_section,style_chat,BG,PANEL,LINE,TEXT,ACCENT,MUTED
    style=apply_theme(root)
    left,sidebar_wheel=build_sidebar(root)
    def section(title):
        label=theme_section(left,title)
        label.pack(fill="x",padx=16,pady=(14,4))
        label.bind("<MouseWheel>",sidebar_wheel)
    section("Обучение")
    panel=ttk.Frame(root,padding=18)
    panel.grid(row=0,column=1,sticky='nsew')
    panel.rowconfigure(1,weight=1)
    panel.columnconfigure(0,weight=1)
    title=tk.Label(panel,text='Общение',bg=BG,fg=TEXT,font=('Segoe UI',21,'bold'))
    title.grid(row=0,column=0,sticky='w',pady=(0,12))
    chatframe=tk.Frame(panel,bg=BG,highlightbackground=LINE,highlightthickness=1,borderwidth=0)
    chatframe.grid(row=1,column=0,sticky='nsew')
    chatframe.rowconfigure(0,weight=1); chatframe.columnconfigure(0,weight=1)
    chat=tk.Text(chatframe,bg='#1c293d',fg='#e8f0fa',font=('Segoe UI',12),wrap='word',state='disabled',padx=18,pady=16,borderwidth=0,highlightthickness=0)
    chat.grid(row=0,column=0,sticky='nsew')
    scrollbar=ttk.Scrollbar(chatframe,command=chat.yview)
    scrollbar.grid(row=0,column=1,sticky='ns')
    chat.configure(yscrollcommand=scrollbar.set)
    style_chat(chat)
    pet=None
    def log(s,tag=None):
        chat.configure(state='normal')
        chat.insert('end',s+'\n\n',tag or 'assistant')
        chat.see('end')
        chat.configure(state='disabled')
        if pet is not None and tag!='user':
            low=str(s).casefold()
            if low.startswith('ошибка') or 'нет доступных учебных текстов' in low or 'не удалось распознать' in low:pet.notify(s,'error')
            elif any(x in low for x in ('две противоречащие версии','сведения есть противоречие','найдены противоречивые сведения','нужна проверка обеих версий')):pet.notify(s,'conflict')
            elif tag is None:pet.notify(s,'happy')
    def speaker():
        from conversation import identity_name
        with db() as c:return identity_name(c)+": "
    messages=queue.Queue()
    busy=False
    auto_job=None
    stop_scan=threading.Event()
    status=tk.StringVar(value='Готов к работе')
    auto=tk.BooleanVar(value=False)
    network=tk.BooleanVar(value=False)
    voice=tk.BooleanVar(value=False)
    listening=False
    allow_desktop=False
    approved_folder_roots=()
    explorer_active=False
    from speech import Speech
    speech=Speech(lambda message:messages.put(('speech_error',message)))
    def say(text):
        if voice.get():speech.say(text)
    def toggle_voice():
        if not voice.get():
            speech.stop()
            return
        if not speech.available():
            voice.set(False);messagebox.showinfo('Голос','На устройстве нет доступного локального синтезатора речи.');return
        say('Голос включён. Теперь я буду озвучивать свои ответы и вопросы.')
    ttk.Checkbutton(panel,text='Голос',variable=voice,command=toggle_voice).grid(row=0,column=0,sticky='w',padx=(135,0),pady=(0,12))
    progress=tk.DoubleVar(value=0)
    last_question=None
    last_candidate=''
    last_sources=[]
    worker_thread=None
    closing=False
    training_job=False
    current_job_label=''
    def report(s):
        messages.put(('report',str(s)))
    def launch(label,fn,done=None):
        nonlocal busy,worker_thread,training_job,current_job_label
        if busy:
            status.set('Сначала дождись завершения текущей задачи.')
            return False
        busy=True
        current_job_label=label
        training_job=any(x in label for x in ('Обучаю','Изучаю папку','Самообучение','Читаю книгу'))
        if training_job:progress.set(0)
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
        nonlocal busy,listening
        if closing:
            return
        try:
            while True:
                typ,payload=messages.get_nowait()
                if typ=='speech_error':
                    log(payload,'status');voice.set(False)
                elif typ=='report':
                    status.set(payload)
                    import re
                    match=re.search(r'(\d+)%',payload)
                    if match:
                        value=int(match.group(1))
                        if training_job:
                            # Four trainable stages, in the same order as train().
                            stage=3 if "Нейронное ядро" in payload else 2 if "Словесная" in payload else 0 if "ранжирование" in payload else 1
                            progress.set(min(100,stage*25+value/4))
                else:
                    value,done,error=payload
                    busy=False
                    listening=False
                    if training_job and not error and not stop_scan.is_set() and not (isinstance(value,tuple) and isinstance(value[0],str) and ('Мне не удалось получить учебные' in value[0] or 'Получил только краткие' in value[0] or 'тренировка моделей не завершена' in value[0] or 'без личных данных' in value[0])):progress.set(100)
                    buttons_state('normal')
                    if error:
                        status.set('Ошибка: '+error)
                        log('Ошибка: '+error,'status')
                    elif done:
                        done(value)
                    else:
                        status.set(str(value))
                        log(str(value),'status')
                        if 'Я нашёл две противоречащие версии' in str(value):say(str(value).split('Я нашёл две противоречащие версии',1)[1])
                    if closing:return
                    schedule_auto()
        except queue.Empty:
            pass
        root.after(100,poll)
    def open_education():
        os.startfile(str(EDU))
    def learn_and_train():
        report(learn(report,cancelled=stop_scan.is_set))
        if stop_scan.is_set(): return 'Обучение остановлено.'
        report('Обучаю собственные нейросети…')
        return train(report,stop_scan.is_set)
    auto_paths=()
    @recorded_activity('Диагностика устройства и самообучение')
    def device_cycle(paths):
        with db() as c:
            info=f'Операционная система: {platform.system()} {platform.release()}\nАрхитектура: {platform.machine()}\nПроцессор: {platform.processor() or "Не определён"}\nЛогических процессоров: {os.cpu_count()}'
            c.execute('INSERT OR REPLACE INTO documents VALUES (?,?)',('Характеристики устройства',info))
        scan=learn(report,cancelled=stop_scan.is_set)
        from rehearsal import due
        with db() as c:repeat=due(c)
        if paths and not stop_scan.is_set():
            return scan+"\n"+study_local(paths,report,stop_scan.is_set,train_even_if_empty=True,rehearse=repeat)
        if stop_scan.is_set():return scan+' Сканирование остановлено.'
        report(scan+' Проверяю учебные данные…')
        return scan+' '+train(report,stop_scan.is_set,only_changed=True,rehearsal=repeat)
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
            launch('Самообучение: изучаю документы…',lambda:device_cycle(auto_paths))
        elif auto.get():
            schedule_auto()
    def toggle_auto():
        nonlocal auto_paths
        if auto.get():
            from privacy import folders
            from local_study import safe_path
            with db() as c:selected=folders(c)
            if not selected:
                chosen=filedialog.askdirectory(parent=root,title="Выбери папку для самообучения (отмена — только Education)",mustexist=True)
                if chosen:selected=[Path(chosen)]
            try:auto_paths=tuple(safe_path(p) for p in selected)
            except (OSError,ValueError) as exc:
                messagebox.showerror("Самообучение",str(exc),parent=root);auto.set(False);return
            paths="\n".join(map(str,auto_paths)) or "Только Education"
            if not messagebox.askyesno('Самообучение','Разрешить периодически читать и обучаться на Education и следующих папках?\n'+paths+'\nТексты попадут в память и веса. Примерно раз в 6 часов MyAI повторяет изученный материал. Не выбирай секретные документы. Исходные файлы не изменяются. Выключи режим, чтобы остановить обучение.'):
                auto.set(False);auto_paths=();return
            if busy: schedule_auto()
            else: run_auto()
        else:
            if busy: stop_scan.set()
            schedule_auto()
    def stop():
        auto.set(False)
        speech.stop()
        stop_scan.set()
        schedule_auto()
        status.set('Остановка после текущей операции…' if busy else 'Остановлено')
    def sidebar(label,command,accent=False):
        b=ttk.Button(left,text=label,command=command,style='Accent.TButton' if accent else 'Sidebar.TButton')
        b.pack(fill='x',padx=13,pady=2)
        b.bind('<MouseWheel>',sidebar_wheel)
        return b
    learnbtn=sidebar('Обучиться',lambda:launch('Изучаю папку education…',learn_and_train),True)
    trainbtn=sidebar('Тренировать нейросеть',lambda:launch('Обучаю нейросети…',lambda:train(report,stop_scan.is_set)))
    sidebar('Папка обучения',open_education)
    def start_study(selected,question=None,keep_pet=False):
        if busy or not selected:return False
        from local_study import safe_path
        try:paths=tuple(safe_path(p) for p in selected)
        except (ValueError,OSError) as exc:messagebox.showerror("Обучение",str(exc),parent=root);return False
        description="\n".join(str(p) for p in paths[:10])
        if len(paths)>10:description+=f"\n... и ещё {len(paths)-10}"
        if not messagebox.askyesno("Разрешение на обучение",f"Изучить локально следующие материалы?\n{description}\n\nТекст попадёт в память и веса нейросетей. Не выбирай личные или секретные файлы. Удаление индекса не отменяет обучение весов. Сеть не используется, исходные файлы не изменяются.",parent=root):return False
        if keep_pet and pet is not None:hide_chat()
        def completed(value):
            if not stop_scan.is_set() and "Нет доступных учебных текстов" not in value:value+="\nМожешь задать мне вопрос по изученному материалу."
            log(speaker()+value)
            say(value)
            if not voice.get() and root.state()=="withdrawn":open_chat()
            status.set('Готов к работе')
        label="Изучаю папку…" if any(p.is_dir() for p in paths) else "Читаю книгу / документ…"
        if launch(label,lambda:study_local(paths,report,stop_scan.is_set),completed):
            if question:
                entry.delete(0,'end')
                log('Вы: '+question,'user')
            return True
        return False
    def choose_study(kind,question=None):
        if busy:return
        if kind=='folder':
            selected=filedialog.askdirectory(parent=root,title="Выбери папку для обучения",mustexist=True)
            selected=(selected,) if selected else ()
        else:
            from local_study import STUDY_EXT
            selected=filedialog.askopenfilenames(parent=root,title="Выбери учебную книгу или документы",filetypes=[("Учебные документы, код и картинки"," ".join("*"+ext for ext in sorted(STUDY_EXT)))])
        start_study(selected,question)
    def choose_windows(selected=None,question=None,keep_pet=False):
        if busy:return
        from windows_study import system_root,ROOT_ROLES
        system=system_root()
        if system is None:
            messagebox.showinfo("Windows","Изучение Windows доступно на устройстве с Windows.",parent=root);return
        if selected is not None:
            try:scope=Path(selected).resolve(strict=True)
            except OSError as exc:messagebox.showerror("Windows",str(exc),parent=root);return
            if scope!=system and scope not in {system/name for name in ROOT_ROLES}:
                messagebox.showinfo("Windows","Эта системная область не изучается автоматически. Можно выбрать Windows или одну из обычных системных папок: "+", ".join(ROOT_ROLES),parent=root);return
        else:scope=system
        open_chat()
        if not messagebox.askyesno("Изучить Windows","Разрешить изучить безопасные метаданные известных компонентов и папок Windows?\n"+str(scope)+"\n\nТолько чтение сведений о назначении и версии. Файлы, закрытые данные и настройки системы не изменяются; содержимое системных двоичных файлов не копируется.",parent=root):return
        if keep_pet and pet is not None:hide_chat()
        def completed(result):
            log(speaker()+result);say(result)
            if not voice.get() and root.state()=="withdrawn":open_chat()
            status.set("Готов к работе")
        if launch("Изучаю папку Windows…",lambda:study_windows(report,stop_scan.is_set,scope),completed) and question:
            entry.delete(0,"end");log("Вы: "+question,"user")
    def study_from_explorer(path):
        from windows_study import in_system
        from local_study import STUDY_EXT
        hidden=root.state()=="withdrawn"
        open_chat()
        if in_system(path):choose_windows(path,keep_pet=hidden)
        elif Path(path).is_file() and Path(path).suffix.lower() not in STUDY_EXT:
            messagebox.showinfo("Изучить с MyAI","Этот формат ещё не поддерживается. Исходный файл не изменён.",parent=root)
            if hidden and pet is not None:hide_chat()
        else:start_study((path,),keep_pet=hidden)
    def paste_for_study(text=None):
        if busy:return
        if text is None:
            try:text=root.clipboard_get()
            except tk.TclError:
                messagebox.showinfo("Буфер обмена","В буфере обмена нет текста.",parent=root);return
        from clipboard_learning import validate,save
        try:text=validate(text)
        except ValueError as exc:messagebox.showinfo("Обучение",str(exc),parent=root);return
        hidden=root.state()=="withdrawn";open_chat()
        preview=text[:350]+("…" if len(text)>350 else "")
        if not messagebox.askyesno("Вставить и изучить",f"Изучить этот текст ({len(text)} символов)?\n\n{preview}\n\nСохраняется локально. Не вставляй пароли или личные данные.",parent=root):return
        if hidden and pet is not None:hide_chat()
        def work():
            with db() as c:source,added=save(c,text)
            if stop_scan.is_set():return "Обучение остановлено."
            result=train(report,stop_scan.is_set,only_changed=True)
            return ("Сохранил и изучил вставленный текст. " if added else "Этот текст уже был в памяти. ")+result
        def done(value):
            log(speaker()+value);say(value)
            if not voice.get() and root.state()=="withdrawn":open_chat()
            status.set("Готов к работе")
        launch("Читаю книгу / документ…",work,done)
    def dropped(event):
        if busy:
            status.set("Сначала закончу текущую задачу.")
            return "refuse_drop"
        from material_drop import parse
        try:kind,value=parse(event.data,root.tk.splitlist,plain_text=event.type==DND_TEXT)
        except (ValueError,OSError,tk.TclError) as exc:
            root.after(0,lambda msg=str(exc):messagebox.showinfo("Учебный материал",msg,parent=root))
            return "refuse_drop"
        hidden=root.state()=="withdrawn"
        def begin():
            if busy:return
            if kind=="text":
                paste_for_study(value);return
            open_chat()
            if kind=="paths":
                start_study(value,keep_pet=hidden)
            elif not network.get():
                log(speaker()+"Для изучения статьи по ссылке включи «Сеть», затем перетащи её ещё раз.")
            elif messagebox.askyesno("Изучить статью","Разрешить чтение открытой статьи по этой ссылке?\n"+value,parent=root):
                entry.delete(0,"end");entry.insert(0,"Изучи "+value)
                send()
        root.after(0,begin)
        return "copy"
    bookbtn=sidebar('Изучить книгу / картинку',lambda:choose_study('file'))
    pastebtn=sidebar('Вставить и изучить',paste_for_study)
    folderbtn=sidebar('Изучить папку',lambda:choose_study('folder'))
    def choose_photo(question=None):
        if busy:return
        from local_study import safe_path
        from photo_memory import inspect
        chosen=filedialog.askopenfilename(parent=root,title="Выбери фото для локального изучения",filetypes=[("Изображения","*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp")])
        if not chosen:return
        try:path=safe_path(chosen)
        except (OSError,ValueError) as exc:messagebox.showerror("Фото",str(exc),parent=root);return
        if not messagebox.askyesno("Фото","Разрешить изучить локальное изображение? Сохраню отпечаток файла и твою подпись локально. Для мест и предметов — общие цветовые признаки. Изображение не отправляется в сеть.",parent=root):return
        def work():
            with db() as c:return inspect(c,path)
        def done(value):
            log(speaker()+value)
            say(value)
            status.set('Готов к работе')
        if launch('Изучаю фото…',work,done) and question:
            entry.delete(0,'end');log('Вы: '+question,'user')
    photobtn=sidebar('Изучить фото',choose_photo)
    def open_projects():
        folder=ROOT/'projects';folder.mkdir(exist_ok=True)
        os.startfile(str(folder))
    sidebar('Папка проектов',open_projects)
    section('Режим работы')
    ttk.Checkbutton(left,text='Самообучение',variable=auto,command=toggle_auto).pack(anchor='w',padx=16,pady=(14,4))
    sidebar('Остановить',stop)
    def toggle_network():
        if network.get() and not messagebox.askyesno('Сеть','Разрешить отправку текущего вопроса в Википедию, DuckDuckGo и при необходимости Open Library? Веб-результаты непроверенные. При команде «Обучись в сети» отправляется только заданная тема, для PHP читается официальное руководство. По команде «Изучи https://…» читается указанная публичная статья. Документы и память не отправляются.'):
            network.set(False)
        netbtn.configure(text='Сеть: ВКЛ' if network.get() else 'Сеть: ВЫКЛ',style='Online.TButton' if network.get() else 'Offline.TButton')
    def switch_network():
        network.set(not network.get())
        toggle_network()
    style.configure('Online.TButton',background='#15803d',foreground='white')
    style.configure('Offline.TButton',background='#b91c1c',foreground='white')
    netbtn=sidebar('Сеть: ВЫКЛ',switch_network)
    netbtn.configure(style='Offline.TButton')
    section('Статус')
    ttk.Label(left,text='Ход текущей задачи').pack(anchor='w',padx=16,pady=(8,0))
    ttk.Progressbar(left,variable=progress,maximum=100).pack(fill='x',padx=16,pady=4)
    percent=tk.StringVar(value='0%')
    progress.trace_add('write',lambda *_:percent.set(f'{progress.get():.0f}%'))
    ttk.Label(left,textvariable=percent).pack(anchor='center')
    hardware_status=tk.StringVar(value='CPU · проверка устройства…')
    tk.Label(left,textvariable=hardware_status,justify='left',wraplength=205,bg=PANEL,fg=MUTED,font=('Segoe UI',10)).pack(side='bottom',anchor='w',padx=18,pady=16)
    def refresh_hardware():
        from compute_runtime import profile,last_inference
        p=profile()
        text=(f'CPU · {p.cores} потоков\nRAM свободно: {p.memory_gib:.1f} ГБ\n' + ('CUDA: '+p.cuda_name if p.cuda_ready else 'CUDA: нет' if p.cuda_checked else 'CUDA: проверяю…') + '\nПоследнее сравнение: '+last_inference())
        hardware_status.set(text)
        if not closing:root.after(2000,refresh_hardware)
    root.after(100,refresh_hardware)
    bottom=ttk.Frame(panel)
    bottom.grid(row=2,column=0,sticky='ew',pady=(12,0))
    bottom.columnconfigure(0,weight=1)
    entry=ttk.Entry(bottom,font=('Segoe UI',12),style='Composer.TEntry')
    entry.grid(row=0,column=0,sticky='ew',ipady=8,padx=(0,8))
    from chat_clipboard import install as install_clipboard
    install_clipboard(entry)
    install_clipboard(chat,readonly=True)
    def choose_transfer(hint=None,question=None):
        if busy:return
        from portable import transfer, target_path, TransferError, SpaceError, Cancelled
        from experience import begin_question,finish_question,journal
        initial=Path(hint) if hint else ROOT.parent
        if not initial.is_dir():initial=ROOT.parent
        chosen=filedialog.askdirectory(parent=root,title="Выбери диск или папку для новой папки MyAI",initialdir=str(initial),mustexist=True)
        if not chosen:return
        try:
            _,parent,destination=target_path(ROOT,chosen)
        except (OSError,TransferError) as exc:
            if messagebox.askretrycancel('Перенос MyAI',str(exc),parent=root):
                root.after(0,lambda:choose_transfer(None,question))
            return
        if not messagebox.askyesno('Перенос MyAI',
            f'Перенести программу, память, обученные модели, документы и проекты в:\n{destination}\n\n'
            'Исходная установка останется резервной копией. Временные файлы сборки и окружение Python можно восстановить отдельно. '
            'Все прочие окна MyAI и программы, редактирующие её файлы, должны быть закрыты. Продолжить?',parent=root):
            return
        auto.set(False);schedule_auto()
        with db() as c:
            ident=begin_question(c,question or "Перенеси себя на "+str(parent))
            finish_question(c,ident,"Запрошен перенос в "+str(destination)+". Исходная установка сохранится.","transfer")
            journal(c,"Перенос MyAI","recorded",str(destination))
        def work():
            try:return ("ok",transfer(ROOT,parent,report,stop_scan.is_set))
            except SpaceError as exc:return ("space",str(exc))
            except Cancelled as exc:return ("cancelled",str(exc))
        def done(result):
            kind,value=result
            if kind!="ok":
                status.set(value);log("MyAI: "+value,"status")
                if kind=="space" and messagebox.askretrycancel("Недостаточно места",value,parent=root):
                    root.after(0,lambda:choose_transfer(None,question))
                return
            status.set("Копия проверена")
            log("MyAI: перенос завершён. Все перенесённые файлы проверены. Новая папка: "+str(value),"status")
            try:
                # The verified copy is now independent. Record completion in both histories.
                for path in (DATA/"knowledge.sqlite3",value/"local_data"/"knowledge.sqlite3"):
                    with sqlite3.connect(path,factory=ClosingConnection) as c:
                        journal(c,"Перенос MyAI","done",str(value))
            except (OSError,sqlite3.Error) as exc:
                log("Копия цела, но запись события не удалась: "+str(exc),"status")
            if messagebox.askyesno("Перенос завершён",
                f"Новая установка: {value}\n\nЗапустить MyAI с нового носителя и закрыть исходную программу? "
                "Исходная папка не удаляется.",parent=root):
                try:
                    env=os.environ.copy();env["PYINSTALLER_RESET_ENVIRONMENT"]="1"
                    frozen=os.name=="nt" and getattr(sys,"frozen",False)
                    if frozen:
                        import ctypes
                        ctypes.windll.kernel32.SetDllDirectoryW(None)
                    try:subprocess.Popen([str(value/"MyAI.exe")],cwd=str(value),env=env)
                    finally:
                        if frozen:ctypes.windll.kernel32.SetDllDirectoryW(sys._MEIPASS)
                except OSError as exc:
                    messagebox.showerror("Запуск MyAI","Копия сохранена. Запусти MyAI.exe вручную: "+str(exc),parent=root)
                    return
                close()
        launch("Переношу MyAI…",work,done)
    transferbtn=ttk.Button(panel,text='Перенести MyAI',command=choose_transfer)
    transferbtn.grid(row=0,column=0,sticky='e',pady=(0,12))
    def privacy_dialog():
        nonlocal last_question,last_candidate,last_sources
        if busy:return
        auto.set(False);schedule_auto()
        from privacy import list_history,delete_history,retain,get,folders,save_folders,validate_folder
        dialog=tk.Toplevel(root);dialog.title("Приватность и папки обучения")
        dialog.geometry("850x600");dialog.minsize(650,480);dialog.transient(root);dialog.grab_set()
        tabs=ttk.Notebook(dialog);tabs.pack(fill="both",expand=True,padx=12,pady=12)
        history=ttk.Frame(tabs,padding=10);scans=ttk.Frame(tabs,padding=10)
        tabs.add(history,text="История");tabs.add(scans,text="Папки самообучения")
        ttk.Label(history,text="История хранится локально без шифрования. Удаление истории не стирает подтверждённые знания, веса, исходные документы или старые резервные копии.",wraplength=730).pack(anchor="w",pady=6)
        row=ttk.Frame(history);row.pack(fill="x")
        ttk.Label(row,text="Срок хранения:").pack(side="left")
        options={"Без срока":0,"7 дней":7,"30 дней":30,"90 дней":90,"365 дней":365}
        with db() as c:days=get(c,"retention_days",0)
        period=ttk.Combobox(row,values=list(options),state="readonly",width=15)
        period.set(next(k for k,v in options.items() if v==days));period.pack(side="left",padx=8)
        tree=ttk.Treeview(history,columns=("date","q"),show="headings",selectmode="extended")
        tree.heading("date",text="Дата");tree.heading("q",text="Вопрос (последние 500)")
        tree.column("date",width=110,stretch=False);tree.column("q",width=530)
        tree.pack(fill="both",expand=True,pady=8)
        details=tk.Text(history,height=5,wrap="word");details.pack(fill="x")
        def refresh():
            for item in tree.get_children():tree.delete(item)
            with db() as c:records=list_history(c)
            for ident,date,q,a in records:tree.insert("","end",iid=str(ident),values=(date[:10] or "нет даты",q[:260]))
            details.delete("1.0","end")
        def selected(_=None):
            ids=tree.selection()
            if not ids:return
            with db() as c:r=c.execute("SELECT question,answer FROM history WHERE rowid=?",(int(ids[0]),)).fetchone()
            details.delete("1.0","end")
            if r:details.insert("end","Вопрос: "+r[0]+"\nОтвет: "+r[1])
        tree.bind("<<TreeviewSelect>>",selected)
        def refresh_chat():
            nonlocal last_question,last_candidate,last_sources
            last_question=None;last_candidate="";last_sources=[]
            chat.configure(state="normal");chat.delete("1.0","end");chat.configure(state="disabled")
            with db() as c:recent=list_history(c,10)
            for _,_,q,a in reversed(recent):log("Вы: "+q,"user");log(speaker()+a)
        def apply_period():
            with db() as c:retain(c,options[period.get()])
            refresh();refresh_chat()
        ttk.Button(row,text="Применить",command=apply_period).pack(side="left")
        controls=ttk.Frame(history);controls.pack(fill="x",pady=6)
        def remove(all_rows=False):
            ids=None if all_rows else tree.selection()
            if ids is not None and not ids:return
            if not messagebox.askyesno("Удаление","Удалить "+("всю историю, черновики и сетевой кеш" if all_rows else "выбранные записи и связанные черновики")+"? Вернуть их из этой базы нельзя.",parent=dialog):return
            with db() as c:
                delete_history(c,ids)
                if all_rows:c.execute("DELETE FROM activity_log")
            refresh();refresh_chat()
        ttk.Button(controls,text="Удалить выбранное",command=remove).pack(side="left")
        ttk.Button(controls,text="Очистить историю",command=lambda:remove(True)).pack(side="left",padx=8)
        refresh()
        ttk.Label(scans,text="education всегда доступна для обучения. Добавь только нужные папки. Никакого автоматического обхода всего диска. Дополнительные папки — локальный поиск. Для обучения весов выбери «Изучить папку» или «Изучить книгу / картинку».",wraplength=730).pack(anchor="w",pady=8)
        box=tk.Listbox(scans,selectmode="extended");box.pack(fill="both",expand=True,pady=8)
        with db() as c:paths=[str(p) for p in folders(c)]
        for p in paths:box.insert("end",p)
        def add_folder():
            path=filedialog.askdirectory(parent=dialog,title="Выбери папку для локального индексирования")
            if not path:return
            try:p=str(validate_folder(path))
            except (OSError,ValueError) as e:messagebox.showerror("Папка",str(e),parent=dialog);return
            if p not in box.get(0,"end"):box.insert("end",p)
        def remove_folder():
            for i in reversed(box.curselection()):box.delete(i)
        def save_selection():
            try:
                with db() as c:save_folders(c,box.get(0,"end"))
                messagebox.showinfo("Папки","Выбор сохранён. Самообучение выключено — включи его сам.",parent=dialog)
            except (ValueError,OSError) as exc:messagebox.showerror("Папки",str(exc),parent=dialog)
        ttk.Button(scans,text="Добавить папку",command=add_folder).pack(side="left",padx=4)
        ttk.Button(scans,text="Убрать из списка",command=remove_folder).pack(side="left",padx=4)
        ttk.Button(scans,text="Сохранить выбор",command=save_selection).pack(side="left",padx=4)
        def purge_index():
            if not messagebox.askyesno("Индекс","Удалить из локальной базы все материалы, ранее найденные вне education? Исходные файлы не удаляются. История и подтверждённые знания очищаются отдельно. Уже обученные веса не стираются.",parent=dialog):return
            from privacy import purge_external
            with db() as c:n=purge_external(c)
            messagebox.showinfo("Индекс",f"Удалено записей: {n}.",parent=dialog)
        ttk.Button(scans,text="Очистить внешний индекс",command=purge_index).pack(side="left",padx=4)
        def purge_photos():
            if not messagebox.askyesno("Фото","Удалить сохранённые подписи и признаки фотографий? Уже обученные веса и история чата останутся.",parent=dialog):return
            from photo_memory import erase
            with db() as c:n=erase(c)
            messagebox.showinfo("Фото",f"Удалено записей: {n}.",parent=dialog)
        ttk.Button(scans,text="Очистить фото",command=purge_photos).pack(side="left",padx=4)
    privacybtn=ttk.Button(panel,text='Приватность',command=privacy_dialog)
    privacybtn.grid(row=0,column=0,sticky='e',padx=(0,145),pady=(0,12))
    def enable_desktop():
        nonlocal allow_desktop,approved_folder_roots
        if allow_desktop:
            allow_desktop=False;approved_folder_roots=()
            status.set("Управление компьютером выключено");return
        from desktop_control import folder_roots
        from privacy import folders
        with db() as c:roots=folder_roots(EDU,folders(c))
        listing="\n".join(map(str,roots[:12])) or "Только явно выбранная папка"
        if messagebox.askyesno("Управление компьютером","Разрешить открывать папки и установленные приложения по твоей прямой команде в этом сеансе?\nПоиск только среди следующих папок и ярлыков меню Пуск:\n"+listing+"\nКурсор не перемещается, файлы не удаляются, программы сами не устанавливаются.",parent=root):
            allow_desktop=True;approved_folder_roots=tuple(roots)
            status.set("Управление компьютером включено")
    def desktop_open(req,question=None):
        if busy:return
        from desktop_control import find_folders,find_apps,start_menu_roots,open_target,remember,recalled,vendor_page,suggest_sites,safe_root,outcome,shortcut_hash
        if not allow_desktop:
            open_chat()
            enable_desktop()
            if not allow_desktop:return
        if not req.name:
            open_chat()
            path=filedialog.askdirectory(parent=root,title="Выбери папку, которую нужно открыть",mustexist=True)
            if not path:return
            req=type(req)("folder",path)
        selected_roots=tuple(approved_folder_roots) if req.kind=="folder" else tuple(start_menu_roots())
        direct=req.kind=="folder" and Path(req.name).is_absolute()
        if direct:
            try:exact=safe_root(req.name)
            except (OSError,ValueError) as exc:messagebox.showerror("Папка",str(exc),parent=root);return
            if not messagebox.askyesno("Открыть папку","Открыть именно эту папку?\n"+str(exact),parent=root):return
            selected_roots=()
        phrase=question or "Открой "+("папку " if req.kind=="folder" else "")+req.name
        def record(status,path=None):
            with db() as c:outcome(c,req,phrase,path,status)
        def missing_app():
            message="Не нашёл установленное приложение «"+req.name+"» среди ярлыков меню Пуск."
            log(speaker()+message);say(message)
            if not network.get():
                status.set("При включённой «Сети» могу предложить официальный сайт.")
                return
            open_chat()
            if not messagebox.askyesno("Приложение не найдено","Найти сайт разработчика, чтобы предложить установку? MyAI не скачивает и не запускает установщики сам.",parent=root):return
            official=vendor_page(req.name)
            def show_sites(rows):
                if not rows:
                    log(speaker()+"Не нашёл подходящий сайт. Установка не выполнялась.");return
                text="Возможные сайты (проверь название и адрес):\n"+"\n".join(f"{i+1}. {title} — {url}" for i,(title,url) in enumerate(rows))
                log(speaker()+text)
                chosen=simpledialog.askinteger("Открыть сайт",text+"\n\nВыбери номер, если хочешь открыть сайт. Отмена — ничего не открывать.",parent=root,minvalue=1,maxvalue=len(rows))
                if chosen and network.get():
                    import webbrowser
                    url=rows[chosen-1][1]
                    if messagebox.askyesno("Открыть сайт","Открыть в браузере: "+url+"? Установка остаётся твоим решением.",parent=root):webbrowser.open(url)
                status.set("Готов к работе")
            if official:show_sites([("Сайт производителя",official)])
            else:launch("Ищу сайт приложения в сети…",lambda:suggest_sites(req.name,stop_scan.is_set),show_sites)
        def select(matches):
            if stop_scan.is_set():record("cancelled");status.set("Открытие остановлено.");return
            if not matches:
                record("not_found")
                if req.kind=="app":missing_app()
                else:
                    log(speaker()+"Не нашёл папку «"+req.name+"» в разрешённых местах. Укажи полный путь или добавь нужное место в «Приватность».")
                    status.set("Папка не найдена")
                return
            if len(matches)==1:path=matches[0]
            else:
                open_chat()
                options="\n".join(f"{i+1}. {p}" for i,p in enumerate(matches))
                i=simpledialog.askinteger("Выбор", "Нашёл несколько вариантов. Какой открыть?\n"+options,parent=root,minvalue=1,maxvalue=len(matches))
                if not i:record("cancelled");return
                path=matches[i-1]
            try:fingerprint=shortcut_hash(path) if req.kind=="app" else None
            except (OSError,ValueError) as exc:log("Ошибка: "+str(exc),"status");return
            if pet is not None:pet.show()
            def execute():
                try:result=open_target(path,req.kind,selected_roots,stop_scan.is_set,expected_hash=fingerprint)
                except (OSError,ValueError):
                    record("failed",path);raise
                if result.startswith("Windows приняла"):
                    with db() as c:remember(c,req,path,phrase)
                else:record("cancelled" if stop_scan.is_set() else "unavailable",path)
                return result
            def completed(result):
                from experience import begin_question,finish_question
                with db() as c:
                    ident=begin_question(c,phrase);finish_question(c,ident,result,"desktop")
                log(speaker()+result)
                say(result)
                status.set("Готов к работе")
            launch("Открываю папку…" if req.kind=="folder" else "Запускаю приложение…",execute,completed)
        def search():
            if direct:return [exact]
            with db() as c:known=recalled(c,req,selected_roots)
            if known:return [known]
            return find_folders(req.name,selected_roots,stop_scan.is_set) if req.kind=="folder" else find_apps(req.name,selected_roots,stop_scan.is_set)
        if launch("Ищу папку…" if req.kind=="folder" else "Ищу приложение…",search,select):
            if question:entry.delete(0,"end");log("Вы: "+question,"user")
    def menu_open(kind):
        from desktop_control import OpenRequest
        open_chat()
        name=simpledialog.askstring("Открыть","Название папки или её полный путь:" if kind=="folder" else "Название установленного приложения:",parent=root)
        if name is not None:desktop_open(OpenRequest(kind,name))
    def send(event=None):
        nonlocal last_question,last_candidate,last_sources
        q=entry.get().strip()
        if not q or busy: return
        if q.casefold().strip(" .!") in {"я здесь","это я","я вернулся","я вернулась"}:
            entry.delete(0,"end");log("Вы: "+q,"user");i_am_here();return
        from windows_study import request as windows_request
        if windows_request(q):
            choose_windows(question=q);return
        from desktop_control import request as open_request
        control=open_request(q)
        if control:
            desktop_open(control,q)
            return
        from portable import request as transfer_request
        relocating,hint=transfer_request(q)
        if relocating:
            entry.delete(0,'end');log('Вы: '+q,'user')
            choose_transfer(hint,q)
            return
        from photo_memory import request as photo_request
        if photo_request(q):
            choose_photo(q)
            return
        from local_study import request as local_request
        kind=local_request(q)
        if kind:
            choose_study(kind,q)
            return
        old=last_question or ""
        online=network.get()
        from privacy import sensitive
        if sensitive(q):
            if not messagebox.askyesno("Чувствительные данные","Запрос может содержать личные данные или секрет. Продолжить только локально? Запрос будет сохранён в истории без шифрования.",parent=root):return
            online=False
        def show(result):
            nonlocal last_candidate,last_sources
            a,last_candidate,last_sources=result
            log(speaker()+a)
            say(a)
            if not voice.get() and root.state()=='withdrawn':open_chat()
            status.set('Готов к работе')
        from study import request_topic,request_url
        label='Обучаюсь в сети…' if (request_topic(q) is not None or request_url(q)) and online else 'Анализирую вопрос…'
        if launch(label,lambda:answer(q,old,online,details=True,report=report,cancelled=stop_scan.is_set),show):
            last_question=q
            last_candidate=''
            last_sources=[]
            entry.delete(0,'end')
            log('Вы: '+q,'user')
    sendbtn=ttk.Button(bottom,text='Отправить',command=send,style='Accent.TButton')
    sendbtn.grid(row=0,column=1,sticky='e')
    entry.bind('<Return>',send)
    def microphone():
        nonlocal listening
        if busy:return
        from speech import listen,spoken_command
        speech.stop()
        def recognized(result):
            text,error=result
            if stop_scan.is_set():
                status.set('Готов к работе');return
            if error:
                log(speaker()+error,'status')
                status.set('Готов к работе')
                if not stop_scan.is_set():say(error)
                return
            entry.delete(0,'end')
            entry.insert(0,spoken_command(text))
            if network.get():
                # Do not silently search the Internet using a potentially
                # misheard query; allow the user to confirm the transcript.
                open_chat()
                status.set('Проверь распознанный текст и нажми Отправить.')
            else:
                send()
        listening=launch('Слушаю одну фразу…',lambda:listen(stop_scan.is_set),recognized)
    micbtn=ttk.Button(bottom,text='Микрофон',command=microphone)
    micbtn.grid(row=0,column=2,padx=(8,0))
    actions=ttk.Frame(panel)
    actions.grid(row=3,column=0,sticky='ew',pady=(8,0))
    def edit_answer():
        nonlocal last_candidate,last_sources
        if busy or not last_question: return
        a=simpledialog.askstring('Обучение на исправлении','Правильный ответ:',parent=root)
        if a and a.strip():
            from privacy import sensitive
            if sensitive(a) and not messagebox.askyesno("Чувствительные данные","Исправление может попасть в память и веса нейросети. Сохранить его?",parent=root):return
            correct(last_question,a)
            last_candidate=a.strip();last_sources=[]
            log('Исправление сохранено: '+a,'status')
            launch('Обучаю нейросети на исправлениях…',lambda:train(report,stop_scan.is_set))
    editbtn=ttk.Button(actions,text='Исправить ответ',command=edit_answer)
    editbtn.pack(side='left')
    def approve_answer():
        if busy or not last_question or not last_candidate:
            messagebox.showinfo('Память','Сначала получи ответ, который можно проверить.')
            return
        if messagebox.askyesno('Подтверждение знания','Ты проверил ответ и хочешь использовать его для дальнейшего обучения?'):
            from knowledge import approve
            from experience import journal
            with db() as c:
                from dialogue_context import effective_latest
                resolved=effective_latest(c,last_question)
                approve(c,resolved,last_candidate,last_sources)
                journal(c,'Подтверждение знания','done',resolved)
            log("Знание сохранено. Обновляю модели.","status")
            launch("Обучаю нейросети…",lambda:train(report,stop_scan.is_set,only_changed=True))
    approvebtn=ttk.Button(actions,text='Подтвердить знание',command=approve_answer)
    approvebtn.pack(side='left',padx=5)
    def experimental():
        if busy: return
        prompt=entry.get().strip() or last_question or 'myai'
        def generate():
            from brain import Brain
            return Brain(DATA/'brain.npz').generate(prompt,cancel=stop_scan.is_set)
        launch('Генерирую экспериментальный текст…',generate,lambda a:(log('Эксперимент (не фактологический ответ): '+a,'status'),status.set('Готов к работе')))
    genbtn=ttk.Button(actions,text='Тест модели',command=experimental)
    genbtn.pack(side='left',padx=5)
    def repair_entry():
        if busy:return
        symptom=simpledialog.askstring('Опыт ремонта','Какая была неисправность?',initialvalue=last_question or '',parent=root)
        if not symptom or not symptom.strip():return
        device=simpledialog.askstring('Опыт ремонта','Устройство и модель (можно оставить пустым):',parent=root)
        if device is None:return
        action=simpledialog.askstring('Опыт ремонта','Что было сделано?',parent=root)
        if not action or not action.strip():return
        result=simpledialog.askstring('Опыт ремонта','Результат: помогло, не помогло или неизвестно',parent=root)
        if result is None:return
        outcome={'помогло':'fixed','не помогло':'failed','неизвестно':'unknown'}.get(result.strip().lower())
        if not outcome:
            messagebox.showwarning('Опыт ремонта','Укажи: помогло, не помогло или неизвестно.')
            return
        from privacy import sensitive
        if sensitive(' '.join((symptom,device,action))) and not messagebox.askyesno('Чувствительные данные','Запись будет храниться локально без шифрования. Сохранить?',parent=root):return
        try:
            ident=record_repair(symptom,device,action,outcome)
        except Exception as exc:
            messagebox.showerror('Опыт ремонта',str(exc))
            return
        log(f'Опыт ремонта №{ident} сохранён. Теперь его можно использовать при похожей проблеме.','status')
    repairbtn=ttk.Button(actions,text='Опыт ремонта',command=repair_entry)
    repairbtn.pack(side='left',padx=3)
    section('Память')
    developbtn=sidebar('Проверить знания',lambda:launch('Проверяю связи знаний…',lambda:develop(report,stop_scan.is_set)))
    statsbtn=sidebar('Память и статистика',lambda:launch('Читаю статистику…',knowledge_report,lambda a:(log(a,'status'),status.set('Готов к работе'))))
    footer=ttk.Frame(panel)
    footer.grid(row=4,column=0,sticky='ew',pady=(10,0))
    ttk.Label(footer,text='MyAI 2.8 Alpha').pack(side='left')
    ttk.Label(footer,textvariable=status,wraplength=325).pack(side='left',padx=12)
    def update_app():
        if busy:
            messagebox.showinfo('Обновление','Дождись завершения обучения или останови его.')
            return
        if getattr(sys,"frozen",False) and messagebox.askyesno("GitHub","Скачать готовое обновление без Python и Git?"):
            if not network.get():
                messagebox.showinfo("Сеть","Включи «Сеть», чтобы загрузить обновление.");return
            from tkinter import simpledialog
            from release_update import download
            from portable_update import start_helper
            token=simpledialog.askstring("GitHub","Токен доступа к закрытому MyAI (Contents: Read). Не сохраняется.",show="*",parent=root)
            if token is None:return
            def ready(stage):
                try:start_helper(stage,ROOT)
                except Exception as exc:
                    messagebox.showerror("Обновление",str(exc));return
                close()
            launch("Загружаю готовую сборку GitHub…",lambda:download(ROOT,token),ready)
            return
        if getattr(sys,"frozen",False):
            choice=messagebox.askyesnocancel("Обновить эту копию MyAI",
                "Да — загрузить из GitHub (нужны Git, Python и доступ к репозиторию).\nНет — выбрать папку с готовой сборкой MyAI 1.9 или новее.\n\nОбновится папка "+str(ROOT))
            if choice is None:return
            if not choice:
                from portable_update import prepare,start_helper
                source=filedialog.askdirectory(parent=root,title="Выбери проверенную папку MyAI с нового компьютера",mustexist=True)
                if not source:return
                if not messagebox.askyesno("Доверенная сборка","Установить программу из "+source+"? Выбирай только свою проверенную сборку. Контрольные суммы не подтверждают автора."):return
                auto.set(False);schedule_auto()
                def prepared(stage):
                    try:start_helper(stage,ROOT)
                    except Exception as exc:
                        messagebox.showerror("Обновление",str(exc));return
                    close()
                launch("Проверяю локальную сборку…",lambda:prepare(source,ROOT),prepared)
                return
        if not network.get():
            messagebox.showinfo("Сеть","Включи «Сеть», чтобы загрузить обновление.");return
        script=ROOT/"maintenance.py"
        if not getattr(sys,"frozen",False) and not script.is_file():
            messagebox.showerror("Обновление","Не найден maintenance.py.");return
        import hashlib,shutil
        if getattr(sys,"frozen",False):
            trusted=Path(sys._MEIPASS)/"trusted"/"maintenance.py"
            if not trusted.is_file():
                messagebox.showerror("Обновление","Локальный скрипт обслуживания отличается от встроенной проверенной копии. Обновление остановлено. Проверь исходники в GitHub Desktop.");return
            script=trusted
        from maintenance import find_python_command
        command=find_python_command(ROOT)
        if not command:
            messagebox.showerror("Обновление","Для сборки из исходников нужен рабочий Python 3.11–3.14. Можно также скачать готовый релиз GitHub.");return
        if messagebox.askyesno("Обновление","Загрузить чистую копию из GitHub, проверить коммит и собрать обновление без изменения личных файлов?"):
            try:
                env=os.environ.copy()
                env["PYINSTALLER_RESET_ENVIRONMENT"]="1"
                env["PYTHONUTF8"]="1"
                if os.name=="nt" and getattr(sys,"frozen",False):
                    import ctypes
                    ctypes.windll.kernel32.SetDllDirectoryW(None)
                subprocess.Popen(command+["-I",str(script),"update"],cwd=str(ROOT),creationflags=subprocess.CREATE_NEW_CONSOLE,env=env)
            except OSError as e:
                messagebox.showerror("Обновление",str(e));return
            close()
    updatebtn=ttk.Button(footer,text='Обновить',command=update_app)
    updatebtn.pack(side='right')
    activebuttons=(learnbtn,trainbtn,bookbtn,pastebtn,folderbtn,photobtn,sendbtn,micbtn,editbtn,genbtn,approvebtn,statsbtn,updatebtn,netbtn,repairbtn,developbtn,transferbtn,privacybtn)
    def buttons_state(state):
        for b in activebuttons: b.configure(state=state)
    def close():
        nonlocal closing
        if busy:
            if messagebox.askyesno('Завершение','Остановить текущую задачу? Дождись сохранения прогресса.'):
                stop()
            return
        closing=True
        speech.stop()
        try:
            from explorer_integration import remove
            remove()
        except OSError:pass
        root.destroy()
    # The animated companion owns no separate model or data. Its menu invokes
    # the very same existing controls, preserving all permission dialogs.
    from avatar import DesktopPet
    from privacy import get as ui_get,set_value as ui_set
    compact_view=False
    def layout_chat(compact):
        nonlocal compact_view
        # The pet normally shows only the conversation, with all controls
        # still available from its right-click menu and via the full window.
        if compact==compact_view:return
        compact_view=compact
        sidebar_shell=left.master.master
        if compact:
            sidebar_shell.grid_remove()
            panel.grid_configure(column=0,columnspan=2)
            root.minsize(630,430)
            root.geometry("740x570")
        else:
            sidebar_shell.grid()
            panel.grid_configure(column=1,columnspan=1)
            root.minsize(940,640)
            root.geometry("1160x760")
    def open_chat():
        layout_chat(pet is not None and pet.visible)
        root.deiconify()
        root.lift()
        entry.focus_set()
    def hide_chat():
        if pet is None:return
        pet.show()
        root.withdraw()
    def ordinary_window():
        if pet is not None:pet.hide()
        open_chat()
        save_pet(mode="window")
    def show_pet():
        if pet is not None:
            hide_chat()
            save_pet(mode="pet")
    def save_pet(**changes):
        try:
            with db() as c:
                settings=ui_get(c,"avatar_settings",{})
                if not isinstance(settings,dict):settings={}
                settings.update(changes)
                ui_set(c,"avatar_settings",settings)
        except (OSError,ValueError,sqlite3.Error):pass
    def pet_state():
        p=speech.process
        speaking=bool(p is not None and p.poll() is None)
        state_text=status.get()
        if busy and current_job_label.startswith("Читаю книгу") and "изученных документов" in state_text.casefold():state_text=current_job_label
        return {"status":state_text,"busy":busy,"training":training_job,
                "listening":listening,"speaking":speaking,
                "progress":progress.get(),"network":network.get(),"auto":auto.get()}
    def with_chat(action):
        def run():
            open_chat()
            return action()
        return run
    def menu_auto():
        if not auto.get():open_chat()
        auto.set(not auto.get());toggle_auto()
    def menu_network():
        if not network.get():open_chat()
        switch_network()
    def menu_voice():
        voice.set(not voice.get());toggle_voice()
    def explorer_menu():
        nonlocal explorer_active
        from explorer_integration import installed,install,remove
        if os.name!="nt":
            messagebox.showinfo("Проводник","Этот пункт доступен только на Windows.",parent=root);return
        if installed():
            try:remove()
            except OSError as exc:messagebox.showerror("Проводник",str(exc),parent=root);return
            with db() as c:ui_set(c,"explorer_menu",False)
            explorer_active=False
            status.set("Меню Проводника выключено")
            return
        if not messagebox.askyesno("Контекстное меню Windows","Добавить в контекстное меню файлов и папок Windows пункт «Изучить с MyAI» для текущего пользователя? Он действует только при явном выборе папки и подтверждении обучения. При выходе из MyAI пункт удаляется.",parent=root):return
        try:
            install()
            with db() as c:ui_set(c,"explorer_menu",True)
            explorer_active=True
            status.set("Меню Проводника включено")
        except OSError as exc:messagebox.showerror("Проводник",str(exc),parent=root)
    def explorer_poll():
        if closing:return
        if not busy and explorer_active:
            try:
                from explorer_integration import pop
                path=pop(DATA)
                if path:study_from_explorer(path)
            except (OSError,ValueError):pass
        root.after(1000,explorer_poll)
    from presence import Presence, idle_seconds, phrase as presence_phrase
    presence=Presence()
    with db() as c:remember_presence=ui_get(c,"presence_enabled",os.name=="nt")
    presence_enabled=tk.BooleanVar(value=bool(remember_presence and os.name=="nt"))
    last_presence_phrase=""
    from collections import deque
    recent_presence=deque(maxlen=4)
    def next_presence_phrase(confirmed=False):
        nonlocal last_presence_phrase
        with db() as c:
            last_presence_phrase=presence_phrase(confirmed,last_presence_phrase,c,DATA,recent=recent_presence)
        recent_presence.append(last_presence_phrase)
        return last_presence_phrase
    def i_am_here():
        presence.confirmed()
        msg=next_presence_phrase(True)
        log(speaker()+msg)
        if not busy and not listening:say(msg)
        if pet is not None:pet.notify(msg,"happy")
    def presence_poll():
        if closing:return
        speaking=speech.process is not None and speech.process.poll() is None
        available=not busy and not listening and not speaking and not (pet is not None and pet.popup_open)
        if presence.observe(idle_seconds() if presence_enabled.get() else None,available,presence_enabled.get()):
            msg=next_presence_phrase()
            log(speaker()+msg)
            if pet is not None:pet.notify(msg,"presence")
            if voice.get():say(msg)
        root.after(3000,presence_poll)
    def toggle_presence():
        presence_enabled.set(not presence_enabled.get())
        with db() as c:ui_set(c,"presence_enabled",presence_enabled.get())
        presence.reset()
    ttk.Button(panel,text="Я здесь",command=i_am_here).grid(row=0,column=0,sticky="e",pady=(0,12))
    def menu_entities():
        ready=not busy
        mark=lambda name,enabled:("✓ " if enabled else "")+name
        learning=[
            ("Обучиться из Education",learnbtn.invoke,ready),
            ("Изучить книгу / картинку",with_chat(bookbtn.invoke),ready),
            ("Вставить и изучить",paste_for_study,ready),
            ("Изучить фото",with_chat(photobtn.invoke),ready),
            ("Изучить папку",with_chat(folderbtn.invoke),ready),
            ("Изучить Windows",with_chat(choose_windows),ready),
            ("Тренировать нейросеть",trainbtn.invoke,ready),
            ("Саморазвитие: проверить знания",developbtn.invoke,ready),
            ("Повторить изученное",lambda:launch("Обучаюсь: повторяю знания…",lambda:train(report,stop_scan.is_set,rehearsal=True)),ready),
            ("Открыть папку обучения",open_education,True)]
        computer=[
            (mark("Управление компьютером",allow_desktop),with_chat(enable_desktop),ready),
            ("Открыть папку по названию",lambda:menu_open("folder"),ready),
            ("Открыть приложение",lambda:menu_open("app"),ready),
            ("Папка проектов",open_projects,True)]
        settings=[
            ("Память и статистика",with_chat(statsbtn.invoke),ready),
            ("Опыт ремонта",with_chat(repairbtn.invoke),ready),
            ("Приватность и настройки",with_chat(privacybtn.invoke),ready),
            ("Контекстное меню Проводника",with_chat(explorer_menu),ready),
            ("Перенести MyAI",with_chat(transferbtn.invoke),ready),
            ("Обновить",with_chat(updatebtn.invoke),ready)]
        return [
            ("Я здесь",i_am_here,True),
            (mark("Замечать возвращение",presence_enabled.get()),toggle_presence,os.name=="nt"),
            ("Микрофон",microphone,ready),
            (mark("Голос",voice.get()),menu_voice,True),
            (mark("Сеть",network.get()),menu_network,ready),
            (mark("Самообучение",auto.get()),menu_auto,ready or auto.get()),
            ("Вставить и изучить",paste_for_study,ready),
            ("Обучение и саморазвитие",learning,True),
            ("Компьютер",computer,True),
            ("Память и настройки",settings,True),
            ("Остановить",stop,True),
            (None,None,True),
            ("Обычное окно",ordinary_window,True),
            ("Выход из MyAI",with_chat(close),True)]
    try:
        with db() as c:avatar_settings=ui_get(c,"avatar_settings",{})
        if not isinstance(avatar_settings,dict):avatar_settings={}
        pet=DesktopPet(root,pet_state,menu_entities,open_chat,save_pet,avatar_settings)
        ttk.Button(footer,text="Свернуть к роботу",command=show_pet).pack(side="right",padx=4)
        root.protocol('WM_DELETE_WINDOW',show_pet)
        if avatar_settings.get("mode","pet")=="pet":root.after_idle(hide_chat)
        else:pet.hide()
    except (tk.TclError,OSError,ValueError,sqlite3.Error):
        # A platform without overlay support must still have a usable chat.
        if pet is not None:pet.hide()
        pet=None
        root.protocol('WM_DELETE_WINDOW',close)
    if dnd_ready:
        from tkinterdnd2 import DND_FILES,DND_TEXT
        for widget in (chat,pet.canvas if pet is not None else root):
            try:
                widget.drop_target_register(DND_FILES,DND_TEXT)
                widget.dnd_bind("<<Drop>>",dropped)
            except tk.TclError:pass
    log('Перетащи текст, книгу, документ или папку на робота или в чат, чтобы начать обучение.','status')
    log('Напиши «Изучи книгу», «Изучи папку» или «Изучи https://…» при включённой сети. Самообучение изучает разрешённые папки.','status')
    log('Готов. Каждый вопрос сохраняется в памяти SSD или папки программы. Спроси «Что мы обсуждали?», «Что мы делали?» или «Что мы ремонтировали?». Для нового случая ремонта используй «Опыт ремонта». Напиши «Обучись в сети: PHP», чтобы изучить тему, или нажми «Проверить знания» для повторной проверки прежних вопросов.','status')
    try:
        with db() as c:
            recent=c.execute('SELECT question,answer FROM history ORDER BY rowid DESC LIMIT 10').fetchall()
        for q,a in reversed(recent):
            log('Вы: '+q,'user'); log(speaker()+a)
        if recent: last_question=recent[0][0]
    except Exception as e: log('Не удалось восстановить историю: '+str(e),'status')
    try:
        from explorer_integration import install
        with db() as c:
            enabled=ui_get(c,"explorer_menu",False)
            prompted=ui_get(c,"explorer_menu_prompted",False)
        if enabled and os.name=="nt":
            install();explorer_active=True
        elif os.name=="nt" and not prompted and not initial_folder:
            def first_explorer_offer():
                nonlocal explorer_active
                if closing:return
                if busy:
                    root.after(1000,first_explorer_offer);return
                with db() as c:ui_set(c,"explorer_menu_prompted",True)
                if root.state()=="withdrawn":
                    # Parent the choice on the companion, not on a withdrawn chat.
                    parent=pet.win if pet is not None else root
                else:parent=root
                if messagebox.askyesno("MyAI в Проводнике","Добавить пункт «Изучить с MyAI» в контекстное меню файлов и папок Windows? Доступ к содержимому будет подтверждаться отдельно.",parent=parent):
                    try:
                        install();explorer_active=True
                        with db() as c:ui_set(c,"explorer_menu",True)
                        status.set("Меню Проводника включено")
                    except OSError as exc:log("Меню Проводника не зарегистрировано: "+str(exc),"status")
            root.after(700,first_explorer_offer)
    except OSError as exc:log("Меню Проводника не зарегистрировано: "+str(exc),"status")
    if initial_folder:
        root.after(250,lambda:study_from_explorer(initial_folder))
    root.after(1000,explorer_poll)
    root.after(3000,presence_poll)
    from conversation_bootstrap import needed as starter_needed, initialize as starter_initialize
    def initial_dialogue_training():
        if closing or not starter_needed(DATA):return
        if busy:
            root.after(2000,initial_dialogue_training)
            return
        def completed(value):
            log(value,"status")
            status.set("Готов к работе")
        launch("Обучаю основы общения…",lambda:starter_initialize(DATA,report,stop_scan.is_set),completed)
    root.after(1800,initial_dialogue_training)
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
        from word_model import WordLanguage
        from web_search import query_from
        from reasoning import compose
        from study import request_topic
        from portable import request as transfer_request
        assert transfer_request("Перенеси себя")[0]
        from project_skills import build_page
        assert request_topic('Обучись в сети: PHP')=='PHP'
        assert 'htmlspecialchars' in build_page('Тест','Привет')
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)
            rank=NeuralRanker(path/'ranker.npz')
            lm=TinyLanguage(path/'language.npz')
            assert rank.w.size and lm.w.size and WordLanguage(path/'words.npz').w.size
            from brain import Brain
            model=Brain(path/'brain.npz')
            assert model.train(['Учебный пример.'],[('Вопрос','Ответ')],steps=2) is not None
            assert Brain(path/'brain.npz').steps==2
            from conversation_bootstrap import initialize
            from dialogue_model import intent
            initialize(path)
            assert intent("Зовут как тебя?",path)=="name"
            assert Brain(path/'brain.npz').steps==2
            assert query_from('поиск: тест')=='тест'
            assert compose('теплотрасса', [('test','','Теплотрасса в аварийном состоянии.')])
            from mind import interact
            from knowledge import setup
            from contextlib import closing
            with closing(sqlite3.connect(':memory:')) as c:
                setup(c)
                interact(c,'SSD является накопителем')
                interact(c,'Накопитель является устройством')
                assert 'Логический вывод' in interact(c,'Является ли SSD устройством?')
        root=tk.Tk()
        try:
            from tkinterdnd2 import TkinterDnD,DND_FILES
            TkinterDnD.require(root)
            from ui_theme import apply as apply_theme,sidebar as build_sidebar,style_chat
            apply_theme(root)
            panel,_=build_sidebar(root)
            sample=tk.Text(root);style_chat(sample);sample.destroy()
            from avatar import DesktopPet
            pet=DesktopPet(root,lambda:{'status':'Готов','busy':False,'training':False,'listening':False,'speaking':False},lambda:[],lambda:None)
            pet.show();root.withdraw();root.update_idletasks()
            pet.canvas.drop_target_register(DND_FILES)
            assert pet.canvas.winfo_exists()
        finally:root.destroy()
        return 0
    except Exception:
        import traceback
        (ROOT/'self_test.log').write_text(traceback.format_exc(),encoding='utf-8')
        return 1

if __name__ == '__main__':
    if len(sys.argv)==3 and sys.argv[1]=="--install-local" and getattr(sys,"frozen",False):
        from portable_update import finish
        sys.exit(finish(ROOT,sys.argv[2]))
    if '--self-test' in sys.argv:
        sys.exit(self_test())
    if len(sys.argv)==3 and sys.argv[1]=='--study-folder':
        main(sys.argv[2])
    else:main()
