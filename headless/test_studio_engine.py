"""Studio lifecycle checks. Use temporary rooms and an isolated Replay folder."""
import tempfile
import unittest
from pathlib import Path
from subprocess import Popen
from unittest.mock import Mock, patch

from drive import BASE, read_json
from lesson_core import card_data, prepare
from lesson_replay import CLIENTS
from studio import Studio
from studio_engine import StudioEngine


class StudioEngineTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.engine = StudioEngine(self.base/'教学 runs')
        self.addCleanup(self.engine.close)
        self.scene = read_json(BASE/'lessons/black-hole.json')

    def test_client_opens_only_the_verified_field_and_never_answers(self):
        game = self.base/'测试客户端'
        game.mkdir()
        exe = game/'MDPro3.exe'
        exe.touch()
        app = Studio(self.engine,self.base/'scenes',game,{})
        # Validate with the actual native subprocess, intercept only the GUI launch.
        def start(argv,**kw):
            return Mock(pid=1234) if argv[0]==str(exe) else Popen(argv,**kw)
        with patch('studio_engine.client_running',return_value=False), \
                patch('studio_engine.subprocess.Popen',side_effect=start) as launch:
            args = {'scene':self.scene,'game':'../other','script':'untrusted'}
            opened = app.call('client',args)
            path = game/'Puzzle'/opened['puzzle']
            self.assertEqual(opened['pid'],1234)
            self.assertEqual(launch.call_args.args[0],[str(exe),'-s',path.stem])
            self.assertEqual(launch.call_args.kwargs['cwd'],game)
            self.assertEqual(path.read_bytes(),prepare(self.scene,card_data())[2])
            self.assertNotIn(b'BeginPuzzle',path.read_bytes())
            self.assertNotIn(b'DUEL_SIMPLE_AI',path.read_bytes())
            self.assertEqual(self.engine.status(),{'phase':'idle'})
            self.assertFalse(self.engine.runs.exists())
            self.assertEqual(app.call('client',args),opened)
            path.write_bytes(b'keep')
            with self.assertRaisesRegex(ValueError,'同名残局'):
                app.call('client',args)
            self.assertEqual(path.read_bytes(),b'keep')

    def test_busy_or_invalid_client_never_writes_a_puzzle(self):
        (self.base/'MDPro3.exe').touch()
        with patch('studio_engine.client_running',return_value=True) as busy:
            for scene in ({'a':{'ydk':'bad.ydk'},'b':{}},{'a':{'hand':[0]},'b':{}}):
                with self.assertRaises(ValueError):
                    self.engine.open_client(scene,self.base)
            busy.assert_not_called()
            with self.assertRaisesRegex(ValueError,'正在运行'):
                self.engine.open_client(self.scene,self.base)
            self.assertFalse((self.base/'Puzzle').exists())

    def test_no_client_paths_or_other_rooms(self):
        self.scene['a'] = {'ydk':'C:/untrusted.ydk'}
        for action in (self.engine.check, self.engine.start):
            with self.assertRaisesRegex(ValueError, 'ydk'):
                action(self.scene)
        self.assertEqual(self.engine.status(), {'phase':'idle'})
        for action in (self.engine.finish, self.engine.replay):
            with self.assertRaises(ValueError):
                action('../another-run')
        self.assertFalse(list(self.base.iterdir()))

    def test_exam_never_exposes_a_question_or_accepts_editor_answers(self):
        self.assertEqual(self.engine.check(self.scene), {'mode':'exam','seed':12345,'verified_cards':17})
        state = self.engine.start(self.scene)
        run = state['run']
        self.assertEqual(state['phase'], 'playing')
        self.assertNotIn('view', state)
        self.assertNotIn('黑洞', str(self.engine.status()))
        with self.assertRaises(ValueError):
            self.engine.answer(run,'a',{'id':1,'choice':0,'reason':'禁止代答'})
        with self.assertRaises(ValueError):
            self.engine.start(self.scene)
        with self.assertRaises(ValueError):
            self.engine.replay(run)
        end = self.engine.finish(run)
        self.assertEqual(end['phase'], 'finished')
        self.assertEqual(end['result']['reason'], 'teacher_finish')
        self.assertIsNone(end['result']['winner'])
        self.assertNotIn('view', end)
        self.assertNotIn('死者苏生', str(end))

    def choose(self, state, label):
        v = state['view']
        [index] = [i for i,c in enumerate(v['choices']) if c.split('] ',1)[1].startswith(label)]
        return self.engine.answer(state['run'],v['player'],{'id':v['id'],'choice':index,'reason':'验收'})

    def test_demo_requires_explicit_current_answer_and_preserves_chain(self):
        start = self.engine.start({**self.scene,'mode':'demo'})
        run = start['run']
        self.assertEqual(start['view']['player'],'a')
        payload = {'id':start['view']['id'],'choice':0,'reason':'测试'}
        for extra in ({'id':0}, {'choice':True}, {'packet':'00'}, {'plan':[]}, {'auto_pass':True},
                      {'indices':[0]}, {'reason':''}):
            with self.assertRaises(ValueError):
                self.engine.answer(run,'a',{**payload,**extra})
        for room,seat in ((run,'b'),('../other','a')):
            with self.assertRaises(ValueError):
                self.engine.answer(room,seat,payload)
        self.assertEqual(self.engine.status()['view'], start['view'])
        place = self.choose(start,'发动 黑洞')
        with self.assertRaises(ValueError):
            self.engine.answer(run,'a',payload)
        counter = self.choose(place,'我S1')
        self.assertEqual((counter['view']['player'], counter['view']['kind']),('b',16))
        self.assertIn('不连锁',str(counter['view']['choices']))
        self.assertIn('神之宣告',str(counter['view']['choices']))
        action = self.choose(counter,'神之宣告')
        self.assertEqual(action['view']['lp'],[3500,2800])
        self.assertEqual(self.engine.finish(run)['phase'],'finished')

    def test_multizone_rejection_then_explicit_two_zones(self):
        scene = read_json(BASE/'lessons/ground-collapse.json')['scene']
        first = self.engine.start(scene)
        zones = self.choose(self.choose(first,'发动 地盘沉下'),'我S0')['view']
        self.assertEqual(zones['place_count'],2)
        labels = [c.split('] ',1)[1] for c in zones['choices']]
        picks = [labels.index(s) for s in ('敌M2','敌M0')]
        reply = dict(id=zones['id'],indices=picks[:1],reason='验证拒绝后可重新作答')
        rejected = self.engine.answer(first['run'],'a',reply)
        self.assertTrue(rejected['error'])
        self.assertEqual(rejected['view'],zones)
        action = self.engine.answer(first['run'],'a',dict(reply,indices=picks))
        self.assertEqual(action['view']['kind'],11)
        self.assertNotIn('error',action)

    def test_natural_finish_replay_and_new_run(self):
        scene = read_json(BASE/'lessons/fireball-start.json')['scene']
        first = self.engine.start(scene)
        run = first['run']
        end = self.choose(self.choose(first,'发动 火球'),'我S0')
        self.assertEqual((end['phase'], end['result']['winner']),('finished','a'))
        target = self.base/'client/Replay'
        target.mkdir(parents=True)
        existing = target/f'教学-{run}-终局.yrp3d'
        existing.write_bytes(b'keep')
        with patch.dict(CLIENTS, main=target.parent):
            new = Path(self.engine.replay(run)['imported'])
            self.assertEqual(new.parent,target)
            self.assertEqual(existing.read_bytes(),b'keep')
            self.assertEqual(new.read_bytes(),(Path(first['path'])/'teacher/lesson.yrp3d').read_bytes())
        second = self.engine.start(scene)
        self.assertNotEqual(second['run'],run)
        with self.assertRaises(ValueError):
            self.engine.finish(run)
        self.engine.close()
        self.assertEqual(self.engine.status()['phase'],'finished')
