"""Read-only MDPro3 assets and a single, process-local teaching duel."""
import ctypes as C
import sqlite3
import struct
from contextlib import closing, contextmanager
from pathlib import Path

from session import GAME, RUNTIME, PROMPTS, u32

# zone, default position, permitted positions, number of slots (0 = ordered pile)
ZONES = {
    'deck': (1, 2, (2,), 0), 'hand': (2, 2, (2,), 0),
    'monsters': (4, 1, (1, 4, 8), 7), 'spells': (8, 2, (1, 2), 6),
    'grave': (16, 1, (1,), 0), 'banished': (32, 1, (1, 8), 0),
    'extra': (64, 2, (2, 1), 0),
}
POSITION = {'attack':1, 'defense':4, 'set':8, 'up':1, 'down':2}
EXTRA = 0x40 | 0x2000 | 0x800000 | 0x4000000
LINK = 0x4000000


def card_data():
    cards = {}
    for path in [RUNTIME/'Data/locales/zh-CN/cards.cdb', *sorted((RUNTIME/'Expansions').glob('*.cdb'))]:
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
            for row in db.execute('SELECT d.id,t.name,d.alias,d.setcode,d.type,d.atk,d.def,d.level,d.race,d.attribute '
                                  'FROM datas d JOIN texts t ON d.id=t.id'):
                cards[row[0]] = row[1:]
    return cards


def integer(value, lo, hi):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f'须为 {lo} 到 {hi} 的整数，收到 {value!r}')
    return value


def check_keys(obj, allowed):
    if not isinstance(obj, dict) or set(obj) - set(allowed):
        raise ValueError(f'请输入对象，允许的字段为 {sorted(allowed)}')


def piles(source):
    if 'ydk' not in source:
        return None
    if 'deck' in source or 'extra' in source or not isinstance(source['ydk'],str):
        raise ValueError('ydk 须为牌表路径，不能与 deck 或 extra 同时指定')
    path = Path(source['ydk'])
    if path.suffix.lower()!='.ydk':
        raise ValueError('牌表必须为 .ydk')
    result = {'deck':[], 'extra':[]}
    section = 'deck'
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        line = line.strip()
        if line in ('!side','#pickup'):
            break
        if line=='#extra':
            section = 'extra'
        elif line.isdecimal():
            result[section].append(int(line))
        elif line and not line.startswith('#'):
            raise ValueError('无法识别牌表行 '+line)
    if not result['deck']:
        raise ValueError('牌表主卡组为空')
    return result


def prepare(scene, cards):
    """Normalize names to IDs and compile only validated numbers into the setup script."""
    check_keys(scene, ('a','b','mode','seed'))
    mode = scene.get('mode','exam')
    if mode not in ('exam','demo'):
        raise ValueError('mode 仅支持 exam 或 demo')
    saved = {'mode':mode, 'seed':integer(scene.get('seed',1),1,0xffffffff)}
    expected = {}
    shared = set()
    setup = ['Debug.ReloadFieldBegin(DUEL_ATTACK_FIRST_TURN,5)']
    for side, key in enumerate(('a','b')):
        source = scene.get(key)
        check_keys(source, [*ZONES, 'lp','ydk'])
        remaining = piles(source)
        lp = integer(source.get('lp',8000),1,0x7fffffff)
        saved[key] = {'lp':lp}
        setup.append(f'Debug.SetPlayerInfo({side},{lp},0,1)')
        # Debit placed cards before building the remaining piles in YDK order.
        for name in sorted(ZONES,key=lambda n:n in ('deck','extra')):
            zone,default,allowed,slots = ZONES[name]
            items = (remaining or {}).get(name,source.get(name,[]))
            if not isinstance(items,list) or len(items) > (slots or 255):
                raise ValueError(f'{key}.{name} 必须为列表，最多 {slots or 255} 张')
            rows = saved[key][name] = []
            for i, item in enumerate(items):
                if not isinstance(item,dict):
                    item = {'card':item}
                check_keys(item, ['card','position','proper'] + (['slot'] if slots else []))
                code = item.get('card')
                if isinstance(code,str):
                    matches = [k for k,v in cards.items() if v[0] == code]
                    if len(matches)!=1:
                        raise ValueError(f'{code} 请指定唯一卡号，匹配到 {matches[:12]}')
                    code = matches[0]
                if type(code) is not int or code not in cards:
                    raise ValueError(f'{key}.{name}[{i}] 未知卡号 {code!r}')
                typ = cards[code][3]
                if remaining and name not in remaining:
                    pile = remaining['extra' if typ & EXTRA else 'deck']
                    if code not in pile:
                        raise ValueError(f'{key} 的牌表中没有剩余的 {code}，请核对卡号和数量')
                    pile.remove(code)
                if typ & 0x26 and not any((RUNTIME/f'script/c{c}.lua').is_file() for c in (code,cards[code][1])):
                    raise ValueError(f'卡号 {code} 缺少效果脚本')
                slot = integer(item.get('slot',i),0,slots-1) if slots else i
                label = item.get('position')
                if label is None and 'position' not in item:
                    pos = default
                elif zone==4 and label in ('attack','defense','set'):
                    pos = POSITION[label]
                elif zone!=4 and label in ('up','down'):
                    pos = 8 if zone==32 and label=='down' else POSITION[label]
                else:
                    raise ValueError(f'{key}.{name} 表示形式无效')
                proper = item.get('proper',False)
                if (pos not in allowed or type(proper) is not bool
                        or (zone==4 and (not typ&1 or typ&LINK and pos!=1))
                        or (zone==64 and not typ&(EXTRA|0x1000000))
                        or (zone in (1,2) and typ&EXTRA)
                        or (zone==8 and slot==5 and not typ&0x80000)):
                    raise ValueError(f'{key}.{name}[{slot}] 不适合卡号 {code} 或其表示形式')
                loc = side,zone,slot
                if loc in expected:
                    raise ValueError(f'{key}.{name}[{slot}] 重复占位')
                if zone==4 and slot>=5:
                    shared_slot = 11-slot if side else slot
                    if shared_slot in shared:
                        raise ValueError('双方额外怪兽区重叠')
                    shared.add(shared_slot)
                expected[loc] = code,pos
                row = {'card':code}
                if slots:
                    row['slot'] = slot
                if label:
                    row['position'] = label
                if proper:
                    row['proper'] = True
                rows.append(row)
                setup.append(f'Debug.AddCard({code},{side},{side},{zone},{slot if slots else 0},{pos},{str(proper).lower()})')
    # aux.BeginPuzzle would force a loss at the end of turn one.
    setup.append("""Debug.ReloadFieldEnd()
for _,code in ipairs({EFFECT_SKIP_DP,EFFECT_SKIP_SP}) do
    local e=Effect.GlobalEffect()
    e:SetType(EFFECT_TYPE_FIELD)
    e:SetProperty(EFFECT_FLAG_PLAYER_TARGET)
    e:SetCode(code)
    e:SetTargetRange(1,0)
    e:SetReset(RESET_PHASE+PHASE_END)
    Duel.RegisterEffect(e,0)
end""")
    return saved, expected, '\n'.join(setup).encode()


