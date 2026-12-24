import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import lesson
from studio_backup import backup, restore
from studio import Studio


class TransferTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.exe = self.root/'旧版'/'开始使用.exe'
        self.old = self.exe.parent/'app/headless/studio-data'
        self.new = self.root/'studio-data'
        self.archive = self.root/'教学 存档.zip'
        self.scene = dict(a={},b={},mode='demo')
        Studio(None,self.old/'scenes',self.root,{}).call('save',dict(name='试题',scene=self.scene))
        self.exe.write_bytes(b'never run')
        self.snap = next((self.old/'scenes').glob('*.json')).relative_to(self.old)
        self.run = Path('runs/studio-20261220-101010-a123456789')
        teacher = self.old/self.run/'teacher'
        teacher.mkdir(parents=True)
        (teacher/'scenario.json').write_text(json.dumps(self.scene))
        (teacher/'scenario.sha256').write_text(lesson.scene_id(self.scene))
        (teacher/'lesson.yrp3d').write_bytes(b'replay')
        info = dict(reason='teacher_finish',sha256=hashlib.sha256(b'replay').hexdigest())
        (teacher/'replay.json').write_text(json.dumps(info))
        (teacher.parent/'result.json').write_text(json.dumps(dict(reason=info['reason'])))

    def test_zip_roundtrip_omits_seats_private_files_and_unfinished_runs(self):
        for path in ['local-settings.json',self.run/'a/state.json',self.run/'room.json',
                     'runs/studio-20261221-101010-a123456789/teacher/scenario.json']:
            file = self.old/path
            file.parent.mkdir(exist_ok=True,parents=True)
            file.write_bytes(b'private')
        backup(self.archive,self.old)
        with zipfile.ZipFile(self.archive) as z:
            self.assertEqual(len(z.namelist()),6)
            self.assertNotIn(b'private',b''.join(z.read(n) for n in z.namelist()))
        with self.assertRaises(FileExistsError):
            backup(self.archive,self.old)
        self.assertEqual(restore(self.archive,self.new),2)
        self.assertEqual(restore(self.archive,self.new),0)
        self.assertEqual(lesson.saved_scene(self.new/self.run),self.scene)
        saved = Studio(None,self.new/'scenes',self.root,{}).call('saved',{})
        self.assertEqual(saved['items'][0]['name'],'试题')

    def test_direct_rc1_and_conflict_preflight(self):
        self.assertEqual(restore(self.exe,self.new),2)
        (self.new/self.snap).write_bytes(b'keep')
        with self.assertRaisesRegex(ValueError,'同名'):
            restore(self.exe,self.new)
        self.assertEqual((self.new/self.snap).read_bytes(),b'keep')

    def test_partial_backup_keeps_other_scenes_and_reports_damage(self):
        (self.old/self.run/'teacher/lesson.yrp3d').unlink()
        with patch('builtins.print') as log:
            backup(self.archive,self.old)
        self.assertIn('部分完成',str(log.call_args_list))
        self.assertIn(self.run.name,str(log.call_args_list))
        self.assertEqual(restore(self.archive,self.new),1)
        self.assertTrue((self.new/self.snap).is_file())
        self.assertFalse((self.new/self.run).exists())

    def test_invalid_replay_or_extra_entry_writes_nothing(self):
        backup(self.archive,self.old)
        with zipfile.ZipFile(self.archive,'a') as z:
            z.writestr('../escape','bad')
        with self.assertRaisesRegex(ValueError,'非工坊'):
            restore(self.archive,self.new)
        (self.old/self.run/'teacher/lesson.yrp3d').write_bytes(b'corrupt')
        with self.assertRaisesRegex(ValueError,'校验失败'):
            restore(self.exe,self.new)
        self.assertFalse(self.new.exists())
        self.assertFalse((self.root/'escape').exists())

    def test_startup_stops_before_loading_studio_when_resources_changed(self):
        import studio
        with patch('session.RUNTIME',self.root), patch('setup_runtime.check_client'), \
                patch('compatibility.runtime_changes',return_value=['Data/script.zip']), \
                patch('studio.ThreadingHTTPServer') as server, patch('sys.stderr'):
            with self.assertRaises(SystemExit):
                studio.main(['--no-browser'])
            server.assert_not_called()
