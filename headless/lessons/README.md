# 教学局和导演模式

想摆好牌直接进入游戏，可在仓库根目录双击 `教学工坊.cmd`，查卡并编辑双方场面后点「在 MDPro3 中开始」。见[教学工坊使用说明](../studio/README.md)。

要沿用同一摆场做无窗口练习，可在工坊点「保存」→「导出 JSON」，将下文的示例路径换成导出的文件。也可在「打开」→「导入教学 JSON」中载入初始场面。导演文件只读取 `scene`，预排步骤仍由 `director.py` 执行。

先按[安装指南](../../README.md)生成本地资源。以下命令在 `headless` 目录执行。输出路径每次换新。两种模式使用本机 ocgcore，不启动联网房间。

| 目的 | 使用入口 | 谁做决定 |
|---|---|---|
| 两个选手从同一残局练习 | `lesson.py` 的 exam | 每人只读本席可见窗口 |
| 老师演示两种处理 | `lesson.py` 的 demo | 老师分别读取 a、b 的窗口，可见双方手牌 |
| 固定操作、复现剧情 | `director.py` | 逐题明确编排，牌序可预排 |

## 让 Agent 现场操作一道题

复制[黑洞与神之宣告](black-hole.json)调整卡号即可自定义。先检查原生场面，然后启动主持端并保留进程。

```powershell
python -X utf8 lesson.py check lessons/black-hole.json
python -X utf8 lesson.py start lessons/black-hole.json --out lesson-runs/one
```

分别交给两位控制者，每人只运行自己的命令。答题方法见 [Agent 手册](../../AGENTS.md)。教学局仅自动回复没有候选的空连锁，不能附加跨窗口授权。

```powershell
python -X utf8 drive.py lesson-runs/one --seat a --stream
python -X utf8 drive.py lesson-runs/one --seat b --stream
```

如果一位老师演示两席，可以把场景副本的 mode 设成 demo，再分别使用 `--seat a --wait 0` 和 `--seat b --wait 0` 读取当前待答的一席。等引擎判胜，或由老师在待答窗口提前收题。收题没有胜者。以下四行分别在相应阶段执行。

```powershell
python -X utf8 lesson.py finish lesson-runs/one
python -X utf8 lesson.py restart lesson-runs/one --out lesson-runs/two
# 第二局结束或收题后
python -X utf8 lesson.py compare lesson-runs/one lesson-runs/two
python -X utf8 lesson.py import-replay lesson-runs/one --client main
```

## 救祓少女练习

**教练专用，含双方起手和分支答案。** 使用 [exosister.json](exosister.json) 练习同一张干扰在不同时点的效果。它是一道九张卡的小题，适合检验固定展开在什么时候失效。盲测时给选手独立的对话，只给对应席位的任务和运行目录。已经读过答案的选手可做复现练习。

### 出题

在 `headless` 下开主持终端，执行以下两行。示例中的 `exo1` 到 `exo4` 都要用未占用的目录。

```powershell
python -X utf8 lesson.py check lessons/exosister.json
python -X utf8 lesson.py start lessons/exosister.json --out lesson-runs/exo1
```

分别发给两个选手。A 看不到 B 的手牌。只把本次计划验证的 B 席任务发给 B。

> A 席。读 AGENTS.md，在 headless 运行 `python -X utf8 drive.py lesson-runs/exo1 --seat a --stream`。你手里有马尔法，自己的主卡组还有埃莉丝、连祷、和平问候、斯特拉，额外有米迦埃莉丝。争取用一张起动卡做出超量怪兽并盖好连祷。每次按实际候选作答。达成目标或原路线被拦住后，处理完连锁，在当前主要阶段重新看到 `kind=11` 且 `chain=[]` 时暂停。不要进入战斗或结束回合。报告场上和手里还剩什么，等待主持人收题。

