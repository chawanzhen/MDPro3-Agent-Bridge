"""Drive a live-file headless duel: submit one answer, then wait for the next window.

用法：
  python drive.py <run_name>                              只看当前窗口
  python drive.py <room> --seat Gemini --ready            确认准备并等本席窗口
  python drive.py <run_name> --answer - [--wait 90]        从标准输入提交并等下一个窗口

窗口 JSON 里的 id 是引擎当前的 decision.id；提交时必须带同一个 id 和 reason。
"""
import argparse
import json
import os
import secrets
import sys
import tempfile
import time
from pathlib import Path

from compact_requests import delta_view, view_base
from local_paths import reserved_name

BASE = Path(__file__).resolve().parent
ROOMS = BASE/'rooms'


def named_room(name):
    if (not 1 <= len(name) <= 60 or name.strip() != name or reserved_name(name)
            or any(not c.isalnum() and c not in ' _-·' for c in name)):
        raise ValueError('请使用 1 至 60 个中英文、数字、空格、下划线、连字符或间隔号作为房名')
    path = ROOMS/name
    if path.resolve().parent != ROOMS.resolve() or path.is_symlink() or path.is_junction():
        raise ValueError('房间目录不可重定向')
    return path


def read_json(path, default=None):
    try:
        return json.loads(path.read_text(encoding='utf-8', errors='replace'))
    except Exception:
        return default


def write_atomic(path, value, *, replace=False):
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, suffix='.tmp', delete=False) as temp:
        temporary = Path(temp.name)
        json.dump(value, temp, ensure_ascii=False)
    try:
        # Link publishes a complete file and refuses to replace a pending answer.
        if replace:
            temporary.replace(path)
        else:
            path.hardlink_to(temporary)
    finally:
        temporary.unlink(missing_ok=True)


def first_read(out, decision, *, state=None):
    path = out / 'read.json'
    seen = read_json(path, {})
    identity = {'id':decision['id'], 'opened_utc_ms':decision.get('opened_utc_ms')}
    if isinstance(seen,dict) and all(seen.get(key) == value for key,value in identity.items()):
        return seen.get('read_utc_ms')
    if state:
        now = time.time_ns() // 1_000_000
        record = {**identity,'read_utc_ms':now}
        if state.get('player') and decision.get('opened_utc_ms') is not None:
            record['base'] = view_base(state)
        write_atomic(path, record, replace=True)
        return now


def terminal(out, room):
    # A seat can receive MSG_WIN before the native replays and peer result arrive.
    root = out.parent if room else out
    inactive = room and (not room.get('room_id') or not (root/room['room_id']).is_file())
    if (root/'result.json').is_file():
        result = read_json(out/'result.json')
        if result:
            return {'finished':result}
    error = read_json(root/'error.json')
    if error or (room and room.get('phase') == 'stopped'):
        return {'phase':'stopped', 'error':error}
    if inactive:
        return {'phase':'stale', 'error':'房间进程已退出或是旧版房间，不能再提交'}


