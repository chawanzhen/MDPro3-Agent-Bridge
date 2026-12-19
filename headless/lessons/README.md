# 教学局和导演模式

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
