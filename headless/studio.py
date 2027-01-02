"""Local teaching editor. Uses a private loopback port, never a live PvP room."""
import argparse
import json
import os
import re
import secrets
import sqlite3
import webbrowser
from contextlib import closing
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

BASE = Path(__file__).resolve().parent
STATIC = {'/':'index.html', '/studio.css':'studio.css', '/studio.mjs':'studio.mjs', '/scene.mjs':'scene.mjs',
          '/lobby.mjs':'lobby.mjs','/lobby.css':'lobby.css',
          '/center':'center.html','/center.css':'center.css','/center.mjs':'center.mjs','/ydk.mjs':'ydk.mjs'}


def catalog(runtime):
    cards = {}
    for file in [runtime/'Data/locales/zh-CN/cards.cdb', *sorted((runtime/'Expansions').glob('*.cdb'))]:
        with closing(sqlite3.connect(file.as_uri()+'?mode=ro', uri=True)) as db:
            for row in db.execute('SELECT id,name,type,attribute,race,level,atk,def,alias,desc '
                                  'FROM datas JOIN texts USING(id)'):
                cards[row[0]] = dict(zip(('id','name','type','attribute','race','level','atk','def','alias','desc'),row))
    from ydk import mark_missing_scripts
    mark_missing_scripts(runtime,cards)
    return cards


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',',':')).encode('utf8')