def bind(dll, name, result, *args):
    fn = getattr(dll,name)
    fn.argtypes = list(args)
    fn.restype = result
    return fn


class Core:
    def __init__(self, scene, *, setup=None):
        cards = card_data()
        self.scene, self.expected, script = (setup or prepare)(scene,cards)
        self.names = {k:v[0] for k,v in cards.items()}
        lib = C.CDLL(str(GAME/'MDPro3_Data/Plugins/x86_64/ocgcore.dll'))
        ptr, uint, num, byte = C.c_void_p, C.c_uint, C.c_int, C.c_ubyte
        self.lib = lib
        self.buf = C.create_string_buffer(1024*512)
        self.errors = []
        pool = {}

        @C.CFUNCTYPE(ptr,C.c_char_p,C.POINTER(num))
        def read_script(path, length):
            length[0] = 0
            try:
                name = path.decode('utf8').replace('\\','/').split('/')[-1]
                if not name.endswith('.lua') or ':' in name:
                    return None
                if name not in pool:
                    raw = script if name=='lesson.lua' else (RUNTIME/'script'/name).read_bytes()
                    pool[name] = C.create_string_buffer(raw)
                length[0] = len(pool[name])-1
                return C.addressof(pool[name])
            except FileNotFoundError:
                return None  # The core also probes for optional card scripts.
            except Exception as exc:
                self.errors.append(str(exc))
                return None

        @C.CFUNCTYPE(uint,uint,ptr)
        def read_card(code, out):
            if code not in cards:
                return 0
            try:
                _,alias,group,typ,atk,defense,level,race,attr = cards[code]
                # CoreWrapper.CardData has 16 uint16 setcodes. Link markers occupy the DB defense column.
                data = struct.pack('<IIQ24xIIIIiiIIII',code,alias,group%(1<<64),typ,level&255,attr,race,
                                   atk,0 if typ&LINK else defense,(level>>24)&255,(level>>16)&255,
                                   defense if typ&LINK else 0,0)
                C.memmove(out,data,len(data))
                return code
            except Exception as exc:
                self.errors.append(str(exc))
                return 0

        @C.CFUNCTYPE(uint,ptr,uint)
        def log(duel, kind):
            buf = C.create_string_buffer(65536)
            lib.get_log_message(duel,buf)
            self.errors.append(buf.value.decode('utf8','replace'))
            return 0

        self.callbacks = (read_script,read_card,log)
        for name, cb in zip(('set_script_reader','set_card_reader','set_message_handler'),self.callbacks):
            bind(lib,name,None,ptr)(cb)
        bind(lib,'get_log_message',None,ptr,ptr)
        bind(lib,'create_duel',ptr,uint)
        bind(lib,'set_player_info',None,ptr,num,num,num,num)
        bind(lib,'preload_script',num,ptr,C.c_char_p)
        bind(lib,'start_duel',None,ptr,uint)
        bind(lib,'process',uint,ptr)
        bind(lib,'get_message',num,ptr,ptr)
        bind(lib,'set_responseb',None,ptr,ptr)
        bind(lib,'query_field_card',num,ptr,byte,byte,num,ptr,num)
        bind(lib,'end_duel',None,ptr)

    def check(self):
        if self.errors:
            raise RuntimeError('ocgcore: '+' / '.join(self.errors[:3]))

    @contextmanager
    def duel(self):
        lib = self.lib
        d = self.handle = lib.create_duel(self.scene['seed'])
        if not d:
            raise RuntimeError('无法创建教学局')
        try:
            for side in (0,1):
                lib.set_player_info(d,side,8000,0,1)
            if not lib.preload_script(d,b'lesson.lua'):
                self.check()
                raise RuntimeError('教学脚本未载入')
            lib.start_duel(d,0)
            actual = {loc:(c['code'],c['position']) for loc,c in self.field().items()}
            if actual != self.expected:
                bad = [loc for loc in actual.keys() | self.expected.keys() if actual.get(loc)!=self.expected.get(loc)]
                raise ValueError(f'原生引擎摆场回读不符，检查位置 {bad[:5]}')
            yield self
        finally:
            lib.end_duel(d)

    def field(self):
        result = {}
        for side in (0,1):
            for zone, *_ in ZONES.values():
                n = self.lib.query_field_card(self.handle,side,zone,0x30b,self.buf,0)
                offset = 0
                while offset<n:
                    length = u32(self.buf,offset)
                    if length==28:
                        flags,code,s,z,slot,pos,typ,atk,defense = struct.unpack_from('<II4BIii',self.buf,offset+4)
                        if flags!=0x30b or (s,z)!=(side,zone):
                            raise RuntimeError('未知场面查询格式')
                        result[s,z,slot] = dict(code=code,position=pos,type=typ,atk=atk,**{'def':defense})
                    elif length!=4:
                        raise RuntimeError('场面记录长度异常')
                    offset += length
        self.check()
        return result

    def respond(self, reply):
        if not 1 <= len(reply) <= 64:
            raise ValueError('回答必须为 1 至 64 字节')
        self.lib.set_responseb(self.handle,C.create_string_buffer(reply,64))

    def messages(self):
        confirmed = False
        while True:
            status = self.lib.process(self.handle)
            n = self.lib.get_message(self.handle,self.buf)
            self.check()
            parts = list(split_messages(self.buf.raw[:n]))
            # This core can pause once after MSG_CONFIRM_CARDS, without a question.
            if confirmed and not parts and status == 0x10000000:
                confirmed = False
                continue
            confirmed = bool(parts and parts[-1][0] == 31)
            if status&0x10000000 and (not parts or parts[-1][0] not in QUESTIONS | {1}):
                raise RuntimeError('引擎正在等待未知询问，已停止')
            yield from parts
            if status&0x20000000:
                return


