# 第三方来源与修改说明

本项目由 XJTU-WW 维护者基于 [OK-WW](https://github.com/ok-oldking/ok-wuthering-waves) 维护。以下记录 2026-12-12 的移植和修改。项目许可证见随附的 [GNU Affero General Public License 第 3 版](LICENSE.txt)。[XJTU-WW 源码](https://github.com/GodRaymond233/xjtu-ww) 中的发行标签与便携包版本相对应，包内 `build-info.json` 记录构建提交。

## 程序

- [OK-WW v3.8.29](https://github.com/ok-oldking/ok-wuthering-waves/tree/4dcdb2826165e8ee4300492fbbe3b7b949af292b)，ok-oldking 及贡献者，AGPL-3.0。同步部分战斗识别、角色、索拉指南、重登、多账号子会话、培养目标、副本、活动和推理后端修复，按 XJTU-WW 的工坊和识别逻辑调整，并移植相关回归用例。
- [CoCo-WW v2.0.2](https://github.com/wk321425/coco-ww/tree/25c80dab344d32c512b2e0a821519d96c90c309a)，wk321425 及贡献者，AGPL-3.0。终局配队、编队识别、深塔、矩阵、海墟及界面来自该项目。改动集中在本地工坊接入、轴标识与加载、手选约束、停止和结算保护、界面与任务配置。对应源码位于 `src/endgame/`、`src/gui/EndgameTab.py` 和 `src/task/`。多方案存档和战斗事件复盘亦参考其设计。
- [WutheringWavesAssistant v3.8.13](https://github.com/wakening/WutheringWavesAssistant/tree/a56f3c4c65fc2e4a90a644d2c9a47e7dddbab56d)，wakening 及贡献者，AGPL-3.0。参考聚落选择、活跃度奖励位置与颜色，以及邮件和先约电台的页面判断，适配 XJTU-WW 的 OCR 和日常分项结果。
- 本项目使用 [ok-script](https://github.com/ok-oldking/ok-script) 自动化框架及其 Qt 界面。框架和依赖各自的许可条款见 [ok-script 许可证](https://github.com/ok-oldking/ok-script/blob/master/LICENSE.txt) 和各依赖的发行文件。

## 工坊数据与图像

- 随包队伍来自 [GodRaymond233/ok-ww-char-code](https://github.com/GodRaymond233/ok-ww-char-code/tree/1ad2d4e0ed5cde6b237f84af0133f3f1f1b739b8)。各作者、版本和说明见 `workshop_bundle/teams.json` 与各队归档。在线镜像以该仓库 main 分支为准。
- `workshop_bundle/samples.json` 中的 40 套配置样本来自 [CoCo-WW 工坊](https://github.com/wk321425/coco-ww-char-code/tree/6fd4929aafe5e533166d921fa01d150b9e2c96c9) 的对应作者标注。按三份角色脚本内容匹配、归一化角色别名，再绑定到随包归档的 SHA-256。样本用于展示和筛选，作者配置不代表最低要求。
- 编队头像 `assets/char_heads/` 取自上述 CoCo-WW 版本，聚落相关图标 `assets/nests/` 取自上述 WutheringWavesAssistant 版本。游戏角色、名称、商标及图像归《鸣潮》相关权利人所有。引用的程序许可不代表获得游戏素材的另行授权。
