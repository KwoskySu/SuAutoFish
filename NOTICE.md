# 来源和许可

SuAutoFish 是面向 Windows 的独立非官方修改项目。代码按 [GNU Affero General Public License v3.0 only](LICENSE) 发布。修改日期为 2026 年 12 月 15 日至 16 日。仓库中的上游文件保留各自的版权和许可说明。

- 上游为 [MaaPetit](https://github.com/architect9331/MaaPetit)。beta.6 使用提交 `065f35c6f3b6cb6c84cffa65d2f37b6a9ce92cec`，beta.7 使用提交 `1afea251d5d681b987592361c75a0b015d18e454`。
- 桌面客户端基于 MXU 和 MaaPetit。两套桌面源代码的改动包括侧栏、鱼塘页、版本选择、策略参数、统计、透明悬浮窗、快捷键、启动入口和可选更新暂停。参阅 [beta.6 第三方声明](upstream/THIRD_PARTY_NOTICES.md) 与 [beta.7 第三方声明](upstream7/THIRD_PARTY_NOTICES.md)，以及各版本的 `licenses` 文件夹。
- 鱼塘模块修改涵盖寻路、斜向移动、显卡识别、落点检查、鱼漂水纹、越界追踪和渔获归档。水纹检测和有限越界重试参考 beta.7 的鱼塘实现。原版入口、资源和校验值来自对应的官方便携包。0.1.4 使用单独启动模块，安装时保留两份原版 Python 入口。已知旧版的导入改动按预设位置修复并重新校验。
- 项目使用 [V1ewMaaPetit](https://github.com/KwoskySu/V1ewMaaPetit) 项目的视觉素材，动效参考 [Vocalo1ng](https://github.com/KwoskySu/Vocalo1ng)。星布谷地相关角色、美术、商标及其他第三方资产的权利归各自权利人。需要复用或二次分发素材时，请另行核对权利和许可。
- Windows 用户需已有相应的完整 MaaPetit 运行环境。构建脚本可下载固定版本的原版发行包，用于提供已校验的还原组件。Git 源码树不收录个人日志、配置、统计账本或服务端部署凭据。
