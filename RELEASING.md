# 检查与发布源码包

本页供维护者使用。普通用户按 [一键安装](README.md#一键安装与环境诊断) 操作即可。以下命令在仓库根目录的 PowerShell 中执行。准备 Windows x64、Python 3.12 x64、Node.js 24、.NET 9 SDK 和 Git。无需 npm 或 pip 安装依赖。

## 1. 每次修改后

```powershell
python -X utf8 scripts/check.py
```

依次检查 Python 语法与离线测试、JavaScript 语法与 Node 测试、C# 双席可见性。第一项失败就停止并返回非零退出码。无需客户端、卡库、模型账号或密钥。离线模式对子进程清除 `MDPRO3_*` 环境变量。

提交 PR、推送到 main 或推送 v 开头的标签时，[GitHub Actions](.github/workflows/check.yml) 在 Windows 上从干净提交打包，解压后执行同一组离线检查。也可在 Actions 页面手动触发。工作流只有仓库只读权限，不会自动上传 ZIP、打标签或创建 Release。

## 2. 发版前本机验收

在独立测试目录完成安装。确认网络限制已生效，优先使用[项目说明](README.md)中的仅本机服务端。以下命令会运行原生代码并临时开房。

```powershell
python -X utf8 scripts/check.py --native
```

完整 Python 测试包含离线用例、原生教学、回放、双席连锁和超时处理，之后仍运行 Node 和 C# 检查。新增离线测试模块或测试类时，请同步维护 `scripts/check.py` 的 `OFFLINE`，避免只在本机运行。

- 人工检查工坊选卡、摆场、打开客户端和观看回放。需要验证窗口桥接时按 [插件指南](bridge/README.md) 编译、装载并运行 probe。C# 测试只编译共享视角逻辑。
- 涉及决策的改动应复核新抽牌、对手动作、未知候选、素材歧义和超时会交回控制端。机械测试不计入真实模型实战。
- 记录操作系统、客户端版本、服务端构建、测试结果和未测项。检查日志中没有密钥、个人路径、私有牌表或席位信息再分享。

## 3. 制作候选包

核对 `git status` 和提交内容。只在已提交、无未提交改动的工作区运行下列命令。

```powershell
python -X utf8 scripts/check.py --package
```

命令用 Git 归档 HEAD，文件必须与 [.gitignore](.gitignore) 中逐个列出的 `!/` 文件完全一致。新增源码时增加精确路径，勿放行整个目录。临时解压复测通过后才会写入 `dist/MDPro3-Agent-Bridge-<提交前12位>.zip`，打印完整提交号和 SHA256。同名包不会覆盖。发现额外文件先检查跟踪记录，勿为了通过检查放行本机数据。

只同步源码时，更新 [变更记录](CHANGELOG.md)、[首页](README.md)与相关操作手册。核对暂存清单，尤其是测试夹具和文档中的个人路径。推送后核对远端分支提交号及 Actions 结果。便携包和标签按后面两节单独发布。

## 4. Windows 便携版

从 [Python 官方 3.13.17 发布页](https://www.python.org/downloads/release/python-31317/) 取 Windows embeddable package (64-bit)，不要使用本机 Python 安装目录。需要系统 .NET Framework 4.x 的 64 位 C# 编译器。使用与源码包相同的干净提交。

```powershell
python -X utf8 scripts/check.py --portable 'D:\Downloads\python-3.13.17-embed-amd64.zip'
```

脚本比对上游 SHA256，按源码包清单取文件，编译启动器，保留 Python 许可证，写入内置模块路径。打包在测试生成缓存前完成，内置 Python 离线复测通过才写入 dist。Windows 便携包使用独立版本标记。更改版本时请同步检查脚本、启动器、兼容清单和快速说明。升级解释器时重新审查上游摘要、许可与模块路径。

在另一可写目录解压候选包。限制 PATH 为系统目录，验证首次安装、选错路径、重开、仅诊断和工坊启动。在 app 目录用 `.\python\python.exe -X utf8 -m unittest discover -s headless` 验证独立的本机原生环境。发布前另在无开发工具的干净 Windows 电脑上手工验证显示缩放、游戏窗口、回放和安全软件提示。保留 [第三方许可说明](THIRD_PARTY.md) 和 `app/python/LICENSE.txt`，复核 Windows 分发条件。候选包未签名，勿建议用户关闭防护。

## 5. 手动发布

1. 在新目录解压候选 ZIP，按普通用户流程安装并完成第 2 节验收。核对 [第三方组件](THIRD_PARTY.md) 和压缩包文件清单。
2. 检查目标提交的 CI 结果。确认发布版本和权限后，在 GitHub Releases 中为**同一提交**建版本标签，附上已验收的 ZIP 和 SHA256，列明兼容环境、变更和限制。
3. 下载该附件，用 `Get-FileHash -Algorithm SHA256 -LiteralPath '下载的文件路径'` 对照摘要。GitHub 自动生成的源码归档与手动上传的附件可能有不同摘要。
