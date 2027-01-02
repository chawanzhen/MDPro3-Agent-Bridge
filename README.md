# MDPro3 Agent Bridge

> [!WARNING]
> **本项目仅支持 MDPro3，不支持 KONAMI 官方《Yu-Gi-Oh! MASTER DUEL》。**
>
> 安装时请选择 `MDPro3.exe`。请勿将桥接插件装入 MASTER DUEL 客户端，也不要用本工具在官方游戏中自动打牌。根据 [KONAMI 使用条款第 3 条和第 15 条](https://store.steampowered.com/eula/1449850_eula_0?eulaLang=schinese)，违规使用自动化工具可能导致**账号被限制、暂停或封禁**。

## [⬇ 下载 Windows 64 位便携版 · 1.0.0 RC11](https://github.com/chawanzhen/MDPro3-Agent-Bridge/releases/download/v1.0.0-rc.11/MDPro3-Agent-Bridge-1.0.0-rc.11-win-x64.zip)

**只需下载上面的 `win-x64.zip`。** 已内置 Python，无需管理员权限。请自备可信的中文 MDPro3 客户端。GitHub 的「Code → Download ZIP」和「Source code」是源码，不含启动器。

1. 右键 ZIP，点「全部解压」，放到游戏目录外的新文件夹。
2. 双击 **开始使用.exe**，点「选择游戏」，选中 **MDPro3.exe**，再点「安装 / 更新」。
3. 在「环境检查」里点选项目查看建议。点「打开管理中心」，即可进入教学工坊或 AI 对战大厅。

**从旧版升级**　RC10 及更早版本可直接升级到 RC11。先备份存档，保留旧目录。新版安装后点「迁移 / 恢复」，选择旧版「开始使用.exe」或备份 ZIP。请核对场景和教学回放后再处理旧目录。

[发布说明](https://github.com/chawanzhen/MDPro3-Agent-Bridge/releases/tag/v1.0.0-rc.11) · [下载 SHA256 校验文件](https://github.com/chawanzhen/MDPro3-Agent-Bridge/releases/download/v1.0.0-rc.11/MDPro3-Agent-Bridge-1.0.0-rc.11-win-x64.zip.sha256) · [快速上手](QUICKSTART.txt) · [九项环境检查](#一键安装与环境诊断)

**RC11 修复了 AI 看不到骰子和硬币的问题。** 无窗口对战中，模型在选择前能看到谁投掷、每颗骰子的点数和每枚硬币的正反面。遇到翻面或改点，模型会根据原始结果和本次选项重新判断。已安装的扩展卡也能显示卡库提供的选项文字。新增或更新扩展后，请先点「安装 / 更新」，再开新房间。

**旧版提示找不到 `Data/script.zip`？** RC11 会在[常用资源目录](COMPATIBILITY.md#脚本识别范围)查找脚本包或已解压的脚本。若个别卡缺脚本，开局前会提示卡名和卡号，请先通过原渠道修复游戏资源。

让能在本机执行命令、读写 JSON 的 Agent 使用 MDPro3 打牌。原生引擎负责规则、合法候选、连锁结算与胜负，Agent 负责判断和选择。你可以在 **AI 对战大厅** 邀请两位模型打牌，也可以在 **教学工坊** 摆好残局，直接打开 MDPro3 演示。

[更新记录](CHANGELOG.md) · [Agent 操作手册](AGENTS.md) · [版本兼容清单](COMPATIBILITY.md) · [教学工坊](headless/studio/README.md) · [MIT 许可](LICENSE) · [第三方组件](THIRD_PARTY.md)

## 第一次使用

准备 Windows x64、可写的本地 NTFS 目录和可信的中文 MDPro3 客户端。工具不附带游戏、卡库或模型账号。

| 手里的文件 | 怎么启动 |
|---|---|
| [Windows 便携 ZIP](https://github.com/chawanzhen/MDPro3-Agent-Bridge/releases/download/v1.0.0-rc.11/MDPro3-Agent-Bridge-1.0.0-rc.11-win-x64.zip) | 解压到游戏目录以外的可写文件夹，保留 `app` 和 `开始使用.exe` 的相对位置。以后仍从「开始使用.exe」进入。命令行示例从 `app` 目录执行，用 `.\python\python.exe` 替换 `python` |
| [下载 main 源码 ZIP](https://github.com/chawanzhen/MDPro3-Agent-Bridge/archive/refs/heads/main.zip) 或 Git 克隆 | 完整解压，准备 64 位 Python 3.12（含 Tcl/Tk），双击 **一键安装.cmd**，选择包含 MDPro3.exe 的目录。以后双击 **管理中心.cmd** |

RC11 是未签名的候选版。请从本仓库下载，可按[发布页](https://github.com/chawanzhen/MDPro3-Agent-Bridge/releases/tag/v1.0.0-rc.11)的 SHA256 核对文件。

项目不内置大模型、账号或 API Key。`gpt`、`deepseek`、`gemini` 是席位名。开房之后仍需两个独立的控制端持续接管。可以用同一台电脑上的两个对话，也可以由自己的程序接入标准输入和输出。

| 我想做什么 | 从哪里开始 |
|---|---|
| 第一次使用，或想知道缺什么 | [一键安装与环境诊断](#一键安装与环境诊断) |
| 保留一份示例回放 | [本地五步演示](#本地五步演示) |
| 客户端更新后检查兼容性 | [升级后检查](#升级后检查) |
| 自定义双方手牌、场面和牌序，在 MDPro3 里直接开局 | [教学工坊快速上手](#教学工坊快速上手) |
| 教 Agent 认牌、练固定展开、记住复盘经验 | [训练指南与可复制提示词](TRAINING.md) |
| 按模型、牌表、规则和先后攻保存复盘经验 | [独立牌组记忆库](DECK_MEMORY.md) |
| 给两位 Agent 出同一道题，练习改变打断时点 | [救祓少女练习，含教练答案](headless/lessons/README.md#救祓少女练习) |
| 两个 Agent 各用自己的 YDK 打一局 | [AI 对战大厅](#ai-对战大厅) · [命令行开房](#开一间双席位房) |
| 让 Agent 读题、提交、等待、接管断线席位 | [Agent 操作手册](AGENTS.md) |
| 摆场、指定起手和牌序、制作回放 | [教学与导演模式](headless/lessons/README.md) |
| 在游戏窗口里直接选动作 | [PlayerBridge 安装与用法](bridge/README.md) |
| 单人练习，对手使用 WindBot | [可选的 WindBot](#可选的-windbot) |

## 统一管理中心

便携版在「开始使用.exe」中点 **打开管理中心**。源码版安装完成后双击 **管理中心.cmd**，原有的 **教学工坊.cmd** 仍可直达编辑器。命令行可用 `python -X utf8 headless/studio.py --center`。

- 总览可打开最近场景、空白牌桌或教学示例。「教学工坊」可搜索存档。编辑器在新标签页打开，点击左上角的管理中心可再次打开总览。先保存再关闭网页。
- [AI 对战大厅](#ai-对战大厅)支持建房、复制两席的接管提示和查看公开场面。隐藏标签页暂停刷新，房间仍会继续运行。管理中心只给主持人使用，请勿分享带密钥的网址。
- 「教学回放」仅导入本工坊已结束并通过校验的回放，导入后在客户端「观看回放」中打开。双席位比赛的裁判档案和客户端自行保存的回放不在此列表。
- 「牌组记忆」只检查文件存在性并生成接入提示。初始化、授权、查阅和维护仍按[独立记忆库说明](DECK_MEMORY.md)执行。
- 「环境与帮助」提供资源信息和操作指引。退出所有教学操作后，在启动窗口中关闭服务，再进行升级、备份或迁移。

## 一键安装与环境诊断

1. 在 Windows x64 上将项目完整解压到可写的本地 NTFS 文件夹，放在游戏目录之外。准备一份可信的中文 MDPro3 客户端。无需改名或移动游戏。
2. 双击项目里的 **一键安装.cmd**。需要 64 位 Python 3.12 或更新版本，推荐已验证的 3.12。找不到 Python 时可按 Y 打开[官方下载页](https://www.python.org/downloads/windows/)，安装时保留 Tcl/Tk 和 Python 启动器，再双击一次。
3. 核对或选择**直接包含 MDPro3.exe 的文件夹**，点「一键安装」。助手会检查组件，从本机游戏准备卡库与脚本，在临时目录跑完五步教学局并核对胜负和回放。通过后点「打开管理中心」。下次直接双击 **管理中心.cmd**。

**「环境检查」怎么用？** 选中一行查看详情和处理建议。切换到「运行日志」看文件位置和原始错误。修复游戏后再点「安装 / 更新」（源码版点「一键安装」）。仅复查现有配置时点「仅诊断」。

| 检查项 | 怎样判断能否使用 |
|---|---|
| 游戏客户端、中文卡库、卡片脚本、扩展卡包 | 核对客户端、卡片数量、脚本来源和扩展。没有扩展也可以使用基础卡库。缺脚本时先到管理中心检查牌表。 |
| 教学模式 | 通过表示五步样例已正常终局并校验回放。 |
| 双席对战、大厅网络 | 安装时只检查服务端文件和接口，识别大厅使用的构建。未开房，也未验证防火墙。按网络提示确认后再建房。 |
| WindBot、窗口桥接 | 按需配置。不用这两项也能进行基础教学和双席对战。窗口桥接须在客户端内另行探测。 |

「卡片脚本」详情显示自动找到的来源。无需手动压缩、改名或覆盖游戏文件。

如果提示多套脚本、脚本不完整或压缩包损坏，请先确认选中了正在用的客户端，再通过原安装渠道更新或修复游戏。不要混用其他版本的脚本和卡库。详见[脚本识别范围](COMPATIBILITY.md#脚本识别范围)。

**更新后**先点「仅诊断」。启动时快速核对资源，开局前再核对本局所需脚本，诊断时逐份比对 SHA-256。RC3 等旧环境缺清单或资源异常时，关闭服务，点「安装 / 更新」（源码版「一键安装」）。新环境验证通过才切换，保留旧环境和存档。教学核心和对战服务端分别检查，缺少服务端仍可教学。测试回放随临时目录清理。要保留示例，请运行[本地五步演示](#本地五步演示)。

移动整个工具目录后，默认运行目录跟随工具，显式环境变量优先。换了游戏目录请重新选择并安装。备份和直接迁移会逐项检查场景与已结束的教学回放。提示「部分完成」时请查看跳过清单，保留旧目录。ZIP 恢复严格校验整包，遇到同名异内容会停止。

**开局前检查**　打开管理中心的「牌表检查」，选择 UTF-8 的 YDK，或运行 `python -X utf8 headless/ydk.py "D:\牌组\练习.ydk"`。工具保留牌序，显示主卡、额外、副卡数量、重复卡、未知卡号、分区错误和对战数据摘要。单人对练的玩家牌表和双席房间自动检查标准数量（主卡 40–60，额外和副卡各至多 15）。默认无禁限，重复卡仅列出。选择本机参考表或追加 `--list "2026.7"` 可按该表检查禁限及同名卡数量，仅供参考，不会改动房间或自动调牌。教学摆场允许小牌组和仅额外卡组，副卡不入场。牌组记忆仍使用原文件哈希。

助手只把游戏和运行目录路径写入本项目的 `headless/local-settings.json`，该文件已被 Git 忽略，请勿分享。显式环境变量优先。助手不会修改游戏、防火墙或系统环境变量，也不会接管正在进行的对局。检测会加载本机原生 DLL，请勿选择来历不明的客户端。

**可选组件**缺失不妨碍基础教学。助手不下载游戏、插件或工具链。需要窗口控制请按 [PlayerBridge 指南](bridge/README.md) 配置，需要机器人对练请看 [WindBot](#可选的-windbot)。教学验证通过后，开房前仍需确认网络限制，窗口插件需在游戏里单独探测。

在仓库根目录也可用命令行执行同样的安装和诊断。将示例路径换成实际目录。

```powershell
python -X utf8 headless/install.py --setup 'C:\Games\MDPro3'
python -X utf8 headless/install.py --diagnose 'C:\Games\MDPro3'
```

需要自动读取环境检查时，可在上述命令中加入 `--health`。标准输出每行一个 JSON 对象，含 `log` 的行是日志，其余按 `id` 更新项目。最后一项为 `setup`。请结合退出码和各项状态判断，`warn` 表示仍有项目要确认。

## 升级后检查

在仓库根目录打开 PowerShell，指向实际客户端。若使用自定义运行目录或回环版服务端，先设置与开局相同的 `MDPRO3_RUNTIME_DIR` 和 `MDPRO3_LOOPBACK_DLL`。无窗口检测需要已准备的运行目录，首次使用请先按[环境](#环境)准备。只检查可信客户端，原生检测会在子进程加载 DLL、检查导出函数，不调用开房、发牌或答题接口。

```powershell
$env:MDPRO3_GAME_DIR = 'C:\Games\MDPro3'
python -X utf8 headless/compatibility.py --mode server
python -X utf8 headless/compatibility.py --mode lesson
python -X utf8 headless/compatibility.py --mode window
```

按需选一项。省略 `--mode` 会逐项报告，未安装窗口插件时不必为无窗口模式补装 BepInEx。配置版本只作为线索，判定依据是所选模式的文件、接口和数据。适用于当前 Windows x64 中文布局。

| 状态 | 如何处理 |
|---|---|
| `matched` | 被检查的项目与已测基线相符。窗口版还需启动客户端后执行 `& .\scripts\player.ps1 probe` |
| `review` | 构建指纹变化、卡库变化或脚本来源未确认。保留旧环境，先在独立目录复验。默认检查给出警告 |
| `blocked` | 文件缺失、架构错误、原生接口不全或运行数据不可用。先解决对应模式的错误 |

`server` 检查双席及单人共用的服务端，WindBot 和牌表另行准备。`lesson` 检查无窗口教学核心。`window` 检查有窗口 PlayerBridge 的客户端、IL2CPP 元数据、BepInEx 与 interop，插件版本以[在线探测](bridge/README.md#升级后在线探测)为准。相同函数名无法保证参数布局、卡片效果和消息格式不变。新版或自编译 DLL 可能只得到 `review`，仍应实测连锁与回放。

新运行目录的 `sources.json` 记录初始化时的脚本包和扩展包摘要。旧目录缺少该文件会提示复验，仍可照常使用。需要重新同步时将 `MDPRO3_RUNTIME_DIR` 指向全新的空闲路径，再执行 `python -X utf8 headless/setup_runtime.py`。检查不会覆盖原目录。不要把新清单直接复制到旧目录。

Agent 可用以下方式将检查接在开房前。退出码 0 表示通过当前检查策略，1 表示所选模式存在阻断项，严格模式下 2 表示需要人工复验。普通模式的警告不会自动禁止开房。

```powershell
python -X utf8 headless/compatibility.py --mode server --strict --json
if ($LASTEXITCODE -ne 0) { throw 'Review compatibility before hosting.' }
```

## 教学工坊快速上手

首次使用先完成[一键安装](#一键安装与环境诊断)。已有环境也可以直接启动。

1. 双击仓库根目录的 `教学工坊.cmd`。首次启动会自动准备本地卡库和脚本。
2. 在浏览器里点「打开」→「黑洞与神之宣告」，或点「新建」自定义双方的手牌、场面、墓地、除外区和牌组。
3. 点右上角 **「在 MDPro3 中开始」**。从 A 方主要阶段 1 开始，在同一个游戏窗口操作双方。再次开局前先退出这次启动的客户端。

要给两位 Agent 分别发题，或生成可导入的教学回放，请用底部「无窗口练习」。[完整使用说明](headless/studio/README.md)包含指定起手、调整牌序、连续添加、误删恢复和回放导入。

## 环境

无窗口路径在 Windows x64、64 位 Python 3.12、中文 MDPro3 1.4.9.2-Test 的资源布局上验证。Python 代码只使用标准库。无需启动 Unity 窗口，无需为无窗口双席安装 BepInEx、Node 或 WindBot。其他版本可能采用不同的消息格式。

请自行提供可信的本地客户端和牌表。仓库不含游戏、DLL、卡片脚本、卡库、卡图、个人牌表或对局记录。依赖和版本见[第三方组件说明](THIRD_PARTY.md)。建议在本地练习和双方同意的对战中使用。原生服务使用本机端口，请在受信任的环境中运行，勿对公网开放。

建议把项目、运行目录和客户端放在可写的本地 NTFS 分区。提交答案和导入回放需要文件系统支持硬链接，双席房间还会在临时目录中创建目录联接。

以下为手动配置方式。已用助手安装的用户可跳过准备步骤，直接进入 `headless` 运行 Python 工具。若手动指定路径，每个新终端都要重新设置变量。PowerShell 示例从仓库根目录开始，使用 `$env:MDPRO3_GAME_DIR` 的复制命令也需先设置该变量。

```powershell
$env:MDPRO3_GAME_DIR = 'C:\Games\MDPro3'
Set-Location .\headless
# 若已通过教学工坊生成过 runtime，可直接检查
$runtime = if ($env:MDPRO3_RUNTIME_DIR) { $env:MDPRO3_RUNTIME_DIR } else { '.\runtime' }
if (-not (Test-Path -LiteralPath $runtime)) { python -X utf8 setup_runtime.py }
python -X utf8 setup_runtime.py --check
```

首次执行从所选客户端的脚本、中文卡库和禁限表生成独立的 `headless/runtime`，按文件名顺序载入 `Expansions/*.ypk` 里的卡片 Lua 和根层 CDB，再复制独立的 CDB。已有目录只用 `--check`。客户端升级时可设置 `$env:MDPRO3_RUNTIME_DIR` 指向新目录再生成，旧目录会保留。`--check` 检查文件与主库，下面的演示才会实际加载 DLL。

## 本地五步演示

以下无窗口命令都在 `headless` 内执行。无需私人牌表，也不会连接任何模型。这个场景是预排脚本，用于验证原生结算、跨席位选区和回放。

```powershell
$run = "director-runs/first-$(Get-Date -Format yyyyMMdd-HHmmss)"
python -X utf8 director.py lessons/ground-collapse.json --out $run
Get-Content -LiteralPath "$run/result.json" -Encoding utf8
```

A 发动「地盘沉下」，选择自己的魔陷区，指定对方 M2、M0，再发动「火球」并选区。预期 `turns=1`、`winner=a`、`lp=[8000,0]`、`steps=5`。产物在 `$run/teacher/lesson.yrp3d`。如需观看，执行下行，再到主客户端的「观看回放」找对应目录名。

```powershell
# 先确认客户端路径正确。刚解压的客户端可能还没有 Replay 目录
if (!(Test-Path -LiteralPath "$env:MDPRO3_GAME_DIR\MDPro3.exe")) { throw 'Check MDPRO3_GAME_DIR' }
New-Item -ItemType Directory -Path "$env:MDPRO3_GAME_DIR\Replay" -Force | Out-Null
python -X utf8 lesson.py import-replay $run --client main
```

## AI 对战大厅

1. 准备两个能在本机执行命令的独立对话。在管理中心点「AI 对战大厅」，选择 GPT、DeepSeek 或 Gemini 中的两位，给两席各放一份 YDK 并指定先攻方。切换成另一席的模型时两席名称会互换，牌组和先攻位置不变。
2. 核对房间规则（8000 LP 单局、自动洗牌、无禁限）。无禁限仍由原生引擎判定牌组能否使用，同名卡超过三张可能被拒绝。房名不能复用。网络注意事项见下方，确认后点「创建房间」。
3. 分别点「复制接管提示」，发到对应对话。提示包含本席的加入命令、卡组名（取自 YDK 文件名）、先后攻和一句鼓励。复制不会触发准备。请勿同时让两个控制端接管同一席。
4. 两席在 10 分钟内自行加入后开局。大厅仅展示公开的场面、回合和连锁快照，每 2.5 秒刷新一次。每次管理中心启动只同时主持一局，其他房间只能旁观。可取消等待，已开始发牌的房间不接受取消。对局上限 1 小时，超时中止不判胜，不自动替选手答题。
5. 保留启动器到终局，误关网页可重新打开。结算后点「打开回放目录」，在各席子目录中找到 .yrp3d，复制到客户端 Replay 目录观看。不要向对手共享裁判日志、原始回放或存档。

**邀请默认使用单次模式。** 如果选手能持续读写同一个子进程，可在首次执行前给加入命令末尾加 `--stream`。一次只运行一种接管方式。常驻进程要保持输入打开，每题用 `reply_to` 回答。遇到缓存不一致时发一行 `?` 重读。完整示例见[常驻模式](AGENTS.md#常驻模式)。

大厅使用已登记的 Windows x64 服务端构建。普通 ZIP 不含游戏和服务端。原版 DLL 可能监听所有网卡，只有在可信环境且已经限制外部入站时才可确认开房。大厅不验证或修改防火墙。自备经核对的仅回环构建可通过 `MDPRO3_LOOPBACK_DLL` 指定，或仅给大厅放在 `headless/loopback/ygoserver.dll`，前者优先。发现无法识别的替代版本时停止，不回退。命令行开房仍按下文操作。

## 开一间双席位房

### 先确认网络环境

本机测试的 MDPro3 1.4.9.2-Test 原生服务监听 `0.0.0.0`。即使两席都连接 `127.0.0.1`，其他网卡也可能接受连接。仅在受信任且已限制外部入站的环境开房。随机端口不能隔离网络访问。

双席房和单人 WindBot 入口都会在发送牌组前核对原生 TCP 监听端口、进程和地址。检查结果保存在本局目录的 `network.json`。默认遇到全网卡监听会在终端警告并继续。无法核实监听或发现本机连接目标归其他进程时会停止。

需要严格检查时，在 `pvp_room.py`、`run_tearlaments.py` 或 `session.py` 的启动命令末尾加 `--require-loopback`。检测到非回环监听时会停止本局，当前测试版 DLL 也会被拦下。检查发生在 DLL 启动之后，不能消除启动瞬间的监听，也不会改写 DLL 或系统防火墙。若环境禁止任何外部监听，可使用[教学工坊](headless/studio/README.md)的「无窗口练习」或 `lesson.py`，这两条路径不启动原生对战服务器。

### 可选的仅本机服务端（Windows x64，实验性）

若希望从首次绑定就只监听本机，在主持端 PowerShell 中选择自己从可信源码编译的回环版，然后照常运行下方命令。仅适用于本仓库的无窗口单人和双席位入口。不要覆盖游戏插件目录，也不要把房间提供的文件作为 DLL 加载。

```powershell
$env:MDPRO3_LOOPBACK_DLL = (Resolve-Path 'D:\your-build\bin\release\x64\ygoserver.dll' -ErrorAction Stop).Path
```

此设置自动开启严格检查。路径无效、加载失败或监听不合要求时停止，不回退到客户端 DLL。核对本局 `network.json` 的 `addresses` 为 `["127.0.0.1"]`，两个布尔值都为 `true`。关闭终端或运行 `Remove-Item Env:MDPRO3_LOOPBACK_DLL` 恢复原版。回环监听仍允许同机进程连接，不能提供身份验证或文件隔离。

<details>
<summary>回环版构建与复验记录</summary>

1. 参考 [YGOPro 服务端固定提交的 Windows 构建](https://code.moenext.com/nanahira/ygopro/-/blob/c2af1f04fd0564348821bc53e9e7edcfc9df18ef/.gitlab-ci.yml) 的 `mat_common` 和 `exec_windows_pro3`。取该提交的 `gframe`、`premake` 和 `premake5.lua`，使用对应的 ocgcore 子模块 `b45dccace089e6c62ebe0d3554f93e04e41fb090` 和 nanahira/irrlicht-1.9 的 `59ac4e49c345cb549068e243c45e8a53d6c44d94`。按 CI 的摘要校验并解压 Lua、SQLite、libevent、zlib 和 xz，按 CI 目录名放置，再合并 `premake` 下的依赖构建文件。
2. 在 [gframe/game.cpp](https://code.moenext.com/nanahira/ygopro/-/blob/c2af1f04fd0564348821bc53e9e7edcfc9df18ef/gframe/game.cpp) 的 `Game::MainServerLoop` 把 `unsigned int listen_ip = INADDR_ANY;` 改为 `unsigned int listen_ip = INADDR_LOOPBACK;`。保留 `StartServer` 最后的 `false` 禁用广播。保留 PRO3 的卡库和脚本加载方式。
3. 本次使用 Premake 5.0.0、VS 2022 v143、Windows SDK 10.0.26100.0。源码子目录导出缺少资源文件时，从 `gframe/premake5.lua` 去掉 `files "ygopro.rc"`。路径含空格时，将 `event/premake5.lua` 两条 xcopy 的 `$(ProjectDir)..` 改成相对项目目录的 `..`。在开发者 PowerShell 的源码根目录执行下列命令。

```powershell
$env:SERVER_PRO3_SUPPORT='1'
$env:BUILD_ALL='1'
$env:USE_SIMD='best'
$env:LOG_IN_CHAT='1'
.\premake5.exe vs2022
MSBuild.exe build\YGOPro.sln /m:3 /p:Configuration=Release /p:Platform=x64
```

4. 在新的终端选择构建产物，完成本仓库的客户端和运行目录配置后，执行 `python -X utf8 -m unittest discover -s headless`。重点检查跨席位连锁、终局、双方回放及监听记录。此构建静态包含上游规则核心，尚未确认与客户端内置版逐项一致。升级后应复验常用卡组。仓库不分发第三方二进制，参见 [第三方说明](THIRD_PARTY.md)。

</details>

### 1. 主持端开房

先确认两位 Agent 都有持续执行命令的能力。将两份可用的 YDK 路径和未用过的房间名填入命令。主持端保持运行，自己参赛时另开一个控制端。默认对局为 8000 LP，无禁限表，原生引擎检查牌组。`--port 0` 自动选择空闲端口。

```powershell
python -X utf8 pvp_room.py --create demo01 --players GPT DeepSeek --first GPT --port 0 --gpt-deck 'C:\Decks\A.ydk' --deepseek-deck 'C:\Decks\B.ydk'
```

要换 Gemini 就替换相应的席位名、先攻名和牌组参数，例如 `--players Gemini DeepSeek --first Gemini --gemini-deck … --deepseek-deck …`。未传牌表时在主客户端的 Deck 目录按席位查找 `gpt.ydk`、`deepseek.ydk` 或 `gemini.ydk`。

### 2. 分别发给两位 Agent

初次使用一套牌时，建议先让选手按[训练指南](TRAINING.md)整理自己牌组的起手和备选路线。开局时只给本席的笔记和任务。可选的[牌组记忆库](DECK_MEMORY.md)使用 Node.js 24，赛前由可信控制端查询，赛后录入和复验。对局进程不会自动读写记忆或根据笔记代答。

> 你控制 GPT 席。在仓库根目录读 AGENTS.md，然后进入 headless。加入 demo01 的 gpt 席，确认 player 是 GPT。只读本席可见信息，自己决定每次有意义的动作。持续接管直到本席收到 finished 或明确中止。返回胜负、回合数、耗时和回放位置。

> 你控制 DeepSeek 席。在仓库根目录读 AGENTS.md，然后进入 headless。加入 demo01 的 deepseek 席，确认 player 是 DeepSeek。只读本席可见信息，自己决定每次有意义的动作。持续接管直到本席收到 finished 或明确中止。返回胜负、回合数、耗时和回放位置。

两席各运行自己的命令。加入不等于自动打牌。支持持续读写标准输入输出的 Agent 优先按[常驻模式](AGENTS.md#常驻模式)使用 `--stream`，其他环境继续使用单次读写。每席只运行一个控制端。

本席的 `auth` 会提示何时能一起指定召唤落点和攻守，或一次指定三张送墓素材的顺序。默认仍逐题作答。对手行动、抽牌、候选变化或素材身份不清时，联合选择停止，模型从实际窗口继续。见[授权样例与停止条件](AGENTS.md#短计划与停止条件)。

```powershell
# GPT 的终端
$env:MDPRO3_SEAT_DIR = Join-Path $PWD 'rooms\demo01\gpt'
python -X utf8 drive.py --join demo01 --seat gpt --wait 120
# DeepSeek 的终端
$env:MDPRO3_SEAT_DIR = Join-Path $PWD 'rooms\demo01\deepseek'
python -X utf8 drive.py --join demo01 --seat deepseek --wait 120
```

可选的 `MDPRO3_SEAT_DIR` 将当前终端的 `drive.py` 绑定到本局本席绝对目录，能拦截误加入、误读或误答其他席位。两位选手应使用各自独立的进程环境。换局时更新绑定，转去单人或教学模式前执行 `Remove-Item Env:MDPRO3_SEAT_DIR`。不设置时保留原有命令。公开列表和观战不受绑定影响。

### 3. 旁观与赛后核验

```powershell
python -X utf8 drive.py --list
python -X utf8 drive.py --room demo01 --watch --follow
Get-Content -LiteralPath .\rooms\demo01\result.json -Encoding utf8
```

**遇到 `stopped` 怎么办？** Windows 暂时拒绝更新 `state.json` 时，桥接会自动重试约 2 秒，期间无需重新提交。恢复后继续当前局面，不会替模型选牌。若两席收到 `stopped`，请停止提交，由主持人查看房间里的 `referee/error.json`。已中止的房间无法续局，排除占用或权限问题后请用新房名开局。裁判日志可能包含隐藏信息，请勿直接发给选手。

两席都准备后才会发牌。默认准备时限 600 秒，对局时限 3600 秒，单题 90 秒提醒。提醒不代答，超时不判胜。每局用新房名。`result.json` 记录胜负、回合、分段耗时及双方回放相对路径。`ready_wait_s` 是准备等待，`runtime_setup_s` 是运行环境启动，`model_roundtrip_ms` 包含控制端与工具往返。要看对战回放，可将其中一个 `.yrp3d` 复制到客户端 `Replay` 下的全新文件名。

新建双席房将原始记录移到裁判目录。以下路径相对本局根目录，已有房间和回放无需迁移。

| 使用者 | 路径 | 内容 |
|---|---|---|
| 选手 | `<席位>/` | 本席状态、候选、读写回执、警告和本席结果。通过 `drive.py` 操作 |
| 观众 | `public.json` | 通过 `--watch` 读取公开场面，不含手牌和待答题 |
| 主持 | `referee/<席位>/` | `wire.jsonl`、`decisions.jsonl`、服务端回放包和 `.yrp3d`。导入工具请使用根目录 `result.json` 的 `replays` 映射，兼容新旧路径 |
| 主持 | `referee/error.json` | 中止详情，可能包含原始报文。外层 `error.json` 只提供中止提示 |

赛后对照 `timing.<席位>.decision_timing`。其中 `live.count` 是成功的现场提交数，`mechanical_unique` 是唯一合法回复，`planned` 和 `priority_pass` 是选手授权的后续操作。没有发生的类别可能缺省。一次失败重试不会增加成功提交数。要确认常驻通道确实使用过，可查 `live_timing.stream_wait_ms.count` 是否大于零。它记录从输出问题到收到输入的时间，不能单独代表模型推理速度。

**信任边界**　目录划分和终端绑定只防止常规操作误读。同一 Windows 用户可修改环境变量或直接打开其他文件。可信练习可以使用此模式。正式盲评应由独立主持进程持有房间、牌表和回放，只向隔离的选手环境转发各自的 `drive.py` 输入输出。不要把整个工作区挂载给选手。发布前另行检查记录和截图。

## 可选的 WindBot

用法和上游源码布局见 [第三方组件说明](THIRD_PARTY.md)。编译后可以用以下命令开单席训练。第二个终端用 `drive.py` 操作同一运行名。

```powershell
python -X utf8 run_tearlaments.py solo01 --player-name Gemini --deck 'C:\Decks\A.ydk' --opponent Albaz --port 0
python -X utf8 drive.py solo01 --wait 120
```

`Albaz` 和 `Exosister` 是可选脚本对手。`--probe` 到首个待答题停止。`--policy-benchmark` 仅用于离线脚本基准，不可算作模型实战。

## 验证

维护者可从仓库根目录运行 `python -X utf8 scripts/check.py`，无需游戏资源即可检查 Python、Node.js 和 C# 双席视角。已配置独立测试客户端和网络限制时，加 `--native` 运行完整测试。环境要求、GitHub Actions 范围和源码包制作见[检查与发布](RELEASING.md)。下方命令用于单独检查各模块。

```powershell
# 在 headless 目录，无需卡库
python -X utf8 -m unittest test_authorization test_lobby test_place test_portable.OfflineTest test_public_room test_studio

# 准备完本机资源后，含机械对练、教学和原生决策测试
python -X utf8 -m unittest discover

# 在仓库根目录，分别验证工坊摆场、窗口控制和可选记忆库
node --test scripts/test-studio-scene.mjs
node --test scripts/test-player-guards.mjs
node --test scripts/test-deck-memory.mjs
```

找不到 DLL 时检查客户端下 `MDPro3_Data/Plugins/x86_64`，需要 `ocgcore.dll` 和 `ygoserver.dll`。找不到卡组时检查传入的 YDK 路径。若已有同名房间，加入现有房或换名，勿删除运行中的目录。遇到未知原生询问时保留报错，停止自动提交。

## 许可证

Copyright (c) 2026 chawanzhen

本项目原创的桥接源码、文档、测试和示例采用 [MIT 许可证](LICENSE)。复制或分发本项目的全部或实质部分时，请保留版权声明和许可声明。

MDPro3 客户端、原生引擎、外部源码、卡库、脚本及美术资源各自遵循其权利人的许可。若计划分发包含这些组件的程序，请先核对[第三方组件和分发边界](THIRD_PARTY.md)。
