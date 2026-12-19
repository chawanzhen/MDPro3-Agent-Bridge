import json
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from pathlib import Path

from drive import read_json, submit, write_atomic
from lesson import compare, finish, private_prompt
from lesson_core import QUESTIONS, card_data, prepare, split_messages
from lesson_replay import CLIENTS, import_replay
from session import BASE
from test_pvp_room import records

SAMPLE = BASE/'lessons/black-hole.json'


class LessonValidation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cards = card_data()

    def test_roundtrip_and_exact_names(self):
        scene = read_json(SAMPLE)
        scene['a']['hand'] = ['黑洞']
        saved, expected, script = prepare(scene,self.cards)
        self.assertEqual(len(expected),17)
        self.assertEqual(prepare(saved,self.cards),(saved,expected,script))
        self.assertNotIn(b'BeginPuzzle',script)
        self.assertNotIn(b'DUEL_SIMPLE_AI',script)

    def test_ambiguous_bad_or_colliding_cards_are_rejected(self):
        for patch in ({'hand':['青眼白龙']},{'hand':[-1]},{'hand':[True]},
                      {'monsters':[53129443]}, {'monsters':[{'card':89631139,'slot':7}]},
                      {'monsters':[89631139,{'card':46986414,'slot':0}]},
                      {'monsters':[{'card':89631139,'slot':5}]},
                      {'spells':[{'card':53129443,'position':'attack'}]},
                      {'lp':0},{'mispelled':[]},{'hand':['1);Debug.AddCard(2']}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                prepare({'a':patch,'b':{'monsters':[{'card':46986414,'slot':6}]}},self.cards)

    def test_batched_events_and_unknown_messages(self):
        data = b'\x28\x00\x29\x04\x00\x10\x01'+bytes(10)
        self.assertEqual([m[0] for m in split_messages(data)],[40,41,16])
        with self.assertRaises(RuntimeError):
            list(split_messages(b'\xff'))

    def test_ydk_charges_existing_copies_and_freezes_piles(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'small.ydk'
            path.write_text('#main\n53129443\n46986414\n#extra\n23995346\n!side\n91152256\n',encoding='utf8')
            scene = {'a':{'ydk':str(path),'hand':[53129443],'grave':[23995346]},'b':{}}
            saved, expected, _ = prepare(scene,self.cards)
            self.assertEqual(saved['a']['deck'],[{'card':46986414}])
            self.assertEqual(saved['a']['extra'],[])
            self.assertNotIn('ydk',saved['a'])
            scene['a']['hand'].append(53129443)
            with self.assertRaises(ValueError):
                prepare(scene,self.cards)
        self.assertEqual(prepare(saved,self.cards)[1],expected)

    def test_hidden_targets_redacted_before_decoding_and_raw_packets(self):
        hidden = struct.pack('<I4B',41420027,1,8,3,2)
        public = struct.pack('<I4B',46986414,1,4,2,4)
        field = {(1,8,3):{'position':2},(1,4,2):{'position':4}}
        for msg in (bytes([15,0,0,1,1,2])+hidden+public,
                    bytes([26,0,1,0,1,2,1])+public+bytes([1])+hidden,
                    bytes([25,0,2])+hidden[:7]+public[:7]):
            clean = private_prompt(msg,field,0,False)
            self.assertNotIn(hidden[:4],clean)
            self.assertIn(public[:4],clean)
            self.assertEqual(private_prompt(msg,field,0,True),msg)


class LessonIntegration(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)

    def launch(self, name, source=SAMPLE, restart=False):
        if isinstance(source,dict):
            path = self.base/(name+'.json')
            write_atomic(path,source)
            source = path
        self.run_dir = self.base/name
        self.host = subprocess.Popen([sys.executable,'-X','utf8',str(BASE/'lesson.py'),
                                      'restart' if restart else 'start',str(source),'--out',str(self.run_dir)],
                                     stdout=subprocess.DEVNULL)
        self.addCleanup(self.shutdown,self.host)
        self.last = {'a':0,'b':0}
        return self.wait('a')

    @staticmethod
    def shutdown(proc):
        if proc.poll() is None:
            proc.kill()
        proc.wait(5)

    def wait(self, key, file='state.json'):
        path = self.run_dir/key/file
        for _ in range(500):
            row = read_json(path,{})
            if row and (file!='state.json' or (row.get('decision') or {}).get('id',0)>self.last[key]):
                return row
            if self.host.poll() is not None:
                break
            time.sleep(.01)
        self.fail(f'未等到 {path} {read_json(self.run_dir/"teacher/error.json")} {row}')

    def choose(self, key, label):
        p = self.wait(key)['decision']
        [index] = [i for i,v in enumerate(p['choices']) if v.startswith(label)]
        self.last[key] = p['id']
        submit(self.run_dir/key,read_json(self.run_dir/'room.json'),
               {'id':p['id'],'choice':index,'reason':'mechanical integration test'})

    def end(self):
        result = finish(self.run_dir)
        self.assertEqual(self.host.wait(5),0)
        self.assertIsNone(result['winner'])
        self.assertEqual(result['reason'],'teacher_finish')
        return result

    def test_real_chain_branches_and_visibility(self):
        initial = self.launch('pass')
        original = self.run_dir
        for negate in (False,True):
            if negate:
                branch = self.launch('negate',original,restart=True)
                self.assertEqual(initial['current'],branch['current'])
                self.assertEqual(initial['decision']['choices'],branch['decision']['choices'])
            self.assertEqual(initial['current']['cards']['敌B0'],'未知 里侧')
            self.assertNotIn('敌H0',initial['current']['cards'])
            self.assertNotIn('神之宣告',str(initial))
            self.assertNotIn('死者苏生',str(initial))
            self.choose('a','发动 黑洞')
            self.choose('a','我S1')
            window = self.wait('b')
            self.assertEqual(window['decision']['kind'],16)
            self.assertIn('神之宣告',window['decision']['choices'][0])
            self.assertIn('不连锁',window['decision']['choices'])
            self.assertNotIn('反射镜力',str(window))
            self.assertNotIn('神之宣告',str(read_json(self.run_dir/'public.json')))
            self.choose('b','神之宣告' if negate else '不连锁')
            self.assertEqual(self.wait('a')['decision']['kind'],11)
            result = self.end()
            events = list(records(self.run_dir/'teacher/lesson.yrp3d'))
            self.assertEqual([k for k,_ in events[:2]],[162,235])
            self.assertEqual(events[-1][0],164)
            self.assertFalse(any(k in QUESTIONS | {1,5} for k,_ in events))
            self.assertEqual([int.from_bytes(data[:4],'little') for k,data in events if k==70],
                             [53129443,41420027] if negate else [53129443])
            self.assertEqual([struct.unpack('<BI',data) for k,data in events if k==100],
                             [(1,2800)] if negate else [])
            initial_data = {(b[0],b[1]):b[2:] for k,b in events[2:16] if k==6}
            self.assertEqual(len(initial_data),14)
            for zone,code in [((0,2),53129443),((1,2),83764718),((1,8),41420027),
                              ((1,32),74677422),((0,16),70781052),((0,64),23995346)]:
                self.assertIn(struct.pack('<I',code),initial_data[zone])
            self.assertEqual(result['lp']['b'],2800 if negate else 5600)
            self.assertEqual('M1' in result['cards']['a'],negate)
            self.assertEqual('M2' in result['cards']['b'],negate)
            self.assertNotIn('死者苏生',str(result))
            for key in ('a','b'):
                rows = (self.run_dir/key/'decisions.jsonl').read_text(encoding='utf8').splitlines()
                for row in map(json.loads,rows):
                    if row['source']=='mechanical-unique':
                        self.assertEqual((row['kind'],row['legal']),(16,['不连锁']))
                    else:
                        self.assertIn('controller',row['source'])
        branches = compare([original,self.run_dir])['branches']
        self.assertEqual(branches[1]['lp_vs_first'],{'a':0,'b':-2800})
        path = original/'teacher/scenario.json'
        write_atomic(path,{},replace=True)
        with self.assertRaises(ValueError):
            compare([original,self.run_dir])

    def test_core_rejection_reopens_the_window_without_a_default(self):
        self.launch('retry')
        self.choose('a','发动 黑洞')
        p = self.wait('a')['decision']
        self.last['a'] = p['id']
        submit(self.run_dir/'a',read_json(self.run_dir/'room.json'),
               {'id':p['id'],'packet':'010801','reason':'deliberately invalid side'})
        retry = self.wait('a')
        self.assertEqual(p['choices'],retry['decision']['choices'])
        self.assertIn('拒绝',retry['current']['recent'][-1])
        self.choose('a','我S1')
        self.assertEqual(self.wait('b')['decision']['kind'],16)
        self.end()
        self.assertNotIn(1,[k for k,_ in records(self.run_dir/'teacher/lesson.yrp3d')])

    def test_teacher_only_import_after_finish_and_no_overwrite(self):
        self.launch('copy')
        dest = self.base/'client'/'Replay'
        dest.mkdir(parents=True)
        with patch.dict(CLIENTS,main=dest.parent):
            with self.assertRaises(ValueError):
                import_replay(self.run_dir,'main')
            self.assertFalse(list(self.run_dir.rglob('*.yrp3d')))
            self.end()
            source = self.run_dir/'teacher/lesson.yrp3d'
            self.assertEqual(list(self.run_dir.rglob('*.yrp3d')),[source])
            old = dest/'教学-copy-收题.yrp3d'
            old.write_bytes(b'original')
            new = import_replay(self.run_dir,'main')
            self.assertEqual(old.read_bytes(),b'original')
            self.assertEqual(new.read_bytes(),source.read_bytes())
            self.assertEqual(import_replay(self.run_dir,'main'),new)
            self.assertEqual(len(list(dest.iterdir())),2)
            source.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                import_replay(self.run_dir,'main')
            self.assertNotEqual(new.read_bytes(),source.read_bytes())

    def test_actual_hidden_target_does_not_leak(self):
        self.launch('target',{'a':{'hand':[5318639]},'b':{'spells':[41420027,44095762]}})
        self.choose('a','发动 旋风')
        self.choose('a','我S0')
        target = self.wait('a')
        self.assertEqual(target['decision']['kind'],15)
        self.assertEqual(set(target['decision']['choices']),{'未知@敌S0','未知@敌S1'})
        self.assertNotIn('神之宣告',str(target))
        self.assertNotIn('反射镜力',str(target))
        self.end()

    def test_stale_and_plan_submissions_do_not_advance(self):
        initial = self.launch('bad')
        path = self.run_dir/'a'
        for bad in ({'id':0}, {'auto_pass':True}, {'plan':[]}, {'choice':999}):
            (path/'choice-error.json').unlink(missing_ok=True)
            write_atomic(path/'choice.json',{'id':1,'choice':0,'reason':'bad',**bad})
            self.wait('a','choice-error.json')
            self.assertEqual(self.wait('a')['decision'],initial['decision'])
            self.assertEqual((path/'decisions.jsonl').stat().st_size,0)
        self.choose('a','结束回合')
        state = self.wait('b')['current']
        self.assertEqual(state['turn'],2)
        self.assertEqual(state['cards']['我H数量'],2)
        self.assertEqual(state['cards']['我H1'],'精灵剑士')
        self.assertNotIn('敌H0',read_json(path/'state.json')['current']['cards'])
        self.end()

    def test_demonstration_and_public_view(self):
        scene = read_json(SAMPLE)
        scene['mode'] = 'demo'
        initial = self.launch('demo',scene)
        self.assertEqual(initial['current']['cards']['敌H0'],'死者苏生')
        self.assertIn('神之宣告',initial['current']['cards']['敌S3'])
        self.assertNotIn('神之宣告',str(read_json(self.run_dir/'public.json')))
        self.end()
        demo = self.run_dir
        self.launch('exam')
        self.end()
        with self.assertRaises(ValueError):
            compare([demo,self.run_dir])

    def test_natural_end_through_existing_driver(self):
        self.launch('attack',{'a':{'monsters':[89631139]},'b':{'lp':500}})
        args = [sys.executable,'-X','utf8',str(BASE/'drive.py'),str(self.run_dir),'--seat','a','--wait','5']
        def drive(*tail):
            return json.loads(subprocess.check_output([*args,*tail],encoding='utf8',timeout=10))
        p = drive()
        for label in ('战斗阶段','攻击 '):
            [index] = [i for i,s in enumerate(p['choices']) if label in s]
            p = drive('--answer',json.dumps([p['id'],index,'mechanical integration test']))
        self.assertEqual(p['finished']['winner'],'a')
        self.assertEqual(self.host.wait(5),0)
        self.assertEqual(read_json(self.run_dir/'b/result.json')['winner'],'a')
        events = list(records(self.run_dir/'teacher/lesson.yrp3d'))
        self.assertEqual(events[-1],(5,b'\x00\x01'))
        self.assertIn(110,[k for k,_ in events])
        self.assertEqual(sum(k==5 for k,_ in events),1)


if __name__=='__main__':
    unittest.main()