def emit(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def public_snapshot(out):
    active = any(out.glob('room-*.active'))
    snapshot = read_json(out/'public.json')
    if snapshot and not active and snapshot.get('phase') not in ('finished','stopped'):
        snapshot['phase'] = 'stale'
    return snapshot


def list_rooms():
    rooms = []
    for folder in sorted(ROOMS.glob('*')):
        if not folder.is_dir() or folder.is_symlink() or folder.is_junction():
            continue
        snapshot = public_snapshot(folder)
        if snapshot and snapshot['phase'] in ('waiting','starting','playing'):
            rooms.append({key:snapshot[key] for key in ('name','players','first','ready','phase','fixture')})
    return rooms


def watch(out, follow):
    previous = None
    while True:
        snapshot = public_snapshot(out)
        if not snapshot:
            raise SystemExit('找不到该房间的公开观战状态')
        if snapshot != previous:
            print(json.dumps(snapshot,ensure_ascii=False),flush=True)
            previous = snapshot
        if not follow or snapshot['phase'] in ('stopped','stale','finished'):
            return
        time.sleep(.2)


def compact(state):
    current = state.get('current') or {}
    decision = state.get('decision') or {}
    choices = decision.get('choices') or []
    view = {
        'turn': current.get('turn'),
        'phase': current.get('phase'),
        'active': current.get('active'),
        'lp': current.get('lp'),
        'chain': current.get('chain'),
        'cards': current.get('cards'),
        'recent': current.get('recent'),
        'id': decision.get('id'),
        'kind': decision.get('kind'),
        'prompt': decision.get('prompt'),
        'hint': decision.get('hint'),
    }
    if state.get('player'):
        view['player'] = state['player']
    if choices:
        view['choices'] = [f'[{index}] {label}' for index, label in enumerate(choices)]
    for key in ('auth', 'min', 'max', 'multiselect', 'already', 'place_count', 'place_card', 'hint_id', 'effect_id', 'summon',
                'timing', 'effect_ids', 'key_count', 'pass_options', 'attack_ref', 'question', 'finishable', 'cancelable',
                'opened_ms', 'opened_utc_ms', 'engine_advance_ms', 'declare'):
        if key in decision:
            view[key] = decision[key]
    if current.get('targets'):
        view['targets'] = current['targets']
    if state.get('plan_stopped'):
        view['plan_stopped'] = state['plan_stopped']
    if decision.get('ordering'):
        view['ordering'] = True
        view['note'] = '用 order 提交：候选编号按你想要的顺序，例如 [2,0,1]'
    if decision.get('sum'):
        view['sum'] = decision['sum']
        view['note'] = '用 indices 提交可选素材编号'
    if decision.get('place_count',1)>1:
        view['note'] = '用 indices 按顺序提交 place_count 个不同位置的候选编号'
    if decision.get('manual_packet') or decision.get('declare'):
        if decision.get('manual_packet'):
            view['manual_packet'] = True
        view['raw'] = decision.get('raw')
    return view


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('run_name',nargs='?')
    parser.add_argument('--room',type=named_room,help='指定已创建的房名')
    parser.add_argument('--join',type=named_room,help='按房名接管本席并确认准备')
    parser.add_argument('--list',action='store_true',help='列出活动的具名房间')
    parser.add_argument('--watch',action='store_true',help='只读取公开观战状态')
    parser.add_argument('--follow',action='store_true',help='持续输出变化的公开状态，直至终局')
    parser.add_argument('--seat', type=str.lower, help='双席房间内的本席名称')
    reply = parser.add_mutually_exclusive_group()
    reply.add_argument('--ready', action='store_true', help='确认本席已准备，等待双方就绪')
    reply.add_argument('--answer', help='JSON string, or - for UTF-8 stdin')
    reply.add_argument('--answer-file', type=Path, help='Read an answer from a JSON file')
    parser.add_argument('--after', type=int, default=-1, help='只报告 id 大于它的窗口')
    parser.add_argument('--delta', action='store_true', help='相对已提交的 --after 或本次回答返回增量')
    parser.add_argument('--stream',action='store_true',help='持续接管本席，逐行收发 JSON，自动增量读题')
    parser.add_argument('--wait', type=float, default=120.0)
    args = parser.parse_args()
    if args.stream and (args.list or args.watch or args.answer is not None or args.answer_file or args.wait<=0):
        parser.error('--stream 只用于持续读写本席，不能合并单次答题、观战或零等待')

    if sum(bool(x) for x in (args.run_name,args.room,args.join,args.list)) != 1:
        parser.error('请选择运行目录、--room 房名、--join 房名或 --list 中的一项')
    if args.follow and not args.watch:
        parser.error('--follow 须与 --watch 一起使用')
    if args.list or args.watch:
        if (args.seat or args.ready or args.join or args.answer is not None or args.answer_file
                or args.delta or args.after != -1 or (args.watch and args.list)):
            parser.error('观战和房间列表只允许读取公开信息')
        if args.list:
            return emit({'rooms':list_rooms()})
    out = args.room or args.join or (BASE / args.run_name).resolve()
    if args.watch:
        return watch(out,args.follow)
    bound = os.environ.get('MDPRO3_SEAT_DIR')
    if bound is not None:
        seat = Path(bound)
        target = out / args.seat if args.seat else out
        if (not seat.is_absolute() or seat.name.lower() not in ('gpt','deepseek','gemini')
                or seat.is_symlink() or seat.is_junction() or target.resolve()!=seat.resolve()):
            parser.error('当前终端已绑定其他房间或席位，请核对 MDPRO3_SEAT_DIR')
    if args.join:
        if not args.seat or args.answer is not None or args.answer_file:
            parser.error('--join 须指定 --seat，不能同时提交决策')
        deadline = time.monotonic() + args.wait
        while not (out/'room.json').is_file():
            if time.monotonic() >= deadline:
                return emit({'phase':'not_created','timeout':True})
            time.sleep(.1)
        args.wait = max(0,deadline-time.monotonic())
        args.ready = True
    if args.room and not args.seat:
        parser.error('请指定 --seat 或 --watch')
    room = None
    if not args.seat and (out.parent/'room.json').is_file():
        args.seat = out.name.lower()
        out = out.parent
    if args.seat or (out/'room.json').is_file():
        room = read_json(out/'room.json')
        if not room or args.seat not in room.get('controllers', {}):
            raise SystemExit('请在房间目录用 --seat 指定本局的参赛者')
        if (out / args.seat).is_symlink() or (out / args.seat).is_junction():
            raise SystemExit('席位目录不可重定向')
        out = out / args.seat
    elif args.ready:
        raise SystemExit('--ready 仅用于双席房间')
    if not out.is_dir():
        raise SystemExit(f'运行目录不存在: {out}')

    if end := terminal(out, room):
        return emit(end)
    if room and not args.ready and room['phase'] == 'waiting' and read_json(out/'ready.json') != {
            'seat':args.seat, 'room_id':room['room_id']}:
        return emit({'phase':'waiting','ready_required':args.seat,'first':room['first']})
    if args.ready:
        ready = {'seat':args.seat, 'room_id':room['room_id']}
        path = out/'ready.json'
        if read_json(path) != ready:
            if room['phase'] != 'waiting':
                raise SystemExit('本局已过准备阶段')
            write_atomic(path, ready, replace=True)
        if args.wait == 0 and not args.stream:
            return emit({'ready':args.seat, 'first':room['first']})

    submitted = None
    if args.answer is not None or args.answer_file is not None:
        raw = (args.answer_file.read_text(encoding='utf-8-sig') if args.answer_file else
               sys.stdin.buffer.read().decode('utf-8-sig') if args.answer == '-' else args.answer)
        try:
            payload = parse_answer(raw)
            submitted = submit(out, room, payload)
        except ValueError as error:
            raise SystemExit(str(error)) from None
        args.after = max(args.after, payload['id'])
        if args.wait == 0:
            return emit({'queued':payload['id']})
    if args.stream:
        return stream(out, room, args.after)
    view = next_window(out,room,args.after,args.delta,args.wait,submitted)
    if view.get('timeout'):
        if args.ready:
            view['ready'] = args.seat
        if submitted is not None:
            view['submitted'] = payload['id']
    emit(view)


def parse_answer(raw):
    payload = json.loads(raw)
    if isinstance(payload,list):
        if len(payload) not in (3,4,5) or type(payload[1]) is not int:
            raise ValueError('短回复格式为 [题号,候选编号,"理由"]，可追加明确的后续授权')
        answer = {'id':payload[0],'choice':payload[1],'reason':payload[2]}
        if len(payload)>3:
            spec = payload[3]
            if isinstance(spec,list):
                if (len(payload)!=4 or len(spec) not in (2,3) or spec[0]!='过'
                        or not all(isinstance(s,str) and s for s in spec[1:])):
                    raise ValueError('放行须明确写出 ["过",时点名称]，最多两个时点')
                answer['pass_next'] = spec[1:]
            elif isinstance(spec,(str,dict)):
                answer['follow'] = spec
            else:
                raise ValueError('无效的后续授权')
        if len(payload)==5:
            if not isinstance(spec,str) or not isinstance(payload[4],list):
                raise ValueError('攻击放行需要指定攻击对象与放行窗口')
            answer['attack_pass'] = payload[4]
        return answer
    if not isinstance(payload,dict):
        raise ValueError('请发送 JSON 对象或单选短回复')
    return payload


def submit(out, room, payload, *, stream_cache=None):
    if not isinstance(payload.get('reason'), str) or not payload['reason'].strip():
        raise ValueError('提交必须带 reason')
    state = read_json(out / 'state.json', {})
    current = state.get('decision') or {}
    if (state.get('phase') != 'decision' or type(payload.get('id')) is not int
            or payload['id'] != current.get('id')):
        raise ValueError('提交的 id 不对应当前待决策窗口')
    if room and (read_json(out.parent/'room.json',{}).get('phase') != 'playing'
                 or out.name.lower() != state.get('player','').lower()):
        raise ValueError('席位或房间状态不匹配')
    if 'follow' in payload and current.get('kind') not in (10,11,15,18):
        raise ValueError('本题不能追加 follow，请重新判断当前选项')
    if 'materials' in payload and 'materials' not in current.get('auth',{}):
        raise ValueError('本题未开放联合选择，请逐张判断')
    if stream_cache is not None:
        if stream_cache['decision'] != current or stream_cache['base'] != view_base(state):
            raise ValueError('本席窗口已变化，请重读')
        read_at = stream_cache['read_at']
    else:
        read_at = first_read(out, current)
    if read_at is not None:
        payload['read_utc_ms'] = read_at
    submitted = time.time_ns() // 1_000_000
    payload['submitted_utc_ms'] = submitted
    try:
        write_atomic(out / 'choice.json', payload)
    except FileExistsError:
        raise ValueError('仍有一条 choice.json 等待引擎消费') from None
    return submitted


def next_window(out, room, after, delta, wait, submitted, *, stream_cache=None):
    start = time.monotonic()
    deadline = start + wait
    while True:
        if end := terminal(out, room):
            return end
        state = read_json(out / 'state.json')
        if state:
            if state.get('phase') in ('blocked','stopped'):
                return {'phase':state['phase'], 'error':read_json(out.parent/'error.json') if room else None}
            decision = state.get('decision') or {}
            if decision.get('id') is not None and (decision['id'] > after
                                                   or (delta and decision['id'] < after)):
                view = compact(state)
                warning = read_json(out/'warning.json', {})
                if warning.get('id') == decision['id']:
                    view['warning'] = warning
                if delta:
                    cached = stream_cache if stream_cache is not None else read_json(out/'read.json')
                    view = delta_view(view,state,cached.get('base') if isinstance(cached,dict) else None,
                                      after,stream=stream_cache is not None)
                view['read_utc_ms'] = first_read(out, decision, state=state)
                if stream_cache is not None:
                    stream_cache.update(base=view_base(state),decision=decision,read_at=view['read_utc_ms'])
                return view
        if state and (state.get('decision') or {}).get('id') == after:
            error = read_json(out / 'choice-error.json', {})
            if error.get('prompt_id') == after and error.get('at_utc_ms', -1) >= (submitted or 0):
                return {'choice_error':error}
        now = time.monotonic()
        if now >= deadline:
            return {'timeout':True, 'phase':(state or {}).get('phase')}
        # Briefly poll faster after a submission, then back off during the other seat's turn.
        time.sleep(.005 if submitted and now-start < .12 else .025)


def stream(out, room, after):
    # Bind deltas to this seat and process. Reconnect starts with a full view.
    cache = {}
    submitted = error = None
    while True:
        view = next_window(out,room,after,True,float('inf'),submitted,stream_cache=cache)
        if 'choice_error' in view:
            error = view['choice_error']
            after, submitted = -1, None
            continue
        if 'id' not in view:
            print(json.dumps(view,ensure_ascii=False,separators=(',',':')),flush=True)
            return
        for key in ('read_utc_ms','opened_utc_ms','opened_ms','engine_advance_ms'):
            view.pop(key,None)
        if error is not None:
            view['choice_error'] = error
        ticket = f"{view['id']}-{secrets.token_hex(3)}"
        view['reply_to'] = ticket
        print(json.dumps(view,ensure_ascii=False,separators=(',',':')),flush=True)
        output_at = time.time_ns() // 1_000_000
        line = sys.stdin.readline()
        input_at = time.time_ns() // 1_000_000
        if not line:
            return
        after, submitted, error = -1, None, None
        if line.strip() == '?':
            continue
        try:
            payload = parse_answer(line)
            if payload.get('id') != ticket:
                raise ValueError('请用本题的 reply_to 作答')
            payload['id'] = view['id']
            payload.update(stream_output_utc_ms=output_at,stream_input_utc_ms=input_at)
            if terminal(out,room):
                continue
            submitted = submit(out,room,payload,stream_cache=cache)
            after = view['id']
        except ValueError as exc:
            error = {'error':str(exc),'prompt_id':view['id']}


if __name__ == '__main__':
    main()
