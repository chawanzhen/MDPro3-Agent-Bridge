import shutil
import subprocess

from compatibility import ResourceMismatch

LABELS = {
    'client':'游戏客户端', 'cards':'中文卡库', 'scripts':'卡片脚本', 'expansions':'扩展卡包',
    'lesson':'教学模式', 'server':'双席对战', 'windbot':'WindBot', 'window':'窗口桥接',
    'network':'大厅网络', 'setup':'环境检查',
}

GUIDE = {
    'client':'请选择可信的 Windows 64 位中文 MDPro3 客户端，确认目录中有 MDPro3.exe。',
    'cards':'请在游戏内完成中文资源更新，确认卡库、中文文本和禁限表齐全。',
    'scripts':'请通过原渠道修复游戏脚本，保留一套与卡库配套的基础脚本，再点「安装 / 更新」。',
    'expansions':'请检查提示中的扩展包，向提供者获取完整版本，关闭服务后再点「安装 / 更新」。',
    'lesson':'请核对 ocgcore.dll、卡库和脚本是否来自同一客户端，修复后重试。',
    'server':'请核对 ygoserver.dll 和运行目录，关闭服务后点「安装 / 更新」。',
    'window':'仅控制游戏窗口时需要。请按 bridge/README.md 安装匹配的 BepInEx 和 PlayerBridge。',
    'setup':'请保存场景、关闭服务，检查客户端和桥接目录后再点「安装 / 更新」。',
}


class Health:
    def __init__(self, update):
        self.update = update
        self.rows = {}
        for key in LABELS:
            if key!='setup':
                self.set(key,'pending','待检查')
        self.stage = 'client'

    def set(self, key, state, summary, detail=''):
        row = dict(id=key,label=LABELS[key],state=state,summary=summary,detail=detail or summary)
        self.rows[key] = row
        if self.update:
            self.update(row)

    def fail(self, exc):
        key = self.stage
        if isinstance(exc,subprocess.TimeoutExpired):
            hint = '验证超时，请等待游戏更新完成后重试。'
        elif isinstance(exc,PermissionError):
            hint = '文件被占用或无写入权限，请关闭相关程序，把桥接放在可写的本地 NTFS 文件夹。'
        elif isinstance(exc,OSError) and (exc.errno==28 or getattr(exc,'winerror',None)==112):
            hint = '磁盘空间不足，请释放空间后重新安装。'
        else:
            hint = GUIDE[key]
        detail = hint+'\n'+str(exc)
        if key=='setup':
            detail = str(exc) if isinstance(exc,ResourceMismatch) else str(exc)+'\n'+hint
        if key!='setup':
            self.set(key,'error','检查未通过',detail)
        self.set('setup','error',LABELS[key]+'未通过，原配置未更改',detail)
        return hint

    def finish(self, install):
        issues = [r['label'] for r in self.rows.values() if r['state'] in ('error','warn')]
        summary = '安装完成' if install else '诊断完成，未保存设置'
        if issues:
            summary += '，请查看'+'、'.join(issues)
        self.set('setup','warn' if issues else 'ok',summary,'可选项按需配置。诊断不会开房或检查防火墙。')

    def extras(self, base, game, runtime):
        from lobby import network, POWERSHELL
        available = self.rows['server']['state'] in ('ok','warn')
        if not available:
            self.set('network','optional','未检测','请先修复对战服务端，再运行「仅诊断」。')
        else:
            try:
                mode,_ = network(game)
            except (OSError,ValueError) as exc:
                self.set('network','error','大厅无法开房',str(exc))
            else:
                if mode=='local':
                    self.set('network','ok','识别到回环版','开房时仍会核验监听地址。本次未启动服务。')
                else:
                    self.set('network','warn','需确认入站限制','原版可能监听所有网卡。请限制外部入站后再开房。未检测或更改防火墙。')
            if not POWERSHELL.is_file():
                self.set('server','error','缺少 PowerShell','请恢复 Windows PowerShell 后再从大厅开房。')
        if not (base/'bin/Release/net9.0/WindBot.dll').is_file() or not shutil.which('dotnet'):
            self.set('windbot','optional','未配置','仅单人对练需要。按 README 的 WindBot 一节准备 .NET 和机器人。')
        elif not available:
            self.set('windbot','warn','缺少对战服务','请先修复无窗口对战服务端。')
        else:
            bot = runtime/'Data/Windbot'
            decks = [name for name in ('Albaz','Exosister') if (bot/f'Decks/AI_{name}.ydk').is_file()]
            if not decks or not (bot/'Dialogs/MadameVerre.zh-CN.json').is_file():
                self.set('windbot','warn','对练资源不全','请检查 Data/Windbot 中的牌表和中文对话文件。')
            else:
                self.set('windbot','ok','找到对练文件','已找到牌表：'+'、'.join(decks)+'。未启动机器人，开局前仍会检查牌表。')
