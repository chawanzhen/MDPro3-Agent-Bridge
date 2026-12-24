"""Tests that don't need historical player logs, personal decks or a GitHub account."""
import json
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import session
from director import run
from file_plans import FilePlan
from setup_runtime import CARDS, prepare, unpack


class OfflineTest(unittest.TestCase):
    def test_pass_needs_same_window_known_choices_and_remaining_permission(self):
        scope = dict(turn=1,phase='主要1',active='我',allow=['效果甲@我H0'],max_passes=1)
        state = dict(turn=1,phase='主要1',active='我',lp=[8000,8000],chain=[],cards={'我H0':'效果甲'})
        plan = FilePlan(dict(reason='只放行一次',auto_pass=scope),state)
        prompt = dict(kind=16,choices=['效果甲@我H0 0','不连锁'])
        for current,window,repeat,reason in [
            (dict(state,turn=2),prompt,True,'scope_changed'),
            (dict(state,chain=['敌:反击']),prompt,True,'opponent_event'),
            (dict(state,cards={'敌M0':'新怪兽'}),prompt,True,'opponent_event'),
            (state,dict(prompt,choices=['效果乙@我H1 0','不连锁']),True,'unexpected_chain_option'),
            (state,prompt,False,'chain_context_changed'),
        ]:
            with self.subTest(reason=reason):
                self.assertEqual(plan.choose(window,current,0,repeat),(None,None,reason))
                self.assertEqual(plan.passes,1)
        self.assertEqual(plan.choose(prompt,state,0,True)[0]['choice'],1)
        self.assertEqual(plan.choose(prompt,state,0,True),(None,None,'pass_budget_reached'))

    def test_cannot_authorize_ignoring_draws_or_opposing_events(self):
        state = dict(turn=1,phase='主要1',active='我',cards={})
        for key in ('stop_on_new_draw','stop_on_opponent_event'):
            scope = dict(turn=1,phase='主要1',active='我',allow=['效果甲@我H0'],max_passes=1)
            scope[key] = False
            with self.assertRaisesRegex(ValueError,'must stop'):
                FilePlan(dict(reason='越界授权',auto_pass=scope),state)

    def test_material_selection_stops_on_ambiguous_hand_copies(self):
        state = dict(turn=1,phase='主要1',active='我',lp=[8000,8000],chain=[],cards={'我H0':'甲','我H1':'甲'})
        step = dict(kind=15,label='甲@我H*',hint_id=500,chain=[])
        plan = FilePlan(dict(reason='选择素材',plan=[step]),state)
        prompt = dict(kind=15,choices=['甲@我H0','甲@我H1'],hint_id=500)
        self.assertEqual(plan.choose(prompt,state,0,False),(None,None,'plan_target_missing_or_ambiguous'))
        self.assertEqual(len(plan.steps),1)

    def test_unknown_candidate_blocks_even_a_different_planned_choice(self):
        state = dict(turn=1,phase='主要1',active='我',lp=[8000,8000],chain=[],cards={})
        step = dict(kind=11,label='结束回合')
        for label in ['发动 99999999@我H0 0','未知@我D1','特召 未知@我E0','是 88888888@敌M1 0']:
            plan = FilePlan(dict(reason='end',plan=[step]),state)
            prompt = dict(kind=11,choices=[label,'结束回合'])
            self.assertEqual(plan.choose(prompt,state,0,False),(None,None,'plan_context_changed'))
            self.assertEqual(len(plan.steps),1)
        prompt = dict(kind=11,choices=['特召 No.39 希望皇 霍普@我E0','结束回合'])
        self.assertEqual(plan.choose(prompt,state,0,False)[0]['choice'],1)

    def test_runtime_archive_only_loads_expected_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)/'runtime'
            (root/'script').mkdir(parents=True)
            (root/'Expansions').mkdir()
            pack = Path(temp)/'cards.ypk'
            with zipfile.ZipFile(pack,'w') as archive:
                for name in ['script/constant.lua','script/c123.lua','addon.cdb','../out.cdb',
                             'script/../../out.lua','script/note.exe','pictures/p.jpg']:
                    archive.writestr(name,'test')
            unpack(pack,root,expansion=True)
            self.assertEqual(sorted(p.relative_to(temp).as_posix() for p in Path(temp).rglob('*') if p.is_file()),
                ['cards.ypk','runtime/Expansions/addon.cdb','runtime/script/c123.lua','runtime/script/constant.lua'])
            with self.assertRaisesRegex(ValueError,'保留已有目录'):
                prepare(Path(temp)/'client',root)

    def test_only_card_names_are_shared_and_reloaded_for_each_room(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(session,'RUNTIME',Path(temp)):
            path = Path(temp)/CARDS
            path.parent.mkdir(parents=True)
            db = sqlite3.connect(path)
            try:
                db.executescript("CREATE TABLE texts (id INTEGER, name TEXT); INSERT INTO texts VALUES (1,'first');")
                names = session.card_names()
                with self.assertRaises(TypeError):
                    names[1] = 'changed'
                db.executescript("UPDATE texts SET name='second';")
                self.assertEqual(session.card_names()[1],'second')
                self.assertEqual(names[1],'first')
            finally:
                db.close()


class NativeTest(unittest.TestCase):
    def test_ground_collapse(self):
        doc = json.loads((session.BASE/'lessons/ground-collapse.json').read_text('utf8'))
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)/'game'
            result = run(doc,out)
            self.assertEqual((result['winner'],result['lp'],result['steps']),('a',[8000,0],5))
            self.assertTrue((out/'teacher/lesson.yrp3d').is_file())
            doc['steps'][2][-1] = ['敌M2','敌M2']
            invalid = Path(temp)/'invalid'
            with self.assertRaisesRegex(ValueError,'第 3 步'):
                run(doc,invalid)
            pending = json.loads((invalid/'next.json').read_text('utf8'))
            self.assertEqual(pending['place_count'],2)
            self.assertFalse((invalid/'result.json').exists())
