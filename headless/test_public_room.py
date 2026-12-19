import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from session import BASE, i32
from test_pvp_room import deck_args, read, wait_for


class PublicRoomTest(unittest.TestCase):
    def test_name_validation(self):
        from drive import named_room, ROOMS
        self.assertEqual(named_room('第三期 训练赛'), ROOMS/'第三期 训练赛')
        for bad in ('', '.', '..', 'D:demo', '../x', 'a/b', 'a\\b', 'COM1', 'x.', 'x ', ' x', 'x*'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                named_room(bad)

    def test_create_list_join_watch_and_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            name = '第三期 训练赛'
            root = Path(tmp)/name
            def cmd(module,*args):
                setup = 'import drive,sys; drive.ROOMS=drive.Path(sys.argv.pop(1)); '
                return [sys.executable,'-X','utf8','-c',setup+f'import {module}; {module}.main()',tmp,*args]
            def cli(*args):
                return json.loads(subprocess.check_output(cmd('drive',*args),cwd=BASE,encoding='utf8'))
            create = cmd('pvp_room','--create',name,'--players','DeepSeek','Gemini','--ready-timeout','15',
                         *deck_args(tmp,'deepseek','gemini'))
            self.assertEqual(cli('--join',name,'--seat','Gemini','--wait','0')['phase'],'not_created')
            self.assertFalse(root.exists())
            with subprocess.Popen(create,cwd=BASE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT) as process:
                try:
                    wait_for(root/'room.json',process)
                    self.assertEqual(cli('--list')['rooms'][0]['name'],name)
                    snapshot = cli('--room',name,'--watch')
                    self.assertEqual(snapshot['ready'],[])
                    self.assertEqual(snapshot['first'],'DeepSeek')
                    self.assertNotIn('controllers',snapshot)
                    self.assertNotIn('room_id',snapshot)
                    self.assertFalse(list(root.glob('*/ready.json')))
                    for args in (create,cmd('drive','--join',name,'--seat','GPT','--wait','0'),
                                 cmd('drive','--room',name,'--watch','--ready','--seat','Gemini')):
                        self.assertNotEqual(subprocess.run(args,cwd=BASE,capture_output=True,timeout=4).returncode,0)
                    self.assertFalse(list(root.glob('*/ready.json')))
                    self.assertEqual(cli('--join',name,'--seat','Gemini','--wait','0')['ready'],'gemini')
                    self.assertEqual(cli('--room',name,'--watch')['ready'],['gemini'])
                    self.assertFalse((root/'deepseek/ready.json').exists())
                    self.assertFalse((root/'gemini/read.json').exists())
                finally:
                    process.terminate()
                    process.wait(5)
            self.assertEqual(cli('--room',name,'--watch')['phase'],'stale')
            self.assertEqual(cli('--list')['rooms'],[])
            self.assertEqual(cli('--join',name,'--seat','DeepSeek','--wait','0')['phase'],'stale')

    def test_public_board_filters_both_sides_before_writing(self):
        from pvp_room import PublicTable
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            table = PublicTable(root)
            table.update_room({'name':'演示','players':['gemini','gpt'],'first':'GPT','ready':[],
                               'phase':'playing','fixture':True,'controllers':{'Gemini':'SECRET'}})
            seat = SimpleNamespace(me=1,player_name='Gemini',opponent_name='GPT',turn=2,
                                   phase=4,active=1,lp=[8000,7000],field={},
                                   pending={'choices':['SECRET']},observed=['SECRET'],chain=['SECRET'],
                                   label=lambda code: '公开' if code==1 else 'SECRET')
            for side in (0,1):
                for zone in (1,2,4,8,16,32,64,128):
                    seat.field[side,zone,0]={'code':2,'position':8,'atk':12345,'def':12345}
                seat.field[side,4,1]={'code':1,'position':1,'atk':2000,'def':1000}
                seat.field[side,2,2]={'code':2,'position':1}
                seat.field[side,16,1]={'code':1,'position':5}
                seat.field[side,32,1]={'code':2,'position':10}
            table.observe(seat,bytes((41,4,0)))
            path = root/'public.json'
            board = read(path)
            self.assertEqual(board['active'],'Gemini')
            self.assertEqual(board['lp'],{'Gemini':7000,'GPT':8000})
            for player in ('GPT','Gemini'):
                self.assertIn('公开',board['cards'][player]['M1'])
                self.assertEqual(board['cards'][player]['S0'],'盖放')
                self.assertEqual(board['cards'][player]['G1'],'公开')
                self.assertEqual(board['cards'][player]['B1'],'盖放')
            for secret in ('SECRET','12345','H0','H2','D0','E0','pending','choices','recent','controllers'):
                self.assertNotIn(secret,path.read_text(encoding='utf8'))
            table.observe(seat,bytes((70,))+i32(1)+bytes(4)+bytes((1,))+bytes(7))
            self.assertEqual(read(path)['chain'],[{'player':'Gemini','card':'公开'}])
            table.observe(seat,bytes((74,)))
            self.assertEqual(read(path)['chain'],[])
