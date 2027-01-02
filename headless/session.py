"""Act on explicit choices in one local MDPro3 duel, and preserve the wire replay."""
import argparse
import ctypes
import json
import os
import random
import socket
import sqlite3
import statistics
import struct
import subprocess
import sys
import threading
import time
from contextlib import closing
from collections import Counter
from pathlib import Path
from types import MappingProxyType

from compact_requests import view_base, view_digest
from compatibility import load_native
from local_paths import paths
from conditional_decisions import event_blocker
from file_plans import ActionFollow, FilePlan, MaterialFollow, authorization_hints
from priority_windows import FieldUpdates, FilePriorityPasses, attack_reference, known_chain_choices, pass_templates
from special_prompts import PHASE, SummonTrigger, checked_indices, encode_order, read_order, read_sum


BASE = Path(__file__).resolve().parent
GAME, RUNTIME = paths(BASE)
SECOND_GAME = Path(os.getenv('MDPRO3_SECOND_GAME_DIR') or GAME.parent / 'MDPro3-DeepSeek').resolve()
BOT = BASE / 'bin/Release/net9.0/WindBot.dll'
MAIN_DECK = GAME / 'Deck/gpt.ydk'
OPPONENTS = {'Exosister': '救祓少女', 'Albaz': '烙印'}
PROMPTS = {10:'战斗', 11:'主要', 12:'发动效果', 13:'是非', 14:'选项', 15:'选卡', 16:'连锁',
           18:'位置', 19:'攻守', 20:'解放', 21:'连锁排序', 22:'计数物', 23:'合计', 24:'位置',
           25:'排序', 26:'选择素材', 141:'宣言属性', 142:'宣言卡名', 143:'宣言数字', 144:'宣言卡名'}
ZONES = {1:'D',2:'H',4:'M',8:'S',16:'G',32:'B',64:'E',128:'X'}
POSITIONS = {1:'攻',2:'里攻',4:'守',8:'里守'}
STATE_PUBLISH_TIMEOUT = 2.0


def u32(data, offset=0):
    return struct.unpack_from('<I', data, offset)[0]


def i32(number):
    return struct.pack('<I', number & 0xffffffff)


def fixed_name(name, chars):
    return name.encode('utf-16le')[:2*(chars-1)].ljust(2*chars, b'\0')


def recv_exact(sock, n):
    answer = bytearray()
    while len(answer) < n:
        data = sock.recv(n - len(answer))
        if not data:
            raise EOFError('socket closed')
        answer.extend(data)
    return bytes(answer)


def recv_packet(sock):
    return recv_exact(sock, struct.unpack('<H', recv_exact(sock, 2))[0])


def frame(packet):
    return struct.pack('<H', len(packet)) + packet


def independent_port(port):
    with socket.socket() as check:
        check.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        check.bind(('0.0.0.0', port))
        return check.getsockname()[1]


def server_library(plugins, require_loopback):
    override = os.environ.get('MDPRO3_LOOPBACK_DLL')
    if override is None:
        return plugins / 'ygoserver.dll', require_loopback
    path = Path(override)
    if not path.is_absolute() or not path.is_file():
        raise ValueError('MDPRO3_LOOPBACK_DLL must point to an existing absolute DLL path')
    return path, True


def shutdown_server(server, dll):
    server.join(1)
    if server.is_alive():
        dll.stop_server()
        server.join(3)


def tcp_listeners(port):
    """Windows IP Helper TCP_TABLE_OWNER_PID_LISTENER, IPv4 and IPv6."""
    query = ctypes.WinDLL('iphlpapi').GetExtendedTcpTable
    for family, row in ((socket.AF_INET, struct.Struct('<4x4sI8xI')),
                        (socket.AF_INET6, struct.Struct('<16s4xI28xI'))):
        size = ctypes.c_ulong(0)
        buf = None
        while True:
            status = query(buf, ctypes.byref(size), False, family, 3, 0)
            if status != 122:  # ERROR_INSUFFICIENT_BUFFER, also possible if table grew
                break
            buf = ctypes.create_string_buffer(size.value)
        if status:
            raise ctypes.WinError(status)
        for i in range(struct.unpack_from('<I',buf)[0]):
            address, raw_port, pid = row.unpack_from(buf,4+i*row.size)
            if socket.ntohs(raw_port & 0xffff)==port:
                yield socket.inet_ntop(family,address), pid


def check_listener(port, output, require_loopback):
    # The port probe is released before the DLL starts. Check ownership before sending data.
    deadline = time.monotonic()+5
    while True:
        listeners = list(tcp_listeners(port))
        if any(pid!=os.getpid() and ip in ('127.0.0.1','0.0.0.0') for ip,pid in listeners):
            raise RuntimeError(f'Port {port} belongs to another process. Connection cancelled.')
        addresses = sorted(ip for ip,pid in listeners if pid==os.getpid())
        if '127.0.0.1' in addresses or '0.0.0.0' in addresses:
            break
        if time.monotonic()>=deadline:
            raise RuntimeError(f'Cannot verify native listener on port {port}')
        time.sleep(.05)
    local = all(ip in ('127.0.0.1','::1') for ip in addresses)
    write_json(output/'network.json',dict(pid=os.getpid(),port=port,addresses=addresses,
                                         loopback_only=local,require_loopback=require_loopback))
    if not local:
        message = f'Native TCP port {port} listens on {addresses}, not loopback only.'
        if require_loopback:
            raise RuntimeError(message+' --require-loopback stopped startup before sending decks.')
        print('WARNING:',message,'Use a trusted network and block external inbound connections.',file=sys.stderr,flush=True)


def write_replay(path, messages):
    with path.open('wb') as f:
        for message in messages:
            f.write(struct.pack('<BI',message[0],len(message)-1)+message[1:])


