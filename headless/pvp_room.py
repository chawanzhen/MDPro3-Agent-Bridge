"""Run one native MDPro3 duel with two independent file-controlled seats."""
import argparse
import base64
import ctypes
import json
import os
import queue
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
from contextlib import suppress
from pathlib import Path

from drive import named_room, read_json
from compatibility import load_native
from ydk import deck_packet, duel_cards
from session import STATE_PUBLISH_TIMEOUT, check_listener, face_up, server_library, shutdown_server
from session import GAME, RUNTIME, PHASE, POSITIONS, ZONES, Session, card_names, fixed_name, i32, independent_port, recv_packet, u32, write_json, write_replay


DEFAULT_PLAYERS = ('gpt', 'deepseek')
NAMES = {'gpt':'GPT', 'deepseek':'DeepSeek', 'gemini':'Gemini'}
DECKS = {key:GAME/'Deck'/f'{key}.ydk' for key in NAMES}





def prepare_runtime(runtime):
    runtime.mkdir()
    (runtime / 'replay').mkdir()
    for path in RUNTIME.iterdir():
        if path.is_file():
            shutil.copy2(path, runtime / path.name)

    # Native rule assets are inputs shared with the solo runner. Each room gets its own replay directory.
    def literal(path):
        return "'" + str(path).replace("'", "''") + "'"

    commands = [
        f'New-Item -ItemType Junction -Path {literal(runtime / name)} -Target {literal(RUNTIME / name)} -ErrorAction Stop | Out-Null'
        for name in ('Data', 'Expansions', 'script', 'specials')
    ]
    script = "$ProgressPreference = 'SilentlyContinue'\n" + '\n'.join(commands)
    encoded = base64.b64encode(script.encode('utf-16le')).decode('ascii')
    subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                   creationflags=subprocess.CREATE_NO_WINDOW, check=True, stdout=subprocess.DEVNULL)


class PublicTable:
    """Publish a separate, allowlisted view. Never copy a player's state or recent messages."""
    def __init__(self, output):
        self.output = output
        self.view = {}

    def publish(self, **changes):
        view = {**self.view, **changes}
        if view != self.view:
            try:
                write_json(self.output/'public.json',view)
            except OSError as error:
                # A viewer locking this optional file must not disconnect either seat.
                print(f'Cannot update spectator view: {error}',flush=True)
            self.view = view

    def update_room(self, room, result=None):
        info = {key:room[key] for key in ('name','players','first','ready','phase','fixture')}
        if 'lobby_id' in room:
            info['lobby_id'] = room['lobby_id']
            info['stop_code'] = room.get('stop_code')
        if result:
            info.update({key:result[key] for key in ('winner','turn','elapsed_s')})
        self.publish(**info)
        write_json(self.output/'room.json',room)

    def observe(self, seat, msg):
        kind = msg[0]
        if seat.me is None or kind not in (4,6,7,40,41,50,53,70,74,91,92,94,100):
            return
        names = (seat.player_name,seat.opponent_name) if seat.me==0 else (seat.opponent_name,seat.player_name)
        cards = {name:{} for name in names}
        for (side,zone,slot),card in seat.field.items():
            if side not in (0,1) or zone not in (4,8,16,32):
                continue
            position = card.get('position')
            label = '盖放'
            # MSG_MOVE also uses POS_FACEUP (5) for spells and graveyard cards.
            if face_up(zone,position):
                label = seat.label(card.get('code',0))
                if zone==4 and position in POSITIONS:
                    label += ' '+POSITIONS[position]
                    if 'atk' in card and 'def' in card:
                        label += f" {card['atk']}/{card['def']}"
            cards[names[side]][ZONES[zone]+str(slot)] = label
        chain = self.view.get('chain',[])
        if kind == 70:
            # MSG_CHAINING is broadcast to both players. No source hand slot or hidden prompt.
            chain = [*chain,{'player':names[msg[9]],'card':seat.label(u32(msg,1))}]
        elif kind == 74:
            chain = []
        self.publish(turn=seat.turn,active=names[seat.active] if seat.turn else None,
                     duel_phase=PHASE.get(seat.phase),lp=dict(zip(names,seat.lp)),cards=cards,chain=chain)


