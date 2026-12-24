import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import drive
from lesson_replay import CLIENTS
from studio import Studio


class CenterTest(unittest.TestCase):
    def test_deck_check_never_creates_a_room_or_reads_a_deck_path(self):
        with self.assertRaises(ValueError):
            self.app.call('check-deck',dict(text='1'))
        self.app.cards = {1:dict(name='A',alias=0,type=1)}
        path = self.app.game/'Data/lflist_merged.conf'
        path.parent.mkdir(parents=True)
        path.write_text('!demo\n1 0 -- Card\n',encoding='utf8')
        self.assertEqual(self.app.call('center',{})['rules'],['demo'])
        self.assertEqual(self.app.call('check-deck',dict(text='1\n'*40))['issues'],[])
        self.assertIn('上限 0',self.app.call('check-deck',dict(text='1\n'*40,rule='demo'))['issues'][0])
        for args in [dict(path='test.ydk'),dict(text='1',rule='missing')]:
            with self.assertRaises(ValueError):
                self.app.call('check-deck',args)
        self.assertFalse(drive.ROOMS.exists())

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.data = self.base/'studio-data'
        self.app = Studio(None,self.data/'scenes',self.base/'client',{})
        self.enterContext(patch.object(drive,'ROOMS',self.base/'rooms'))
        self.enterContext(patch.dict(os.environ,MDPRO3_MEMORY_HOME=str(self.base/'memory')))

    def test_only_active_public_rooms_and_visible_zones(self):
        folder = drive.ROOMS/'练习'
        folder.mkdir(parents=True)
        view = dict(phase='playing',players=['gpt','gemini'],first='GPT',ready=['gpt'],
                    controllers='PRIVATE',pending='PRIVATE',cards={'GPT':{'M1':'公开','H0':'PRIVATE','D0':'PRIVATE'}})
        (folder/'public.json').write_text(json.dumps(view))
        self.assertEqual(self.app.call('rooms',{}),{'rooms':[]})
        (folder/'room-test.active').touch()
        with patch('drive.read_json',wraps=drive.read_json) as read:
            rows = self.app.call('rooms',{})['rooms']
            read.assert_called_once_with(folder/'public.json')
        self.assertNotIn('PRIVATE',str(rows))
        self.assertEqual(rows[0]['seats'][0]['cards'],{'M1':'公开'})
        self.assertFalse(rows[0]['seats'][1]['ready'])
        self.assertFalse(list(folder.glob('*/ready.json')))

    def test_memory_reports_presence_only_and_scene_load_is_explicit(self):
        home = self.base/'memory'
        home.mkdir()
        (home/'gpt.mem').write_bytes(b'PRIVATE')
        scene = {'a':{'hand':[53129443]},'b':{}}
        self.app.call('save',dict(name='练习',scene=scene))
        with patch.object(Path,'read_bytes',side_effect=AssertionError('must not read memory')):
            result = self.app.call('center',{})
        self.assertEqual(result['memory'],dict(GPT=True,DeepSeek=False,Gemini=False))
        self.assertNotIn('53129443',str(result))
        doc = self.app.call('load-scene',{'id':result['scenes'][0]['id']})
        self.assertEqual(doc['scene'],scene)
        for action in ('load-scene','import-replay'):
            for name in ('../local-settings.json','../gpt.mem','a/state.json',None):
                with self.assertRaises(ValueError):
                    self.app.call(action,{'id':name})

    def test_finished_verified_replay_only_and_repeat_import(self):
        name = 'studio-20261221-112233-0123456789'
        run = self.data/'runs'/name
        teacher = run/'teacher'
        teacher.mkdir(parents=True)
        (run/'room.json').write_text(json.dumps(dict(phase='playing',lesson='demo')))
        (run/'result.json').write_text(json.dumps(dict(reason=0,winner='a',turn=2)))
        info = dict(sha256=hashlib.sha256(b'replay').hexdigest(),reason=0)
        (teacher/'replay.json').write_text(json.dumps(info))
        replay = teacher/'lesson.yrp3d'
        replay.write_bytes(b'bad')
        self.assertEqual(self.app.call('center',{})['replays'],[])
        with self.assertRaises(ValueError):
            self.app.call('import-replay',{'id':name})
        (run/'room.json').write_text(json.dumps(dict(phase='finished',lesson='demo')))
        self.assertEqual(self.app.call('center',{})['replays'][0]['id'],name)
        dest = self.app.game/'Replay'
        dest.mkdir(parents=True)
        with patch.dict(CLIENTS,main=self.app.game):
            with self.assertRaisesRegex(ValueError,'校验失败'):
                self.app.call('import-replay',{'id':name})
            self.assertFalse(list(dest.iterdir()))
            replay.write_bytes(b'replay')
            first = self.app.call('import-replay',{'id':name})
            self.assertEqual(first,self.app.call('import-replay',{'id':name}))
            self.assertEqual((dest/first['file']).read_bytes(),b'replay')
            self.assertEqual(len(list(dest.iterdir())),1)
