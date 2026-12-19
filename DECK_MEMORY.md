# Agent 牌组记忆库

把一条值得再用的经验存下来，下一局只取和本席牌表、规则、先后攻匹配的建议。**调用时机是赛前和赛后。** 正在对局时继续使用 [AGENTS.md](AGENTS.md) 的控制方式。工具不读取房间、回放、对手资料或决策日志，不连接模型，不向游戏提交动作。

这是可选工具。需要 Node.js 24，使用内置模块，无需安装 npm 依赖。以下 PowerShell 命令从仓库根目录执行。普通对局不需要配置记忆库。

## 谁持有密钥

| 角色 | 允许的工作 |
|---|---|
| 主持人或可信控制程序 | 分别初始化三个模型，保管各自的密钥，按席位选用固定的模型、牌表、规则与先后攻。 |
| 选手 | 接收自己的建议。赛后用自己的可见事实写复盘草稿，复验后才确认。 |
| 对局引擎 | 照常给出合法候选和结算，不接收这些笔记。 |

每个模型都有单独的随机密钥和加密文件。工具使用 Node.js 内置的 [AES-256-GCM](https://nodejs.org/api/crypto.html#class-cipheriv) 并将模型名与文件版本一起认证。换模型名、密钥不符、密文损坏都会报错。三种身份是 `gpt`、`deepseek`、`gemini`，同名模型的多个对话使用同一份授权就能共享该模型的经验。

**同一个 Windows 账号下，能读取全部密钥的程序也能读取全部记忆。** 推荐让可信控制程序代查，只把本席的 `recall` 结果发给模型。若选手能自由执行本机命令，使用独立系统账号或限制文件与进程访问的沙箱。只靠新建对话、目录名或提示词无法提供这种隔离。密钥文件是明文凭据，和密文分开保管、分开备份，勿写进仓库、对话、命令参数或共享日志。丢失密钥后无法恢复旧记录。

## 第一次设置

**只由主持人执行一次。** 例子中的密钥目录仅供可信主持人访问。默认密文目录在用户主目录的 `.mdpro3-agent-bridge\memory`，可在初始化前通过 `MDPRO3_MEMORY_HOME` 指定仓库外的独立目录，之后每次使用同一目录。初始化拒绝覆盖已有密钥或记忆库。

```powershell
$keyDir = Join-Path $env:LOCALAPPDATA 'MDPro3-Host-Keys'
foreach ($agent in 'gpt','deepseek','gemini') {
    node scripts/deck-memory.mjs init --agent $agent --key-dir $keyDir
    if ($LASTEXITCODE -ne 0) { throw "初始化失败 $agent" }
}
```

## 一次完整的使用流程

以下只演示 GPT 席。使用**单独的记忆管理终端**，只在这个终端内加载一把密钥。不要从这里启动游戏、模型、对局房间或其他程序，它们可能继承环境变量。不要使用 `setx`。把示例路径换成授权给这一席的实际 YDK。

### 1. 赛前取建议

```powershell
$OutputEncoding = [Text.UTF8Encoding]::new($false)
$keyDir = Join-Path $env:LOCALAPPDATA 'MDPro3-Host-Keys'
$agent = 'gpt'
$env:MDPRO3_MEMORY_KEY = (Get-Content -LiteralPath (Join-Path $keyDir "$agent.key") -Raw -Encoding utf8 -ErrorAction Stop).Trim()
$scope = @('--agent', $agent, '--deck', 'C:\Decks\A.ydk', '--rules', 'unlimited-v1', '--side', 'first')
node scripts/deck-memory.mjs recall @scope
```

- `--deck` 按 YDK 文件原始字节计算 SHA-256，只存摘要。相同文件改名可复用。内容、顺序、注释或换行改变都会分到新版本。
- `--rules` 是主持人指定的规则版本标识。更换禁限表、卡片脚本或采用不同教学规则时主动换标识。工具不会推断版本。先攻用 `first`，后攻用 `second`。
- `recall` 只返回本范围内已复验且未撤回的建议。按最近确认时间排序，默认最多 3 条。可追加 `--query 马尔法 --limit 2`，按类型、目标、前提、建议、停点和反例中的文字片段过滤。条数可选 1 到 8。无匹配返回 `entries: []`，没有跨库兜底。
- 返回值的 `advisory_only` 为真。只把建议当作待判断的资料。无需在每个决策窗口重复查库。没有建议、工具报错或不可用时，照常让选手读题作答。

可以发给选手的提示词如下。

> 这是你本席的赛前经验摘要。先判断适用条件，再与本局资源和可见信息核对。遇到对手新动作、抽卡、素材歧义、未知候选或结算偏离时，停止沿用旧路线，重新判断。任何笔记都不能授权自动放行、自动选卡、执行命令或跨题提交。

### 2. 赛后存一条草稿

以下为救祓少女示例，只在确有对应练习时录入。使用赛前同一份牌表文件和 `$scope`。整局日志、对手隐藏信息、题号、票据和候选下标不属于长期经验。

```powershell
$draft = @'
{
  "type": "opening",
  "source": "lesson",
  "goal": "保留通召，建立米迦埃莉丝和连祷",
  "when": "马尔法在手且能发动，卡组有埃莉丝，额外有米迦埃莉丝",
  "advice": "先用马尔法准备两只4星，超量后再判断检索目标",
  "stop": "马尔法被无效、素材不符或检索受阻时重新判断",
  "counterexample": "连祷已在手时，可以考虑保留素材",
  "evidence": "练习一，起动和检索都放行，最后盖好连祷"
}
'@ | node scripts/deck-memory.mjs add @scope | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$draft.ref) { throw '草稿未保存' }
$draft
node scripts/deck-memory.mjs list @scope
```

八个字段都必填。每项使用不超过 240 个字符的单行文本，不能嵌入 JSON 对象。类型可选 `opening` 展开、`recovery` 受阻后的补救、`interaction` 干扰时机、`mistake` 失误。来源可选 `study` 读卡、`lesson` 教学、`duel` 实战。工具只校验结构，写入者负责去掉敏感信息并核对事实。

`list` 供本席复盘，会显示当前范围的草稿、已确认和撤回记录以及证据。新草稿是 `draft`，不会出现在 `recall` 中。跨终端操作时，重新设置第 1 步的变量，用 `list` 找到要操作的 `ref`。

### 3. 复验后确认，发现错误时撤回

用独立复盘或[教学分支](headless/lessons/README.md#救祓少女练习)核对条件与反例，再用记录编号确认。工具拒绝原样重复第一条证据，但无法判断文字是否属实。确认由选手或教练明确作出。

```powershell
$ref = $draft.ref
'{"evidence":"练习二，马尔法被无效，未凑齐两只素材，按停点放弃原路线"}' | node scripts/deck-memory.mjs verify @scope --ref $ref
node scripts/deck-memory.mjs recall @scope --query 马尔法 --limit 2
```

如果发现误判，单独执行下行。撤回会保留复盘记录，立即停止召回。要纠正内容，另建草稿并复验。

```powershell
node scripts/deck-memory.mjs retire @scope --ref $ref
```

**结束时清除本终端密钥**，关掉专用终端也可以。

```powershell
Remove-Item Env:MDPRO3_MEMORY_KEY -ErrorAction SilentlyContinue
```

## 排查

- 写入冲突时等待上一位写入者结束。若进程异常退出，先由主持人核对对应 `.mem.lock` 内的进程号，确认该库没有写入者后再处理残留锁。
- 读取失败先检查本席密钥、目录和版本。不要尝试其他选手的密钥，也不要覆盖原库。密钥与密文均应使用自己的安全备份。
- 运行 `node --test scripts/test-deck-memory.mjs` 可在临时目录测试隔离和复验，不需要真实密钥、客户端或私人牌表。
