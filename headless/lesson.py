"""Independent scenario host for MDPro3. Run one lesson per process, without a server."""
import argparse
import hashlib
import json
import os
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

from drive import read_json
from lesson_core import Core, QUESTIONS
from lesson_replay import CLIENTS, LessonReplay, import_replay
from pvp_room import PublicTable
from session import POSITIONS, Session, u32, write_json

PLAYERS = ('a','b')


def visible(loc, card, me, demo):
    side,zone,_ = loc
    return zone!=1 and (side==me or (demo and zone!=64)
                        or zone in (4,8,16,32,64) and bool(card.get('position',0)&5))


def private_prompt(msg, field, me, demo):
    """The raw core has no server filtering. Redact before decoding, including raw manual packets."""
    if demo:
        return msg
    data = bytearray(msg[1:])
    kind = msg[0]

    def group(offset, width):
        count = data[offset]
        p = offset+1
        for _ in range(count):
            loc = tuple(data[p+4:p+7])
            if loc[0]!=me and not visible(loc,field.get(loc,{}),me,False):
                data[p:p+4] = bytes(4)
            p += width
        return p

    if kind in (15,20):
        group(4,8)
    elif kind==26:
        group(group(5,8),8)
    elif kind==23:
        group(group(8,11),11)
    elif kind in (21,25):
        group(1,7)
    elif kind==22:
        group(5,9)
    return bytes([kind])+data


class LessonSeat(Session):
    def __init__(self, output, me, core):
        # Use the observation-only decoder. Lesson policy below owns every submission.
        super().__init__(output,0,True,names=core.names)
        self.publish_live_status = False
        self.me = me
        self.player_name = PLAYERS[me]
        self.opponent_name = PLAYERS[1-me]
        self.live_source = f'{self.player_name} lesson controller'
        self.lp = [core.scene[key]['lp'] for key in PLAYERS]
        self.demo = core.scene['mode']=='demo'
        self.reply = None
        self.start = time.perf_counter()

    def refresh(self, field):
        self.field = {loc:dict(card) if visible(loc,card,self.me,self.demo)
                      else {'code':0,'position':card['position']} for loc,card in field.items()}

    def public_state(self):
        state = super().public_state()
        cards = {}
        for side in (0,1):
            for zone in (1,2,64):
                name = self.where((side,zone,0))[:-1]
                cards[name+'数量'] = sum(loc[:2]==(side,zone) for loc in self.field)
        for loc,c in sorted(self.field.items()):
            zone = loc[1]
            if zone==1 or (zone in (2,64) and not c['code']):
                continue
            pos = c['position']
            label = self.label(c['code']) if c['code'] else '未知'
            if zone==4:
                label += ' '+POSITIONS.get(pos,'')
                if c['code']:
                    label += f' {c["atk"]}/{c["def"]}'
            if zone in (8,32,64):
                label += ' 正面' if pos&5 else ' 里侧'
            cards[self.where(loc)] = label
        state['cards'] = cards
        state['mode'] = 'demo' if self.demo else 'exam'
        return state

    def status(self, state):
        if state=='probe':
            self.pending.pop('pass_options',None)
            self.pending.pop('attack_ref',None)
            state = 'decision'
        super().status(state)

    def answer(self, command, source, **kwargs):
        if isinstance(command,dict):
            if set(command) - {'id','reason','choice','indices','order','packet','read_utc_ms','submitted_utc_ms',
                               'stream_output_utc_ms','stream_input_utc_ms'}:
                raise ValueError('教学局只接受当前窗口的明确选择，不支持跨窗口授权')
            if 'packet' in command and not 1<=len(bytes.fromhex(command['packet']))<=64:
                raise ValueError('回答必须为 1 至 64 字节')
        super().answer(command,source,**kwargs)

    def send(self, kind, data=b''):
        self.reply = data

    def ask(self, msg, output, retry=False):
        self.reply = None
        if retry:
            self.observed.append('引擎拒绝上一条回复，请重新选择')
        if msg[0]==16 and len(msg)==12 and msg[2]==0 and not retry:
            # An empty chain window has exactly one wire reply, -1.
            self.prompt_id += 1
            self.log(self.decisions,source='mechanical-unique',prompt_id=self.prompt_id,kind=16,
                     legal=['不连锁'],choice='不连锁',wire_reply='ffffffff',reason='没有连锁候选')
            return b'\xff'*4
        if msg[0] in (132,140):
            self.prompt_id += 1
            title = '猜拳' if msg[0]==132 else '宣言种族'
            hint = '请用 packet 提交原生回复'
            if msg[0]==140:
                mask = u32(msg,3)
                available = [f'{self.strings.get(1020+i,i)}={1<<i}' for i in range(32) if mask & (1<<i)]
                hint = f'选 {msg[2]} 种，合并位掩码后用 packet 提交四字节小端整数。'+ ' '.join(available)
            self.pending = dict(id=self.prompt_id,kind=msg[0],prompt=title,hint=hint,raw=msg,
                                opened=time.perf_counter(),opened_utc_ms=time.time_ns()//1_000_000,
                                opened_ms=round((time.perf_counter()-self.origin)*1000,2),
                                engine_advance_ms=None,choices=[],options=[],manual_packet=True)
            self.status('decision')
        else:
            self.game(private_prompt(msg,self.field,self.me,self.demo))
        while self.pending:
            if (output/'finish.request').exists():
                return None
            if not self.consume_choice():
                time.sleep(self.choice_poll_delay())
        if self.reply is None:
            raise RuntimeError('窗口未生成明确回复')
        return self.reply