> B 席。读 AGENTS.md，在 headless 运行 `python -X utf8 drive.py lesson-runs/exo1 --seat b --stream`。只看自己的手牌与公开行动。第一轮分别在马尔法和米迦埃莉丝检索的连锁窗口明确选不连锁。没有可答题就继续等待，不操作 A 席。

### 改变一个决定，再打一次

为了便于对照，A 的基准路线如下。各步都要等待真实窗口。下面的区域和素材只供复现实验，实战中要重新选择。

1. 在手里发动马尔法①，放在 M1 守备。从卡组选埃莉丝，放在 M3 守备。
2. 选择特召米迦埃莉丝。问超量素材时选择马尔法和埃莉丝，注意候选中有「取消」。米迦埃莉丝放在 M2 攻击表示。
3. 发动「卡组检索」，取除马尔法。若出现加入手卡的题，在连祷和和平问候之间选择连祷，确认已到手，盖到 S1。
4. 在 A 的 `kind=11`、`chain=[]`、仍是主要阶段时停下。若中间有 `kind=16`，先让该席做决定，不能把连锁还在处理时的场面当作结果。

从另一个终端收题。主持人确认 `finish` 已完成后，如果旧的 `--stream` 进程还停在答题处，向它输入一行 `?` 读取 `finished`，不要提交新选择。每轮为两席重新启动进程，把命令中的 `exo1` 换成本轮目录。每条 `restart` 都是一个持续运行的主持进程，等该分支达到停点，从另一终端执行对应的 `finish` 再继续。

```powershell
python -X utf8 lesson.py finish lesson-runs/exo1
python -X utf8 lesson.py restart lesson-runs/exo1 --out lesson-runs/exo2
# 第二轮结束时另开终端
python -X utf8 lesson.py finish lesson-runs/exo2
python -X utf8 lesson.py restart lesson-runs/exo1 --out lesson-runs/exo3
# 第三轮结束时另开终端
python -X utf8 lesson.py finish lesson-runs/exo3
python -X utf8 lesson.py restart lesson-runs/exo1 --out lesson-runs/exo4
# 第四轮结束时另开终端
python -X utf8 lesson.py finish lesson-runs/exo4
python -X utf8 lesson.py compare lesson-runs/exo1 lesson-runs/exo2 lesson-runs/exo3 lesson-runs/exo4
```

### 对照答案

| 轮次 | B 席选择 | A 席应观察的结果 |
|---|---|---|
| exo1 | 两次都放行 | 米迦埃莉丝在 M2，马尔法在墓地，S1 盖有连祷。A 手卡 0，主卡组剩 2。 |
| exo2 | 马尔法发动时连锁灰流丽 | 马尔法仍在手里，A 场上没有怪兽，主卡组剩 4。不要继续寻找双素材选项。 |
| exo3 | 放行马尔法，连锁米迦埃莉丝的检索发动灰流丽 | A 在连锁中及结算后分别判断，两次都选择不除外。米迦埃莉丝留场，马尔法已经取除，检索未成功，主卡组剩 3，灰流丽在 B 墓地。 |
| exo4 | 同 exo3 | A 在灰流丽后连锁米迦埃莉丝的「对方卡除外」，选择墓地的灰流丽。灰流丽被除外，检索依旧没有成功。 |

比较 `exo2` 和 `exo3`，让 B 解释早拦和晚拦分别让 A 留下什么。比较 `exo3` 和 `exo4`，让 A 说明除外灰流丽是否达到了保护检索的目的。

想考迁移能力，可以在题目副本中把唯一的连祷（197042）从 A 的 `deck` 移到 `hand`，用 `start` 开一道新题。让 A 比较检索和平问候与保留素材的价值。初始场面已变，不能和原题用 `compare` 横比。

