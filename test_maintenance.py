import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import maintenance

class MaintenanceTest(unittest.TestCase):
    def test_backup_and_replace(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            target=root/'MyAI.exe'; target.write_bytes(b'old')
            staged=root/'fresh.exe'; staged.write_bytes(b'new')
            with patch.object(maintenance,'ROOT',root),patch.object(maintenance,'LOG',root/'logs'/'update.log'):
                maintenance.replace_exe(staged,target,timeout=0)
            self.assertEqual(target.read_bytes(),b'new')
            self.assertEqual((root/'local_data'/'update_backup'/'MyAI.exe').read_bytes(),b'old')
            self.assertFalse((root/'MyAI.next.exe').exists())
    def test_locked_exe_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            target=root/'MyAI.exe'; target.write_bytes(b'old')
            staged=root/'fresh.exe'; staged.write_bytes(b'new')
            with patch.object(maintenance,'ROOT',root),patch.object(maintenance,'LOG',root/'logs'/'update.log'),patch('maintenance.os.replace',side_effect=PermissionError):
                with self.assertRaisesRegex(RuntimeError,'still locked'):
                    maintenance.replace_exe(staged,target,timeout=0)
            self.assertEqual(target.read_bytes(),b'old')
    def test_wrong_origin_rejected(self):
        with patch.object(maintenance,'find_git',return_value='git'),patch.object(maintenance,'say'),patch.object(maintenance,'capture',side_effect=[str(maintenance.ROOT),'https://github.com/unrelated/project']),patch.object(maintenance,'run') as command:
            with self.assertRaisesRegex(RuntimeError,'Unexpected Git origin'):
                maintenance.update()
            command.assert_not_called()

if __name__=='__main__':
    unittest.main()
