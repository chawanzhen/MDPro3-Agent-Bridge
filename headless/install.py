"""Local setup for the Windows bridge. No downloads, client writes or live-room commands."""
import argparse
import json
import os
import queue
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import uuid
import zipfile
from pathlib import Path

from compatibility import ResourceMismatch, check_binary, digest, inspect_mode, require_current, version_hint
from drive import write_atomic
from health import GUIDE, Health
from ydk import card_index
from local_paths import paths
from setup_runtime import check_runtime, prepare, required, script_source, unpack, unpack_expansion

BASE = Path(__file__).resolve().parent
ERRORS = (OSError, RuntimeError, ValueError, sqlite3.Error, zipfile.BadZipFile, subprocess.SubprocessError)


def child_env(game, runtime):
    env = dict(os.environ,MDPRO3_GAME_DIR=str(game),MDPRO3_RUNTIME_DIR=str(runtime))
    env.pop('MDPRO3_MEMORY_KEY',None)
    return env


def verify_demo(game, runtime):
    with tempfile.TemporaryDirectory(prefix='bridge-demo-') as tmp:
        out = Path(tmp)/'demo'
        proc = subprocess.run([sys.executable,'-X','utf8',str(BASE/'director.py'),
                               str(BASE/'lessons/ground-collapse.json'),'--out',str(out)],
                              env=child_env(game,runtime),cwd=tmp,timeout=45,capture_output=True,
                              encoding='utf8',errors='replace',creationflags=subprocess.CREATE_NO_WINDOW)
        if proc.returncode:
            detail = proc.stderr.strip().splitlines()
            raise ValueError('教学演示未通过。'+(detail[-1] if detail else f'原生进程退出 {proc.returncode}'))
        result = json.loads((out/'result.json').read_text(encoding='utf8'))
        replay = json.loads((out/'teacher/replay.json').read_text(encoding='utf8'))
        if ([result.get(k) for k in ('turns','winner','lp','steps')]!=[1,'a',[8000,0],5]
                or digest(out/'teacher/lesson.yrp3d')!=replay.get('sha256')
                or replay.get('reason')!=result.get('reason')):
            raise ValueError('教学演示结果或回放校验失败，请检查卡库与引擎是否配套。')


def reusable(game, runtime):
    try:
        check_runtime(runtime)
        require_current(game,runtime)
        return True
    except ERRORS:
        return False


def setup(game, install, report=print, *, update=None):
    health = Health(update)
    try:
        result = _setup(game,install,report,health)
    except ERRORS as exc:
        hint = health.fail(exc)
        if update is None:
            report(hint)
        raise
    health.finish(install)
    return result


