import subprocess
import sys
import tempfile
import unittest
from collections import deque
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.parse import unquote

import avatar
import clipboard_learning
import code_practice
import coding_knowledge
import desktop
import knowledge
import material_drop
import mind
import presence
import privacy
import reflection


class DraftAuditTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup)
        self.sandbox=Path(temp.name)
        self.data=self.sandbox/'data'
        self.data.mkdir()
        swap=patch.object(desktop,'DATA',self.data)
        swap.start();self.addCleanup(swap.stop)

    def seed_conflicts(self):
        with desktop.db() as c:
            for i,text in enumerate(('Кит является животным','Кит не является животным',
                                     'Кит является млекопитающим','Кит не является млекопитающим')):
                c.execute('INSERT INTO documents VALUES (?,?)',(f'book{i}.txt',text+'.'))
            mind.sync(c)

    def test_exact_dispute_and_revoke_after_restart(self):
        self.seed_conflicts()
        answer=desktop.answer('Является ли кит млекопитающим?')
        self.assertIn('1. Кит является млекопитающим',answer)
        self.assertNotIn('1. Кит является животным',answer)
        self.assertIn('учебный пример',desktop.answer('Ответ: 2 потому что так сказано в учебнике'))
        with desktop.db() as c:
            self.assertEqual(list(reflection.decisions(c)),[mind.parse('Кит является млекопитающим')[0][:3]])
        self.assertIn('отозвано',desktop.answer('Забудь факт: Кит не является млекопитающим'))
        with desktop.db() as c:
            mind.sync(c)
            self.assertFalse(reflection.decisions(c))
            self.assertIsNone(knowledge.best_confirmed(c,'Верно ли, что кит является млекопитающим?'))
            self.assertFalse(c.execute("SELECT text FROM mind_claims WHERE kind='confirmed'").fetchall())
        self.assertNotIn('Знание подтверждено пользователем',desktop.answer('Верно ли, что кит является млекопитающим?'))

    def test_pending_question_not_silently_overwritten(self):
        import curiosity
        self.seed_conflicts()
        with desktop.db() as c:
            curiosity.put(c,'learning.pending_question','Где станция?')
            self.assertIsNone(reflection.ask_conflict(c))
            self.assertEqual(curiosity.get(c,'learning.pending_question'),'Где станция?')

    def teach_blue(self):
        with desktop.db() as c:clipboard_learning.save(c,'<p>Пример</p><style>p {color: blue;}</style>')

    def test_chat_compares_requested_goal_and_truthfully_reports_browser(self):
        self.teach_blue()
        with patch.object(code_practice,'browser_check',return_value=('browser','Браузер подтвердил вычисленное свойство')) as verify:
            answer=desktop.answer('Создай HTML страницу, цвет текста оранжевый')
        verify.assert_called_once_with('color','orange',expected='orange')
        self.assertIn('color: orange;',answer)
        self.assertIn('Браузер подтвердил',answer)
        self.assertNotIn('не запускался',answer)
        with patch.object(code_practice,'browser_path',return_value=None):
            answer=desktop.answer('Создай HTML страницу, цвет текста красного цвета')
        self.assertIn('color: red;',answer)
        self.assertIn('браузерная проверка не выполнена',answer)
        self.assertNotIn('Браузер подтвердил',answer)
        with patch.object(code_practice,'browser_path') as launch:
            for color in ('неизвестного оттенка','тёмно-синий','красный или синий','#12345','не красный'):
                answer=desktop.answer('Создай HTML страницу, цвет текста '+color)
                self.assertIn('Уточни',answer)
                self.assertNotIn('<style>',answer)
            launch.assert_not_called()
        self.assertIn('нет проверенного примера',desktop.answer('код неверный'))

    def test_chat_button_task_is_not_validated_against_a_paragraph(self):
        with desktop.db() as c:
            clipboard_learning.save(c,'<style>button {background-color: red;}</style>')
        with patch.object(code_practice,'browser_check',return_value=('browser','Браузер подтвердил вычисленное свойство')) as verify:
            response=desktop.answer('Сделай кнопку синей')
        verify.assert_called_once_with('background-color','blue',expected='blue',target='button')
        self.assertIn('button { background-color: blue; }',response)
        self.assertIn('<button type="button">',response)
        with patch.object(code_practice,'browser_path',return_value='/example/browser'), patch.object(
            code_practice.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'<body data-myai-test="passed">','')) as run:
            self.assertEqual(code_practice.browser_check('background-color','blue',expected='blue',target='button')[0],'browser')
        self.assertIn('querySelector("button")',unquote(run.call_args.args[0][-1]))

    def test_probe_references_independent_expected_value(self):
        with patch.object(code_practice,'browser_path',return_value='/example/browser'), patch.object(
            code_practice.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'<body data-myai-test="failed">','')) as run:
            self.assertEqual(code_practice.browser_check('color','blue',expected='orange')[0],'failed')
        html=unquote(run.call_args.args[0][-1])
        self.assertIn('color: blue;',html)
        self.assertIn('ref.style.setProperty("color","orange")',html)

    def test_latest_feedback_wins_in_training(self):
        with desktop.db() as c:
            for _ in range(2):code_practice.record(c,'color','red','browser','ok')
            code_practice.feedback(c,'код неверный')
            pairs=list(code_practice.training_examples(c))
            self.assertEqual(len(pairs),1)
            self.assertIn('не подошёл',pairs[0][1])

    def test_explicit_code_drop_and_plain_clipboard(self):
        from tkinter import Tcl
        from device_scan import EXT
        from local_study import collect
        src=self.sandbox/'lesson.py'
        src.write_text('def double(x):\n    return x * 2',encoding='utf-8')
        kind,paths=material_drop.parse('{'+str(src)+'}',Tcl().splitlist)
        self.assertEqual((kind,paths),('paths',(src,)))
        self.assertNotIn('.py',EXT)  # broad automatic indexing was not widened
        with desktop.db() as c:
            self.assertEqual(collect(c,paths,desktop.extract)[0],1)
        self.assertIn('def double(x):',desktop.answer('Покажи изученные конструкции Python'))
        with desktop.db() as c:
            clipboard_learning.save(c,'def square(y):\n    return y * y')
        self.assertIn('def square(y):',desktop.answer('Покажи изученные конструкции Python'))

    def test_purge_removes_derived_material_and_preserves_teacher_examples(self):
        from local_study import collect
        import syntax_learning
        outside=self.sandbox/'outside.html'
        outside.write_text('<p>Художник красил раму.</p><style>body {background-color: teal;}</style>',encoding='utf-8')
        with desktop.db() as c:
            self.assertEqual(collect(c,[outside],desktop.extract)[0],1)
            coding_knowledge.sync(c)
            syntax_learning.teach(c,'Художник красил раму.','corpus')
            syntax_learning.teach(c,'Мама мыла посуду.')
            self.assertTrue(any('teal' in a for q,a in knowledge.training_pairs(c)))
            self.assertEqual(privacy.purge_external(c),1)
            for table in ('learned_code','learned_syntax'):
                self.assertFalse(c.execute('SELECT source FROM '+table+' WHERE source=?',(str(outside),)).fetchone())
            self.assertFalse(any('teal' in a for q,a in knowledge.training_pairs(c)))
            self.assertEqual(c.execute('SELECT source FROM syntax_examples').fetchall(),[('teacher',)])
        self.assertTrue(outside.is_file())

    def test_pet_displays_learned_question_and_varies_on_repeated_returns(self):
        with desktop.db() as c:
            presence.learn(c,['Кто сегодня заглянул? Кто снова подоспел к нам?'])
            recent=deque(maxlen=4)
            for _ in range(5):
                message=presence.phrase(False,recent[-1] if recent else '',c,None,recent)
                self.assertNotIn(message.partition('?')[0],{s.partition('?')[0] for s in recent})
                recent.append(message)
            # A learned opening was used, not merely a rotation of built-ins.
            self.assertTrue(any('подоспел' in s or 'заглянул' in s for s in recent))
        canvas=MagicMock()
        pet=avatar.DesktopPet.__new__(avatar.DesktopPet)
        pet.notify('Кто сегодня заглянул? Если это ты, дай знать.','presence')
        avatar.draw_frame(canvas,'robot','presence',.5,caption=pet.notice_caption)
        self.assertIn('Кто сегодня заглянул?',[item.kwargs.get('text') for item in canvas.create_text.call_args_list])

    def test_cancel_unresponsive_worker_not_a_hardware_test(self):
        from training_backend import _monitor
        worker=subprocess.Popen([sys.executable,'-c','import time; time.sleep(20)'],
            stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        try:
            flag=self.sandbox/'cancel'
            _monitor(worker,flag,lambda s:None,lambda:True,grace=.05,max_silence=3)
            self.assertIsNotNone(worker.poll())
            self.assertNotEqual(worker.returncode,0)
            self.assertTrue(flag.is_file())
        finally:
            if worker.poll() is None:worker.kill();worker.wait()

    def test_one_sentence_is_not_inverted_into_invalid_grammar(self):
        import syntax_learning
        with desktop.db() as c:
            syntax_learning.teach(c,'Мама мыла раму.')
            self.assertEqual(syntax_learning.sample(c),[])
