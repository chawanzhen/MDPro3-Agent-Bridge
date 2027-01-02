# 更新记录

## 1.0.0 RC11 · 无窗口投掷结果与扩展选项

[下载 Windows x64 便携版](https://github.com/chawanzhen/MDPro3-Agent-Bridge/releases/download/v1.0.0-rc.11/MDPro3-Agent-Bridge-1.0.0-rc.11-win-x64.zip) · [发布说明与校验值](https://github.com/chawanzhen/MDPro3-Agent-Bridge/releases/tag/v1.0.0-rc.11)

- 单次和常驻控制端都能在 `recent` 读到双方的原始骰子点数和硬币正反面，按投掷顺序列出。相同结果可区分，异常消息会提示无法解析。
- 投掷会清除上一题残留的提示和战斗放行状态。旧计划中断，新的改点、翻面和目标选择交回模型。即便连续移卡或自动提交唯一合法回复，投掷记录仍保留到本席下一次现场回答。
- 扩展卡的效果与选项从已安装扩展的 `texts.str1` 至 `str16` 读取，覆盖顺序与卡名一致。缺少文案时保留卡名和编号。原生候选顺序与回复格式不变。
- 升级时请解压到新目录，点击「安装 / 更新」同步本机扩展。便携包不含游戏、扩展包或私人牌表。

## 1.0.0 RC10 · 环境检查、脚本兼容与开局保护

[下载 Windows x64 便携版](https://github.com/chawanzhen/MDPro3-Agent-Bridge/releases/download/v1.0.0-rc.10/MDPro3-Agent-Bridge-1.0.0-rc.10-win-x64.zip) · [发布说明与校验值](https://github.com/chawanzhen/MDPro3-Agent-Bridge/releases/tag/v1.0.0-rc.10)

本版合并 RC9 与 RC10。RC9 未单独发布，使用 RC8 或更早版本的用户可直接升级。

### 环境检查与脚本目录兼容

- 便携版和源码版安装助手统一显示九项检查结果。选中项目可查看中文解决建议，完整信息保留在「运行日志」。
- 区分教学演示、文件检查、可选组件和网络确认。游戏更新或扩展变化时显示与运行目录不一致的文件。可通过 `--health` 读取同一套检查结果。
- 新增 `Resources` 等资源目录、`scripts.zip`、复数脚本目录和多种 ZIP 目录结构。继续优先使用 `Data/script.zip`，详见[兼容清单](COMPATIBILITY.md#脚本识别范围)。

### 开局前检查卡片脚本与终局处理

- 安装和诊断显示缺失或空脚本涉及的卡片数量及示例。管理中心、双席房、单人对练和教学场景会检查本次使用的卡片，避免效果缺失后跳过连锁机会。
- 终局时先等待原生服务自行退出，减少重复停服导致房间结果未写入的风险。
- 同一压缩包内的重复脚本会报错。不同扩展包仍按原顺序加载。
- 新建的解压脚本清单会区分内容变动与单纯修改时间的变化。对战期间的应答与授权规则保持不变。

## 1.0.0 RC8 · 自动识别卡片脚本

[下载 Windows x64 便携版](https://github.com/chawanzhen/MDPro3-Agent-Bridge/releases/download/v1.0.0-rc.8/MDPro3-Agent-Bridge-1.0.0-rc.8-win-x64.zip) · [发布说明与校验值](https://github.com/chawanzhen/MDPro3-Agent-Bridge/releases/tag/v1.0.0-rc.8)

- 安装器优先使用 `Data/script.zip`。找不到时会在[所选客户端的常见目录](COMPATIBILITY.md#脚本识别范围)里查找脚本包或已解压的脚本。无需自己重打包。
- 安装日志显示脚本位置。找到多套可用备选时列出路径并停止，避免混用。启动、诊断和安装使用相同的识别规则。
- 保留原来的扩展加载顺序和对战控制协议。使用本机 MDPro3 资源验证了替代布局，尚未验证所有 MyCard 发行版本。

## 1.0.0 RC7 · 修复无窗口对战意外中止

[下载 Windows x64 便携版](https://github.com/chawanzhen/MDPro3-Agent-Bridge/releases/download/v1.0.0-rc.7/MDPro3-Agent-Bridge-1.0.0-rc.7-win-x64.zip) · [发布说明与校验值](https://github.com/chawanzhen/MDPro3-Agent-Bridge/releases/tag/v1.0.0-rc.7)

- Windows 暂时拒绝替换席位的 `state.json` 时，桥接会在约 2 秒内重试发布同一份局面。文件恢复可写后继续原题，不重发动作，不改变模型授权。
- 持续失败时，两席控制端都会收到 `stopped`。主持人可在 `referee/error.json` 查看错误、尝试次数和耗时。已恢复的重试记录在对应席位的 `wire.jsonl` 中。
- 原生双席机械联调在提交后、连锁询问和战斗选择时模拟文件占用。与无占用对照局相比，34 条引擎回复逐条一致，两席均生成回放。

## 1.0.0 RC6 · Windows 便携版与双席授权更新

[下载 Windows x64 便携版](https://github.com/chawanzhen/MDPro3-Agent-Bridge/releases/download/v1.0.0-rc.6/MDPro3-Agent-Bridge-1.0.0-rc.6-win-x64.zip) · [发布说明与校验值](https://github.com/chawanzhen/MDPro3-Agent-Bridge/releases/tag/v1.0.0-rc.6)

本版打包了管理中心、双席授权和精简邀请。ZIP 自带 Python 和启动器。游戏、卡库、对战服务端 DLL、模型账号与窗口插件由用户自行准备。旧版用户请先备份并解压到新目录。

### 玩家与主持人

- 在源码目录双击 **一键安装.cmd**，选择本机客户端。安装助手准备运行资源、验证教学样例和回放，支持只读诊断。安装完成后从 **管理中心.cmd** 进入。
- [管理中心](README.md#统一管理中心)整合教学摆场、牌表检查、教学回放、牌组记忆入口和环境帮助。可按说明备份与迁移本地教学存档。
- [AI 对战大厅](README.md#ai-对战大厅)支持选择两位模型、各自的 YDK 和先攻方。每席的短邀请包含加入命令、本席牌表文件名、先后攻和鼓励语。观战页只显示公开信息。
- 双席对局的原生回放与原始日志移到裁判目录。主持人按房间根目录 `result.json` 的 `replays` 取文件。已有房间不用迁移。

### Agent 接入

- 单次命令仍可使用。支持持续标准输入输出的控制端可用 [常驻模式](AGENTS.md#常驻模式)，按题目票据回答。重连或无法确认缓存时读取全量场面。
- 当前窗口的 `auth` 提供可选写法。模型可以提前指定已决定的放置位置与攻守，或者明确放弃指定时点的连锁。未授权时保持逐题选择。
- 仅在满足条件的三张送墓素材首题提供 `materials`。使用首题的三个不同候选编号指定顺序。桥接逐张检查卡号、位置、已选集合和剩余候选。遇到插入事件、重排或歧义时停止。教学局仍只接受当前题的决定。
- 窗口插件增加席位视角检查与版本探测。更新客户端后按 [PlayerBridge 指南](bridge/README.md)重新验证。

### 升级与验证

1. 先保存场景，等现有房间结束，关闭服务。将新版解压到新的可写目录，保留旧工具和存档。
2. 对照[兼容清单](COMPATIBILITY.md)完成安装与诊断。开房前核对[监听范围](README.md#先确认网络环境)。同一系统账号下的目录划分只提供逻辑隔离。
3. 维护者可执行 [源码检查](RELEASING.md)。GitHub Actions 只跑不需要游戏的检查，原生对局、窗口插件装载和回放观看需本机验证。

本次提交前的本机原生测试包含教学、双席连锁、视角、超时和回放。另用一场已完成的双席实战复核了 330 个决策窗口，按相同选择重放后双方的原生回复逐字节一致。该检查只覆盖这场已发生的对局。仓库不包含对局存档或模型凭据。