def _setup(game, install, report, health):
    game = game.resolve()
    if not (game/'MDPro3.exe').is_file():
        raise ValueError('请选择包含 MDPro3.exe 的游戏文件夹。')
    if game in BASE.parents or game==BASE:
        health.stage = 'setup'
        raise ValueError('请将桥接项目放在游戏目录以外，避免客户端升级时覆盖项目。')
    check_binary(game/'MDPro3.exe',x64=True)
    health.set('client','ok','已识别 Windows x64',f'{game}  ·  {version_hint(game) or "版本未知"}')
    health.stage = 'cards'
    required(game,['Data/lflist_merged.conf','Data/locales/zh-CN/cards.cdb','Data/locales/zh-CN/strings.conf'])
    report(f'客户端  {version_hint(game) or "版本未知"}    Python {sys.version.split()[0]} x64')
    health.set('cards','pending','已找到文件，待校验')
    health.stage = 'scripts'
    source = script_source(game)
    health.set('scripts','pending','已找到来源，待校验',source.relative_to(game).as_posix())
    health.stage = 'setup'
    report(f'卡片脚本  {source.relative_to(game).as_posix()}')
    try:
        with tempfile.TemporaryDirectory(dir=BASE) as tmp:
            probe = Path(tmp)/'test'
            probe.touch()
            (probe.parent/'link').hardlink_to(probe)
    except OSError as exc:
        raise ValueError('项目目录不可写或不支持硬链接，请把桥接项目移至可写的本地 NTFS 目录。') from exc
    report('目录检查通过，支持写入和硬链接。')
    current, runtime = paths(BASE)
    if game!=current:
        runtime = BASE/'runtime'
    if install and not reusable(game,runtime):
        if runtime.exists() or runtime.is_symlink() or runtime!=BASE/'runtime':
            runtime = BASE/('runtime-'+uuid.uuid4().hex[:10])
            report('保留原运行目录，另建独立环境。')
        report('正在从本机客户端提取资源，生成逐文件校验清单…')
        with tempfile.TemporaryDirectory(dir=BASE,prefix='setup-') as tmp:
            staged = Path(tmp)/'runtime'
            try:
                prepare(game,staged)
            except (ValueError,zipfile.BadZipFile,sqlite3.Error) as exc:
                if isinstance(exc,sqlite3.Error):
                    health.stage = 'cards'
                elif '.ypk' in str(exc).lower() or '.cdb' in str(exc).lower():
                    health.stage = 'expansions'
                elif '脚本' in str(exc) or 'script' in str(exc):
                    health.stage = 'scripts'
                raise
            validate(game,staged,report,health=health)
            health.stage = 'setup'
            staged.rename(runtime)
    else:
        health.stage = 'scripts'
        if source.is_file():
            try:
                unpack(source)
            except zipfile.BadZipFile as exc:
                raise ValueError(f'无法读取 {source.relative_to(game).as_posix()}，请修复客户端资源。') from exc
        health.stage = 'expansions'
        for pack in sorted((game/'Expansions').glob('*.ypk')):
            unpack_expansion(pack)
        health.stage = 'setup'
        validate(game,runtime,report,full=not install,health=health)
        health.stage = 'setup'
    report(f'运行目录  {runtime}')
    if install:
        location = runtime.name if runtime.parent==BASE else str(runtime)
        write_atomic(BASE/'local-settings.json',dict(game=str(game),runtime=location),replace=True)
        report('已保存到本项目。以后可直接打开管理中心。')
        if os.getenv('MDPRO3_GAME_DIR') or os.getenv('MDPRO3_RUNTIME_DIR'):
            report('当前终端另有路径环境变量，命令行仍优先使用环境变量。')
    return game,runtime