def write_json(path, value):
    """Publish atomically and return timing details only if replacement needed retries."""
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    # Windows readers can temporarily prevent replacement. Retry only this complete snapshot.
    live_state = path.name == 'state.json' and value.get('phase') not in ('stopped','blocked')
    started = time.perf_counter()
    attempts = 0
    while True:
        attempts += 1
        try:
            os.replace(temporary, path)
            break
        except PermissionError as error:
            if not live_state:
                if attempts >= 40:
                    raise
                time.sleep(.01)
                continue
            elapsed = time.perf_counter() - started
            if elapsed >= STATE_PUBLISH_TIMEOUT:
                raise PermissionError(f'State publish failed after {elapsed:.3f}s ({attempts} attempts): {error}') from error
            time.sleep(min(.01 if attempts < 40 else .05, STATE_PUBLISH_TIMEOUT - elapsed))
    if attempts > 1:
        return dict(attempts=attempts,elapsed_ms=round((time.perf_counter()-started)*1000,2))


def timing_summary(series):
    return {key: {'count':len(values), 'median_ms':round(statistics.median(values),2) if values else None,
                  'total_ms':round(sum(values),2) if values else None} for key,values in series.items()}


def card_names():
    # Shared within one duel only. No player state or SQLite connection crosses threads.
    names = {}
    for path in [RUNTIME/'Data/locales/zh-CN/cards.cdb', *sorted((RUNTIME/'Expansions').glob('*.cdb'))]:
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as database:
            names.update(database.execute('select id,name from texts'))
    return MappingProxyType(names)


def expansion_effects():
    effects = {}
    for path in sorted((RUNTIME/'Expansions').glob('*.cdb')):
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as database:
            columns = {row[1].lower() for row in database.execute('pragma table_info(texts)')}
            fields = [f'str{i}' if f'str{i}' in columns else 'NULL' for i in range(1,17)]
            for row in database.execute('select id,'+','.join(fields)+' from texts'):
                effects[row[0]] = row[1:]
    return effects


def face_up(zone, position):
    return zone in (4,8,16,32) and position in (1,4,5)


