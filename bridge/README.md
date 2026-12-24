# 有窗口的 PlayerBridge

用于自己控制的本地 MDPro3 单人练习，或双方都同意的本机测试局。插件在客户端主线程读取当前席位的可见状态，执行选定的 UI 动作。Agent 通过本机文件交换 JSON。请让每位 Agent 只访问自己的客户端目录和进程。能写入该目录的其他进程也能发指令，严禁将交换目录共享到网络或同步到仓库。

## 准备与安装

[一键安装](../README.md#一键安装与环境诊断)只检查窗口桥接文件，插件仍需按下文安装。未显式指定客户端时，`player.ps1` 和 `openPlayer` 可读取助手保存的游戏路径。多客户端请逐席明确指定目录，编译时仍需传入 `GameDir`。

**首次编译需要 net6.0 引用包。** 在只装 .NET 9 SDK、NuGet 缓存为空的 Windows 环境中，完全离线构建会报 NU1101。可先配置可信的 NuGet 源并执行下方构建，或提前准备兼容的离线源。本机验证恢复了 Microsoft.NETCore.App.Ref、Microsoft.WindowsDesktop.App.Ref 和 Microsoft.AspNetCore.App.Ref。恢复完成且依赖未改变时，可在同一环境给构建命令追加 `--no-restore` 重新编译。参考 [Microsoft 引用程序集说明](https://learn.microsoft.com/en-us/dotnet/standard/assembly/reference-assemblies)。

用户自行准备 Windows x64 的 MDPro3 IL2CPP 客户端、可用的本地牌表、匹配的 BepInEx 6 Unity IL2CPP、支持编译 net6.0 的 .NET SDK 和 Node.js。项目所用客户端目录对应 1.4.9.2-Test，BepInEx 为 6.0.0-be.793。客户端内部类可能随版本变化。建议使用独立的测试副本。

1. 按 BepInEx 说明安装到客户端，在正常启动一次并退出后确认已有 `BepInEx\interop\Assembly-CSharp.dll`。运行单人练习还需要本地 WindBot。
2. 在仓库根目录的 PowerShell 中执行下列命令。第一行替换成自己的客户端根目录，目录内应有 `MDPro3.exe`。未设置时默认使用仓库下的 `MDPro3-1.4.9.2-Test`。新终端需要重新设置变量。

```powershell
$env:MDPRO3_GAME_DIR = 'C:\Games\MDPro3'
dotnet build .\bridge\PlayerBridge.csproj -c Release "-p:GameDir=$env:MDPRO3_GAME_DIR"
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
Copy-Item -LiteralPath .\bridge\bin\Release\net6.0\PlayerBridge.dll -Destination "$env:MDPRO3_GAME_DIR\BepInEx\plugins\PlayerBridge.dll" -Confirm
```

3. 启动这份客户端，进入主菜单。在同一终端执行 `& .\scripts\player.ps1 state`。预期 JSON 中有 `bridgeVersion: 3`、`scene` 和 `ticket`。主菜单的 `playing` 为 false 属正常。只保留这一路径下的一个目标进程即可，其他客户端目录不受影响。

## 升级后在线探测

在启动目标客户端后，从仓库根目录执行 `& .\scripts\player.ps1 probe`。使用与安装时相同的 `MDPRO3_GAME_DIR`。探测只请求一次 state，摘要不包含卡片、动作、票据或手牌。主菜单返回 `playing=false` 正常。

- `protocol=v3` 表示识别到协议 3，并通过当前状态的票据、场景、候选、连锁、事件和优先权字段检查。`plans=true` 表示协议支持短计划，每一步仍需原有授权和窗口复核。
- `legacy-single` 表示旧协议或未标版本，基础结构通过时仍可单步操作，禁止跨窗口计划。
- 遇到未知协议、无效票据或缺少关键字段，先停止提交，核对客户端目录、进程和插件。使用更新后生成的 interop 重新编译插件。切勿通过手改版本号恢复提交。

探测通过只证明当前状态可读。验证实际对局仍需按下方流程检查双方视角和操作。PowerShell 的 `act` 和 `solo` 会在提交前额外读一次状态，Node 控制端在读状态时复核协议。原始 `state` 命令仍可用于诊断，输出可能带有本席私有信息。

## Agent 操作步骤

> 只控制指定客户端。先读 state，检查对局、阶段、连锁、合法动作和 ticket。每个有意义的决定都由你作出。按候选原文和下标选择，不因只有一个发动选项就跳过是否发动的判断。出现新连锁、对方动作、抽牌、素材不明或候选变化时重新看状态。不能读取对手私有文件。超时先查状态，禁止盲重发。

已有本地对局直接读状态。需要自己开单人练习时，在主菜单运行 `& .\scripts\player.ps1 solo -Deck '牌表文件名去掉.ydk后缀'`。它会切换当前牌表，使用 17931 端口，先确认端口空闲。按窗口实际给出的 Ready、Start、先后攻选项逐步选择。

```powershell
$s = & .\scripts\player.ps1 state | ConvertFrom-Json
$s | ConvertTo-Json -Depth 12
$s.actionDetails | Format-Table index,label,uid,zone,slot
```

从这次 `actions` 里选定一个动作，使用从 0 开始的下标。以下函数只定义提交方式，调用时传入刚才的状态与自己选定的整数下标。

```powershell
function Submit-PlayerChoice($state, $index) {
    if ($index -isnot [int] -or $index -lt 0 -or $index -ge $state.actions.Count) { throw 'Invalid index' }
    & .\scripts\player.ps1 step -Ticket $state.ticket -Index $index
}
```

- `step` 返回已接受的动作和后续状态。`decision` 时用返回的 `state` 重新判断。`waiting` 时用 `& .\scripts\player.ps1 wait` 继续等。`scene_changed` 时重新读状态。`finished` 时检查胜负并停止。
- 候选为空时等待。票据失效、超时或进程重启时丢弃旧下标并重新读状态。只在明确选择单张卡且同意确认时给 `step` 加 `-ConfirmCard`。
- 常驻 Node 会话可在仓库根目录用 `const {openPlayer} = await import('./scripts/player-client.mjs')`，然后调用 `const player = openPlayer(pid, root)`、`await player.state()` 和 `await player.step(ticket, index)`。显式根目录优先于环境变量。使用前按完整可执行文件路径确认 PID。存活检查不能排除 PID 已被其他进程复用。
- 建议先用单步。旧版插件缺少完整连锁和事件信息，版本低于 3 或缺少版本号时，计划会报告 bridgeVersion 不匹配，选区与表示形式也需单步提交。这个窗口插件未提供回放播放命令。

## 双客户端视角与本机联调

在独立客户端副本上分别创建 `openPlayer(pid, root)`，只把对应的实例交给本席。使用无其他人可接入的测试网络。窗口版房主从该客户端的插件目录加载服务端，**不会读取无窗口版的 `MDPRO3_LOOPBACK_DLL`**。本机验证用回环版服务端的独立副本。客户端自带版可能监听全部网卡。

在主菜单由房主调用 `await player.localRoom({role:"host", port, deck})`，待房主入房后，访客使用同一端口及自己的牌表调用 `await player.localRoom({role:"guest", port, deck})`。两端的 `deck` 都是各自 Deck 目录中的文件名，不带 .ydk。逐次读取 state，按当前票据选择准备、开始、猜拳、先后攻和每个决策。客户端本身的自动猜拳或连锁设置会影响出现的窗口。

调用 `await player.localRoom({role:"inspect"})` 可检查本席。新版在回合开始后额外返回 `nativeSelf` 和 `localSelf`。对局外这两个值为 null，旧插件可能不返回。

| 字段 | 含义 |
|---|---|
| role / host / seat | 连接方式、当前是否为房主、房间座号。独立服务端的首位加入者也可能是房主 |
| nativeSelf | 原生双人对局编号，先攻为 0，后攻为 1 |
| localSelf | 客户端换算后的本席，正常为 0。若稳定进入回合后仍不为 0，请停止提交并核对版本与进程 |
| cards.side / chain.controller / lp | 0 为本席、1 为对手，LP 本席在前。控制权变化按当前控制者显示，切勿按房间座号再次翻转 |
| clock.decisionRemainingMs | 来自客户端计时器的最近读数。无限时、未同步或对方计时时可能为 null。是否有操作以当前票据和候选为准 |

对方手牌、盖卡和里侧除外保留占位，隐藏卡名、卡号、属性和 uid。己方牌组或额外卡组的动作标签用 `[区域/-]` 省略牌序。候选下标仍以当前 actions 为准，遇到同名或不明确的选项请重新判断。短计划使用旧标签时需要重新核对。票据过期后不得自动代选。

## 排查与验证

使用 .NET 9 SDK 在仓库根目录运行 `dotnet run --project scripts/duel-view-tests -c Release`，可独立测试卡片可见性、双方原生编号的连锁与目标换算、计时归属，不需要客户端。客户端升级后再双开交换先攻，核验暗牌、公开召唤、跨席连锁、控制权转移与归还、伤害和终局。

若提示未找到唯一进程，检查 `Get-Process -Name MDPro3 | Select-Object Id,Path`。若桥接没加载，查看目标目录的 `BepInEx\LogOutput.log` 和 `BepInEx\PlayerBridge\<PID>`。缺少程序集时先核对客户端版本和 interop 是否已生成。

在仓库根目录运行 `node --test scripts/test-player-guards.mjs`，无需游戏或 npm 安装。测试覆盖目录选择、失效 PID、增量数据与短计划边界。插件装载、UI 操作和对局结果仍需在目标客户端验证。