class Seat(Session):
    def __init__(self, output, port, index, deck, first, stop, host_ready, players, warn_after, table, names):
        archive = output.parent/'referee'/output.name
        archive.mkdir()
        super().__init__(output, port, False, prepared=True, names=names, archive=archive)
        self.index = index
        self.player_name = NAMES[players[index]]
        self.opponent_name = self.opponent_winner = NAMES[players[1 - index]]
        self.warn_after = warn_after
        self.table = table if index==0 else None
        self.live_source = f'{self.player_name} file controller'
        self.publish_live_status = False
        self.replay_path = archive / f'{output.name}.yrp3d'
        self.deck = deck
        self.first = first
        self.stop = stop
        self.host_ready = host_ready

    def trace(self, side, direction, packet):
        self.log(self.wire, seat=self.player_name, direction=direction, packet=packet.hex())

    def game(self, msg):
        super().game(msg)
        if self.table:
            self.table.observe(self,msg)
        if msg[0] == 90 and msg[1] == self.me:
            self.status('running')

    def wait_for_choice(self):
        warned = False
        while self.pending and not self.stop.is_set():
            if self.consume_choice():
                continue
            elapsed = time.perf_counter() - self.pending['opened']
            if not warned and elapsed >= self.warn_after:
                warned = True
                warning = {'player':self.player_name, 'id':self.pending['id'], 'waiting_s':round(elapsed,2)}
                write_json(self.output/'warning.json', warning)
                print('Waiting for decision:', json.dumps(warning), flush=True)
            self.stop.wait(self.choice_poll_delay())

    def run(self):
        self.status('lobby')
        if self.index:
            while not self.stop.is_set() and not self.host_ready.wait(.05):
                pass
        connect_deadline = time.monotonic() + 10
        while not self.stop.is_set():
            try:
                self.sock = socket.create_connection(('127.0.0.1', self.port), .25)
                break
            except OSError:
                if time.monotonic() >= connect_deadline:
                    raise RuntimeError(f'Native server did not listen on port {self.port}')
                self.stop.wait(.05)
        else:
            return

        with self.sock:
            self.sock.settimeout(None)
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.send(0x17, i32(0) + '127.0.0.1\0'.encode('utf-16le'))
            self.send(0x10, fixed_name(self.player_name, 20))
            self.send(0x12, struct.pack('<H', 0x1362) + b'\xcc\xcc\0\0\0\0' + fixed_name('', 20))
            self.play()

    def play(self):
        ready = set()
        started = False
        while not self.stop.is_set():
            packet = recv_packet(self.sock)
            if not packet:
                continue
            self.trace(self.player_name, 'from-server', packet)
            kind, data = packet[0], packet[1:]
            if kind == 1:
                self.game(data)
                self.wait_for_choice()
            elif kind == 2:
                raise RuntimeError(f'{self.player_name} room/deck rejected: {packet.hex()}')
            elif kind == 3:
                # Reproducible pre-match only. In-duel decisions use the seat's own controller.
                self.send(3, bytes([2 if self.index == self.first else 1]))
            elif kind == 4:
                self.send(4, bytes([int(self.index == self.first)]))
            elif kind == 0x12:
                self.send(2, self.deck)
            elif kind == 0x13:
                if (data[0] & 0x0f) != self.index or bool(data[0] & 0x10) != (self.index == 0):
                    raise RuntimeError(f'Unexpected native seat for {self.player_name}: {data.hex()}')
                self.send(0x22)
            elif kind == 0x21 and self.index == 0:
                position, state = data[0] >> 4, data[0] & 0x0f
                if state == 9:
                    ready.add(position)
                elif state == 10:
                    ready.discard(position)
                if 0 in ready:
                    self.host_ready.set()
                if ready == {0, 1} and not started:
                    started = True
                    self.send(0x25)
            elif kind == 0x18 and (self.me is None or data[0] == self.me):
                self.send(0x15)
            elif kind in (0x17, 0x30):
                (self.archive / f'server-replay-{kind:02x}.bin').write_bytes(data)
                if kind == 0x17:
                    write_replay(self.replay_path, self.replay + [bytes([231]) + data])
                    self.replay_ready = True
            elif kind == 0x16:
                if not self.winner or not self.replay_ready:
                    raise RuntimeError(f'{self.player_name} duel ended without result and native replay')
                self.status('finished')
                return


def wait_for_players(output, room, players, table):
    start = time.monotonic()
    while True:
        if 'lobby_id' in room and (output/('cancel-'+room['lobby_id'])).is_file():
            raise InterruptedError('主持人已取消等候，本局未发牌')
        ready = [key for key in players if read_json(output/key/'ready.json') ==
                 {'seat':key, 'room_id':room['room_id']}]
        if ready != room['ready']:
            room['ready'] = ready
            table.update_room(room)
        elapsed = time.monotonic() - start
        if len(ready) == 2:
            room['ready_wait_s'] = round(elapsed,3)
            return
        if elapsed >= room['ready_timeout_s']:
            missing = ', '.join(key for key in players if key not in ready)
            raise TimeoutError(f'Controller readiness timed out waiting for {missing}')
        time.sleep(.05)


