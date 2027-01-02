"""Local host controls. A room process owns the match. Only drive.py joins seats."""
import json
import os
import secrets
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

import drive
import ydk
from compatibility import BUILDS, digest
from session import BASE, GAME, RUNTIME, server_library
from setup_runtime import PLUGINS
from studio_center import PLAYERS, rooms

POWERSHELL = Path(os.getenv('SystemRoot',r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'


def network(game):
    local = BASE/'loopback/ygoserver.dll'
    if 'MDPRO3_LOOPBACK_DLL' not in os.environ and local.exists():
        library,strict = local,True
    else:
        library,strict = server_library(game/PLUGINS,False)
    try:
        build = BUILDS['server'].get(digest(library))
    except OSError:
        raise ValueError('未找到对战服务端，请检查游戏目录和回环版路径，再运行「仅诊断」。') from None
    if build=='loopback-local':
        return 'local',library
    if strict or not build:
        raise ValueError('大厅未识别此服务端。请核对兼容清单，未切换到其他 DLL。')
    return 'stock',library


def named(name):
    if not isinstance(name,str) or name.startswith('-') or drive.ROOMS.is_junction() or drive.ROOMS.is_symlink():
        raise ValueError('房名不能以连字符开头，房间目录不能重定向。')
    return drive.named_room(name)


def validate(args, cards):
    if set(args)-{'deck_names'}!={'name','players','decks','first','firewall'}:
        raise ValueError('请重新填写建房信息。')
    if 'deck_names' in args:
        files = args['deck_names']
        if (not isinstance(files,list) or len(files)!=2 or
                not all(isinstance(f,str) and Path(f).suffix.lower()=='.ydk' for f in files)):
            raise ValueError('请核对两份 YDK 文件名。')
    output = named(args['name'])
    if output.exists():
        raise ValueError('房名已使用，请换一个名称。旧房间和回放会保留。')
    players,decks = args['players'],args['decks']
    if (not isinstance(players,list) or len(players)!=2 or
            not all(isinstance(k,str) and k in PLAYERS for k in players) or
            players[0]==players[1] or args['first'] not in players):
        raise ValueError('请选择两个不同的模型，并指定其中一方先攻。')
    if not isinstance(decks,list) or len(decks)!=2 or not all(isinstance(s,str) for s in decks):
        raise ValueError('请分别选择两份 YDK 牌表。')
    for seat,text in zip(players,decks):
        try:
            ydk.deck_packet(text,cards,inline=True,runtime=RUNTIME)
        except ValueError as exc:
            raise ValueError(f'{PLAYERS[seat]} 牌表未通过，{exc}') from exc
    return output


def invite(name, seat, first, deck):
    def quote(value):
        return "'"+str(value).replace("'","''")+"'"
    python = r'..\python\python.exe' if (BASE.parent/'python/python.exe').is_file() else sys.executable
    command = (f"Set-Location -LiteralPath {quote(BASE)}\n"
               f"$env:MDPRO3_SEAT_DIR = Join-Path $PWD {quote(Path('rooms')/name/seat)}\n"
               f"& {quote(python)} -X utf8 drive.py --join {quote(name)} --seat {seat}")
    return (f'{PLAYERS[seat]}，这局用「{deck}」{"先攻" if first else "后攻"}。加油，打出你的节奏！\n'
            f'```powershell\n{command}\n```')


class Lobby:
    def __init__(self):
        self.lock = threading.Lock()
        self.proc = None
        self.name = self.identity = None
        self.closed = False

    def close(self):
        with self.lock:
            if self.proc and self.proc.poll() is None:
                raise ValueError('大厅房间仍在运行。等待加入时可取消，已开局请等对战结束。')
            self.closed = True

    def public(self):
        if not self.name:
            return {}
        path = named(self.name)/'public.json'
        if path.is_symlink():
            return {}
        view = drive.read_json(path)
        return view if isinstance(view,dict) and view.get('lobby_id')==self.identity else {}

    def call(self, app, action, args):
        with self.lock:
            if self.closed:
                raise ValueError('管理中心正在关闭。')
            running = self.proc is not None and self.proc.poll() is None
            if action=='create-room':
                if running:
                    raise ValueError('本次管理中心已有房间，请等待本局结束。')
                if not app.cards:
                    raise ValueError('请先安装卡库。')
                try:
                    current = ydk.duel_cards(app.game,RUNTIME)
                except (OSError,ValueError,sqlite3.Error) as exc:
                    raise ValueError('运行资源检查失败，请关闭服务后点「安装 / 更新」。') from exc
                output = validate(args,current)
                mode,library = network(app.game)
                if mode=='stock' and args['firewall'] is not True:
                    raise ValueError('原版服务端可能监听所有网卡。请先确认已限制外部入站。')
                if not POWERSHELL.is_file():
                    raise ValueError('请先安装或恢复 Windows PowerShell。')
                env = dict(os.environ)
                env['PATH'] = str(POWERSHELL.parent)+os.pathsep+env.get('PATH','')
                for key in ('MDPRO3_MEMORY_KEY','MDPRO3_SEAT_DIR','PVP_FIXTURE_EVIDENCE'):
                    env.pop(key,None)
                if mode=='local':
                    env['MDPRO3_LOOPBACK_DLL'] = str(library)
                identity = secrets.token_hex(16)
                payload = json.dumps(dict(name=output.name,players=args['players'],first=args['first'],
                                          decks=args['decks'],identity=identity,mode=mode),ensure_ascii=False).encode()
                proc = subprocess.Popen([sys.executable,'-X','utf8',str(BASE/'lobby.py')],cwd=BASE,
                                        stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                        env=env,creationflags=subprocess.CREATE_NO_WINDOW)
                self.proc,self.name,self.identity = proc,output.name,identity
                self.deck_names = {seat:' '.join(Path(f).stem.split()) or '本席卡组'
                                   for seat,f in zip(args['players'],args.get('deck_names',[]))}
                with proc.stdin:
                    proc.stdin.write(payload)
                return dict(name=self.name)

            view = self.public()
            if action=='lobby':
                error,mode = '',None
                try:
                    mode,_ = network(app.game)
                except (OSError,ValueError) as exc:
                    error = str(exc)
                if not app.cards:
                    error = '请先在启动器中安装卡库。'
                elif not POWERSHELL.is_file():
                    error = '请恢复 Windows PowerShell 后再创建房间。'
                listed = rooms(self.name if view else None)
                own = next((r for r in listed if r['name']==self.name and view),None)
                status = own['phase'] if own else None
                if self.name and not status:
                    status = 'opening' if running else 'failed'
                return dict(rooms=listed,name=self.name,status=status,running=running,
                            network=mode,error=error,players=PLAYERS)

            if args.get('name')!=self.name or not view:
                raise ValueError('当前管理中心没有这个活动房间，请刷新。')
            if action=='room-replays' and view.get('phase')=='finished':
                folder = named(self.name)/'referee'
                if not folder.is_dir() or folder.is_symlink() or folder.is_junction():
                    raise ValueError('找不到本局回放目录。')
                os.startfile(folder)
                return dict(opened=True)
            if not running:
                raise ValueError('本房间已经结束。')
            if action=='cancel-room':
                if view.get('phase')!='waiting':
                    raise ValueError('只有等待接入的房间可以取消。')
                (named(self.name)/('cancel-'+self.identity)).touch(exist_ok=True)
                return dict(requested=True)
            seat = args.get('seat')
            if (action!='invite' or view.get('phase')!='waiting' or not isinstance(seat,str)
                    or seat not in PLAYERS or seat not in view.get('players',[]) or seat in view.get('ready',[])):
                raise ValueError('请只邀请尚未准备的本房间席位。')
            return dict(text=invite(self.name,seat,view['first']==PLAYERS[seat],self.deck_names.get(seat,'本席卡组')))


def worker():
    from pvp_room import run_room
    job = json.load(sys.stdin)
    mode,_ = network(GAME)
    if mode!=job['mode']:
        raise ValueError('启动时服务端已变更')
    run_room(named(job['name']),*job['decks'],players=job['players'],first=job['first'],
             require_loopback=mode=='local',lobby_id=job['identity'])


if __name__=='__main__':
    worker()