def validate(game, runtime, report, *, full=True, health=None):
    health = health or Health(None)
    verified = False
    report('正在完整校验脚本与扩展文件…' if full else '脚本与扩展文件已完整核对，复用现有环境。')
    for mode,label in [('lesson','教学核心'),('server','无窗口对战'),('window','窗口桥接（可选）')]:
        health.stage = mode
        row = inspect_mode(game,runtime,mode,full=full and not verified)
        if row.get('changes'):
            health.stage = 'setup'
            changes = row['changes']
            groups = {}
            for name in changes:
                if name.startswith('Expansions/'):
                    key = 'expansions'
                elif name.startswith(('Data/locales/','Data/lflist')):
                    key = 'cards'
                else:
                    key = 'scripts'
                groups.setdefault(key,[]).append(name)
            for key,files in groups.items():
                health.set(key,'error','资源已变化',str(ResourceMismatch(files)))
            raise ResourceMismatch(changes)
        if row['errors']:
            optional = mode=='window' and not (game/'BepInEx/plugins/PlayerBridge.dll').is_file()
            health.set(mode,'optional' if optional else 'error','未配置' if optional else '检查未通过',
                       GUIDE[mode]+'\n'+'；'.join(row['errors']))
            report('可选组件  '+label+'不可用。'+'；'.join(row['errors']))
            continue
        if row['warnings']:
            report(label+'需复验。'+'；'.join(row['warnings']))
        else:
            report(label+'文件检查通过。')
        if mode in ('lesson','server') and not verified:
            report(row['check'])
            health.stage = 'cards'
            cards = card_index(runtime)
            health.set('cards','ok',f'已载入 {len(cards):,} 张',row['check']+'。显示数量包含扩展，按卡号去重。')
            count = sum(1 for p in (game/'Expansions').glob('*') if p.suffix.lower() in ('.ypk','.cdb') and p.is_file())
            health.set('expansions','ok' if count else 'optional',f'已核对 {count} 份' if count else '未使用扩展',
                       '检查扩展来源和运行副本，未逐卡测试效果。' if count else '使用基础卡库时无需额外安装扩展。')
            health.stage = 'scripts'
            missing = [f"{c['name']}（{n}）" for n,c in cards.items() if c.get('missing_script')]
            source = row.get('scripts','')
            if missing:
                health.set('scripts','warn',f'{len(missing)} 张卡缺脚本',
                           GUIDE['scripts']+'\n'+'、'.join(missing[:8])+'\n'+source)
                report(f'脚本需复验  缺少或为空的卡片脚本涉及 {len(missing)} 张卡，例如{"、".join(missing[:3])}。'
                       '涉及这些卡的对局无法开始。请修复客户端资源后点「安装 / 更新」。')
            else:
                health.set('scripts','ok','已找到所需脚本',source+'  ·  已核对所需文件存在且非空，未逐卡实测。')
                report('卡库所需脚本均已找到且非空。')
            verified = True
        health.stage = mode
        if mode=='lesson':
            report('正在校验五步教学局与回放…')
            verify_demo(game,runtime)
            report('原生教学验证通过，5 步正常终局，回放校验成功。')
        summary,detail = {
            'lesson':('5 步教学通过','原生教学演示正常终局，回放已校验。'),
            'server':('文件检查通过','已核对服务端文件和必要接口。未开房，未发牌。'),
            'window':('文件检查通过','尚未连接游戏。请按 bridge/README.md 启动后执行 player.ps1 probe。')
        }[mode]
        warnings = row['warnings']
        health.set(mode,'warn' if warnings else 'ok',summary+('，需复验' if warnings else ''),
                   detail+'；'.join(warnings))
        if mode=='server' and row.get('build')!='loopback-local':
            report('开房提示  请先限制外部入站连接，或使用仅本机服务端。')
    health.stage = 'setup'
    health.extras(BASE,game,runtime)
    if not shutil.which('powershell.exe'):
        report('启动提示  未找到 Windows PowerShell，请在启动游戏前检查系统路径。')
    if not shutil.which('node'):
        report('可选组件  未找到 Node.js，窗口计划和牌组记忆库需另行配置。')
    if not (BASE/'bin/Release/net9.0/WindBot.dll').is_file() or not shutil.which('dotnet'):
        report('可选组件  WindBot 单人对练未就绪，不影响工坊和双席对战。')
    if not verified:
        if not runtime.is_dir():
            raise ValueError('尚未安装当前游戏的运行环境，请先点「安装 / 更新」（源码版点「一键安装」）。')
        raise ValueError('教学和对战环境均未通过。请核对客户端并点「安装 / 更新」修复。')

