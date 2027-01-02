import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from unittest.mock import Mock, patch

from session import BASE, check_listener, server_library, write_json


def records(path):
    data = path.read_bytes()
    offset = 0
    while offset < len(data):
        kind, length = struct.unpack_from('<BI', data, offset)
        offset += 5
        if offset + length > len(data):
            raise ValueError('Truncated replay')
        yield kind, data[offset:offset + length]
        offset += length


def fixture_deck(path, opening=()):
    # Normal monsters keep the 40-card test deck independent of installed decks and triggers.
    filler = [4148264, 5053103, 5388481, 5464695, 7359741, 7459013, 11091375, 11321183, 11813953,
              11987744, 12493482, 14531242, 14575467, 14898066, 16587243, 18108166, 23115241, 23771716]
    first = [*opening, 46986414, 89631139][:4]
    last = list(reversed(first))
    middle = [*filler, *filler][:40 - len(first) - len(last)]
    path.write_text('#main\n' + '\n'.join(map(str, first + middle + last)) + '\n#extra\n!side\n', encoding='utf-8')


def deck_args(directory, first, second):
    path = Path(directory)/'fixture.ydk'
    fixture_deck(path)
    return [f'--{first}-deck',str(path),f'--{second}-deck',str(path)]


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def drive(room, seat, *args):
    cmd = [sys.executable, '-X', 'utf8', str(BASE/'drive.py'), str(room), '--seat', seat, '--wait', '0', *args]
    return json.loads(subprocess.check_output(cmd, encoding='utf8'))


def wait_for(path, process, limit=10):
    deadline = time.monotonic() + limit
    while not path.is_file():
        if process.poll() is not None or time.monotonic() > deadline:
            raise AssertionError(f'No {path}, process exit {process.poll()}')
        time.sleep(.025)
    return read(path)


class ListenerTest(unittest.TestCase):
    def test_server_gets_time_to_exit_before_explicit_stop(self):
        from session import shutdown_server
        for still_running in (False,True):
            server,dll = Mock(),Mock()
            server.is_alive.return_value = still_running
            def stop():
                server.join.assert_called_once()
            dll.stop_server.side_effect = stop
            shutdown_server(server,dll)
            self.assertEqual(dll.stop_server.call_count,int(still_running))
            self.assertEqual(server.join.call_count,1+int(still_running))

    def test_loopback_build_always_enforces_check_and_never_falls_back(self):
        with patch.dict(os.environ), tempfile.TemporaryDirectory() as folder:
            plugins = Path(folder)
            os.environ.pop('MDPRO3_LOOPBACK_DLL', None)
            for strict in (True, False):
                self.assertEqual(server_library(plugins, strict), (plugins/'ygoserver.dll', strict))
            library = plugins/'local.dll'
            for invalid in ('', library.name, str(library)):
                os.environ['MDPRO3_LOOPBACK_DLL'] = invalid
                with self.assertRaises(ValueError):
                    server_library(plugins, False)
            library.touch()
            self.assertEqual(server_library(plugins, False), (library, True))

    @unittest.skipUnless(os.name=='nt','Windows IP Helper')
    def test_real_loopback_listener(self):
        with tempfile.TemporaryDirectory() as folder, socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            sock.listen()
            check_listener(sock.getsockname()[1],Path(folder),True)
            info=read(Path(folder)/'network.json')
            self.assertEqual(info['addresses'],['127.0.0.1'])
            self.assertTrue(info['loopback_only'])

    def test_other_owner_and_external_listener(self):
        with tempfile.TemporaryDirectory() as folder, patch('session.tcp_listeners') as listeners:
            output=Path(folder)
            listeners.return_value=[('127.0.0.1',os.getpid()+1)]
            with self.assertRaisesRegex(RuntimeError,'another process'):
                check_listener(1234,output,False)
            for ips in (['0.0.0.0'],['127.0.0.1','::']):
                listeners.return_value=[(ip,os.getpid()) for ip in ips]
                with self.assertRaisesRegex(RuntimeError,'require-loopback'):
                    check_listener(1234,output,True)
                self.assertFalse(read(output/'network.json')['loopback_only'])
                with patch('sys.stderr') as warning:
                    check_listener(1234,output,False)
                    self.assertTrue(warning.write.called)


