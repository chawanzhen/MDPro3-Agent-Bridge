import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from drive import next_window, terminal
from session import BASE, Session, i32, write_json
from test_pvp_room import deck_args, read, wait_for


class PublicRoomTest(unittest.TestCase):
    @unittest.skipUnless(os.name=='nt','Windows file sharing')
    def test_reader_holding_previous_state_does_not_drop_battle_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root/'state.json'
            write_json(path,{'phase':'running','decision':None})
            seat = Session.__new__(Session)
            seat.output, seat.player_name, seat.publish_live_status = root, 'DeepSeek', False
            seat.lock, seat.origin, seat.wire = threading.Lock(), time.perf_counter(), io.StringIO()
            seat.winner = seat.previous_digest = seat.plan_stopped = None
            seat.public_state = lambda: {}
            seat.pending = {'id':108,'kind':10,'choices':['攻击','结束战斗']}
            with path.open('rb') as reader:
                release = threading.Timer(.8,reader.close)
                release.start()
                try:
                    seat.status('decision')
                finally:
                    release.join()
            view = next_window(root,None,107,False,0,None)
            self.assertEqual((view['id'],view['choices']),(108,['[0] 攻击','[1] 结束战斗']))
            recovery = json.loads(seat.wire.getvalue())
            self.assertEqual(recovery['prompt_id'],108)
            self.assertGreater(recovery['attempts'],1)
            self.assertGreater(recovery['elapsed_ms'],0)
            self.assertFalse((root/'choice.json').exists())
            self.assertFalse((root/'state.tmp').exists())

    @unittest.skipUnless(os.name=='nt','Windows file sharing')
    def test_locked_seat_does_not_mask_room_stop_or_leave_peer_waiting(self):
        from pvp_room import run_room
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as handles:
            root = Path(tmp)/'room'
            deck = '1\n'*40
            cards = {1:dict(type=1,name='test',alias=0)}
            path = root/'gpt/state.json'

            def locked(*args):
                handles.enter_context(path.open('rb'))
                write_json(path,{'phase':'decision','decision':{'id':108}})

            with patch('pvp_room.duel_cards',return_value=cards), patch('pvp_room.wait_for_players',locked):
                with self.assertRaises(PermissionError) as failure:
                    run_room(root,deck,deck,lobby_id='test')
            self.assertEqual(read(root/'referee/error.json')['error'],str(failure.exception))
            self.assertNotIn('state.json',str(read(root/'error.json')))
            room = read(root/'room.json')
            self.assertEqual(room['phase'],'stopped')
            self.assertEqual(read(root/'public.json')['phase'],'stopped')
            self.assertEqual(read(root/'deepseek/state.json')['phase'],'stopped')
            self.assertEqual(read(path)['phase'],'waiting')
            for seat in ('gpt','deepseek'):
                self.assertEqual(terminal(root/seat,room)['phase'],'stopped')
            self.assertFalse((root/'result.json').exists())

    def test_hidden_slots_and_control_changes_for_both_first_players(self):
        for me in (0,1):
            seat = Session.__new__(Session)
            seat.me = seat.active = me
            seat.phase, seat.turn, seat.lp = 4, 1, [8000,8000]
            seat.chain, seat.targets, seat.observed, seat.pending_tosses = [], [], [], []
            seat.names = {1:'公开',2:'SECRET',3:'本席'}
            enemy = 1-me
            seat.field = {(enemy,zone,0):{'code':2,'position':8,'atk':12345,'def':12345}
                          for zone in (1,2,4,8,32,64)}
            seat.field[me,1,4] = dict(code=2,position=1)
            seat.field[me,2,0] = dict(code=3)
            seat.field[enemy,16,0] = dict(code=1,position=5)
            view = seat.public_state()
            self.assertEqual(view['cards']['我H0'],'本席')
            self.assertEqual(view['cards']['敌G0'],'公开')
            for private in ('SECRET','12345','敌H','敌D','敌E','我D'):
                self.assertNotIn(private,str(view))
            for zone in (1,2,4,8,32,64):
                self.assertTrue(seat.card_label(0,(enemy,zone,0)).startswith('未知@'))
            self.assertEqual(seat.card_label(0,(me,2,0)),'本席@我H0')
            self.assertEqual(seat.card_label(1,(enemy,2,0)),'公开@敌H0')
            self.assertEqual(seat.event_location((enemy,2,3)),'敌H')
            self.assertEqual(seat.event_location((me,2,3)),'我H3')
            self.assertEqual(seat.event_location((me,1,23)),'我D')
            seat.move(i32(2)+bytes((enemy,1,23,0,enemy,8,2,8)))
            self.assertNotIn('D23',str(seat.public_state()))
            self.assertNotIn('SECRET',str(seat.public_state()))
            seat.move(i32(3)+bytes((me,2,0,0,me,4,2,8)))
            self.assertIn('本席',seat.public_state()['cards']['我M2'])
            seat.move(i32(3)+bytes((me,4,2,8,enemy,4,2,8)))
            self.assertNotIn('本席',seat.public_state()['cards']['敌M2'])
            self.assertEqual(seat.card_label(0,(enemy,4,2)),'未知@敌M2')
            seat.field[enemy,4,2]['position'] = 1
            self.assertEqual(seat.card_label(0,(enemy,4,2)),'本席@敌M2')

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
                if module=='pvp_room':
                    codes = {int(v) for v in (Path(tmp)/'fixture.ydk').read_text().splitlines() if v.isdecimal()}
                    setup += f'import pvp_room; pvp_room.duel_cards=lambda *a:dict.fromkeys({codes!r},dict(type=1,name="test",alias=0)); '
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
                    env = dict(os.environ,MDPRO3_SEAT_DIR=str(root/'gemini'))
                    for args in (('--join',name,'--seat','DeepSeek'),(str(root/'deepseek'),),
                                 ('--room',name,'--seat','DeepSeek','--answer','{}')):
                        denied = subprocess.run(cmd('drive',*args,'--wait','0'),cwd=BASE,env=env,capture_output=True,timeout=4)
                        self.assertNotEqual(denied.returncode,0)
                        self.assertIn(b'MDPRO3_SEAT_DIR',denied.stderr)
                    joined = subprocess.check_output(cmd('drive','--join',name,'--seat','Gemini','--wait','0'),
                                                     cwd=BASE,env=env,encoding='utf8')
                    self.assertEqual(json.loads(joined)['ready'],'gemini')
                    # Joining writes the seat file first. The host publishes the room asynchronously.
                    deadline = time.monotonic()+3
                    while not read(root/'room.json')['ready'] and time.monotonic()<deadline:
                        time.sleep(.025)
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