def scene_id(scene):
    raw = json.dumps(scene,sort_keys=True,separators=(',',':')).encode()
    return hashlib.sha256(raw).hexdigest()


def play(core, seats, table, replay):
    output = table.output
    previous = None
    for msg in core.messages():
        replay.record(core,msg)
        k = msg[0]
        if k in QUESTIONS or k==1 or k==5:
            field = core.field()
            for seat in seats:
                seat.refresh(field)
            table.publish(counts={key:{name:sum(loc[:2]==(side,zone) for loc in field)
                                       for name,zone in (('deck',1),('hand',2),('extra',64))}
                                  for side,key in enumerate(PLAYERS)})
            table.observe(seats[0],b'\x06')
            if k==5:
                return (PLAYERS[msg[1]] if msg[1]<2 else 'draw'),msg[2]
            if k!=1:
                previous = msg
            if not previous:
                raise RuntimeError('引擎请求重试但没有可重试的窗口')
            side = previous[2] if previous[0]==23 else previous[1]
            if side not in (0,1):
                raise RuntimeError('未知决策席位')
            seats[1-side].status('running')
            reply = seats[side].ask(previous,output,retry=k==1)
            if reply is None:
                return None,'teacher_finish'
            core.respond(reply)
        else:
            for seat in seats:
                if k==2 and msg[2]!=seat.me:
                    continue
                if k in (30,42) or k==31 and msg[1]==seat.me:
                    p = 4 if k==31 else 3
                    seat.observed.append('确认 '+ '、'.join(seat.label(u32(msg,i)) for i in range(p,len(msg),7)))
                seat.game(msg)
                seat.replay.clear()
            if k in (70,74):
                table.observe(seats[0],msg)
    raise RuntimeError('原生引擎退出，未报告胜负')


def start(core, output):
    output = output.resolve()
    output.mkdir(parents=True,exist_ok=False)
    teacher = output/'teacher'
    teacher.mkdir()
    write_json(teacher/'scenario.json',core.scene)
    (teacher/'scenario.sha256').write_text(scene_id(core.scene),encoding='ascii')
    with ExitStack() as stack:
        marker = stack.enter_context(tempfile.NamedTemporaryFile(dir=output,prefix='room-',suffix='.active'))
        table = PublicTable(output)
        room = dict(name=output.name,room_id=Path(marker.name).name,pid=os.getpid(),phase='playing',
                    players=PLAYERS,first='a',ready=[],fixture=False,lesson=core.scene['mode'],
                    controllers={key:str(output/key/'state.json') for key in PLAYERS})
        try:
            stack.enter_context(core.duel())
            seats = []
            for i,key in enumerate(PLAYERS):
                seat = LessonSeat(output/key,i,core)
                for handle in (seat.cards,seat.wire,seat.decisions):
                    stack.callback(handle.close)
                seats.append(seat)
            table.publish(lesson=room['lesson'])
            table.update_room(room)
            print(f"教学局 {room['lesson']}  {output}  席位 a / b",flush=True)
            replay = LessonReplay()
            winner,reason = play(core,seats,table,replay)
            elapsed = round(time.perf_counter()-seats[0].start,3)
            replay.save(teacher,reason)
            result = dict(winner=winner,reason=reason,turn=seats[0].turn,elapsed_s=elapsed)
            for seat in seats:
                seat.pending = None
                seat.winner = {**result,**seat.public_state()}
                write_json(seat.output/'result.json',seat.winner)
                seat.status('finished')
            room['phase'] = 'finished'
            table.update_room(room,result)
            write_json(output/'result.json',{**table.view,'reason':reason})
            return result
        except (Exception,KeyboardInterrupt) as exc:
            write_json(teacher/'error.json',{'error':str(exc) or 'Interrupted'})
            write_json(output/'error.json',{'error':'教学局已停止，请由出题端检查 teacher/error.json'})
            room['phase'] = 'stopped'
            table.update_room(room)
            raise


