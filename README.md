# SuAutoFish 0.1.7 (Praxidike / Oizys)

> [!WARNING]
> **本项目已停止更新与维护。**
> 作者不再进行后续版本适配、功能更新、Bug 修复，亦不再处理 Issue 与 Pull Request。现有源码及历史 Release 安装包按现状公开保留，仍可自由查看、下载或基于 AGPL-3.0 协议自行学习与二次开发。

基于 [MaaPetit](https://github.com/architect9331/MaaPetit) 鱼塘钓鱼的独立开源二次修改版（Windows x64）。  
**版本限制**：当前 `0.1.7` **仅支持官方 MaaPetit `0.2.6-beta.8`** 安装与还原（不提供全量客户端安装，非 `0.2.6-beta.8` 版本禁止安装）。

| 下载与源码 | 说明 |
|---|---|
| [完整界面版 · SuAutoFish-0.1.7.exe](https://github.com/KwoskySu/SuAutoFish/releases/download/v0.1.7/SuAutoFish-0.1.7.exe) | 含独立 SuAutoFish 桌面页面、策略/模式二级切换、置顶透明统计遮罩（支持远程桌面显示）、实时日志与可选暂停自动更新。 |
| [纯策略版 · SuAutoFish-Strategy-0.1.7.exe](https://github.com/KwoskySu/SuAutoFish/releases/download/v0.1.7/SuAutoFish-Strategy-0.1.7.exe) | 保留 MaaPetit 官方桌面程序与自动更新机制，安装时指定策略版本后在「鱼塘自动钓鱼 → 抛竿策略 → 甩狙」生效。 |
| [SHA-256 校验文件 · SHA256SUMS.txt](https://github.com/KwoskySu/SuAutoFish/releases/download/v0.1.7/SHA256SUMS.txt) | 两个 EXE 均可从 [GitHub Release v0.1.7](https://github.com/KwoskySu/SuAutoFish/releases/tag/v0.1.7) 直接下载并对照核验。 |
| [0.1.7 完整对应源码](https://github.com/KwoskySu/SuAutoFish/tree/v0.1.7) | `upstream8` 桌面客户端源码、全系列鱼塘策略源码、两套安装器源码与构建脚本。 |

## 版本与策略说明

- **0.1.7 · Praxidike / Oizys**：引入独立前置抛竿标定（鱼塘）+ 极速白线巡逻与高通量决策，支持 DirectML 与 CPU 双后端选择（默认提供 DirectML 选项；非必要不建议开启额外显卡并行加速）。
- **0.1.6 · Erebos / Hypnos / Morpheus**：三套高速寻路与甩狙/中心复核策略。
- **0.1.5 · Aphrodite / Cronus / Demeter**：首圈水纹复核、窄岸避让换鱼与低耗时策略分支。
- **0.1.4 / 0.1.3 / 0.1.2**：对应 `Olympian` / `Titan` / `Primordial` 经典模式保留支持。

> 多设备 8 小时测试参考方案：[【星布谷地手动钓鱼鱼塘+挂机捕虫场-哔哩哔哩】](https://www.bilibili.com/video/BV1WXHQ65EyU)（测试平均值参考：195–210 条/小时；实际效率受鱼塘点位、刷新、画质光照与设备负载影响，不作固定效率承诺）。

## 安装与使用注意事项

1. **前置确认**：安装器执行安装/更新/覆盖前会依次弹出 **5 步强制确认警告**（免责声明条款、插件声明条款、安全性警告条款、责任危害警告、常见问题与使用说明）；安装后进入应用同样会弹出对应的 **5 步使用声明**（须逐页确认遵守并承担全部责任，末页可勾选「不再提醒」）。
2. **仅支持 `0.2.6-beta.8`**：请先下载并解压官方 [MaaPetit v0.2.6-beta.8](https://github.com/architect9331/MaaPetit/releases/tag/v0.2.6-beta.8) 便携包，选择包含 `MaaPetit.exe` 与 `interface.json` 的目录进行安装。若目标目录非 `0.2.6-beta.8`，安装器将直接拒绝安装。
3. **不提供跨群维护**：请勿在 MAA 官方群、其他修改策略或他人钓鱼策略下传播或反馈本修改版问题。如原版 MaaPetit 需要升级，请先用本安装器「一键卸载」还原官方文件（自动流配置与历史渔获保留）。
4. **安全与备份**：安装器未作 Windows 代码签名，请从本仓库 Release 下载并校验 SHA-256。覆盖修改过的文件前会自动备份至 `SuAutoFish-backups`。使用自动化工具请自行评估游戏规则与账号风险。

## 源码结构

[从源码构建](BUILDING.md) · [来源与第三方声明](NOTICE.md) · [纯策略工具说明](strategy-only/USAGE.txt)

| 目录 | 内容 |
|---|---|
| `upstream8` | 基于 MaaPetit `0.2.6-beta.8` 的完整 React + Tauri + Rust 桌面端源码与任务配置 |
| `extension8` | 随宿主安装的 Python 策略模块、异步统计（`pond_plugin_stats.py`）、注册入口、本地化与任务定义 |
| `src/maapetit/agent` | 当前鱼塘全系列策略独立 Python 源码镜像 |
| `manager` | 完整版 WPF 安装器、5 步前置警示弹窗、`0.2.6-beta.8` 版本锁、事务备份与还原及资源打包器 |
| `strategy-only` | 纯策略控制台安装器，与 `manager` 共用版本校验与原子文件事务引擎 |

## 开源协议

本项目基于 **[GNU Affero General Public License v3.0 only (AGPL-3.0)](LICENSE)** 协议开源，按“现状（AS-IS）”免费提供，严禁一切商业售卖与二次倒卖。上游项目与第三方组件版权及许可归各自权利人所有。