四轮均为主动收题，`winner=null`。公开比较结果只显示「盖放」，盖卡身份由 A 依据本席记录确认。把复验过的条件写入[本席笔记](../../TRAINING.md#长期记忆怎么用)，不要把 B 本题的起手当作下一局已知情报。

## 摆场字段

教学 JSON 顶层含 `mode`、可选的 `seed` 和 `a`、`b` 两席。导演 JSON 将同样的场景放在 `scene` 中且要求 demo。A 先行动，跳过首回合抽卡和准备阶段。教学局允许首回合攻击，导演模式禁止。

| 每席字段 | 写法 |
|---|---|
| lp | 生命值，默认 8000 |
| hand、grave、banished | 卡号列表。里侧除外可写 `[{"card":74677422,"position":"down"}]` |
| monsters | `[{"card":89631139,"slot":1,"position":"attack"}]`。主怪兽区 0–4，额外怪兽区 5、6，支持 attack、defense、set。已正规出场的怪兽可加 `"proper":true` |
| spells | 魔陷区 0–4，场地 5。默认 down 盖放，up 表侧 |
| deck、extra | 未摆出的剩余卡，deck 数组末尾为牌顶 |
| ydk | 用本机 YDK 路径替代 deck、extra。按卡号从牌表扣除手牌和已摆卡，数量不足时停止。路径相对启动目录或用绝对路径 |

摆场不能恢复任意已用效果、连锁栈或临时限制。若剧情依赖这些历史条件，从更早的局面开始演示。

## 编排表演赛

完整示例是[地盘沉下与火球](ground-collapse.json)。想自己从头写时，复制[火球起手](fireball-start.json)。

```powershell
Copy-Item -LiteralPath lessons/fireball-start.json -Destination my-scene.json -ErrorAction Stop
python -X utf8 director.py my-scene.json --out director-runs/try1
Get-Content -LiteralPath director-runs/try1/next.json -Encoding utf8
```

初始 `steps` 为空，程序在第 1 步停止并输出 next.json。它是编排提示，不产生终局回放。查看 state、hint、choices，把 template 的末项 null 改成完整候选文字，追加到 my-scene.json 的 steps。这里要选「发动 火球@我H0 0」，第一项是盖放，不能盲选第一项。

换新输出目录重新运行，第 2 步指定「我S0」。本机两步示例如下。以实际模板里的回合、席位、询问类型、摘要和候选为准。

```json
[
  [1, "a", 11, "09019cb056e51d48c4700bdc", "发动 火球@我H0 0"],
  [1, "a", 18, "8beb474d979511c7d68a8a9e", "我S0"]
]
```

多选、排序和多格位置都要提供文字数组，例如 `["敌M2","敌M0"]`。候选不唯一、窗口变化时会停止。修改第 N 步请删除从第 N 步开始的旧指令，核对新窗口。猜拳和宣言种族等特殊询问暂不支持。

附加字段与 scene 同级。`top` 按先抽到后抽预排开局牌顶，如 `{"a":[1845204]}`。`turns` 例如 `{"3":{"b":[74018812]}}`，在第三回合首次场面调整时将仍在 B 主卡组里的指定卡移至顶部。检索和效果仍会影响后续牌序。`control` 例如 `[{"owner":"b","from":1,"to":0}]`，把 B 主怪兽区 1 的表侧怪兽放到 A 空置的主怪兽区 0，所有者仍为 B。

## 校验和导入成品

```powershell
python -X utf8 director.py lessons/ground-collapse.json --out director-runs/show
python -X utf8 director.py director-runs/show/teacher/director.json --out director-runs/repeat
(Get-FileHash director-runs/show/teacher/lesson.yrp3d).Hash -eq (Get-FileHash director-runs/repeat/teacher/lesson.yrp3d).Hash
python -X utf8 lesson.py import-replay director-runs/show --client main
```

`True` 表示回放字节完全一致。导演存档已展开 YDK，仍依赖同版本引擎和资源。导入会校验摘要并复制到 Replay 目录。第二客户端可以通过 `MDPRO3_SECOND_GAME_DIR` 设置，然后选择 `--client deepseek`。教学和导演回放含隐藏信息，发布前请标明预排或教学性质。