def run_room(output, deck_a, deck_b, *, players=DEFAULT_PLAYERS, port=0, first=None,
             timeout=3600, ready_timeout=600, warn_after=90, fixture=False, require_loopback=False, lobby_id=None):
    if len(players) != 2 or len(set(players)) != 2 or not all(key in NAMES for key in players):
        raise ValueError('Choose two different players')
    first = first or players[0]
    if first not in players or min(timeout,ready_timeout,warn_after) <= 0:
        raise ValueError('First player must be seated and all time limits must be positive')
    output = output.resolve()
    cards = duel_cards(GAME,RUNTIME)
    decks = []
    for seat,path in zip(players,(deck_a,deck_b)):
        try:
            decks.append(deck_packet(path,cards,inline=lobby_id is not None,runtime=RUNTIME))
        except ValueError as exc:
            raise ValueError(f'{NAMES[seat]} 牌表检查失败，{exc}') from exc
    output.mkdir(parents=True, exist_ok=False)
    (output/'referee').mkdir()
    for key in players:
        (output/key).mkdir()
    # On Windows this marker is deleted by the OS even on forced process exit.
    with tempfile.NamedTemporaryFile(dir=output, prefix='room-', suffix='.active') as marker:
        table = PublicTable(output)
        room = {'name':output.name,'room_id':Path(marker.name).name, 'pid':os.getpid(), 'phase':'waiting',
                'players':players, 'first':NAMES[first], 'fixture':fixture, 'ready':[],
                'timeout_s':timeout, 'ready_timeout_s':ready_timeout, 'warn_after_s':warn_after,
                'controllers':{key:str(output/key/'state.json') for key in players}}
        if lobby_id:
            room['lobby_id'] = lobby_id
        try:
            for key in players:
                write_json(output/key/'state.json', {'phase':'waiting', 'player':NAMES[key],
                                                     'decision':None, 'current':{}, 'result':None})
            table.update_room(room)
            print(f'Waiting for {players[0]} and {players[1]}: {output}', flush=True)
            wait_for_players(output, room, players, table)
            room.update(port=independent_port(port), phase='starting')
            table.update_room(room)
            result = play_room(output, decks, room, players.index(first), table, require_loopback)
        except (Exception, KeyboardInterrupt) as error:
            if lobby_id:
                if isinstance(error,InterruptedError):
                    room['stop_code'] = 'cancelled'
                elif isinstance(error,TimeoutError):
                    room['stop_code'] = 'ready_timeout' if room['phase']=='waiting' else 'timeout'
                elif 'room/deck rejected' in str(error):
                    room['stop_code'] = 'rejected'
            room['phase'] = 'stopped'
            write_json(output/'referee'/'error.json', {'port':room.get('port'), 'error':str(error) or 'Interrupted'})
            write_json(output/'error.json', {'error':'房间已中止，请主持人检查裁判日志'})
            for key in players:
                state = read_json(output/key/'state.json', {})
                # drive.py checks the room error first, even if one seat file remains locked.
                with suppress(PermissionError):
                    write_json(output/key/'state.json', {**state, 'phase':'stopped', 'decision':None})
            table.update_room(room)
            raise
        write_json(output/'result.json', result)
        room['phase'] = 'finished'
        table.update_room(room,result)
        print(json.dumps(result, ensure_ascii=False), flush=True)
        return result


