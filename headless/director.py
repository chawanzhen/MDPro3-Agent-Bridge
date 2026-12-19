"""Offline, full-information scripted exhibitions. Never connected to a live room."""
import argparse
import hashlib
import json
from contextlib import ExitStack
from pathlib import Path

from lesson import LessonSeat
from lesson_core import Core, QUESTIONS, check_keys, integer, prepare
from lesson_replay import LessonReplay, import_replay, CLIENTS
from session import write_json

ORDER = """
local function order(tp,ids)
    local used=Group.CreateGroup()
    for i=#ids,1,-1 do
        local g=Duel.GetMatchingGroup(Card.IsCode,tp,LOCATION_DECK,0,used,ids[i])
        local tc=g:GetFirst()
        if not tc then error('missing deck card '..ids[i]) end
        used:AddCard(tc)
        Duel.MoveSequence(tc,SEQ_DECKTOP)
    end
end
local e=Effect.GlobalEffect()
e:SetType(EFFECT_TYPE_FIELD+EFFECT_TYPE_CONTINUOUS)
e:SetCode(EVENT_ADJUST)
local done={}
e:SetOperation(function()
    local t=Duel.GetTurnCount()
    if done[t] then return end
    done[t]=true
"""


def orders(group, cards):
    check_keys(group, ('a','b'))
    for key, ids in group.items():
        if not isinstance(ids,list) or len(ids)>255 or any(type(i)!=int or i not in cards for i in ids):
            raise ValueError(f'{key} 牌序须为有效卡号列表')
        yield key, ids


def staging(doc, cards):
    check_keys(doc, ('scene','top','turns','steps','control'))
    scene = prepare(doc['scene'],cards)[0]
    if scene['mode']!='demo':
        raise ValueError('导演模式仅接受全明牌 demo')
    for key, ids in orders(doc.get('top',{}),cards):
        deck = scene[key]['deck']
        chosen = []
        for code in ids:
            card = next((x for x in deck if x['card']==code),None)
            if not card:
                raise ValueError(f'{key} 剩余主卡组中没有足够的 {code}')
            deck.remove(card)
            chosen.append(card)
        deck.extend(reversed(chosen))
    scene, expected, script = prepare(scene,cards)
    # Debit the owner's YDK first. Only face-up main monster zones can be transferred.
    original = set(expected)
    for move in doc.get('control',[]):
        check_keys(move, ('owner','from','to'))
        owner = ('a','b').index(move['owner'])
        side = 1-owner
        src = owner,4,integer(move['from'],0,4)
        dst = side,4,integer(move['to'],0,4)
        if src not in original or src not in expected or expected[src][1]==8 or dst in original or dst in expected:
            raise ValueError('控制权转移需要原主人的表侧怪兽和对方空置的主怪兽区')
        code = expected[src][0]
        expected[dst] = expected.pop(src)
        script = script.replace(f'Debug.AddCard({code},{owner},{owner},4,{src[2]},'.encode(),
                                f'Debug.AddCard({code},{owner},{side},4,{dst[2]},'.encode())
        control = f"""do
local c=Duel.GetFieldCard({side},LOCATION_MZONE,{dst[2]})
local e=Effect.CreateEffect(c)
e:SetType(EFFECT_TYPE_SINGLE)
e:SetCode(EFFECT_SET_CONTROL)
e:SetProperty(EFFECT_FLAG_CANNOT_DISABLE)
e:SetValue({side})
e:SetReset(RESET_EVENT+RESETS_STANDARD)
c:RegisterEffect(e)
end
Debug.ReloadFieldEnd()"""
        script = script.replace(b'Debug.ReloadFieldEnd()',control.encode())
    script = script.replace(b'DUEL_ATTACK_FIRST_TURN',b'DUEL_PSEUDO_SHUFFLE')
    lua = [ORDER]
    for turn, group in doc.get('turns',{}).items():
        t = integer(int(turn),2,65535)
        if str(t)!=turn:
            raise ValueError('回合号须使用十进制正整数')
        lua.append(f'if t=={t} then')
        for key, ids in orders(group,cards):
            lua.append(f"order({'ab'.index(key)},{{{','.join(map(str,ids))}}})")
        lua.append('end')
    lua.append('end)\nDuel.RegisterEffect(e,0)')
    return scene, expected, script+'\n'.join(lua).encode()