QUESTIONS = set(PROMPTS) | {132,140}
# Length excludes the message byte. One process() call can return several events.
FIXED = {1:0,2:6,3:0,5:2,32:1,34:1,35:1,37:0,38:6,40:1,41:2,50:16,53:9,54:8,55:16,
         56:4,60:8,61:0,62:8,63:0,64:8,65:0,70:16,71:1,72:1,73:1,74:0,75:1,76:1,
         91:5,92:5,93:8,94:5,95:4,96:8,97:8,100:5,101:7,102:7,110:8,111:26,112:0,
         113:0,114:0,120:8,133:1,160:9,165:6,170:4}
COUNTED = {30:7,33:4,36:8,39:4,42:7,80:4,81:4,90:4,130:1,131:1}


def split_messages(data):
    i = 0
    while i<len(data):
        start = i
        k = data[i]
        i += 1
        if k in QUESTIONS:
            # The engine waits immediately after issuing a selection.
            i = len(data)
        elif k in FIXED:
            i += FIXED[k]
        elif k in COUNTED:
            i += 2+data[i+1]*COUNTED[k]
        elif k==31:
            i += 3+data[i+2]*7
        elif k==83:
            i += 1+data[i]*4
        elif k==162:
            i += 1
            for _ in range(2):
                i += 4
                for slots,extra in ((7,2),(8,1)):
                    for _ in range(slots):
                        i += 1+extra*bool(data[i])
                i += 6
            i += 1+data[i]*15
        elif k in (163,164):
            i += 3+struct.unpack_from('<H',data,i)[0]
        else:
            raise RuntimeError(f'未支持的引擎消息 {k}，已停止')
        if i>len(data):
            raise RuntimeError(f'引擎消息 {k} 不完整')
        yield data[start:i]