def read_scene(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def saved_scene(run):
    if read_json(run/'room.json',{}).get('lesson') not in ('demo','exam'):
        raise ValueError('只能操作教学局目录')
    scene = read_scene(run/'teacher/scenario.json')
    if scene_id(scene)!=(run/'teacher/scenario.sha256').read_text(encoding='ascii'):
        raise ValueError('教学存档已改变，请以新题启动')
    return scene


def finish(run):
    saved_scene(run)
    room = read_json(run/'room.json')
    if room['phase']!='playing' or not (run/room['room_id']).is_file():
        raise ValueError('教学局未运行')
    (run/'finish.request').touch()
    for _ in range(250):
        if result:=read_json(run/'result.json'):
            return result
        if (run/'error.json').exists():
            break
        time.sleep(.02)
    raise RuntimeError('教学局未正常结束，请检查其进程和日志')


def compare(runs):
    digest = None
    rows = []
    for run in runs:
        current = scene_id(saved_scene(run))
        if digest and current!=digest:
            raise ValueError('初始场面、模式或种子不相同，不能作为同题分支比较')
        digest = current
        result = read_json(run/'result.json')
        if not result:
            raise ValueError(f'请先结束分支 {run}')
        rows.append({'run':str(run),**{k:result[k] for k in
                     ('winner','reason','turn','duel_phase','active','lp','counts','cards','chain','elapsed_s')}})
        if len(rows)>1:
            rows[-1]['lp_vs_first'] = {k:result['lp'][k]-rows[0]['lp'][k] for k in PLAYERS}
    return {'same_scenario':True,'branches':rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest='cmd',required=True)
    for name in ('check','start','restart','finish'):
        sub = cmds.add_parser(name)
        sub.add_argument('path',type=Path)
        if name in ('start','restart'):
            sub.add_argument('--out',type=Path,required=True)
            sub.add_argument('--import-replay',choices=CLIENTS,help='结束后将全信息回放导入指定客户端')
    sub = cmds.add_parser('import-replay',help='导入已结束教学局的全信息回放')
    sub.add_argument('path',type=Path)
    sub.add_argument('--client',choices=CLIENTS,default='main')
    cmds.add_parser('compare').add_argument('runs',nargs='+',type=Path)
    args = parser.parse_args()
    if args.cmd=='import-replay':
        result = {'imported':str(import_replay(args.path,args.client))}
    elif args.cmd=='compare':
        if len(args.runs)<2:
            parser.error('比较至少需要两个教学局')
        result = compare(args.runs)
    elif args.cmd=='finish':
        result = finish(args.path)
    else:
        from session import GAME, RUNTIME
        from compatibility import require_current
        from setup_runtime import check_runtime
        require_current(GAME,RUNTIME,full=False)
        check_runtime(RUNTIME)
        core = Core(saved_scene(args.path) if args.cmd=='restart' else read_scene(args.path))
        if args.cmd=='check':
            with core.duel():
                result = {'mode':core.scene['mode'],'verified_cards':len(core.expected),'seed':core.scene['seed']}
        else:
            result = start(core,args.out)
            if args.import_replay:
                result['imported'] = str(import_replay(args.out,args.import_replay))
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
