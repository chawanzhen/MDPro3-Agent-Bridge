"""Local host dashboard. No seat state, decisions or memory contents."""
import os
import re
import shutil
from pathlib import Path

import drive
from compatibility import version_hint
from lesson_replay import import_replay
from studio_backup import RUN, SCENE, safe

PLAYERS = {'gpt':'GPT','deepseek':'DeepSeek','gemini':'Gemini'}


def rooms(owner=None):
    result = []
    if drive.ROOMS.is_symlink() or drive.ROOMS.is_junction():
        return result
    for folder in sorted(drive.ROOMS.glob('*')):
        if not folder.is_dir() or folder.is_symlink() or folder.is_junction() or (folder/'public.json').is_symlink():
            continue
        active = any(folder.glob('room-*.active'))
        if not active and folder.name!=owner:
            continue
        view = drive.read_json(folder/'public.json')
        if not isinstance(view,dict):
            continue
        ended = view.get('phase') in ('finished','stopped')
        if ended and folder.name!=owner:
            continue
        if not ended and (not active or view.get('phase') not in ('waiting','starting','playing')):
            continue
        players = view.get('players')
        if not isinstance(players,list) or len(players)!=2 or any(not isinstance(p,str) or p not in PLAYERS for p in players):
            continue
        if not isinstance(view.get('ready'),list) or any(not isinstance(view.get(k,{}),dict) for k in ('lp','cards')):
            continue
        seats = []
        for key in players:
            name = PLAYERS[key]
            lp = (view.get('lp') or {}).get(name)
            board = (view.get('cards') or {}).get(name,{})
            if not isinstance(board,dict):
                board = {}
            cards = {slot:label for slot,label in board.items()
                     if re.fullmatch(r'[MSGB][0-9]+',slot) and isinstance(label,str)}
            seats.append(dict(name=name,ready=key in view.get('ready',[]),first=name==view.get('first'),
                              active=name==view.get('active'),lp=lp if type(lp) is int else None,cards=cards))
        chain = [dict(player=c['player'],card=c['card']) for c in (view.get('chain') if isinstance(view.get('chain'),list) else [])
                 if isinstance(c,dict) and c.get('player') in PLAYERS.values() and isinstance(c.get('card'),str)]
        result.append(dict(name=folder.name,phase=view['phase'],fixture=bool(view.get('fixture')),chain=chain,
                           stop=view.get('stop_code') if view.get('stop_code') in ('cancelled','ready_timeout','timeout','rejected') else None,
                           winner=view.get('winner') if ended and view.get('winner') in (*PLAYERS.values(),'draw') else None,
                           elapsed=view.get('elapsed_s') if ended and type(view.get('elapsed_s')) in (float,int) else None,
                           turn=view.get('turn') if type(view.get('turn')) is int else None,
                           stage=view.get('duel_phase') if isinstance(view.get('duel_phase'),str) else None,seats=seats))
    return result


def replay_dir(data, name):
    if not isinstance(name,str) or not RUN.fullmatch('runs/'+name):
        raise ValueError('请选择列表中的教学回放。')
    root = safe(data,'runs/'+name)
    for file in ('room.json','result.json','teacher/replay.json','teacher/lesson.yrp3d'):
        if not safe(root,file).is_file():
            raise ValueError('回放文件不完整。')
    room = drive.read_json(root/'room.json')
    if not isinstance(room,dict) or room.get('phase')!='finished' or room.get('lesson') not in ('demo','exam'):
        raise ValueError('仅可选择已结束的教学局。')
    return root


def call(app, action, args):
    import ydk
    data = app.data.parent
    if action=='rooms':
        return {'rooms':rooms()}
    tables = ydk.lists(app.game/'Data/lflist_merged.conf')
    if action=='check-deck':
        text,rule = args.get('text'),args.get('rule','')
        if not app.cards:
            raise ValueError('请先选择游戏目录并安装卡库。')
        if not isinstance(text,str) or not isinstance(rule,str) or (rule and rule not in tables):
            raise ValueError('请重新选择牌表和参考表。')
        return ydk.review(ydk.parse(text),app.cards,tables.get(rule))
    if action=='load-scene':
        name = args.get('id')
        if not isinstance(name,str) or not SCENE.fullmatch('scenes/'+name):
            raise ValueError('请选择已保存的场景。')
        doc = drive.read_json(safe(data,'scenes/'+name))
        if not isinstance(doc,dict) or not isinstance(doc.get('scene'),dict):
            raise ValueError('场景无法读取，请刷新列表。')
        return dict(name=doc['name'],scene=doc['scene'])
    if action=='import-replay':
        root = replay_dir(data,args.get('id'))
        if not (app.game/'Replay').is_dir():
            raise ValueError('请先在游戏目录新建 Replay 文件夹。')
        return {'file':Path(import_replay(root,'main')).name}
    scenes, replays = [], []
    for file in sorted(safe(data,'scenes').glob('*.json'),reverse=True):
        if not SCENE.fullmatch('scenes/'+file.name) or file.is_symlink():
            continue
        doc = drive.read_json(file)
        if isinstance(doc,dict) and isinstance(doc.get('scene'),dict) and isinstance(doc.get('name'),str):
            scenes.append(dict(id=file.name,name=doc['name'],saved=doc.get('saved'),mode=doc['scene'].get('mode')))
    for folder in sorted(safe(data,'runs').glob('studio-*'),reverse=True):
        try:
            root = replay_dir(data,folder.name)
        except (ValueError,OSError):
            continue
        result = drive.read_json(root/'result.json')
        if isinstance(result,dict) and result.get('reason') is not None:
            replays.append(dict(id=root.name,turn=result.get('turn'),winner=result.get('winner'),
                                stopped=result['reason']=='teacher_finish'))
    home = Path(os.getenv('MDPRO3_MEMORY_HOME') or Path.home()/'.mdpro3-agent-bridge/memory')
    return dict(scenes=scenes,replays=replays,cards=len(app.cards),version=version_hint(app.game),issue=app.issue,rules=list(tables),
                node=bool(shutil.which('node')),memory={name:(home/(key+'.mem')).is_file()
                                                       for key,name in PLAYERS.items()})
