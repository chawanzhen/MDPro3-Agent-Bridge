import json
import os
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import install
import lesson_core
import session
import ydk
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
        with zipfile.ZipFile(self.game/'Data/script.zip','w') as bundle:
            for name in ('constant','procedure','utility','c1'):
                bundle.writestr('script/'+name+'.lua',b'return')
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

    def test_reused_rc8_install_rechecks_archive_conflicts(self):
        with zipfile.ZipFile(self.game/'Data/script.zip','a') as bundle,self.assertWarns(UserWarning):
            bundle.writestr('script/c1.lua',b'other')
        with patch('install.reusable',return_value=True),patch('install.validate'):
            for save in (False,True):
                with self.subTest(save=save),self.assertRaisesRegex(ValueError,'重复.*c1.lua'):
                    install.setup(self.game,save,lambda line:None)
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

    def script_fixture(self):
        db = self.base/'Data/locales/zh-CN/cards.cdb'
        db.parent.mkdir(parents=True)
        with sqlite3.connect(db) as conn:
            conn.executescript('CREATE TABLE datas(id,alias,type); CREATE TABLE texts(id,name);')
            for code,alias,typ,name in [(1,0,17,'普通'),(14558127,0,33,'灰流丽'),(14,1,33,'异画'),
                                        (24,1,33,'同名效果'),(25,0,0x1000011,'灵摆'),(26,0,65,'融合')]:
                conn.execute('INSERT INTO datas VALUES(?,?,?)',(code,alias,typ))
                conn.execute('INSERT INTO texts VALUES(?,?)',(code,name))
        conn.close()
        scripts = self.base/'script'
        scripts.mkdir()
        (scripts/'c1.lua').write_bytes(b'return')
        (scripts/'c14558127.lua').touch()
        return ydk.card_index(self.base)

    def test_script_coverage_handles_artwork_and_non_effect_cards(self):
        cards = self.script_fixture()
        self.assertTrue(ydk.deck_packet('1\n14\n'*20,cards,inline=True))
        for code in (14558127,24,25,26):
            text = '1\n'*40+('#extra\n' if code==26 else '!side\n')+str(code)
            with self.subTest(code=code),self.assertRaisesRegex(ValueError,f'c{code}.lua'):
                ydk.deck_packet(text,cards,inline=True)
        with patch.object(lesson_core,'RUNTIME',self.base),self.assertRaisesRegex(ValueError,'灰流丽.*14558127'):
            lesson_core.prepare(dict(a={},b=dict(hand=[14558127])),{14558127:('灰流丽',0,0,33)})

    def test_installer_reports_missing_scripts(self):
        self.script_fixture()
        report = []
        with patch('install.inspect_mode',return_value=dict(errors=[],warnings=[],check='ok')),patch('install.verify_demo'):
            install.validate(self.game,self.base,report.append)
        self.assertRegex(' '.join(report),'缺少.*4.*灰流丽.*安装 / 更新')

    def test_bot_deck_checked_before_server(self):
        cards = self.script_fixture()
        main = self.base/'main.ydk'
        main.write_text('1\n'*40)
        bot = self.base/'Data/Windbot/Decks/AI_Albaz.ydk'
        bot.parent.mkdir(parents=True)
        bot.write_text('14558127\n'*40)
        with patch.object(session,'RUNTIME',self.base),patch.object(session,'MAIN_DECK',main), \
                patch('ydk.duel_cards',return_value=cards),patch('session.server_library') as server, \
                self.assertRaisesRegex(ValueError,'烙印.*灰流丽'):
            session.Session.run(SimpleNamespace(opponent='Albaz',opponent_name='烙印'))
        server.assert_not_called()

    def test_changed_script_blocks_deck_and_lesson_even_at_same_size(self):
        self.script_fixture()
        scripts = self.base/'script'
        bot = self.base/'cards.ydk'
        bot.write_text('14558127\n'*40)
        (scripts/'c14558127.lua').write_bytes(b'return')
        cards = ydk.card_index(self.base)
        for name in ('constant','utility','procedure'):
            (scripts/(name+'.lua')).write_bytes(b'return')
        manifest = {'script/'+p.name:[6,install.digest(p)] for p in scripts.iterdir()}
        (self.base/'inventory.json').write_text(json.dumps(manifest))
        self.assertTrue(ydk.deck_packet(bot,cards,runtime=self.base))
        (scripts/'c14558127.lua').write_bytes(b'broken')
        with self.assertRaisesRegex(ValueError,'c14558127.lua'):
            ydk.deck_packet(bot,cards,runtime=self.base)
        with patch.object(lesson_core,'RUNTIME',self.base),self.assertRaisesRegex(ValueError,'c14558127.lua'):
            lesson_core.prepare(dict(a={},b=dict(hand=[14558127])),{14558127:('灰流丽',0,0,33)})

    def test_server_failure_does_not_block_teaching(self):
        def inspect(game,runtime,mode,**kwargs):
            return dict(errors=[] if mode=='lesson' else ['missing'],warnings=[],check='ok')
        with patch('install.inspect_mode',side_effect=inspect),patch('install.card_index',return_value={}),patch('install.verify_demo') as demo:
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

    def health_run(self, modes, cards=None):
        events = []
        def inspect(game,runtime,mode,**kwargs):
            return dict({'errors':[],'warnings':[],'check':'ok','build':'1.4.9.2-Test'},**modes.get(mode,{}))
        with patch('install.inspect_mode',side_effect=inspect),patch('install.card_index',return_value=cards or {}), \
                patch('install.verify_demo'), patch('install.shutil.which',return_value=None), \
                patch('lobby.network',return_value=('stock',self.game/'server.dll')):
            install.setup(self.game,False,lambda line:None,update=events.append)
        self.assertFalse(self.settings.exists())
        self.assertEqual(events[-1]['id'],'setup')
        rows = {row['id']:row for row in events}
        self.assertEqual(set(rows),{'client','cards','scripts','expansions','lesson','server','windbot','window','network','setup'})
        self.assertNotIn('pending',[r['state'] for r in rows.values()])
        return rows

    def test_health_distinguishes_probes_and_real_demo(self):
        rows = self.health_run({'window':dict(errors=['PlayerBridge.dll missing'])})
        self.assertIn('5 步',rows['lesson']['summary'])
        self.assertIn('文件',rows['server']['summary'])
        self.assertNotIn('实战通过',str(rows))
        self.assertEqual(rows['network']['state'],'warn')
        self.assertIn('入站',rows['network']['detail'])
        self.assertEqual(rows['windbot']['state'],'optional')
        self.assertEqual(rows['window']['state'],'optional')
        self.assertEqual(rows['setup']['state'],'warn')

    def test_health_missing_card_and_partial_server_failure(self):
        rows = self.health_run({'server':dict(errors=['ygoserver.dll missing'])},
                               {14558127:dict(name='灰流丽',missing_script='c14558127.lua')})
        self.assertEqual(rows['lesson']['state'],'ok')
        self.assertEqual(rows['server']['state'],'error')
        self.assertEqual(rows['scripts']['state'],'warn')
        self.assertIn('灰流丽',rows['scripts']['detail'])
        self.assertIn('安装 / 更新',rows['scripts']['detail'])
        self.assertNotEqual(rows['network']['state'],'ok')

    def test_health_failure_explains_recovery_without_saving(self):
        events = []
        (self.game/'Data/script.zip').unlink()
        with self.assertRaises(ValueError):
            install.setup(self.game,True,lambda text:None,update=events.append)
        rows = {row['id']:row for row in events}
        self.assertEqual(rows['scripts']['state'],'error')
        self.assertIn('修复',rows['scripts']['detail'])
        self.assertEqual(events[-1]['id'],'setup')
        self.assertEqual(events[-1]['state'],'error')
        self.assertFalse(self.settings.exists())

    def test_health_names_changed_expansion_and_preserves_settings(self):
        events = []
        (self.base/'runtime').mkdir()
        errors = dict(errors=['资源不一致'],warnings=[],changes=['Expansions/new.ypk'])
        with patch('install.inspect_mode',return_value=errors),self.assertRaises(ValueError):
            install.setup(self.game,False,lambda text:None,update=events.append)
        rows = {r['id']:r for r in events}
        self.assertEqual(rows['expansions']['state'],'error')
        self.assertIn('new.ypk',rows['setup']['detail'])
        self.assertIn('安装 / 更新',rows['setup']['detail'])
        self.assertFalse(self.settings.exists())

    def test_health_names_broken_alternative_archive(self):
        (self.game/'Data/script.zip').unlink()
        archive = self.game/'Resources/scripts.zip'
        archive.parent.mkdir()
        archive.write_bytes(b'broken')
        events = []
        with self.assertRaises(ValueError):
            install.setup(self.game,False,lambda text:None,update=events.append)
        self.assertIn('Resources/scripts.zip',events[-1]['detail'])
        self.assertFalse(self.settings.exists())

    def test_health_names_unreadable_expansion_instead_of_directing_to_base_scripts(self):
        pack = self.game/'Expansions/custom.ypk'
        pack.parent.mkdir()
        pack.write_bytes(b'broken')
        events = []
        with self.assertRaises(ValueError):
            install.setup(self.game,False,lambda text:None,update=events.append)
        rows = {r['id']:r for r in events}
        self.assertEqual(rows['expansions']['state'],'error')
        self.assertIn('custom.ypk',rows['expansions']['detail'])
        self.assertFalse(self.settings.exists())

    def test_health_does_not_claim_demo_success_on_timeout(self):
        events = []
        with patch('install.inspect_mode',return_value=dict(errors=[],warnings=[],check='ok')), \
                patch('install.card_index',return_value={}), \
                patch('install.verify_demo',side_effect=install.subprocess.TimeoutExpired('demo',45)), \
                self.assertRaises(install.subprocess.TimeoutExpired):
            install.setup(self.game,False,lambda text:None,update=events.append)
        rows = {row['id']:row for row in events}
        self.assertEqual(rows['lesson']['state'],'error')
        self.assertIn('超时',rows['lesson']['detail'])
        self.assertEqual(rows['setup']['state'],'error')

    def test_children_never_receive_memory_key(self):
        with patch.dict(os.environ,MDPRO3_MEMORY_KEY='private'):
            self.assertNotIn('MDPRO3_MEMORY_KEY',install.child_env(self.game,self.base))