class DirectorSeat(LessonSeat):
    def status(self, state):
        pass  # No live choice files or status broadcasts.


def decide(seat, msg, steps, n, out):
    seat.game(msg)
    p = seat.pending
    labels = p['choices']
    context = labels,seat.chain,seat.lp,seat.phase,seat.field
    digest = hashlib.sha256(msg+repr(context).encode()).hexdigest()[:24]
    prefix = [seat.turn,seat.player_name,msg[0],digest]
    step = steps[n] if n<len(steps) else []
    try:
        if len(step)!=5 or step[:4]!=prefix:
            raise ValueError('缺少指令或窗口变化')
        choice = step[4]
        names = choice if isinstance(choice,list) else [choice]
        if any(labels.count(name)!=1 for name in names):
            raise ValueError('选项不存在或不唯一')
        indices = [labels.index(name) for name in names]
        command = {'id':p['id'],'reason':f'导演脚本第 {n+1} 步'}
        if isinstance(choice,list):
            if msg[0] not in (15,23,25) and p.get('place_count',1)<=1:
                raise ValueError('该窗口不支持列表')
            command['order' if msg[0]==25 else 'indices'] = indices
        else:
            command['choice'] = indices[0]
        seat.reply = None
        seat.answer(command,'director')
        return seat.reply
    except ValueError as exc:
        window = dict(number=n+1,template=prefix+[None],choices=labels,
                      state=seat.public_state(),hint=p['hint'],previous=step,error=str(exc))
        if p.get('place_count',1)>1:
            window['place_count'] = p['place_count']
        write_json(out/'next.json',window)
        raise ValueError(f'第 {n+1} 步停止，见 {out/"next.json"}') from exc


def run(doc, out):
    host = Core(doc,setup=staging)
    steps = doc.get('steps',[])
    out.mkdir(parents=True,exist_ok=False)
    teacher = out/'teacher'
    teacher.mkdir()
    write_json(teacher/'scene.json',host.scene)
    write_json(teacher/'director.json',{**doc,'scene':host.scene,'top':{}})
    replay = LessonReplay()
    n = 0
    with ExitStack() as stack:
        stack.enter_context(host.duel())
        seats = [DirectorSeat(teacher/key,i,host) for i,key in enumerate('ab')]
        for seat in seats:
            for f in (seat.wire,seat.cards,seat.decisions):
                stack.callback(f.close)
        for msg in host.messages():
            replay.record(host,msg)
            k = msg[0]
            if k==5:
                if n!=len(steps):
                    raise ValueError(f'提前终局，尚余 {len(steps)-n} 步')
                result = dict(turns=seats[0].turn,winner=('a','b','draw')[msg[1]],
                              lp=[max(0,v) for v in seats[0].lp],reason=msg[2],steps=n)
                replay.save(teacher,msg[2])
                write_json(out/'result.json',result)
                write_json(out/'room.json',dict(lesson='demo',director=True,phase='finished'))
                return result
            if k in (1,132,140):
                raise ValueError(f'已执行 {n} 步，引擎拒绝指令或暂不支持该窗口 {k}')
            if k==16 and len(msg)==12 and msg[2]==0:
                host.respond(b'\xff'*4)
            elif k in QUESTIONS:
                seat = seats[msg[2] if k==23 else msg[1]]
                seat.refresh(host.field())
                host.respond(decide(seat,msg,steps,n,out))
                n += 1
            else:
                for seat in seats:
                    if k!=2 or msg[2]==seat.me:
                        seat.game(msg)
                        seat.replay.clear()
    raise RuntimeError('引擎退出，未报告胜负')


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('script',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--import-replay',choices=CLIENTS)
    args = parser.parse_args()
    try:
        print(run(json.loads(args.script.read_text('utf-8-sig')),args.out))
        if args.import_replay:
            print(import_replay(args.out,args.import_replay))
    except (ValueError,RuntimeError,OSError) as exc:
        parser.error(str(exc))