class Studio:
    def __init__(self, engine, data, game, cards, issue=''):
        from lobby import Lobby
        self.lobby = Lobby()
        self.issue = issue
        self.engine = engine
        self.data = data
        self.game = game
        self.art = (game/'Picture/Art').resolve()
        self.cards = cards
        self.library = encode({'cards':list(cards.values()), 'examples':{
            title:json.loads((BASE/'lessons'/file).read_text(encoding='utf8'))
            for title,file in [('黑洞与神之宣告','black-hole.json'), ('救祓少女练习','exosister.json')]}})

    def picture(self, code):
        if code in self.cards:
            for n in (code, self.cards[code]['alias']):
                path = self.art/f'{n}.jpg'
                if n and path.is_file() and path.resolve().parent == self.art:
                    return path.read_bytes()

    def call(self, action, args):
        if not isinstance(args,dict):
            raise ValueError('请求需要 JSON 对象')
        if self.issue and action in ('client','start','answer','check','finish','replay'):
            raise ValueError(self.issue)
        if self.issue and not self.cards and action=='catalog':
            raise ValueError(self.issue)
        if action in ('lobby','create-room','cancel-room','invite','room-replays'):
            return self.lobby.call(self,action,args)
        if action in ('center','rooms','load-scene','import-replay','check-deck'):
            import studio_center
            return studio_center.call(self,action,args)
        engine = self.engine
        if action=='catalog':
            return self.library
        if action=='status':
            return engine.status()
        if action=='client':
            return engine.open_client(args['scene'],self.game)
        if action in ('check','start'):
            return getattr(engine,action)(args['scene'])
        if action=='answer':
            return engine.answer(args['run'],args['seat'],args['payload'])
        if action in ('finish','replay'):
            return getattr(engine,action)(args['run'])
        if action=='save':
            title = args['name']
            if not isinstance(title,str) or not 1 <= len(title.strip()) <= 60:
                raise ValueError('请输入 1 到 60 个字符的牌局名称')
            scene = args['scene']
            if not isinstance(scene,dict) or set(scene)-{'a','b','seed','mode'} or any(
                    not isinstance(scene.get(seat),dict) or 'ydk' in scene[seat] for seat in 'ab'):
                raise ValueError('请选择本地牌表文件导入，不接受保存文件路径')
            now = datetime.now()
            doc = {'name':title.strip(), 'saved':now.strftime('%Y-%m-%d %H:%M:%S'), 'scene':scene}
            self.data.mkdir(parents=True,exist_ok=True)
            file = self.data/(now.strftime('%Y%m%d-%H%M%S-')+secrets.token_hex(4)+'.json')
            with file.open('xb') as stream:
                stream.write(encode(doc))
            return {'saved':doc['saved']}
        if action=='saved':
            items = []
            for p in sorted(self.data.glob('*.json'), reverse=True):
                if not re.fullmatch(r'\d{8}-\d{6}-[a-f0-9]{8}\.json',p.name) or p.is_symlink():
                    continue
                try:
                    doc = json.loads(p.read_text(encoding='utf8'))
                    items.append({k:doc[k] for k in ('name','saved','scene')})
                except (OSError,ValueError,KeyError,TypeError):
                    continue
            return {'items':items}
        raise ValueError('未知操作')


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *args):
        pass

    def send(self, status, content, mime='application/json; charset=utf-8', cache=False):
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(content)))
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Security-Policy',
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header('Cache-Control','private, max-age=3600' if cache else 'no-store')
        self.end_headers()
        try:
            self.wfile.write(content)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
            pass

    def local(self):
        return (self.headers.get('Host')==self.server.host and
                self.headers.get('Origin','http://'+self.server.host)=='http://'+self.server.host and
                self.headers.get('Sec-Fetch-Site','none') in ('same-origin','none'))

    def do_GET(self):
        if not self.local():
            return self.send(403,b'{}')
        path = urlsplit(self.path).path
        if path in STATIC:
            name = STATIC[path]
            mime = {'html':'text/html','mjs':'text/javascript','css':'text/css'}[name.split('.')[-1]]
            return self.send(200,(BASE/'studio'/name).read_bytes(),mime+'; charset=utf-8')
        if path=='/favicon.ico':
            return self.send(204,b'')
        match = re.fullmatch(r'/art/(\d{1,10})',path)
        if match and (data:=self.server.app.picture(int(match[1]))):
            return self.send(200,data,'image/jpeg',True)
        self.send(404,b'{}')

    def do_POST(self):
        if not self.local() or self.headers.get('X-Studio-Key')!=self.server.key:
            self.close_connection = True
            return self.send(403,encode({'error':'连接已失效，请从启动窗口重新打开教学工坊'}))
        try:
            size = int(self.headers.get('Content-Length','0'))
            if not self.path.startswith('/api/') or not 0<size<=1024*1024:
                raise ValueError('请求无效或超过 1 MB')
            args = json.loads(self.rfile.read(size))
            if self.path=='/api/exit':
                engine = self.server.app.engine
                with engine.lock:
                    if engine.status()['phase']=='playing':
                        raise ValueError('教学局进行中，请先收题')
                    self.server.app.lobby.close()
                    self.close_connection = True
                    self.send(200,b'{}')
                    self.server.shutdown()
                return
            result = self.server.app.call(self.path[5:],args)
            self.send(200,result if isinstance(result,bytes) else encode(result))
        except (ValueError,RuntimeError,OSError,TypeError,KeyError,IndexError,RecursionError) as exc:
            self.send(400,encode({'error':str(exc) or '操作失败'}))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-browser',action='store_true')
    parser.add_argument('--center',action='store_true',help='从管理中心进入')
    parser.add_argument('--data',type=Path,default=BASE/'studio-data')
    args = parser.parse_args(argv)
    os.environ.pop('MDPRO3_MEMORY_KEY',None)
    from session import GAME,RUNTIME
    from compatibility import BUILDS,digest,require_current
    from setup_runtime import PLUGINS,check_client,check_runtime,prepare
    from studio_engine import StudioEngine
    issue = ''
    cards = {}
    try:
        if not RUNTIME.exists():
            if args.center:
                raise ValueError('尚未准备运行目录。')
            check_client(GAME)
            print('首次使用，正在从本机客户端准备卡库和脚本…',flush=True)
            prepare(GAME,RUNTIME)
        require_current(GAME,RUNTIME,full=False)
        print(check_runtime(RUNTIME),flush=True)
        cards = catalog(RUNTIME)
        check_client(GAME)
        if digest(GAME/PLUGINS/'ocgcore.dll') not in BUILDS['lesson']:
            print('教学核心需复验。请先验证新版本的连锁和回放，再用于正式教学。',flush=True)
    except (ValueError,OSError,sqlite3.Error) as exc:
        if not args.center:
            parser.error(f'{exc}\n请重新选择完整游戏目录并运行安装助手。')
        issue = '教学引擎未就绪。可浏览存档，请关闭服务后点「安装 / 更新」修复。'
        print(f'{issue} {exc}',flush=True)
    data = args.data.resolve()
    engine = StudioEngine(data/'runs')
    ThreadingHTTPServer.request_queue_size = 64
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        server.app = Studio(engine,data/'scenes',GAME,cards,issue)
        server.host = '127.0.0.1:'+str(server.server_port)
        server.key = secrets.token_urlsafe(24)
        url = 'http://'+server.host+('/center' if args.center else '/')+'#'+server.key
        print('教学工坊已启动。摆好牌后点击「在 MDPro3 中开始」。\n'
              '退出时请先保存摆场，在网页点「操作说明」→「关闭本地工坊」。\n'+url,flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            engine.close()


if __name__=='__main__':
    main()