class Session:
    def __init__(self, output, port, probe, opponent='Exosister', *, prepared=False, names=None, archive=None):
        self.output = output
        if not prepared:
            output.mkdir(exist_ok=False)
        self.port = port
        self.probe = probe
        self.opponent = opponent
        self.opponent_name = OPPONENTS[opponent]
        self.opponent_winner = 'WindBot'
        self.player_name = 'GPT'
        self.live_source = 'GPT live'
        self.publish_live_status = True
        self.first_player_reason = '单人训练默认选先攻'
        self.replay_path = output/f'headless-{opponent.lower()}.yrp3d'
        self.cards = sqlite3.connect((RUNTIME/'Data/locales/zh-CN/cards.cdb').as_uri()+'?mode=ro',uri=True)
        self.names = card_names() if names is None else names
        self.expansion_effects = expansion_effects()
        self.strings = {}
        for line in (GAME/'Data/locales/zh-CN/strings.conf').read_text(encoding='utf-8-sig').splitlines():
            if line.startswith('!system '):
                _, key, value = line.split(maxsplit=2)
                self.strings[int(key)] = value
        self.unique_hint_texts = {value for value, count in Counter(self.strings.values()).items() if count == 1}
        self.archive = archive or output
        self.wire = (self.archive/'wire.jsonl').open('w', encoding='utf-8', buffering=1)
        self.decisions = (self.archive/'decisions.jsonl').open('w', encoding='utf-8', buffering=1)
        self.lock = threading.Lock()
        self.origin = time.perf_counter()
        self.start = None
        self.finish = None
        self.turn = 0
        self.phase = 0
        self.active = 0
        self.me = None
        self.lp = [8000,8000]
        self.field = {}
        self.chain = []
        self.targets = []
        self.observed = []
        self.pending_tosses = []
        self.hint = 0
        self.selection_hint = None
        self.priority_event = None
        self.repeatable_chain = None
        self.summon_trigger = SummonTrigger()
        self.priority_queries = FieldUpdates()
        self.priority_authorization = None
        self.battle_pass = None
        self.attacker = None
        self.pending = None
        self.previous_digest = None
        self.prompt_id = 0
        self.winner = None
        self.bot_count = 0
        self.bot_prompt = None
        self.replay = []
        self.file_plan = None
        self.follow = None
        self.plan_stopped = None
        self.last_response_at = None
        self.decision_times = {}
        self.live_times = {key:[] for key in ('decision_wait_ms','model_roundtrip_ms','submit_to_consume_ms',
                                               'stream_wait_ms','stream_submit_ms')}
        self.hand_choice = 0
        self.replay_ready = False

    def log(self, handle, **row):
        with self.lock:
            handle.write(json.dumps({'ms':round((time.perf_counter()-self.origin)*1000,2),**row},ensure_ascii=False)+'\n')

    def trace(self, side, direction, packet):
        self.log(self.wire, seat=side, direction=direction, packet=packet.hex())
        if side == 'WindBot' and direction == 'from-server' and len(packet) > 1 and packet[0] == 1 and packet[1] in PROMPTS:
            self.bot_prompt = (packet[1], time.perf_counter())
        if side == 'WindBot' and direction == 'to-server' and packet[0] == 1:
            self.bot_count += 1
            prompt, opened = self.bot_prompt or (0, time.perf_counter())
            elapsed = round((time.perf_counter()-opened)*1000,2)
            with self.lock:
                self.decision_times.setdefault('windbot', []).append(elapsed)
            self.log(self.decisions, source=f'WindBot {self.opponent}Executor', prompt=PROMPTS.get(prompt), turn=self.turn,
                     elapsed_ms=elapsed, wire_reply=packet[1:].hex(), response_number=self.bot_count)
            self.bot_prompt = None

    def send(self, kind, data=b''):
        packet = bytes([kind]) + data
        self.trace('GPT','to-server',packet)
        self.sock.sendall(frame(packet))

    def relay(self, listener):
        remote, _ = listener.accept()
        with remote, socket.create_connection(('127.0.0.1',self.port)) as native:
            def direction(source,dest,label):
                try:
                    while True:
                        packet = recv_packet(source)
                        self.trace('WindBot',label,packet)
                        dest.sendall(frame(packet))
                except (EOFError,OSError):
                    try: dest.shutdown(socket.SHUT_WR)
                    except OSError: pass
            incoming = threading.Thread(target=direction,args=(remote,native,'to-server'),daemon=True)
            incoming.start()
            direction(native,remote,'from-server')

    def label(self, code):
        return self.names.get(code,str(code) if code else '未知')

    def where(self, loc):
        side, zone, seq = loc[:3]
        return f'{"我" if side == self.me else "敌"}{ZONES.get(zone,zone)}{seq}'

    def event_location(self, loc):
        side,zone,seq = loc[:3]
        if zone in (1,64) or (zone==2 and side!=self.me):
            seq = ''
        return self.where((side,zone,seq))

    def effect(self, desc):
        if desc < 10000:
            return self.strings.get(desc, str(desc))
        code, index = divmod(desc,16)
        if code in self.expansion_effects:
            text = self.expansion_effects[code][index]
        else:
            row = self.cards.execute('select str'+str(index+1)+' from texts where id=?',(code,)).fetchone()
            text = row and row[0]
        return text or f'{self.label(code)}#{index}'

    def card_label(self, code, loc):
        # A selection can explicitly reveal a card. Never reconstruct a masked identity from a private slot.
        if not code:
            card = self.field.get(tuple(loc[:3]),{})
            if (loc[0]==self.me and loc[1] in (2,4,8,16,32)) or face_up(loc[1],card.get('position')):
                code = card.get('code',0)
        return self.label(code)+'@'+self.where(loc)

    def update_query(self, side, zone, seq, data):
        if len(data) < 8:
            self.field.pop((side,zone,seq),None)
            return
        flags = u32(data)
        card = self.field.setdefault((side,zone,seq),{})
        pos = 4
        for bit,name in [(1,'code'),(2,'position'),(4,'alias'),(8,'type'),(16,'level'),(32,'rank'),(64,'attribute'),(128,'race'),(256,'atk'),(512,'def')]:
            if flags & bit:
                if pos+4 > len(data): break
                val = u32(data,pos)
                card[name] = data[pos+3] if bit == 2 else val
                pos += 4

    def raw_field(self, kind, d):
        if kind == 6:
            side,zone = d[:2]
            if zone not in (2,4,8,16,32): return
            offset=2
            seq=0
            while offset+4 <= len(d):
                size=u32(d,offset)
                if size < 4 or offset+size > len(d): break
                self.update_query(side,zone,seq,d[offset+4:offset+size])
                offset+=size
                seq+=1
            if zone in (2,16,32):
                for loc in list(self.field):
                    if loc[:2] == (side,zone) and loc[2]>=seq: self.field.pop(loc)
        else:
            side,zone,seq=d[:3]
            if zone in (2,4,8,16,32): self.update_query(side,zone,seq,d[7:])

    def move(self,d):
        code=u32(d)
        old=tuple(d[4:7]); new=tuple(d[8:11]); pos=d[11]
        card=self.field.pop(old,{})
        if old[1] in (2,16,32) and old[:2]!=new[:2]:
            for loc in sorted(self.field):
                if loc[:2]==old[:2] and loc[2]>old[2]: self.field[(loc[0],loc[1],loc[2]-1)]=self.field.pop(loc)
        if new[1] in (2,4,8,16,32):
            card['code']=code
            card['position']=pos
            self.field[new]=card
        if old[1] in (4,8,16,32) or new[1] in (4,8,16,32):
            known = new[0]==self.me and new[1] in (2,4,8,16,32)
            shown = code if known or face_up(new[1],pos) or face_up(old[1],d[7]) else 0
            self.observed.append(f'{self.label(shown)} {self.event_location(old)}→{self.event_location(new)}')

    def public_state(self):
        start = max(0, len(self.observed)-9)
        recent = [self.observed[i] for i in self.pending_tosses if i < start] + self.observed[start:]
        result={'turn':self.turn,'phase':PHASE.get(self.phase,self.phase),'active':'我' if self.active==self.me else '敌',
                'lp':[self.lp[self.me],self.lp[1-self.me]] if self.me is not None else self.lp,
                'chain':self.chain,'targets':self.targets,'recent':recent}
        fields={}
        for loc, card in sorted(self.field.items()):
            side,zone,_=loc
            pos=card.get('position',0)
            if zone not in (2,4,8,16,32) or (side!=self.me and zone==2): continue
            visible=side==self.me or face_up(zone,pos)
            name=self.label(card.get('code',0) if visible else 0)
            stats=f' {card["atk"]}/{card["def"]}' if visible and zone==4 and 'atk' in card and 'def' in card else ''
            fields[self.where(loc)]=name+(' '+POSITIONS.get(pos,'') if zone==4 else '')+stats
        result['cards']=fields
        return result

    def game(self, msg):
        kind=msg[0]; d=msg[1:]
        if kind in (4,32,33,40,41,70,90,130,131) or (kind==50 and self.me in (d[4],d[8])):
            self.battle_pass = None
        if kind not in (3,16):
            self.repeatable_chain = None
        if kind not in PROMPTS and kind not in (2,3,6,7):
            self.selection_hint = None
            self.priority_event = None
        if kind == 4:
            self.me=d[0]&1; self.lp=list(struct.unpack_from('<2i',d,2)); self.replay=[msg]
            name0,name1 = (self.player_name,self.opponent_name) if self.me==0 else (self.opponent_name,self.player_name)
            names = b''.join(fixed_name(x,50) for x in (name0,'',name0,name1,'',name1))
            self.replay.append(bytes([235])+names+i32(d[1]+1))
            return
        if self.me is None: return
        self.replay.append(msg)
        self.summon_trigger.observe(msg, self.chain)
        repeated_query = self.priority_queries.unchanged(msg)
        if self.follow and kind not in PROMPTS and not self.follow.observe(msg, self.me):
            self.plan_stopped = 'materials_event_changed' if isinstance(self.follow,MaterialFollow) else 'follow_event_changed'
            self.follow = None
        if (self.priority_authorization and kind not in PROMPTS and not repeated_query
                and not self.priority_authorization.observe(msg)):
            self.priority_authorization = None
            self.plan_stopped = 'priority_event_changed'
        if self.file_plan and kind not in PROMPTS:
            if stopped := event_blocker(msg, self.me):
                self.file_plan = None
                self.plan_stopped = stopped
            else:
                self.file_plan.observe(msg, self.me)
        if kind == 5:
            self.finish=time.perf_counter()
            with self.lock:
                timing = timing_summary(self.decision_times)
            self.winner={'winner':self.player_name if d[0]==self.me else 'draw' if d[0]==2 else self.opponent_winner,
                         'reason':d[1], 'elapsed_s':round(self.finish-self.start,3) if self.start is not None else None,
                         'decision_timing':timing, 'live_timing':timing_summary(self.live_times),
                         **self.public_state()}
            write_json(self.output/'result.json',self.winner)
            write_replay(self.replay_path,self.replay)
            return
        if kind == 1:
            raise RuntimeError('Engine rejected a decision; retry needs exact prompt: '+msg.hex())
        if kind in (6,7): self.raw_field(kind,d)
        elif kind == 2:
            self.selection_hint = u32(d,2) if len(d)==6 and d[:2]==bytes((3,self.me)) else None
            self.priority_event = u32(d,2) if len(d)==6 and d[:2]==bytes((1,self.me)) else None
            if len(d)>=6 and d[0] in (3,4): self.hint=u32(d,2)
        elif kind == 40: self.turn+=1; self.active=d[0]; self.hint=0
        elif kind == 41: self.phase=struct.unpack_from('<H',d)[0]; self.hint=0
        elif kind == 50: self.move(d)
        elif kind == 53:
            loc=tuple(d[4:7]); card=self.field.setdefault(loc,{})
            card.update(code=u32(d),position=d[8])
        elif kind == 70:
            side=d[8]; desc=u32(d,11)
            self.chain.append(('我' if side==self.me else '敌')+':'+self.label(u32(d))+' '+self.effect(desc))
        elif kind == 74: self.chain=[]; self.targets=[]
        elif kind == 83: self.targets=[self.event_location(d[i:i+4]) for i in range(1,len(d),4)]
        elif kind == 90:
            if self.start is None: self.start=time.perf_counter()
            side,count=d[:2]
            if side==self.me:
                slot=max([loc[2] for loc in self.field if loc[:2]==(side,2)],default=-1)+1
                for j in range(count): self.field[(side,2,slot+j)]={'code':u32(d,2+j*4)&0x7fffffff}
        elif kind in (91,92,94,100):
            side=d[0]; amt=u32(d,1)
            if kind==94: self.lp[side]=amt
            else: self.lp[side]+=amt if kind==92 else -amt
        elif kind == 110:
            self.attacker=self.where(d[:4]); self.observed.append('攻击 '+self.attacker+' → '+(self.where(d[4:8]) if d[5] else '直接'))
        elif kind in (130,131):
            self.hint = 0
            self.pending_tosses.append(len(self.observed))
            event = f'T{self.turn} #{len(self.observed)+1}'
            action = '抛硬币' if kind==130 else '掷骰子'
            values = d[2:]
            valid = (0,1) if kind==130 else range(1,7)
            if not values or d[0] not in (0,1) or d[1]!=len(values) or any(v not in valid for v in values):
                self.observed.append(f'{event} {action} 原始结果无法解析')
            else:
                side = '我' if d[0]==self.me else '敌'
                faces = ('反面(0)','正面(1)')
                result = ', '.join(faces[v] if kind==130 else str(v) for v in values)
                self.observed.append(f'{event} {side} {action} 原始结果 [{result}]')
        elif kind in PROMPTS:
            self.prompt(kind,d)

    def prompt(self,k,d):
        options=[]; meta={}; hint=self.hint
        raw = bytes([k])+d
        if raw != self.repeatable_chain:
            self.repeatable_chain = None
        if k in (15,26) and self.selection_hint is not None:
            hint = meta['hint_id'] = self.selection_hint
            hint_text = self.strings.get(hint)
            if hint_text in self.unique_hint_texts:
                meta['hint_alias'] = hint_text
        if k==18 and self.selection_hint in self.names and d[0]==self.me:
            meta.update(hint_id=self.selection_hint,place_card=self.names[self.selection_hint])
        if k==16:
            # A past selection hint may be unrelated to this response window.
            hint = self.priority_event if self.priority_event in self.strings else None
        self.priority_event = None
        self.selection_hint = None
        def add(label,reply): options.append([label, i32(reply) if isinstance(reply,int) else reply])
        if k in (10,11):
            self.action_codes = []
            p=1
            actions=(['发动','攻击'] if k==10 else ['通召','特召','变位','盖怪','盖魔陷','发动'])
            for action_id,action in enumerate(actions):
                n=d[p];p+=1
                mode=(11 if action=='发动' else 8 if action=='攻击' else 7)
                for index in range(n):
                    self.action_codes.append(u32(d,p))
                    name=self.card_label(u32(d,p),d[p+4:p+7])
                    extra=(' '+self.effect(u32(d,p+7)) if mode==11 else ' 可直击' if mode==8 and d[p+7] else '')
                    add(action+' '+name+extra,(index<<16)|action_id)
                    p+=mode
            if d[p]: add('主要2' if k==10 else '战斗阶段',2 if k==10 else 6)
            if d[p+1]: add('结束回合',3 if k==10 else 7)
            if k==10 and any(c[0].startswith('攻击 ') for c in options) and (ref := attack_reference(self)):
                meta['attack_ref'] = ref
            self.hint=0
        elif k==16:
            forced=False
            meta.update(timing=[u32(d,3),u32(d,7)], effect_ids=[], key_count=d[2])
            for index in range(d[1]):
                p=11+14*index
                forced=forced or bool(d[p+1])
                desc=u32(d,p+10)
                meta['effect_ids'].append(desc)
                add(self.card_label(u32(d,p+2),d[p+6:p+10])+' '+self.effect(desc),index)
            if not forced: add('不连锁',-1)
        elif k in (12,13):
            if k == 12:
                meta['effect_id'] = u32(d,9)
                summon_type = self.summon_trigger.consume(d[1:9], self.me)
                if meta['effect_id'] == 221 and d[0] == self.me and summon_type:
                    meta['summon'] = {'type': summon_type, 'zone': self.where(d[5:8])}
                extra = self.card_label(u32(d,1),d[5:9])+' '+self.effect(meta['effect_id'])
            else:
                meta['effect_id'] = u32(d,1)
                extra = meta['question'] = self.effect(meta['effect_id'])
            add('是 '+extra,1); add('否',0)
        elif k in (14,143):
            for index in range(d[1]):
                value=u32(d,2+index*4)
                add(self.effect(value) if k==14 else str(value),index)
        elif k in (15,20,26):
            if k==26:
                finish,cancel,mn,mx,n=d[1:6]; p=6
                meta.update(min=mn, max=mx, finishable=bool(finish), cancelable=bool(cancel))
                second = p+8*n
                meta['already']=[self.card_label(u32(d,i),d[i+4:i+8])
                                 for i in range(second+1,second+1+8*d[second],8)]
                if finish: add('确认已选',-1)
                elif cancel: add('取消',-1)
            else:
                cancel,mn,mx,n=d[1:5];p=5
                meta.update(min=mn,max=mx,multiselect=True)
                if cancel: add('取消',-1)
            for idx in range(n):
                loc=d[p+4:p+8] if k!=20 else d[p+4:p+7]
                add(self.card_label(u32(d,p),loc),bytes([1,idx]))
                p+=8
        elif k in (18,24):
            mask=(~u32(d,2))&0xffffffff
            meta.update(place_count=d[1])
            if d[1]>1:
                meta.update(multiselect=True,min=d[1],max=d[1])
            for relative in (0,1):
                for zone,offset,slots in [(4,0,7),(8,8,8)]:
                    for slot in range(slots):
                        if mask&(1<<(relative*16+offset+slot)):
                            side=d[0]^relative
                            add(self.where((side,zone,slot)),bytes([side,zone,slot]))
        elif k==19:
            for pos in (1,2,4,8):
                if d[5]&pos: add(POSITIONS[pos]+' '+self.label(u32(d,1)),pos)
        elif k in (23,25):
            # The engine exposes candidate identities for this seat only.
            def compound_label(code, loc):
                return self.label(code)+'@'+self.where(loc)
            meta['manual_packet']=True
            if k == 25:
                meta['ordering']=True
                for label in read_order(d,compound_label): add(label,b'')
            else:
                meta['sum']=read_sum(d,compound_label)
                for candidate in meta['sum']['choices']: add(candidate['card'],b'')
        elif k == 141:
            from itertools import combinations
            mask = u32(d, 2)
            for bits in combinations([i for i in range(7) if mask & (1 << i)], d[1]):
                add('+'.join(self.strings[1010+i] for i in bits), sum(1 << i for i in bits))
        elif k in (142,144):
            meta['declare']=True
        else:
            meta['manual_packet']=True
        self.prompt_id+=1
        opened = time.perf_counter()
        self.pending={'id':self.prompt_id,'kind':k,'prompt':PROMPTS[k],'hint':meta.get('place_card') or (self.effect(hint) if hint else ''),
                      'choices':[c[0] for c in options],'options':options,'raw':raw,'opened':opened,
                      'opened_ms':round((opened-self.origin)*1000,2), 'opened_utc_ms':time.time_ns()//1_000_000,
                      'engine_advance_ms':round((opened-self.last_response_at)*1000,2) if self.last_response_at is not None else None,
                      **meta}
        if self.follow:
            material_step = isinstance(self.follow,MaterialFollow)
            answer = self.follow.choose(self.pending,self.public_state(),self.me)
            if answer is None or not self.follow.steps:
                self.follow = None
            if answer is None:
                self.plan_stopped = 'materials_window_changed' if material_step else 'follow_window_changed'
            elif len(options)>1:
                category = 'priority pass' if 'priority_hint' in answer else 'planned mechanical step'
                self.answer({'id':self.prompt_id, **answer},f'{self.player_name} {category}')
                return
        if k == 16 and (self.priority_authorization or self.file_plan) and not known_chain_choices(self.pending['choices']):
            self.priority_authorization = self.file_plan = None
            self.plan_stopped = 'ambiguous_chain_options'
        priority = self.priority_authorization
        if priority:
            current = self.public_state()
            answer = priority.choose(self.pending, current, self.me)
            if answer is not None:
                if not priority.steps:
                    self.priority_authorization = None
                    if priority.continuation:
                        priority.continuation.state = current
                        self.file_plan = priority.continuation
                self.answer({'id':self.prompt_id, **answer}, f'{self.player_name} priority pass')
                return
            self.priority_authorization = None
            self.plan_stopped = 'priority_window_changed'
        if k==25 and len(options)==1 and not self.probe:
            self.answer({'id':self.prompt_id,'order':[0],'reason':'只有一张卡，顺序唯一'},'mechanical-unique')
            return
        if k == 26:
            if self.plan_stopped in ('materials_event_changed','materials_window_changed'):
                self.status('decision')
                return
            labels = self.pending['choices'] + meta['already']
            if len(set(labels)) != len(labels) or any(
                    label.startswith('未知@') or label.split('@')[0].isdecimal() for label in labels):
                self.file_plan = None
                self.plan_stopped = 'ambiguous_materials'
                self.status('probe' if self.probe else 'decision')
                return
        if len(options)==1 and not self.probe and not meta.get('manual_packet') and meta.get('place_count',1)==1 and (not meta.get('multiselect') or meta['min']==meta['max']==1):
            self.answer({'id':self.prompt_id,'choice':0,'reason':'仅有一种合法回复'},'mechanical-unique')
            return
        if self.file_plan:
            answer, category, stopped = self.file_plan.choose(self.pending, self.public_state(), self.me,
                                                             self.repeatable_chain is not None)
            if not self.file_plan or stopped:
                self.file_plan = None
            if answer is not None:
                source = f'{self.player_name} auto_pass' if category=='auto_pass' else f'{self.player_name} planned mechanical step'
                self.answer({'id':self.prompt_id, **answer}, source)
                return
            self.plan_stopped = stopped
        if k == 16 and (templates := pass_templates(self.pending, self.public_state())):
            self.pending['pass_options'] = [[step['hint'] for step in path] for path in templates]
        if not self.probe and (auth := authorization_hints(self)):
            self.pending['auth'] = auth
        self.status('probe' if self.probe else 'decision')

    def status(self, state):
        prompt={k:v for k,v in self.pending.items() if k not in ('options','opened','raw','hint_alias')} if self.pending else None
        if prompt and (prompt.get('manual_packet') or prompt.get('declare')): prompt['raw']=self.pending['raw'].hex()
        status={'phase':state,'pid':os.getpid(),'player':self.player_name,'current':self.public_state(),
                'decision':prompt,'result':self.winner}
        if prompt and self.plan_stopped:
            status['plan_stopped'] = self.plan_stopped
        if prompt and self.previous_digest:
            status['previous_digest'] = self.previous_digest
        if retry := write_json(self.output/'state.json',status):
            self.log(self.wire,event='state publish recovered',phase=state,prompt_id=prompt and prompt['id'],**retry)
        if self.publish_live_status:
            write_json(BASE/'live-status.json',status|{'run':self.output.name})

    def answer(self, command, source, *, choice_mtime_utc_ms=None):
        p=self.pending
        if (not p or not isinstance(command, dict) or type(command.get('id')) is not int
                or command['id'] != p['id']):
            raise ValueError('Decision ID no longer current')
        if choice_mtime_utc_ms is not None and choice_mtime_utc_ms < p['opened_utc_ms']:
            raise ValueError('Choice file predates this decision')
        materials = None
        if 'materials' in command:
            if (self.probe or source != self.live_source or 'materials' not in p.get('auth',{}) or set(command) - {
                    'id','materials','reason','read_utc_ms','submitted_utc_ms',
                    'stream_output_utc_ms','stream_input_utc_ms'}):
                raise ValueError('materials 只接受本席单独授权，不可混用其他回复或计划')
            materials = MaterialFollow(self,command)
            command = dict(command,choice=command['materials'][0])
        if len(set(command) & {'choice','indices','order','packet'}) != 1:
            raise ValueError('Choose exactly one response format')
        reason=command['reason']
        if not isinstance(reason,str): raise ValueError('Decision reason must be text')
        reason=reason.strip()
        if not reason: raise ValueError('Missing decision reason')
        new_plan = None
        if 'plan' in command or 'auto_pass' in command or 'then' in command:
            if 'then' in command and ('plan' in command or 'auto_pass' in command):
                raise ValueError('Use either then or plan/auto_pass in a reply')
            new_plan = FilePlan(command, self.public_state())
        if p['kind'] in (18,24) and p['place_count']>1:
            # A multi-zone reply is an ordered sequence of (side, zone, slot) triples.
            zones = [wire for _,wire in p['options']]
            indices = command.get('indices')
            if 'packet' in command:
                raw = bytes.fromhex(command['packet'])
                if len(raw)!=3*p['place_count']:
                    raise ValueError('Placement packet needs one triple per requested zone')
                indices = [zones.index(raw[i:i+3]) for i in range(0,len(raw),3)]
            indices = checked_indices(indices,len(zones))
            if len(indices)!=p['place_count']:
                raise ValueError('Select exactly place_count distinct zones using indices')
            reply = b''.join(zones[i] for i in indices)
            decision = '选区 '+' / '.join(p['choices'][i] for i in indices)
        elif 'order' in command and p.get('ordering'):
            order=command['order']
            reply=encode_order(order,len(p['options']))
            decision='排序 '+' → '.join(p['choices'][index] for index in order)
        elif 'indices' in command and ('sum' in p or p.get('multiselect')):
            if 'sum' in p:
                indices=checked_indices(command['indices'],len(p['options']))
                mandatory=len(p['sum']['mandatory'])
                reply=bytes([mandatory+len(indices)]+[0]*mandatory+indices)
            elif p['kind']==15:
                candidates=[i for i,(_,wire) in enumerate(p['options']) if len(wire)==2]
                indices=checked_indices(command['indices'],len(p['options']))
                if not all(i in candidates for i in indices) or not p['min']<=len(indices)<=p['max']:
                    raise ValueError('SelectCard needs the requested number of non-cancel indices')
                reply=bytes([len(indices)]+[p['options'][i][1][1] for i in indices])
            else:
                raise ValueError('This prompt does not support an index list')
            decision='选取 '+' / '.join(p['choices'][i] for i in indices)
        elif 'packet' in command:
            if not (p.get('manual_packet') or p.get('declare') or p['kind'] in (15,18,20,24)):
                raise ValueError('Use the decoded choice for this prompt')
            reply=bytes.fromhex(command['packet'])
            if p.get('ordering') and sorted(reply)!=list(range(len(p['options']))):
                raise ValueError('SortCard packets must assign one distinct position to every candidate')
            decision='explicit packet '+reply.hex()
        else:
            selected=command['choice']
            if p.get('manual_packet'): raise ValueError('Use the compound response for this prompt')
            if type(selected) is not int or selected<0 or selected>=len(p['options']): raise ValueError('Choice index out of range')
            decision,reply=p['options'][selected]
            if p.get('multiselect') and p['kind']==15 and p['min']>1 and len(reply)==2:
                raise ValueError('Use indices for a SelectCard prompt requiring multiple cards')
        new_priority = None
        if 'attack_pass' in command and (p['kind']!=10 or 'follow' not in command):
            raise ValueError('attack_pass requires a declared attack and target')
        if 'follow' in command and source != self.live_source:
            raise ValueError('follow requires a live reply')
        follow = ActionFollow(self,command,decision,reply) if 'follow' in command else materials
        if 'pass_next' in command:
            if ('priority_passes' in command or decision != '不连锁'
                    or command['pass_next'] not in p.get('pass_options', [])):
                raise ValueError('pass_next requires a manual pass and one exact sequence from pass_options')
            index = p['pass_options'].index(command['pass_next'])
            command = {**command, 'priority_passes':pass_templates(p, self.public_state())[index]}
        if 'priority_passes' in command:
            if source != self.live_source or 'auto_pass' in command or 'then' in command:
                raise ValueError('priority_passes requires a live reply without then or auto_pass')
            new_priority = FilePriorityPasses(p, self.public_state(), decision, command['priority_passes'], reason, new_plan)
            new_plan = None
        stopped = self.plan_stopped
        if source == self.live_source:
            self.previous_digest = view_digest(view_base({'decision':p, 'current':self.public_state(),
                                                          'player':self.player_name,'pid':os.getpid()}))
            self.plan_stopped = None
            self.repeatable_chain = p['raw'] if p['kind']==16 and decision=='不连锁' else None
            if p['kind']==16:
                self.battle_pass = p if (self.phase==8 and self.active==self.me and not self.chain
                                         and not self.targets and decision=='不连锁') else None
            self.priority_authorization = new_priority
            self.follow = follow
            self.file_plan = None
        if new_plan:
            self.file_plan = new_plan
        consumed = time.perf_counter()
        consumed_utc_ms = time.time_ns()//1_000_000
        elapsed = round((consumed-p['opened'])*1000,2)
        read_at = command.get('read_utc_ms')
        submitted_at = command.get('submitted_utc_ms', choice_mtime_utc_ms)
        from_open = p['opened_utc_ms']
        valid_read = type(read_at) is int and from_open <= read_at <= consumed_utc_ms
        valid_submission = type(submitted_at) is int and from_open <= submitted_at <= consumed_utc_ms
        output_at, input_at = command.get('stream_output_utc_ms'),command.get('stream_input_utc_ms')
        streamed = (valid_read and valid_submission and type(output_at) is int and type(input_at) is int
                    and read_at <= output_at <= input_at <= submitted_at)
        timing = {
            'opened_ms':p['opened_ms'], 'opened_utc_ms':from_open,
            'read_utc_ms':read_at if valid_read else None,
            'submitted_utc_ms':submitted_at if valid_submission else None,
            'consumed_ms':round((consumed-self.origin)*1000,2), 'consumed_utc_ms':consumed_utc_ms,
            'choice_mtime_utc_ms':choice_mtime_utc_ms, 'engine_advance_ms':p['engine_advance_ms'],
            'decision_wait_ms':read_at-from_open if valid_read else None,
            'model_roundtrip_ms':submitted_at-read_at if valid_read and valid_submission and read_at<=submitted_at else None,
            'submit_to_consume_ms':consumed_utc_ms-submitted_at if valid_submission else None,
            'stream_wait_ms':input_at-output_at if streamed else None,
            'stream_submit_ms':submitted_at-input_at if streamed else None,
        }
        if source == self.live_source:
            category = 'live'
            for key, values in self.live_times.items():
                if timing[key] is not None:
                    values.append(timing[key])
        elif source == f'{self.player_name} priority pass':
            category = 'priority_pass'
        else:
            category = 'auto_pass' if source.endswith(' auto_pass') else (
                'planned' if source.endswith(' planned mechanical step') else 'mechanical_unique' if source=='mechanical-unique' else source)
        with self.lock:
            self.decision_times.setdefault(category, []).append(elapsed)
        audit = {key:command[key] for key in ('then','plan','follow','materials','attack_pass','auto_pass','plan_step','auto_pass_allow',
                                              'auto_pass_remaining','pass_next','priority_passes','priority_hint') if key in command}
        if p['kind'] == 16:
            audit['key_count'] = p['key_count']
        if stopped and source == self.live_source:
            audit['plan_stopped'] = stopped
        if p['kind'] in (13,26):
            audit.update({key:p[key] for key in ('question','effect_id','hint_id','already','min','max',
                                                 'finishable','cancelable') if key in p})
        self.log(self.decisions, source=source, prompt_id=p['id'], kind=p['kind'], elapsed_ms=elapsed,
                 turn=self.turn, phase=PHASE.get(self.phase), prompt=p['prompt'], choice=decision, legal=p['choices'],
                 reason=reason, wire_reply=reply.hex(), state=self.public_state(), **timing, **audit)
        if source == self.live_source:
            self.pending_tosses = []
        self.pending=None
        self.last_response_at = time.perf_counter()
        self.send(1,reply)
        if source==self.live_source: self.status('running')

    def choice_poll_delay(self):
        # Match the driver's short burst. Keep the normal idle cost during deliberation.
        return .005 if time.perf_counter()-self.pending['opened'] < .12 else .025

    def consume_choice(self):
        path = self.output/'choice.json'
        try:
            with path.open('rb') as handle:
                mtime = os.fstat(handle.fileno()).st_mtime_ns//1_000_000
                raw = handle.read()
            path.unlink()
        except (FileNotFoundError,PermissionError):
            return False
        try:
            self.answer(json.loads(raw.decode('utf-8-sig')), self.live_source, choice_mtime_utc_ms=mtime)
        except (KeyError,TypeError,ValueError) as error:
            write_json(self.output/'choice-error.json', {'error':str(error),'prompt_id':self.pending['id'],
                                                         'at_utc_ms':time.time_ns()//1_000_000})
        return True

    def run(self, *, require_loopback=False):
        from ydk import deck_packet, duel_cards
        cards = duel_cards(GAME,RUNTIME)
        prepared_deck = deck_packet(MAIN_DECK,cards,runtime=RUNTIME)
        try:
            deck_packet(RUNTIME/f'Data/Windbot/Decks/AI_{self.opponent}.ydk',cards,runtime=RUNTIME)
        except (OSError,ValueError) as exc:
            raise ValueError(f'WindBot {self.opponent_name} 牌表检查失败，{exc}') from exc
        plugins=GAME/'MDPro3_Data/Plugins/x86_64'
        library,require_loopback=server_library(plugins,require_loopback)
        dll_path=os.add_dll_directory(str(plugins))
        dll=load_native(library,'server')
        dll.start_server.argtypes=[ctypes.c_char_p]
        dll.start_server.restype=ctypes.c_int
        os.chdir(RUNTIME)
        args=f'{self.port} -1 5 0 F F F 8000 5 1 0 0'.encode()
        def start_server():
            self.log(self.wire, event='native server exit', status=dll.start_server(args))
        server=threading.Thread(target=start_server,daemon=True)
        server.start()
        try:
            check_listener(self.port,self.output,require_loopback)
        except BaseException:
            shutdown_server(server,dll)
            dll_path.close()
            raise
        for _ in range(60):
            try:
                self.sock=socket.create_connection(('127.0.0.1',self.port),0.25)
                break
            except OSError:
                time.sleep(.08)
        else: raise RuntimeError('Native server did not listen')
        self.sock.settimeout(None)
        self.sock.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
        self.send(0x17,i32(0)+'127.0.0.1\0'.encode('utf-16le'))
        self.send(0x10,fixed_name(self.player_name,20))
        self.send(0x12,struct.pack('<H',0x1362)+b'\xcc\xcc\0\0\0\0'+fixed_name('',20))
        listener=socket.socket(); listener.bind(('127.0.0.1',0)); listener.listen(1)
        bot=None
        self.status('lobby')
        try:
            while True:
                packet=recv_packet(self.sock)
                if not packet: continue
                self.trace('GPT','from-server',packet)
                kind,*_=packet; data=packet[1:]
                if kind==1:
                    self.game(data)
                    if self.pending and self.probe: break
                    while self.pending:
                        if not self.consume_choice(): time.sleep(self.choice_poll_delay())
                elif kind==2:
                    raise RuntimeError('Server rejected room/deck: '+packet.hex())
                elif kind==3:
                    self.hand_choice+=1
                    choice=2 if self.hand_choice==1 else random.randint(1,3)
                    self.log(self.decisions, source=f'{self.player_name} pre-match', reason='猜拳选石头，平局重新随机猜拳', choice=choice)
                    self.send(3,bytes([choice]))
                elif kind==4:
                    self.log(self.decisions, source=f'{self.player_name} pre-match', reason=self.first_player_reason, choice='先攻')
                    self.send(4,b'\x01')
                elif kind==0x12:
                    self.send(2,prepared_deck)
                elif kind==0x13:
                    self.send(0x22)
                    if bot is None:
                        threading.Thread(target=self.relay,args=(listener,),daemon=True).start()
                        bot=subprocess.Popen(['dotnet',str(BOT),f'Name={self.opponent_name}',f'Deck={self.opponent}','Dialog=MadameVerre.zh-CN','Host=127.0.0.1',
                                               f'Port={listener.getsockname()[1]}','Version=4962','Chat=false','Debug=false'],
                                             cwd=RUNTIME,stdout=(self.output/'windbot.log').open('wb'),stderr=subprocess.STDOUT,
                                             creationflags=subprocess.CREATE_NO_WINDOW,env={**os.environ,'PATH':str(plugins)+os.pathsep+os.environ['PATH']})
                elif kind==0x21 and data[0] == 0x19:
                    self.send(0x25)
                elif kind==0x18:
                    if self.me is None or data[0]==self.me: self.send(0x15)
                elif kind in (0x17,0x30) and self.winner:
                    (self.output/f'server-replay-{kind:02x}.bin').write_bytes(data)
                    if kind == 0x17:
                        write_replay(self.replay_path,self.replay+[bytes([231])+data])
                    self.replay_ready=True
                elif kind==0x16 and self.winner:
                    self.status('finished'); break
                if self.winner:
                    self.status('finished')
                    self.sock.settimeout(2)
        except (TimeoutError,EOFError):
            if not self.winner: raise
        finally:
            self.sock.close()
            listener.close()
            if self.winner: self.status('finished')
            if bot is not None:
                try: bot.wait(timeout=2)
                except subprocess.TimeoutExpired: bot.terminate(); bot.wait(timeout=3)
            shutdown_server(server,dll)
            dll_path.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('run_name')
    parser.add_argument('--port',type=int,default=17958)
    parser.add_argument('--require-loopback',action='store_true',help='Stop before sending decks if the server listens beyond loopback')
    parser.add_argument('--probe',action='store_true')
    args=parser.parse_args()
    if not args.run_name.isascii() or not args.run_name.replace('-','').isalnum(): parser.error('Invalid run name')
    s=Session(BASE/args.run_name,independent_port(args.port),args.probe)
    try: s.run(require_loopback=args.require_loopback)
    except Exception as error:
        write_json(s.output/'error.json', {'error':str(error)})
        s.status('blocked')
        raise
