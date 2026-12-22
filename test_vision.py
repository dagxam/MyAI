import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image,ImageDraw,ImageFont
import desktop,vision,local_study
from brain import Brain

class VisionTests(unittest.TestCase):
    def test_image_text_enters_local_training(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            root=Path(tmp);data=root/'data';data.mkdir()
            image=root/'page.png'
            Image.new('RGB',(800,200),'white').save(image)
            original=image.read_bytes()
            with patch.object(desktop,'DATA',data),patch.object(vision,'local_ocr',return_value=('Дельфин является млекопитающим. Млекопитающее является животным.','test OCR')) as ocr:
                self.assertEqual(local_study.request('Прочитай картинку'),'file')
                self.assertIn('Изучено новых/изменённых материалов: 1',desktop.study_local([image],lambda s:None,lambda:False))
                self.assertGreater(Brain(data/'brain.npz').steps,0)
                self.assertIn('Логический вывод',desktop.answer('Является ли дельфин животным?'))
                with desktop.db() as c:
                    self.assertIn('Дельфин является',local_study.training_texts(c)[0])
                self.assertEqual(image.read_bytes(),original)
                ocr.assert_called_once()

    def test_no_invented_text(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            image=Path(tmp)/'blank.png';Image.new('RGB',(80,80),'white').save(image)
            with patch.object(vision,'local_ocr',return_value=('','unavailable')):
                self.assertIsNone(vision.extract(image))

    @unittest.skipUnless(os.name!='nt' and Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf').is_file(), 'local OCR smoke test')
    def test_real_ocr_when_available(self):
        import shutil
        if not shutil.which('tesseract'):self.skipTest('No external local OCR installed')
        with tempfile.TemporaryDirectory() as tmp:
            image=Path(tmp)/'lesson.png';pic=Image.new('RGB',(1000,250),'white')
            ImageDraw.Draw(pic).text((40,60),'Water freezes at zero degrees.',font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',44),fill='black')
            pic.save(image)
            self.assertIn('Water freezes at zero degrees',vision.read_image(image)['text'])


class PhotoMemoryTests(unittest.TestCase):
    def test_exact_photo_recall_and_unknown_person(self):
        from photo_memory import inspect
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            root=Path(tmp);data=root/'data';data.mkdir()
            first=root/'first.png';second=root/'second.png'
            Image.new('RGB',(90,90),(240,40,40)).save(first)
            Image.new('RGB',(92,92),(240,40,40)).save(second)
            with patch.object(desktop,'DATA',data):
                with desktop.db() as c:self.assertIn('Что изображено',inspect(c,first))
                self.assertIn('Запомнил',desktop.answer('Человек: Пример имени'))
                with desktop.db() as c:
                    self.assertIn('Пример имени',inspect(c,first))
                    answer=inspect(c,second)
                    self.assertNotIn('Пример имени',answer)
                    self.assertIn('Что изображено',answer)
                    self.assertIsNone(c.execute('SELECT features FROM photo_memory').fetchone()[0])
    def test_scene_suggestion_requires_examples(self):
        from photo_memory import inspect
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            root=Path(tmp);data=root/'data';data.mkdir()
            paths=[root/f'{i}.png' for i in range(3)]
            for i,path in enumerate(paths):Image.new('RGB',(90+i,90),(20,110+i,180)).save(path)
            with patch.object(desktop,'DATA',data):
                for path in paths[:2]:
                    with desktop.db() as c:self.assertNotIn('похож на изученные',inspect(c,path))
                    self.assertIn('учебный пример',desktop.answer('Место: Учебная бухта'))
                with desktop.db() as c:
                    guess=inspect(c,paths[2])
                    self.assertIn('Учебная бухта',guess)
                    self.assertIn('лишь предположение',guess)
                    self.assertEqual(c.execute('SELECT count(*) FROM photo_memory').fetchone()[0],2)

if __name__=='__main__':unittest.main()