def wizard(initial):
    import tkinter as tk
    from tkinter import filedialog, ttk, messagebox
    from tkinter.scrolledtext import ScrolledText

    app = tk.Tk()
    app.title('MDPro3 Agent Bridge  ·  RC11  ·  安装与诊断')
    app.configure(bg='#f1f5fa')
    app.option_add('*Font','{Microsoft YaHei UI} 10')
    app.columnconfigure(0,weight=1)
    app.rowconfigure(1,weight=1)
    tk.Label(app,text='MDPro3   /   桥接助手',bg='#152e4f',fg='white',anchor='w',
             padx=26,pady=16,font=('Microsoft YaHei UI',16,'bold')).grid(sticky='ew')
    panel = tk.Frame(app,bg='#f1f5fa',padx=26,pady=18)
    panel.grid(row=1,column=0,sticky='nsew')
    panel.columnconfigure(0,weight=1)
    panel.rowconfigure(4,weight=1)
    tk.Label(panel,text='选择可信的中文客户端目录，里面应有 MDPro3.exe',bg='#f1f5fa',
             fg='#163758').grid(row=0,column=0,columnspan=2,sticky='w')
    path = tk.StringVar(value=str(initial) if (initial/'MDPro3.exe').is_file() else '')
    entry = ttk.Entry(panel,textvariable=path,width=62)
    entry.grid(row=1,column=0,sticky='ew',pady=9,ipady=5)
    def browse():
        folder = filedialog.askdirectory(parent=app,title='选择 MDPro3 所在文件夹',mustexist=True)
        if folder:
            path.set(folder)
    select = ttk.Button(panel,text='选择文件夹',command=browse,padding=6)
    select.grid(row=1,column=1,padx=(10,0))
    status = tk.StringVar(value='首次使用请点「一键安装」，已安装可只做诊断。')
    tk.Label(panel,textvariable=status,bg='#f1f5fa',fg='#1459a6',
             font=('Microsoft YaHei UI',11,'bold')).grid(row=2,column=0,columnspan=2,sticky='w',pady=(8,6))
    bar = ttk.Progressbar(panel,mode='indeterminate')
    bar.grid(row=3,column=0,columnspan=2,sticky='ew',pady=(0,10))
    tabs = ttk.Notebook(panel)
    tabs.grid(row=4,column=0,columnspan=2,sticky='nsew')
    overview = tk.Frame(tabs,bg='white')
    overview.columnconfigure(0,weight=1)
    overview.rowconfigure(0,weight=1)
    tabs.add(overview,text='  环境检查  ')
    ttk.Style().configure('Health.Treeview',rowheight=28)
    table = ttk.Treeview(overview,columns=('module','state','result'),show='headings',
                         style='Health.Treeview',height=9,selectmode='browse')
    for key,title,width in [('module','检测项目',148),('state','状态',100),('result','结果 · 选中一项查看说明',350)]:
        table.heading(key,text=title,anchor='w')
        table.column(key,width=width,stretch=key=='result')
    scroll = ttk.Scrollbar(overview,command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    table.grid(row=0,column=0,sticky='nsew')
    scroll.grid(row=0,column=1,sticky='ns')
    detail = ScrolledText(overview,height=3,width=58,padx=10,pady=6,wrap='char',relief='flat',
                          bg='#edf4fb',fg='#163758')
    detail.grid(row=1,column=0,columnspan=2,sticky='ew')
    def explain(text):
        detail.configure(state='normal')
        detail.delete('1.0','end')
        detail.insert('end',text)
        detail.configure(state='disabled')
    states = {'pending':'待检查','ok':'通过','warn':'需确认','error':'未通过','optional':'可选'}
    for name,color in [('pending','#52687d'),('ok','#12623b'),('warn','#874900'),('error','#b22121'),('optional','#52687d')]:
        table.tag_configure(name,foreground=color)
    rows = {}
    def select_row(event):
        if table.selection():
            explain(rows[table.selection()[0]]['detail'])
    table.bind('<<TreeviewSelect>>',select_row)
    def update(row):
        key = row['id']
        rows[key] = row
        if key=='setup':
            status.set(row['summary'])
            explain(row['detail'])
            return
        if not table.exists(key):
            table.insert('','end',iid=key)
        table.item(key,values=(row['label'],states[row['state']],row['summary']),tags=(row['state'],))
        if key in table.selection():
            explain(row['detail'])
    log = ScrolledText(tabs,width=74,height=13,padx=14,pady=12,wrap='char',relief='flat',
                  bg='white',fg='#263d56',spacing3=5)
    tabs.add(log.master,text='  运行日志  ')
    tabs.select(log.master)
    log.tag_configure('notice',foreground='#874900')
    log.tag_configure('error',foreground='#b22121')
    log.tag_configure('success',foreground='#12623b')
    def show(line,tag=''):
        if line.startswith(('可选组件','开房提示','启动提示')) or '需复验' in line:
            tag = 'notice'
        elif line.startswith('原生教学验证通过'):
            tag = 'success'
        log.configure(state='normal')
        log.insert('end',line+'\n',tag)
        log.see('end')
        log.configure(state='disabled')
    show('安装会从本机准备卡库和脚本，并运行一局教学示例验证回放。\n\n只保存本项目的路径设置，不修改游戏文件或系统环境变量。\n旧运行目录与历史对局会保留。\n\n教学工坊无需模型账号、WindBot 或窗口插件。')
    buttons = tk.Frame(panel,bg='#f1f5fa')
    buttons.grid(row=5,column=0,columnspan=2,sticky='ew',pady=(16,0))
    events = queue.Queue()
    ready = None
    def worker(game,install):
        try:
            result = setup(game,install,lambda line:events.put(('log',line)),
                           update=lambda row:events.put(('row',row)))
            events.put(('done',result))
        except Exception as exc:
            events.put(('error',str(exc) or type(exc).__name__))
    def poll():
        nonlocal ready
        while not events.empty():
            kind,value = events.get()
            if kind=='row':
                update(value)
                continue
            if kind=='log':
                show(value)
                continue
            bar.stop()
            for widget in controls:
                widget.configure(state='normal')
            app.protocol('WM_DELETE_WINDOW',app.destroy)
            if kind=='error':
                if 'setup' not in rows:
                    status.set('检查未完成，请查看运行日志')
                    explain(value)
                show(value,'error')
            else:
                ready = value
                launch.configure(state='normal')
            return
        app.after(80,poll)
    def start(install):
        if not path.get().strip():
            browse()
        if not path.get().strip():
            return
        game = Path(path.get().strip().strip('"'))
        reset()
        tabs.select(overview)
        explain('正在检查本机环境，完整记录见「运行日志」。')
        for widget in (*controls,launch):
            widget.configure(state='disabled')
        app.protocol('WM_DELETE_WINDOW',lambda:status.set('检查进行中，请等待完成后关闭。'))
        log.configure(state='normal')
        log.delete('1.0','end')
        status.set('正在安装并验证…' if install else '正在诊断，不保存设置…')
        bar.start(12)
        threading.Thread(target=worker,args=(game,install),daemon=True).start()
        app.after(80,poll)
    def open_studio():
        try:
            subprocess.Popen([sys.executable,'-X','utf8',str(BASE/'studio.py'),'--center'],cwd=BASE,
                             env=child_env(*ready),creationflags=subprocess.CREATE_NEW_CONSOLE)
        except OSError as exc:
            messagebox.showerror('启动失败',str(exc))
            return
        app.destroy()
    install_button = tk.Button(buttons,text='一键安装',command=lambda:start(True),bg='#165fbd',
                               fg='white',relief='flat',padx=22,pady=8)
    install_button.pack(side='left')
    check = ttk.Button(buttons,text='仅诊断',command=lambda:start(False),padding=8)
    check.pack(side='left',padx=10)
    launch = ttk.Button(buttons,text='打开管理中心',command=open_studio,padding=8,state='disabled')
    launch.pack(side='right')
    controls = (entry,select,check,install_button)
    def reset(*_):
        nonlocal ready
        ready = None
        launch.configure(state='disabled')
        rows.clear()
        table.delete(*table.get_children())
        status.set('请检查当前选择的游戏目录。')
        explain('首次使用请点「一键安装」，已安装可点「仅诊断」。')
        log.configure(state='normal')
        log.delete('1.0','end')
        log.configure(state='disabled')
        tabs.select(overview)
    path.trace_add('write',reset)
    app.update_idletasks()
    width = min(app.winfo_reqwidth(),app.winfo_screenwidth()-40)
    height = min(app.winfo_reqheight(),app.winfo_screenheight()-100)
    app.geometry(f'{width}x{height}')
    app.minsize(min(width,640),min(height,500))
    app.mainloop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--studio',action='store_true')
    action.add_argument('--center',action='store_true')
    action.add_argument('--install',action='store_true',help='打开安装窗口')
    action.add_argument('--setup',type=Path,help='直接安装指定的客户端目录')
    action.add_argument('--diagnose',type=Path,help='仅诊断，不保存配置')
    parser.add_argument('--health',action='store_true',help='逐行输出环境检查 JSON，配合 --setup 或 --diagnose')
    args = parser.parse_args()
    if args.health and not (args.setup or args.diagnose):
        parser.error('--health 需要 --setup 或 --diagnose')
    os.environ.pop('MDPRO3_MEMORY_KEY',None)
    if os.name!='nt' or sys.version_info<(3,12) or sys.maxsize<=2**32:
        parser.error('请使用 Windows x64 和 64 位 Python 3.12+')
    if args.setup or args.diagnose:
        try:
            if args.health:
                def emit(row):
                    print(json.dumps(row,ensure_ascii=False),flush=True)
                setup(args.setup or args.diagnose,bool(args.setup),lambda line:emit(dict(log=line)),update=emit)
            else:
                setup(args.setup or args.diagnose,bool(args.setup))
        except ERRORS as exc:
            parser.error(str(exc))
        return
    game,_ = paths(BASE)
    if args.center or (args.studio and (game/'MDPro3.exe').is_file()):
        from studio import main as studio
        studio(['--center'] if args.center else [])
        return
    try:
        wizard(game)
    except ImportError:
        parser.error('未安装 Tcl/Tk，请修复 Python 安装，或使用 install.py --setup "客户端目录"。')


if __name__=='__main__':
    main()
