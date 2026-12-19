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