class NativeRoomTest(unittest.TestCase):
    def test_official_decks_timeout_does_not_answer_or_award_win(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)/'room'
            decks = deck_args(directory,'gpt','gemini')
            with subprocess.Popen([sys.executable,'-X','utf8',str(BASE/'pvp_room.py'),'--out',str(run),
                                   '--players','GPT','Gemini','--first','Gemini','--timeout','5','--warn-after','1',*decks],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
                try:
                    wait_for(run/'room.json',process)
                    drive(run,'gpt','--ready')
                    drive(run,'gemini','--ready')
                    # A fast effect in the defending hand may get priority first.
                    deadline = time.monotonic() + 12
                    while (not list(run.glob('*/warning.json')) and process.poll() is None
                           and time.monotonic() < deadline):
                        time.sleep(.025)
                    pending = next(run.glob('*/warning.json')).parent.name
                    room = read(run/'room.json')
                    network = read(run/'network.json')
                    if 'MDPRO3_LOOPBACK_DLL' in os.environ:
                        self.assertTrue(network['require_loopback'] and network['loopback_only'])
                    self.assertEqual((network['pid'],network['port']),(process.pid,room['port']))
                    self.assertFalse(room['fixture'])
                    self.assertEqual(room['phase'],'playing')
                    for key in ('gpt','gemini'):
                        state = read(run/key/'state.json')
                        cards = state['current']['cards']
                        self.assertEqual(sum(loc.startswith('我H') for loc in cards),5)
                        self.assertFalse(any(loc.startswith('敌H') for loc in cards))
                    view = drive(run,pending)
                    self.assertEqual(view['active'],'我' if pending == 'gemini' else '敌')
                    self.assertEqual(view['warning']['id'],view['id'])
                    bad = {'id':view['id'], 'choice':0, 'reason':'拒绝无效后续步骤', 'then':[{'kind':13,'label':'否'}]}
                    rejected = drive(run,pending,'--answer',json.dumps(bad),'--wait','1')
                    self.assertEqual(rejected['choice_error']['prompt_id'],view['id'])
                    self.assertEqual(drive(run,pending)['id'],view['id'])
                    self.assertNotEqual(process.wait(10),0)
                finally:
                    if process.poll() is None:
                        process.terminate()
            self.assertIn('timed out',read(run/'referee/error.json')['error'])
            self.assertNotIn('timed out',str(read(run/'error.json')))
            self.assertFalse((run/'result.json').exists())
            for key in ('gpt','gemini'):
                state = read(run/key/'state.json')
                self.assertEqual(state['phase'],'stopped')
                self.assertIsNone(state['decision'])
                self.assertEqual(drive(run,key)['phase'],'stopped')
                decisions = (run/'referee'/key/'decisions.jsonl').read_text(encoding='utf8').splitlines()
                self.assertTrue(all(json.loads(line)['source']=='mechanical-unique' for line in decisions))

    def test_ready_timeout_and_stale_confirmation_do_not_deal(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)/'room'
            with subprocess.Popen([sys.executable,'-X','utf8',str(BASE/'pvp_room.py'),'--out',str(run),
                                   '--players','Gemini','GPT','--first','GPT','--ready-timeout','2',
                                   *deck_args(directory,'gemini','gpt')],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
                try:
                    room = wait_for(run/'room.json', process)
                    self.assertEqual(room['phase'], 'waiting')
                    self.assertEqual(room['first'], 'GPT')
                    self.assertEqual(room['timeout_s'], 3600)
                    self.assertEqual(drive(run,'Gemini','--ready')['ready'],'gemini')
                    self.assertEqual(drive(run,'gemini','--ready')['ready'],'gemini')
                    write_json(run/'gpt/ready.json', {'seat':'gpt','room_id':'other-room'})
                    self.assertNotEqual(process.wait(7),0)
                finally:
                    if process.poll() is None:
                        process.terminate()
            self.assertEqual(read(run/'room.json')['phase'],'stopped')
            self.assertIn('gpt', read(run/'referee/error.json')['error'])
            self.assertEqual(drive(run,'gpt')['phase'],'stopped')
            self.assertFalse(list(run.rglob('wire.jsonl')))
            self.assertFalse((run/'result.json').exists())

    def test_killed_room_cannot_accept_a_stale_choice(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)/'room'
            with subprocess.Popen([sys.executable,'-X','utf8',str(BASE/'pvp_room.py'),'--out',str(run),
                                   *deck_args(directory,'gpt','deepseek')],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
                try:
                    wait_for(run/'room.json', process)
                finally:
                    process.terminate()
                    process.wait(5)
            write_json(run/'gpt/state.json',{'phase':'decision','decision':{'id':1}})
            self.assertEqual(drive(run,'gpt')['phase'],'stale')
            self.assertEqual(drive(run,'gpt','--answer','{"id":1,"choice":0,"reason":"stale"}')['phase'],'stale')
            self.assertFalse((run/'gpt/choice.json').exists())

    def test_both_seats_see_local_hands_and_can_chain(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run = root / 'room'
            gpt_deck = root / 'gpt.ydk'
            deepseek_deck = root / 'deepseek.ydk'
            fixture_deck(gpt_deck, [70368879, 78658564])  # Upstart Goblin, Goblin Attack Force
            fixture_deck(deepseek_deck, [14558127, 74677422])  # Ash Blossom, Red-Eyes Black Dragon
            command = (
                'from pathlib import Path; from pvp_room import run_room; '
                'import sys; run_room(*(Path(arg) for arg in sys.argv[1:]), '
                "first='gemini', players=('gemini','deepseek'), fixture=True, timeout=30, warn_after=0.1)"
            )
            env = dict(os.environ, PYTHONUTF8='1')
            with (root / 'native.log').open('w+b') as log:
                process = subprocess.Popen([sys.executable, '-c', command, str(run), str(gpt_deck), str(deepseek_deck)],
                                           cwd=BASE, stdout=log, stderr=subprocess.STDOUT, env=env)
                try:
                    wait_for(run/'room.json', process)
                    self.assertEqual(drive(run,'Gemini','--ready')['ready'],'gemini')
                    self.assertFalse((run/'gemini/wire.jsonl').exists())
                    self.assertEqual(drive(run,'DeepSeek','--ready')['ready'],'deepseek')
                    warning = wait_for(run/'gemini/warning.json', process)
                    self.assertEqual(warning['id'],read(run/'gemini/state.json')['decision']['id'])
                    observed = self.play_fixture(process, run)
                finally:
                    if process.poll() is None:
                        process.terminate()
                    process.wait(5)
                    if evidence := os.environ.get('PVP_FIXTURE_EVIDENCE'):
                        shutil.copytree(run, evidence)
                log.seek(0)
                self.assertEqual(process.returncode, 0, log.read().decode('utf-8', 'replace'))

            self.assertEqual(observed, {'spell', 'ash', 'attack'})
            result = json.loads((run / 'result.json').read_text(encoding='utf-8'))
            self.assertEqual(result['winner'], 'Gemini')
            self.assertEqual(result['first'], 'Gemini')
            self.assertEqual(read(run/'room.json')['phase'],'finished')
            public = read(run/'public.json')
            self.assertEqual((public['phase'],public['winner'],public['turn']),('finished','Gemini',result['turn']))
            self.assertNotIn('decision',public)
            self.assertNotIn('timing',public)
            self.assertEqual(drive(run,'gemini')['finished']['winner'],'Gemini')
            self.assertGreater(result['ready_wait_s'],0)
            self.assertGreater(result['elapsed_s'], 0)
            self.assertGreaterEqual(result['turn'], 3)
            replays = []
            for seat in ('gemini', 'deepseek'):
                timing = result['timing'][seat]
                self.assertGreater(timing['decision_timing']['live']['count'],0)
                for metric in ('decision_wait_ms','model_roundtrip_ms','submit_to_consume_ms'):
                    self.assertEqual(timing['live_timing'][metric]['count'], timing['decision_timing']['live']['count'])
                archive = run/'referee'/seat
                self.assertEqual(run/result['replays'][seat], archive/f'{seat}.yrp3d')
                for name in ('wire.jsonl','decisions.jsonl','server-replay-17.bin',f'{seat}.yrp3d'):
                    self.assertGreater((archive/name).stat().st_size,0)
                    self.assertFalse((run/seat/name).exists())
                replay = list(records(run/result['replays'][seat]))
                self.assertEqual(replay[0][0], 4)
                self.assertEqual(replay[1][0], 235)
                self.assertEqual(replay[1][1][:600].decode('utf-16le').replace('\0', ''), 'GeminiGeminiDeepSeekDeepSeek')
                self.assertTrue(any(kind == 70 and payload[:4] == struct.pack('<I', 14558127) for kind, payload in replay))
                self.assertEqual(replay[-2][0], 5)
                self.assertEqual(replay[-1][0], 231)
                replays.append(replay)
            self.assertNotEqual(replays[0][0][1][0] & 1, replays[1][0][1][0] & 1)
            self.assertEqual(replays[0][-1], replays[1][-1])

    def play_fixture(self, process, run):
        answered = set()
        observed = set()
        deadline = time.monotonic() + 45
        while process.poll() is None and time.monotonic() < deadline:
            if (run / 'result.json').is_file():
                process.wait(10)
                break
            for seat in ('gemini', 'deepseek'):
                path = run / seat / 'state.json'
                try:
                    state = json.loads(path.read_text(encoding='utf-8'))
                except (FileNotFoundError, PermissionError):
                    continue
                decision = state['decision']
                if not decision or (seat, decision['id']) in answered:
                    continue
                current = state['current']
                choices = decision['choices']
                cards = current['cards']
                self.assertFalse(any(key.startswith('敌H') for key in cards), cards)
                search = '不连锁'
                if seat == 'gemini' and 'spell' not in observed and current['turn'] == 1 and decision['kind'] == 11:
                    public = read(run/'public.json')
                    self.assertEqual(public['active'],'Gemini')
                    self.assertNotIn('灰流丽',str(public))
                    self.assertNotIn('成金哥布林',str(public))
                    search = '发动 成金哥布林'
                    self.assertTrue(any(key.startswith('我H') and '成金哥布林' in value for key, value in cards.items()), cards)
                    self.assertNotIn('灰流丽', str(cards))
                    observed.add('spell')
                elif seat == 'deepseek' and decision['kind'] == 16 and any('敌:成金哥布林' in link for link in current['chain']):
                    until = time.monotonic()+2
                    while not read(run/'public.json')['chain'] and time.monotonic()<until:
                        time.sleep(.025)
                    self.assertEqual(read(run/'public.json')['chain'],[{'player':'Gemini','card':'成金哥布林'}])
                    search = '灰流丽'
                    self.assertTrue(any(key.startswith('我H') and '灰流丽' in value for key, value in cards.items()), cards)
                    observed.add('ash')
                elif decision['kind'] == 11 and seat == 'gemini' and current['turn'] == 1 and not any(key.startswith('我M') for key in cards):
                    search = '通召 哥布林突击部队'
                elif decision['kind'] == 11:
                    search = '战斗阶段' if seat == 'gemini' and current['turn'] >= 3 else '结束回合'
                elif decision['kind'] == 10:
                    search = '攻击 哥布林突击部队'
                    observed.add('attack')
                elif decision['kind'] in (18, 24):
                    search = '我'
                elif decision['kind'] in (12, 13):
                    search = '否'
                index = next((i for i, label in enumerate(choices) if search in label), None)
                self.assertIsNotNone(index, (seat, current, decision, search))
                view = drive(run,seat)
                self.assertEqual(view['id'],decision['id'])
                self.assertEqual(view['cards'],cards)
                payload = {'id': decision['id'], 'choice': index, 'reason': '原生联调测试'}
                drive(run,seat,'--answer',json.dumps(payload))
                answered.add((seat, decision['id']))
            time.sleep(.025)
        return observed


if __name__ == '__main__':
    unittest.main()