def play_room(output, decks, room, first_index, table, require_loopback=False):
    players, port = room['players'], room['port']
    timeout, fixture = room['timeout_s'], room['fixture']
    stop = threading.Event()
    host_ready = threading.Event()
    completed = queue.Queue()
    seats = [None, None]

    def play_seat(index):
        seat = None
        try:
            seat = Seat(output / players[index], port, index, decks[index], first_index, stop, host_ready,
                        players, room['warn_after_s'],table,names)
            seats[index] = seat
            seat.run()
            completed.put((index, seat.winner, None))
        except Exception as error:
            completed.put((index, None, error))
        finally:
            if seat:
                try:
                    if not seat.winner or not seat.replay_ready:
                        seat.pending = None
                        with suppress(PermissionError):
                            seat.status('stopped')
                finally:
                    seat.cards.close()
                    seat.wire.close()
                    seat.decisions.close()

    plugins = GAME / 'MDPro3_Data/Plugins/x86_64'
    origin = Path.cwd()
    staging_started = time.monotonic()
    names = card_names()
    with tempfile.TemporaryDirectory(prefix='gameking-pvp-') as temp, os.add_dll_directory(str(plugins)):
        runtime = Path(temp) / 'runtime'
        prepare_runtime(runtime)
        library, require_loopback = server_library(plugins, require_loopback)
        dll = load_native(library,'server')
        dll.start_server.argtypes = [ctypes.c_char_p]
        dll.start_server.restype = ctypes.c_int
        dll.stop_server.argtypes = []
        dll.stop_server.restype = None
        no_shuffle, lp = ('T', 100) if fixture else ('F', 8000)
        args = f'{port} -1 5 0 F F {no_shuffle} {lp} 5 1 0 0'.encode()
        server = threading.Thread(target=dll.start_server, args=(args,), daemon=True)
        threads = [threading.Thread(target=play_seat, args=(index,), daemon=True) for index in range(2)]
        os.chdir(runtime)
        server.start()
        try:
            check_listener(port,output,require_loopback)
            room.update(phase='playing', runtime_setup_s=round(time.monotonic() - staging_started, 3))
            table.update_room(room)
            for thread in threads:
                thread.start()
            print(f'MDPro3 PvP {port}: {output}', flush=True)
            results = {}
            deadline = time.monotonic() + timeout
            for _ in threads:
                try:
                    index, result, error = completed.get(timeout=max(0, deadline - time.monotonic()))
                except queue.Empty:
                    raise TimeoutError(f'Room timed out after {timeout}s waiting for control or engine') from None
                if error is not None:
                    raise RuntimeError(f'{NAMES[players[index]]}: {error}') from error
                results[index] = result
            if results[0]['winner'] != results[1]['winner'] or results[0]['reason'] != results[1]['reason']:
                raise RuntimeError('The two seat results disagree')
            result = {key: results[first_index][key] for key in ('winner', 'reason', 'elapsed_s', 'turn')}
            result.update(first=room['first'], port=port, fixture=fixture, ready_wait_s=room['ready_wait_s'],
                          runtime_setup_s=room['runtime_setup_s'],
                          timing={key:{metric:results[i][metric] for metric in ('decision_timing','live_timing')}
                                  for i,key in enumerate(players)},
                          replays={key: f'referee/{key}/{key}.yrp3d' for key in players})
            return result
        finally:
            stop.set()
            for seat in seats:
                if seat and hasattr(seat, 'sock'):
                    try:
                        seat.sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
            for thread in threads:
                if thread.ident is not None:
                    thread.join(STATE_PUBLISH_TIMEOUT + 1)
            shutdown_server(server,dll)
            os.chdir(origin)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    location = parser.add_mutually_exclusive_group(required=True)
    location.add_argument('--out', type=Path)
    location.add_argument('--create', type=named_room, help='Create a new named room for drive.py --join')
    parser.add_argument('--port', type=int, default=0, help='Use a free port when omitted')
    parser.add_argument('--require-loopback', action='store_true', help='Stop before sending decks if the server listens beyond loopback')
    parser.add_argument('--players', nargs=2, type=str.lower, choices=NAMES, default=DEFAULT_PLAYERS)
    parser.add_argument('--first', type=str.lower, choices=NAMES, help='Default: the first listed player')
    parser.add_argument('--timeout', type=int, default=3600, help='Duel limit in seconds, excluding readiness')
    parser.add_argument('--ready-timeout', type=int, default=600, help='Seconds to wait for both controllers')
    parser.add_argument('--warn-after', type=int, default=90, help='Warn once per pending choice, never answer it')
    for key in DECKS:
        parser.add_argument(f'--{key}-deck', type=Path)
    args = parser.parse_args()
    if len(set(args.players)) != 2 or (args.first and args.first not in args.players):
        parser.error('Choose two different players and a seated first player')
    if min(args.timeout,args.ready_timeout,args.warn_after) <= 0:
        parser.error('All time limits must be positive')
    overrides = {key:getattr(args,key+'_deck') for key in DECKS}
    if any(path and key not in args.players for key,path in overrides.items()):
        parser.error('Deck specified for an unseated player')
    decks = [overrides[key] or DECKS[key] for key in args.players]
    for key, path in zip(args.players,decks):
        if not path.is_file():
            parser.error(f'找不到 {path}，请用 --{key}-deck 指定本席 YDK')
    if args.create and args.create.exists():
        parser.error('该房间名已使用。加入已有房间或为新局选择新名称')
    try:
        run_room(args.out or args.create, *decks, players=args.players, port=args.port, first=args.first, timeout=args.timeout,
                 ready_timeout=args.ready_timeout, warn_after=args.warn_after, require_loopback=args.require_loopback)
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
