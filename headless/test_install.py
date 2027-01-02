import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import install
from local_paths import paths


class InstallerTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        self.base = root/'bridge'/'headless'
        self.game = root/'测试 客户端'
        self.base.mkdir(parents=True)
        self.game.mkdir()
        (self.game/'MDPro3.exe').touch()
        (self.game/'Data').mkdir()
        (self.game/'Data/script.zip').touch()
        self.settings = self.base/'local-settings.json'
        self.enterContext(patch.dict(os.environ))
        for key in ('MDPRO3_GAME_DIR','MDPRO3_RUNTIME_DIR'):
            os.environ.pop(key,None)
        self.enterContext(patch.object(install,'BASE',self.base))
        for name in ('check_binary','required'):
            self.enterContext(patch.object(install,name))

    def test_diagnose_reports_unpacked_source_without_saving(self):
        (self.game/'Data/script.zip').unlink()
        folder = self.game/'script/script'
        folder.mkdir(parents=True)
        for name in ('constant','procedure','utility','c1'):
            (folder/(name+'.lua')).write_bytes(b'return')
        messages = []
        with patch.object(install,'validate'):
            install.setup(self.game,False,messages.append)
        self.assertIn('script/script',' '.join(messages).replace('\\','/'))
        self.assertFalse(self.settings.exists())

    def test_environment_override_does_not_mix_clients(self):
        saved = self.base/'runtime-original'
        self.settings.write_text(json.dumps(dict(game=str(self.game),runtime=str(saved))),encoding='utf8')
        self.assertEqual(paths(self.base,{}),(self.game,saved))
        other = self.game.parent/'second'
        self.assertEqual(paths(self.base,dict(MDPRO3_GAME_DIR=str(other))),(other,self.base/'runtime'))
        custom = self.base/'custom'
        self.assertEqual(paths(self.base,dict(MDPRO3_RUNTIME_DIR=str(custom))),(self.game,custom))

    def test_moved_copy_prefers_its_own_runtime(self):
        old = self.base/'runtime-0123456789'
        old.mkdir()
        copy = self.base.parent/'copy'
        (copy/old.name).mkdir(parents=True)
        for value in (str(old),old.name):
            (copy/self.settings.name).write_text(json.dumps(dict(game=str(self.game),runtime=value)),encoding='utf8')
            self.assertEqual(paths(copy,{}),(self.game,copy/old.name))

    def test_server_failure_does_not_block_teaching(self):
        def inspect(game,runtime,mode,**kwargs):
            return dict(errors=[] if mode=='lesson' else ['missing'],warnings=[],check='ok')
        with patch('install.inspect_mode',side_effect=inspect),patch('install.verify_demo') as demo:
            install.validate(self.game,self.base,lambda line:None)
            demo.assert_called_once()

    def test_bad_selection_or_failed_demo_keeps_previous_install(self):
        old = self.base/'runtime'
        old.mkdir()
        (old/'replay.yrp3d').write_bytes(b'original')
        self.settings.write_text(json.dumps(dict(game=str(self.game),runtime=str(old))),encoding='utf8')
        before = self.settings.read_bytes()
        with self.assertRaisesRegex(ValueError,'MDPro3.exe'):
            install.setup(self.base,True)
        with patch.object(install,'prepare',side_effect=lambda game,target:target.mkdir()), \
                patch.object(install,'validate',side_effect=ValueError('failed demo')), \
                self.assertRaisesRegex(ValueError,'failed demo'):
            install.setup(self.game,True,lambda line:None)
        self.assertEqual(self.settings.read_bytes(),before)
        self.assertEqual((old/'replay.yrp3d').read_bytes(),b'original')
        self.assertEqual(set(self.base.iterdir()),{old,self.settings})

    def test_upgrade_reuse_and_read_only_diagnostics(self):
        old = self.base/'runtime'
        old.mkdir()
        with patch.object(install,'validate'), patch.object(install,'prepare',
                side_effect=lambda game,target:target.mkdir()) as prepare:
            _,current = install.setup(self.game,True,lambda line:None)
            self.assertNotEqual(current,old)
            self.assertTrue(current.is_dir() and old.is_dir())
            self.assertEqual(paths(self.base),(self.game,current))
            with patch.object(install,'reusable',return_value=True):
                install.setup(self.game,True,lambda line:None)
            with patch.object(install,'write_atomic') as save:
                install.setup(self.game,False,lambda line:None)
                save.assert_not_called()
            prepare.assert_called_once()

    def test_children_never_receive_memory_key(self):
        with patch.dict(os.environ,MDPRO3_MEMORY_KEY='private'):
            self.assertNotIn('MDPRO3_MEMORY_KEY',install.child_env(self.game,self.base))
