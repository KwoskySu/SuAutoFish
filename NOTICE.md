# 来源与第三方许可声明

SuAutoFish 是面向 Windows x64 的独立非官方开源修改项目。本项目源码依据 **[GNU Affero General Public License v3.0 only (AGPL-3.0)](LICENSE)** 发布。主要修改日期为 2026 年 12 月 15 日至 18 日。仓库中的上游代码及依赖组件各自保留原有版权与许可声明。

- **上游客户端**：[MaaPetit](https://github.com/architect9331/MaaPetit)（`v0.2.6-beta.8`，提交 `04b7c36`）。`upstream8` 目录下包含其原始 `LICENSE` 与 `THIRD_PARTY_NOTICES.md`、`licenses\` 文件夹。
- **桌面端修改**：基于 MXU 与 MaaPetit `0.2.6-beta.8`，涵盖 SuAutoFish 独立页面、二级版本/模式选择、置顶统计透明悬浮窗（含远程桌面/截图兼容选项）、插件独立统计模块、快捷键设置、可选自动更新暂停，以及进入应用时的 5 步强制使用声明与协议确认弹窗。
- **鱼塘与策略模块**：包含 `0.1.7`（`Praxidike` / `Oizys`）、`0.1.6`（`Erebos` / `Hypnos` / `Morpheus`）、`0.1.5`（`Aphrodite` / `Cronus` / `Demeter`）及 `0.1.4`–`0.1.2`（`Olympian` / `Titan` / `Primordial`）全套策略与独立启动模块（`suaf_launch.py`、`pond_plugin_stats.py`），安装与卸载过程对原生文件实行 SHA-256 校验与原子还原。
- **安装器与版本锁定**：`manager` 与 `strategy-only` 提供 `0.2.6-beta.8` 单版本严格校验（不提供全量替换）、安装前 5 步强制警告确认弹窗以及冲突文件的自动备份（`SuAutoFish-backups`）。
- **素材与鸣谢**：视觉素材参考 [V1ewMaaPetit](https://github.com/KwoskySu/V1ewMaaPetit) 与 [Vocalo1ng](https://github.com/KwoskySu/Vocalo1ng)。相关游戏角色、美术、商标及其他第三方资产的权利均归各自原权利人所有。
- **严禁商业用途**：本项目永久免费开源，禁止任何收费售卖、付费引流或商业倒卖行为；因违反协议或不当使用造成的一切后果由使用者自行承担。
