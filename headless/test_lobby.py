import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import drive
import lobby
from lobby import network
from pvp_room import wait_for_players
from studio import Studio


class LobbyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.enterContext(patch.object(drive,'ROOMS',self.base/'rooms'))
        self.app = Studio(None,self.base/'scenes',self.base,{1:dict(name='test',type=1,alias=0)})
        self.host = self.app.lobby
        self.args = dict(name='春季 练习',players=['gemini','deepseek'],decks=['1\n'*40]*2,first='deepseek',firewall=False)
        self.net = self.enterContext(patch('lobby.network',return_value=('local',self.base/'server.dll')))
        self.current = self.enterContext(patch('lobby.ydk.duel_cards',return_value=self.app.cards))
        self.enterContext(patch('lobby.POWERSHELL',Path(__file__)))
        self.launch = self.enterContext(patch('lobby.subprocess.Popen'))
        self.launch.return_value.poll.return_value = None
        self.launch.return_value.stdin = io.BytesIO()

    def test_missing_effect_in_second_deck_stops_before_launch(self):
        self.current.return_value = {**self.app.cards,14558127:dict(name='灰流丽',type=33,alias=0,missing_script='c14558127.lua')}
        self.args['decks'][1] = '14558127\n'*40
        with self.assertRaisesRegex(ValueError,'DeepSeek.*灰流丽.*14558127'):
            self.app.call('create-room',self.args)
        self.launch.assert_not_called()

    def test_bad_input_never_opens_a_room(self):
        for change in [dict(name='../wrong'),dict(name='-arg'),dict(name='x;cmd'),dict(players=['gpt','gpt'],first='gpt'),
                       dict(first='gpt'),dict(decks=['1','1']),dict(decks=['999\n'*40]*2),dict(fixture=True),
                       dict(deck_names=['甲.ydk']),dict(deck_names=['甲.ydk',None]),
                       dict(port=2345),dict(ready=True),dict(timeout=1),dict(players=['unknown','deepseek'])]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.app.call('create-room',{**self.args,**change})
        self.net.return_value = ('stock',self.base/'server.dll')
        for flag in (False,1,'true'):
            with self.assertRaisesRegex(ValueError,'入站'):
                self.app.call('create-room',dict(self.args,firewall=flag))
        self.launch.assert_not_called()
        self.assertFalse(drive.ROOMS.exists())

    def test_short_invites_use_only_the_assigned_deck_and_order(self):
        args = dict(self.args,deck_names=['三幻魔.ydk','白银城·破械.YDK'])
        name = self.app.call('create-room',args)['name']
        folder = drive.ROOMS/name
        folder.mkdir(parents=True)
        drive.write_atomic(folder/'public.json',dict(lobby_id=self.host.identity,phase='waiting',
                           players=args['players'],ready=[],first='DeepSeek'))
        for seat,deck,order,other in [('gemini','三幻魔','后攻','白银城'),('deepseek','白银城·破械','先攻','三幻魔')]:
            text = self.app.call('invite',dict(name=name,seat=seat))['text']
            self.assertIn(f"--join '春季 练习' --seat {seat}",text)
            self.assertIn(f'「{deck}」{order}',text)
            self.assertIn('加油',text)
            self.assertNotIn(other,text)
            self.assertNotIn('.ydk',text.lower())
            self.assertNotIn('AGENTS.md',text)
            self.assertNotIn('auth',text)
            self.assertLessEqual(len(text.splitlines()),6)
        self.assertNotIn('三幻魔',str(self.app.call('lobby',{})))

    def test_invite_never_prepares_and_cancel_only_while_waiting(self):
        with patch.dict(lobby.os.environ,MDPRO3_SEAT_DIR='old',MDPRO3_MEMORY_KEY='PRIVATE'):
            name = self.app.call('create-room',self.args)['name']
        for key in ('MDPRO3_MEMORY_KEY','MDPRO3_SEAT_DIR'):
            self.assertNotIn(key,self.launch.call_args.kwargs['env'])
        self.assertNotIn('1\n',str(self.launch.call_args.args))
        with self.assertRaises(ValueError):
            self.app.call('create-room',self.args)
        self.launch.assert_called_once()
        folder = drive.ROOMS/name
        folder.mkdir(parents=True)
        (folder/'room-test.active').touch()
        view = dict(lobby_id=self.host.identity,phase='waiting',players=self.args['players'],ready=['deepseek'],
                    first='DeepSeek',cards={'DeepSeek':{'H0':'PRIVATE','M1':'公开'}},decision='PRIVATE',
                    chain=[dict(player='DeepSeek',card='公开',hidden='PRIVATE')])
        drive.write_atomic(folder/'public.json',view)
        self.assertNotIn('PRIVATE',str(self.app.call('lobby',{})))
        args = dict(name=name,seat='gemini')
        invitation = self.app.call('invite',args)['text']
        self.assertIn("--join '春季 练习' --seat gemini",invitation)
        self.assertNotIn('deepseek',invitation.lower())
        self.assertNotIn('PRIVATE',invitation)
        for action,data in [('invite',dict(name=name,seat='deepseek')),('invite',dict(name=name,seat='gpt')),
                            ('cancel-room',dict(name='other'))]:
            with self.assertRaises(ValueError):
                self.app.call(action,data)
        with self.assertRaises(ValueError):
            self.host.close()
        self.app.call('cancel-room',dict(name=name))
        with self.assertRaises(InterruptedError):
            wait_for_players(folder,view,self.args['players'],Mock())
        view.update(phase='playing')
        drive.write_atomic(folder/'public.json',view,replace=True)
        with self.assertRaises(ValueError):
            self.app.call('room-replays',dict(name=name))
        with self.assertRaises(ValueError):
            self.app.call('cancel-room',dict(name=name))
        self.assertFalse(list(folder.rglob('ready.json'))+list(folder.rglob('choice.json')))
        self.assertFalse((folder/'result.json').exists())
        self.launch.return_value.poll.return_value = 0
        (folder/'room-test.active').unlink()
        drive.write_atomic(folder/'public.json',dict(view,phase='finished',winner='Gemini'),replace=True)
        self.assertEqual(self.app.call('lobby',{})['rooms'][0]['winner'],'Gemini')
        (folder/'referee').mkdir()
        with patch('lobby.os.startfile',create=True) as opened:
            self.app.call('room-replays',dict(name=name))
            opened.assert_called_once_with(folder/'referee')
        with self.assertRaisesRegex(ValueError,'房名已使用'):
            self.app.call('create-room',self.args)
        self.host.close()

    def test_network_override_failure_does_not_fall_back(self):
        with patch.dict(lobby.os.environ,MDPRO3_LOOPBACK_DLL=str(self.base/'missing.dll')):
            with self.assertRaises(ValueError):
                network(self.base)
