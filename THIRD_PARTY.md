# 第三方组件和本机准备

本项目是独立的本地桥接工具。[MIT 许可证](LICENSE)适用于本项目原创内容。源码仓库不分发下列第三方组件。Windows 便携版只内置下列组件中的 Python 运行环境，其余由用户准备。涉及第三方源码、构建产物和游戏素材的使用或分发，请核对对应项目的许可及使用条款。

便携版使用 [Python 3.13.17 Windows embeddable package (64-bit)](https://www.python.org/downloads/release/python-31317/)，保留其发行文件和 `app/python/LICENSE.txt` 中的 PSF 与第三方许可说明。仅在 `python313._pth` 追加本项目的 `../headless` 模块搜索目录。未捆绑 pip、Tcl/Tk 或额外 Python 包。详见 [Python 许可](https://docs.python.org/3.13/license.html)。

| 组件 | 用途 | 本机验证范围 |
|---|---|---|
| MDPro3 中文 Windows x64 客户端 | 原生游戏逻辑、显示与观看回放 | 1.4.9.2-Test 的文件布局 |
| ocgcore.dll、ygoserver.dll | 教学与导演局、无窗口对战 | 从本机匹配的客户端加载，未内置 |
| 中文 cards.cdb、strings.conf、script.zip、lflist_merged.conf 及扩展 | 卡名、询问、规则脚本和禁限表 | 源于同一版本的客户端 |
| Python | 无窗口控制、测试 | 源码版 3.12 x64，便携版 3.13.17 x64，使用标准库 |
| Node.js、BepInEx 6 IL2CPP、.NET SDK | 有窗口插件和控制工具 | 见 [窗口版说明](bridge/README.md) |
| WindBot、YGOSharp、Mono.Data.Sqlite | 可选的单席脚本对手 | 单独编译 net9.0，见下文 |

## 来源与分发边界

以下说明覆盖测试使用的外部依赖。请将仓库自编代码与本地生成的数据和二进制分开处理。仓库中的代码许可不能授予第三方游戏、卡图、卡文、商标或二进制的使用权。

- **MDPro3**　核查了[原仓库固定快照](https://code.moenext.com/sherry_chaos/MDPro3/-/tree/5b4083a8cffffc3d92e13660fa253d39efc77316)和[单人对手参考镜像](https://github.com/daominah/mdpro3fork/tree/025d2b8332846cb936987c6b5d93e8fd8ee1da13)，未找到可覆盖整套客户端和资产的统一再分发许可。请自行准备客户端，不要把客户端目录、互操作程序集或 runtime 打进发布包。
- **原生库**　测试用 ocgcore.dll、ygoserver.dll 与 [MDPro3 的 Windows 插件目录](https://code.moenext.com/sherry_chaos/MDPro3/-/tree/5b4083a8cffffc3d92e13660fa253d39efc77316/Assets/Plugins/Windows)内对应的 Git 文件对象一致。[Nanahira 的核心](https://code.moenext.com/nanahira/ygopro-core/-/blob/b45dccace089e6c62ebe0d3554f93e04e41fb090/LICENSE)和[服务端相关仓库](https://code.moenext.com/nanahira/ygopro/-/blob/de190dc2e9237fe23c385f627ace15f623586113/LICENSE)包含 GPL 第二版文本。尚未核定两个 DLL 的精确构建源码、适用版本选择和例外。Python 主持进程通过 ctypes 加载库。分发组合程序前须另行核对适用的 [GPL 条款](https://spdx.org/licenses/GPL-2.0-only.html)及对应源码要求。
- **数据与脚本**　本机 script.zip 中的 script/LICENSE 为 GPL 第二版文本。初始化仅在本地提取脚本并保留该文件。没有据此认定扩展包、卡库或游戏资源具有相同授权。[SQLite](https://www.sqlite.org/copyright.html) 的公有领域说明针对 SQLite 本身，不覆盖用户数据库的内容。
- **窗口插件**　测试版 [BepInEx 6.0.0-be.793](https://raw.githubusercontent.com/BepInEx/BepInEx/dbc82f05b8ea34833de5b6a723eb60dd8398e0b1/Directory.Build.props) 标注 LGPL-2.1-only，[Il2CppInterop 1.5.3](https://raw.githubusercontent.com/BepInEx/Il2CppInterop/dbda1cb353b0f4253345dc45136d170b9e50a5a0/Directory.Build.props) 标注 LGPL-3.0-only。引用属性 Private=false 用于避免复制程序集。若改为提供二进制，需要重新核对两份 [LGPL 2.1](https://raw.githubusercontent.com/BepInEx/BepInEx/dbc82f05b8ea34833de5b6a723eb60dd8398e0b1/LICENSE)、[LGPL 3](https://raw.githubusercontent.com/BepInEx/Il2CppInterop/dbda1cb353b0f4253345dc45136d170b9e50a5a0/LICENSE) 的通知、源码和替换库等要求，以及 [Unity 软件条款](https://unity.com/legal/editor-terms-of-service/software)和客户端授权。
- **单人对手**　IceYGO 的 [WindBot](https://github.com/IceYGO/windbot/blob/8f850e2a0c3151fbc43f2b7f9ba6be8d4a898117/LICENSE) 和 [YGOSharp](https://github.com/IceYGO/ygosharp/blob/65533cacf8b8a6b21496968a24d8b213eba52d32/LICENSE) 原版为 MIT。构建文件实际使用的镜像源码有差异，未核实所有修改均按 MIT 授权。上游的 [Mono.Data.Sqlite 程序集信息](https://raw.githubusercontent.com/mono/mono/main/mcs/class/Mono.Data.Sqlite/Assembly/AssemblyInfo.cs) 标记 Public Domain。仓库仅提供适配代码与构建说明，不附 WindBot 源码树、编译结果或 SQLite DLL。

## 可选的单人对手

双席、教学和导演模式均不需要此步骤。单人训练对手的参考源码布局来自 [MDPro3 源码镜像的固定版本](https://github.com/daominah/mdpro3fork/tree/025d2b8332846cb936987c6b5d93e8fd8ee1da13)。`headless/BotHost.cs` 为控制台环境提供适配。源码目录中需要以下内容。

- `Assets/Scripts/Windbot`
- `Assets/Scripts/YGOSharp` 下的网络、枚举和卡片读取代码，具体清单见 [WindBot.csproj](headless/WindBot.csproj)
- `Assets/Plugins/Managed/Mono.Data.Sqlite.dll`

本机需安装 .NET 9 SDK 和运行时。进入 `headless` 后，传入包含 Assets 的外部目录，不要把上游工程或 DLL 复制进仓库。

```powershell
$src = 'C:\Sources\MDPro3'
dotnet build .\WindBot.csproj -c Release "-p:UpstreamDir=$src"
Test-Path .\bin\Release\net9.0\WindBot.dll
```

`setup_runtime.py` 在源文件存在时会复制 `Data/Windbot/Decks` 下的 `AI_Albaz.ydk` 和 `AI_Exosister.ydk`，以及 `Dialogs` 下的 `MadameVerre.zh-CN.json`、`Universal.zh-CN.json`。还需要客户端原生插件目录的 `sqlite3.dll`。若启动失败，先检查这些文件、运行名是否未使用，以及输出目录的 `windbot.log` 和 `error.json`。每次用新运行名。

```powershell
python -X utf8 run_tearlaments.py probe01 --probe --port 0 --player-name GPT --opponent Albaz --deck 'C:\Decks\A.ydk'
```

看到 `probe01/state.json` 中 `phase=probe` 表示通信到达首题。该模式在首题退出，不形成实际比赛结果。
