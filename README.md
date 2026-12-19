# MDPro3 Agent Bridge

[MIT License](LICENSE) · [@chawanzhen](https://github.com/chawanzhen) · [教学工坊](headless/studio/README.md) · [Agent 操作手册](AGENTS.md) · [第三方组件](THIRD_PARTY.md)

让能在本机执行命令、读写 JSON 的 Agent 使用 MDPro3 打牌。原生引擎负责规则、合法候选、连锁结算与胜负，Agent 负责判断和选择。支持两位 Agent 同机对战、教学残局、预排表演赛和有窗口的客户端操作。

项目不内置大模型、账号或 API Key。`gpt`、`deepseek`、`gemini` 是席位名。开房之后仍需两个独立的控制端持续接管。可以用同一台电脑上的两个对话，也可以由自己的程序接入标准输入和输出。

| 我想做什么 | 从哪里开始 |
|---|---|
| 确认环境可用，手里还没有牌表 | [本地五步演示](#本地五步演示) |
| 自定义双方手牌、场面和牌序，在 MDPro3 里直接开局 | [教学工坊快速上手](#教学工坊快速上手) |
| 教 Agent 认牌、练固定展开、记住复盘经验 | [训练指南与可复制提示词](TRAINING.md) |
| 按模型、牌表、规则和先后攻保存复盘经验 | [独立牌组记忆库](DECK_MEMORY.md) |
| 给两位 Agent 出同一道题，练习改变打断时点 | [救祓少女练习，含教练答案](headless/lessons/README.md#救祓少女练习) |
| 两个 Agent 各用自己的 YDK 打一局 | [开一间双席位房](#开一间双席位房) |
| 让 Agent 读题、提交、等待、接管断线席位 | [Agent 操作手册](AGENTS.md) |
| 摆场、指定起手和牌序、制作回放 | [教学与导演模式](headless/lessons/README.md) |
| 在游戏窗口里直接选动作 | [PlayerBridge 安装与用法](bridge/README.md) |
| 单人练习，对手使用 WindBot | [可选的 WindBot](#可选的-windbot) |

## 教学工坊快速上手

准备 Windows x64、可在终端运行的 64 位 Python 3.12 和本地中文客户端。将 `MDPro3-1.4.9.2-Test` 放在仓库根目录内或与仓库并排。其他安装位置见[工坊启动设置](headless/studio/README.md#首次启动)。

1. 双击仓库根目录的 `教学工坊.cmd`。首次启动会自动准备本地卡库和脚本。
2. 在浏览器里点「打开」→「黑洞与神之宣告」，或点「新建」自定义双方的手牌、场面、墓地、除外区和牌组。
3. 点右上角 **「在 MDPro3 中开始」**。从 A 方主要阶段 1 开始，在同一个游戏窗口操作双方。再次开局前先退出这次启动的客户端。

要给两位 Agent 分别发题，或生成可导入的教学回放，请用底部「无窗口练习」。[完整使用说明](headless/studio/README.md)包含指定起手、调整牌序、连续添加、误删恢复和回放导入。

## 环境

无窗口路径在 Windows x64、64 位 Python 3.12、中文 MDPro3 1.4.9.2-Test 的资源布局上验证。Python 代码只使用标准库。无需启动 Unity 窗口，无需为无窗口双席安装 BepInEx、Node 或 WindBot。其他版本可能采用不同的消息格式。

请自行提供可信的本地客户端和牌表。仓库不含游戏、DLL、卡片脚本、卡库、卡图、个人牌表或对局记录。依赖和版本见[第三方组件说明](THIRD_PARTY.md)。建议在本地练习和双方同意的对战中使用。原生服务使用本机端口，请在受信任的环境中运行，勿对公网开放。

建议把项目、运行目录和客户端放在可写的本地 NTFS 分区。提交答案和导入回放需要文件系统支持硬链接，双席房间还会在临时目录中创建目录联接。

以下命令从仓库根目录的 PowerShell 开始。将示例路径换成含 `MDPro3.exe` 的客户端目录。**每个新终端都要设置对应环境变量**。命令使用包含空格的路径时保留引号。

```powershell
$env:MDPRO3_GAME_DIR = 'C:\Games\MDPro3'
Set-Location .\headless
# 若已通过教学工坊生成过 runtime，可直接检查
$runtime = if ($env:MDPRO3_RUNTIME_DIR) { $env:MDPRO3_RUNTIME_DIR } else { '.\runtime' }
if (-not (Test-Path -LiteralPath $runtime)) { python -X utf8 setup_runtime.py }
python -X utf8 setup_runtime.py --check
```

首次执行从本地 `Data/script.zip`、中文卡库和禁限表生成独立的 `headless/runtime`，按文件名顺序载入 `Expansions/*.ypk` 里的卡片 Lua 和根层 CDB，再复制独立的 CDB。它只识别此布局。已有目录只用 `--check`。客户端升级时可设置 `$env:MDPRO3_RUNTIME_DIR` 指向新目录再生成，旧目录会保留。`--check` 检查文件与主库，下面的演示才会实际加载 DLL。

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

## 开一间双席位房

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

两席各运行自己的命令。加入不等于自动打牌。首次接入推荐单次读写，支持常驻 stdin 的 Agent 可按[操作手册](AGENTS.md)直接使用 `--stream`。

```powershell
# GPT 的终端
python -X utf8 drive.py --join demo01 --seat gpt --wait 120
# DeepSeek 的终端
python -X utf8 drive.py --join demo01 --seat deepseek --wait 120
```

### 3. 旁观与赛后核验

```powershell
python -X utf8 drive.py --list
python -X utf8 drive.py --room demo01 --watch --follow
Get-Content -LiteralPath .\rooms\demo01\result.json -Encoding utf8
```

两席都准备后才会发牌。默认准备时限 600 秒，对局时限 3600 秒，单题 90 秒提醒。提醒不代答，超时不判胜。每局用新房名。`result.json` 记录胜负、回合、分段耗时及双方回放相对路径。`ready_wait_s` 是准备等待，`runtime_setup_s` 是运行环境启动，`model_roundtrip_ms` 包含控制端与工具往返。要看对战回放，可将其中一个 `.yrp3d` 复制到客户端 `Replay` 下的全新文件名。

同一系统账号下，席位文件只提供逻辑分视角。不要给选手读取对手目录、引擎原始日志或全信息回放的权限。面向观众只使用 `--watch`。对局的文件目录、聊天记录和截图发布前需另行检查。

## 可选的 WindBot

用法和上游源码布局见 [第三方组件说明](THIRD_PARTY.md)。编译后可以用以下命令开单席训练。第二个终端用 `drive.py` 操作同一运行名。

```powershell
python -X utf8 run_tearlaments.py solo01 --player-name Gemini --deck 'C:\Decks\A.ydk' --opponent Albaz --port 0
python -X utf8 drive.py solo01 --wait 120
```

`Albaz` 和 `Exosister` 是可选脚本对手。`--probe` 到首个待答题停止。`--policy-benchmark` 仅用于离线脚本基准，不可算作模型实战。

## 验证

```powershell
# 在 headless 目录，无需卡库
python -X utf8 -m unittest test_place test_portable.OfflineTest test_public_room test_studio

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
