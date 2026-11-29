<div align="center">
  <h1 align="center">
    <img src="icons/icon.png" width="200" alt="XJTU-WW logo"/>
    <br/>
    XJTU-WW
  </h1>

  <p>
    一个基于图像识别的鸣潮自动化程序（内部发行版），支持后台运行。
    <br />
    An image-recognition-based automation tool for Wuthering Waves (internal XJTU-WW build), with background mode support.
  </p>

  <p><i>通过 Windows 接口模拟用户进行操作，无内存读取、无文件修改</i></p>
</div>

<!-- Badges -->
<div align="center">

![平台](https://img.shields.io/badge/platform-Windows-blue)

</div>

<p align="center"><strong>内部发行版：</strong> 本项目为独立维护的内部构建，与任何其他分发渠道无关。</p>

### [English](docs/en/index.md) | 中文说明 | [繁體中文](docs/zh-TW/index.md) | [日本語](docs/ja/index.md)

**演示与教程:** [![YouTube](https://img.shields.io/badge/YouTube-%23FF0000.svg?style=for-the-badge&logo=YouTube&logoColor=white)](https://youtu.be/h6P1KWjdnB4)

---

## ⚠️ 免责声明

本软件为外部辅助工具，旨在自动化《鸣潮》的部分游戏流程。它完全通过模拟常规用户界面与游戏交互，遵循相关法律法规。本项目旨在简化用户的重复性操作，不会破坏游戏平衡或提供不公平优势，也绝不会修改任何游戏文件或数据。

本软件开源、免费，仅供个人学习与交流使用，请勿用于任何商业或营利性目的。开发者团队拥有本项目的最终解释权。因使用本软件而产生的任何问题，均与本项目及开发者无关。

请注意，根据库洛官方的《鸣潮》公平运营声明：
> 严禁利用任何第三方工具破坏游戏体验。
> 我们将严厉打击使用外挂、加速器、作弊软件、宏脚本等违规工具的行为，这些行为包括但不限于自动挂机、技能加速、无敌模式、瞬移、修改游戏数据等操作。
> 一经查证，我们将视违规情况和次数，采取包括但不限于扣除违规收益、冻结或永久封禁游戏账号等措施。

**使用本软件即表示您已阅读、理解并同意以上声明，并自愿承担一切潜在风险。**

## Windows 便携包

解压 `xjtu-ww-*-windows-x64.zip`，运行文件夹内的 `xjtu-ww.exe`。
包内已包含 Python、依赖、OCR 模型和工坊入口；游戏操作需要管理员权限时，请以管理员身份运行。
支持内置更新的正式便携包会在启动后检查更新。确认下载后，程序会校验安装包，等任务结束并保存工坊编辑后退出，在原目录逐文件更新并自动重新打开。新版主界面启动成功后才确认更新；安装或启动失败时尝试恢复原版本，并保留诊断记录。

正式版默认在主界面打开后，后台发送本便携副本的随机标识、当前及上次版本、更新方式和 Windows 大版本，用于按北京时间统计启动活跃与已确认的内置更新。可随时在基本设置中关闭 **Anonymous Usage Statistics（匿名使用统计）**；请求不含游戏账号、用户名、路径或硬件信息，服务端仅临时使用连接 IP 限流，不写入统计库。
从没有内置更新的旧版本迁移时，解压到新目录，再复制旧目录的 `configs`、`ok_tasks` 和 `ok_import`（如有）。
旧版 `xjtu_scripts`、`xjtu_import` 也应复制；首次启动会迁移到对应的 `ok_*` 目录。若存在同名但内容不同的文件，启动会停止并报告冲突，不覆盖任何文件；请先备份并解决冲突。

## ✨ 主要功能
<img width="1774" height="1182" alt="QQ_1762960844719" src="https://github.com/user-attachments/assets/c5eb0145-0d45-44f9-85b3-184de0ef20bf" />

*   **高分辨率支持**: 流畅运行于 4K 及以下所有 16:9 分辨率（最低 1280x720）。部分功能兼容 21:9 等超宽屏。
*   **后台模式**: 支持游戏窗口最小化或被遮挡时在后台运行，不影响您使用电脑。
*   **智能识别**: 全角色自动识别，无需手动配置技能序列，一键启动。
*   **自动静音**: 在后台运行时，可自动将游戏静音。

### 刷共鸣者材料

1. 在游戏中打开索拉指南的“素材获取”。
2. 选择“培养目标”，并设置所需的培养数量。
3. 返回大世界，在 XJTU-WW 的“手动任务”中运行“刷共鸣者材料”。

任务先清理培养目标“声骸培养”中的梦魇聚落（不消耗体力），再依次刷取“共鸣者突破材料”和“技能升级材料”两行，已满足的行跳过。材料行都已满足或本周次数用尽后，剩余结晶波片用于刷“声骸培养”中的无音区。“声骸套装无音区”“声骸套装梦魇聚落”两个开关默认开启。日常任务的“刷什么”可选“培养目标”，按本任务的设置刷取。“共鸣者突破材料”和“技能升级材料”两个开关默认开启，可关闭不需要的行。技能升级材料每周只能领取 3 次奖励；本周次数为 0 时跳过该行，刷取中用尽则结束该行。领取后读取物品详情的实际库存，逐项显示缺口。需求满足或当前结晶波片不足 60 点时，任务退出副本。任务不补充体力，也不使用双倍领取。支持简体中文游戏界面和 16:9 分辨率。

识别或跳转失败时，任务停止并保存错误截图。确认领取后若无法核实结果，任务停止，避免重复领取。声骸收取不影响材料奖励领取。

## 🔧 疑难解答 (Troubleshooting)

如果遇到问题，请在提问前按以下步骤逐一排查：

1.  **杀毒软件**：将软件的安装目录添加到您的杀毒软件（包括 Windows Defender）的**信任区或白名单**中，以防文件被误删或拦截。
2.  **显示设置**：
    *   一般可以开启游戏内滤镜。
    *   可以开启 Windows HDR，但必须关闭 Auto HDR（自动 HDR）。
    *   建议关闭显卡滤镜，例如 RTX HDR、RTX 动态亮丽（RTX Dynamic Vibrance）、AMD 锐化等。
    *   使用游戏默认的亮度设置。
    *   关闭任何在游戏画面上显示信息的叠加层（如 MSI Afterburner、Fraps 等显示的帧率）。
3.  **自定义按键**：如果您修改了游戏内的默认按键，请务必在 `XJTU-WW` 的设置中进行同步配置。仅支持设置中列出的按键。
4.  **软件版本**：检查并确保您使用的是最新版本的 `XJTU-WW`。
5.  **游戏性能**：请确保游戏能稳定在 **60 FPS** 运行。如果帧率不稳定，请尝试降低游戏画质或分辨率。
6.  **运行权限**：解压便携包后运行 `xjtu-ww.exe`；游戏操作需要管理员权限时，请右键选择“以管理员身份运行”。
7.  **OpenVINO 报错**：如果遇到 `0x000005` 报错，并且使用的是带 NPU 的 Intel CPU，请更新至 Intel 最新的 NPU 驱动。
8.  **寻求帮助**：如果以上步骤都无法解决您的问题，请通过 Discord 提交详细的错误报告。
9.  **关闭自动奔跑**：游戏设置里关闭自动奔跑。
10. **为所有角色装备主声骸**：队伍中的每个角色都必须装备主声骸（画面右下角应显示声骸技能图标）。任何一个角色未装备主声骸时，自动战斗将无法正常运行，并可能反复锁定敌人而不攻击。

---

## 💻 开发者专区

### 从源码运行

开发环境、源码运行和贡献说明请参阅[贡献指南](docs/development/contributing.md)。

### AI 技能

在支持项目技能的编码代理中打开本仓库，即可通过技能名称或自然语言提出相关请求。有关具体用法、准备工作和执行流程，请询问编码代理；技能的详细说明也可通过下面的链接查看。

使用队伍评估或改进技能前，请先选好队伍，并进入游戏中的「深境再临」或「终焉矩阵」。

| 技能 | 简介 |
| --- | --- |
| [evaluate-team](.agents/skills/evaluate-team/SKILL.md) | 通过多次战斗评估当前队伍的自动战斗循环并提出建议。 |
| [improve-team](.agents/skills/improve-team/SKILL.md) | 根据队伍评估结果提出并验证角色自动战斗改进。 |
| [ok-script-develop](.agents/skills/ok-script-develop/SKILL.md) | 使用 ok-script 开发和验证游戏自动化功能。 |
| [ok-script-tasks](.agents/skills/ok-script-tasks/SKILL.md) | 创建、修改或审查自动化任务。 |
| [ok-ww-characters](.agents/skills/ok-ww-characters/SKILL.md) | 开发、审查和测试角色自动战斗逻辑。 |
| [ok-script-i18n](.agents/skills/ok-script-i18n/SKILL.md) | 添加、同步和编译任务界面翻译。 |
| [pr-review](.agents/skills/pr-review/SKILL.md) | 审查或合并本项目的 GitHub PR。 |
| [deploy](.agents/skills/deploy/SKILL.md) | 提交已完成的修改，创建版本标签并发布。 |
| [use-local-venv](.agents/skills/use-local-venv/SKILL.md) | 运行 Python 命令时优先使用仓库的本地虚拟环境。 |

### 命令行参数

您可以通过命令行参数实现自动化启动。

```powershell
# 示例：启动后自动执行日常任务（一条龙），并在任务完成后退出程序
.\.venv\Scripts\python.exe main.py -t DailyTask -e
```

*   `-t` 或 `--task`: 启动后自动执行指定任务，可填写任务的类名（如 `DailyTask`）或任务名称。
*   `-e` 或 `--exit`: 任务执行完毕后自动退出程序。

常用任务（`-t` 可填写类名）：

| 类名 | 任务 |
| --- | --- |
| `DailyTask` | 日常一条龙 |
| `FarmEchoTask` | 刷4C(大世界/副本) |
| `NightmareNestTask` | 梦魇巢穴 |
| `TacetTask` | 无音区 |
| `ForgeryTask` | 凝素领域 |
| `SimulationTask` | 模拟领域 |
| `CultivationTask` | 刷共鸣者材料 |
| `MultiAccountDailyTask` | 多账号一条龙 |
| `MultiAccountConfigTask` | 多账号配置执行 |
| `MergeEchoTask` | 融合已弃置声骸 |
| `EnhanceEchoTask` | 批量强化声骸 |
| `ChangeEchoTask` | 批量修改声骸主属性 |
| `GardenTask` | 自动周常乐园 |

## 💬 反馈

内部发行版不提供公开社区支持渠道。问题请通过内部渠道反馈。

## ❤️ 致谢

本项目为独立维护的内部构建。致谢 [lazydog28/mc_auto_boss](https://github.com/lazydog28/mc_auto_boss)、[zhiyiYo/PyQt-Fluent-Widgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets)、[Toufool/AutoSplit](https://github.com/Toufool/AutoSplit)。
