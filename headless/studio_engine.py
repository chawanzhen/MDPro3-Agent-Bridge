"""Launch a client puzzle or host a separate headless lesson."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import drive
import lesson
from lesson_core import card_data, prepare
from lesson_replay import import_replay


@contextmanager
def scene_file(scene):
    # The command-line host can resolve local YDK paths. Browser input must be inline.
    if not isinstance(scene,dict) or any(not isinstance(scene.get(p),dict) for p in ('a','b')):
        raise ValueError('请提供 A、B 双方的场面')
    if any('ydk' in scene[p] for p in ('a','b')):
        raise ValueError('请先导入牌表内容，网页不能指定 ydk 文件路径')
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/'scene.json'
        path.write_text(json.dumps(scene,ensure_ascii=False,allow_nan=False),encoding='utf8')
        yield str(path)


def host(command, source, *args, **options):
    env = os.environ.copy()
    env.pop('MDPRO3_MEMORY_KEY',None)
    return subprocess.Popen([sys.executable,'-X','utf8',str(drive.BASE/'lesson.py'),command,source,*args],
                            stdin=subprocess.DEVNULL, env=env,
                            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0), **options)


def failure(stderr):
    lines = stderr.decode('utf8','replace').strip().splitlines()
    return lines[-1].split(': ',1)[-1][:500] if lines else '原生教学进程异常退出'


def client_running(exe):
    # A different installation (e.g. the second seat) may be playing independently.
    shell = Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    query = ('[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); '
             'Get-Process MDPro3 -ErrorAction SilentlyContinue | ForEach-Object { '
             'if (-not $_.Path) { throw "unknown" }; $_.Path }; exit 0')
    try:
        paths = subprocess.check_output([str(shell),'-NoProfile','-NonInteractive','-Command',query],
                                        creationflags=subprocess.CREATE_NO_WINDOW,timeout=10,
                                        stderr=subprocess.DEVNULL,encoding='utf8')
    except (OSError,subprocess.SubprocessError):
        raise RuntimeError('无法确认 MDPro3 是否正在运行，已取消启动') from None
    return any(Path(p).resolve()==exe.resolve() for p in paths.splitlines() if p)


class StudioEngine:
    def __init__(self, runs: Path):
        self.runs = Path(runs).resolve()
        self.lock = threading.RLock()
        self.process = None
        self.sent = None

    def check(self, scene):
        with self.lock, scene_file(scene) as src:
            with host('check',src,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
                try:
                    output, errors = proc.communicate(timeout=20)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate()
                    raise RuntimeError('原生摆场校验超时') from None
                if proc.returncode:
                    raise ValueError(failure(errors))
                return json.loads(output)

    def open_client(self, scene, game):
        with self.lock:
            if self.status()['phase']=='playing':
                raise ValueError('请先结束正在进行的无窗口练习')
            exe = game/'MDPro3.exe'
            if not exe.is_file():
                raise ValueError('找不到 MDPro3.exe，请核对工坊的客户端目录')
            # check rejects local file references and verifies all placements in ocgcore.
            self.check(scene)
            if client_running(exe):
                raise ValueError('这个 MDPro3 客户端正在运行。请退出该客户端后再点开始，工坊会保留当前摆场。')
            script = prepare(scene,card_data())[2]
            folder = game/'Puzzle'
            folder.mkdir(exist_ok=True)
            if folder.resolve().parent != game.resolve():
                raise ValueError('残局目录不在当前客户端内')
            name = 'Studio-'+hashlib.sha256(script).hexdigest()[:16]
            path = folder/(name+'.lua')
            try:
                with path.open('xb') as stream:
                    stream.write(script)
            except FileExistsError:
                if path.is_symlink() or path.read_bytes()!=script:
                    raise ValueError(f'同名残局内容不同，已保留原文件 {path.name}') from None
            proc = subprocess.Popen([str(exe),'-s',name],cwd=game,stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            threading.Thread(target=proc.wait,daemon=True).start()
            return {'pid':proc.pid,'puzzle':path.name}

    def start(self, scene):
        with self.lock, scene_file(scene) as src, tempfile.TemporaryFile() as errors:
            if self.process and self.process.poll() is None:
                if not (self.out/'result.json').exists():
                    raise ValueError('已有进行中的教学局，请先收题')
                self.process.wait(timeout=5)
            out = self.runs/('studio-'+time.strftime('%Y%m%d-%H%M%S-')+uuid.uuid4().hex[:10])
            proc = host('start',src,'--out',str(out),stdout=subprocess.DEVNULL,stderr=errors)
            deadline = time.monotonic()+20
            while not (out/'room.json').exists():
                if proc.poll() is not None:
                    errors.seek(0)
                    raise ValueError(failure(errors.read()))
                if time.monotonic() >= deadline:
                    proc.kill()
                    proc.wait()
                    raise RuntimeError('教学局启动超时')
                time.sleep(.02)
            self.process, self.out, self.mode = proc, out, scene.get('mode','exam')
            self.sent = None
            return self._next()

    def _require(self, run):
        if self.process is None or run != self.out.name:
            raise ValueError('仅能操作此编辑器当前启动的教学局')

    def status(self):
        with self.lock:
            if self.process is None:
                return {'phase':'idle'}
            info = dict(run=self.out.name,path=str(self.out),mode=self.mode)
            exited = self.process.poll() is not None
            result = drive.read_json(self.out/'result.json')
            if result:
                keys = ('winner','turn','lp','reason','elapsed_s','duel_phase')
                return dict(info,phase='finished',result={k:result[k] for k in keys})
            if exited:
                return dict(info,phase='stopped',error='教学局异常停止，请由出题者检查 teacher/error.json')
            info['phase'] = 'playing'
            if self.mode == 'demo' and not (self.out/'finish.request').exists():
                self._question(info)
            return info

    def _question(self, info):
        for seat in ('a','b'):
            folder = self.out/seat
            state = drive.read_json(folder/'state.json',{})
            if state.get('phase') != 'decision' or state.get('pid') != self.process.pid:
                continue
            prompt = state['decision']
            if self.sent and self.sent[:2] == (seat,prompt['id']):
                # The host unlinks choice.json before updating state.json. Do not reoffer
                # this question in that gap unless it explicitly rejected our submission.
                error = drive.read_json(folder/'choice-error.json',{})
                if error.get('prompt_id') != prompt['id'] or error['at_utc_ms'] < self.sent[2]:
                    return
                info['error'] = '本题提交被拒绝，请重新选择。'+error['error']
            drive.first_read(folder,prompt,state=state)
            info['view'] = drive.compact(state)
            info['view'].pop('raw',None)
            return

    def _next(self):
        deadline = time.monotonic()+1
        while True:
            state = self.status()
            if (self.mode != 'demo' or state['phase'] != 'playing'
                    or 'view' in state or time.monotonic() >= deadline):
                return state
            time.sleep(.01)

    def answer(self, run, seat, payload):
        with self.lock:
            self._require(run)
            view = self.status().get('view')
            if not view or seat != view['player']:
                raise ValueError('仅演示模式下的当前待答席位可以作答')
            if (not isinstance(payload,dict) or type(payload.get('id')) is not int
                    or payload['id'] != view['id']):
                raise ValueError('题号已变化，请重新读取')
            fields = set(payload)-{'id','reason'}
            if len(fields)!=1 or not fields <= {'choice','indices','order'}:
                raise ValueError('仅允许提交当前题的一项明确选择')
            field = fields.pop()
            if field == 'order' and not view.get('ordering'):
                raise ValueError('本题无需排序')
            if field == 'indices' and not (view.get('multiselect') or 'sum' in view):
                raise ValueError('本题无需多选')
            selected = [payload[field]] if field=='choice' else payload[field]
            count = len(view.get('choices',[]))
            if (not isinstance(selected,list) or any(type(i) is not int or not 0<=i<count for i in selected)
                    or len(set(selected))!=len(selected)):
                raise ValueError('请选择本题有效且不重复的候选编号')
            submitted = drive.submit(self.out/seat,drive.read_json(self.out/'room.json'),payload.copy())
            self.sent = seat,view['id'],submitted
            return self._next()

    def finish(self, run):
        with self.lock:
            self._require(run)
            if self.status()['phase'] != 'playing':
                raise ValueError('教学局已结束')
            lesson.finish(self.out)
            return self.status()

    def replay(self, run):
        with self.lock:
            self._require(run)
            return {'imported':str(import_replay(self.out,'main'))}

    def close(self):
        with self.lock:
            if self.process and self.process.poll() is None:
                try:
                    if self.status()['phase']=='playing':
                        lesson.finish(self.out)
                    self.process.wait(timeout=5)
                except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired):
                    if self.process.poll() is None:
                        self.process.kill()
                    self.process.wait()
