# SuAutoFish

SuAutoFish 0.1.2 的鱼塘钓鱼策略核心，基于 [MaaPetit v0.2.6-beta.6](https://github.com/architect9331/MaaPetit/tree/065f35c6f3b6cb6c84cffa65d2f37b6a9ce92cec) 二次修改，非官方项目。

[下载 Windows x64 纯策略安装包](https://github.com/KwoskySu/SuAutoFish/releases/tag/v0.1.2) · [MaaPetit 原项目](https://github.com/architect9331/MaaPetit)

安装包适用于完整的 MaaPetit 0.2.6-beta.6。运行安装工具后选择安装，指定 MaaPetit 目录。请先保存进度。若客户端还在运行，只有手动输入 `STOP` 确认，工具才会强制停止该目录下的 MaaPetit。再次运行同一工具可卸载。

安装后在「鱼塘自动钓鱼」的抛竿策略中选择「甩狙」。其他抛竿策略保持原有行为。Release 中的 ZIP 同时提供安装工具源码和构建脚本。

## 源码接入

本仓库只提供 Agent 侧 Python 模块。需要上游的 Python 3.12 环境、MaaFramework、图像识别模型和资源。使用安装包后无需再手动接入。

1. 在对应版本的 MaaPetit 源码目录中合入本仓库的 `src/maapetit/agent/`。保留上游模块。
2. 在 `src/maapetit/agent/main.py` 注册原有鱼塘动作的位置，额外加入 `import maapetit.agent.action.pond_flick_plus`。
3. 对上游 `MaaPetit_InlandLakeFishing` 节点合并下列覆盖参数。保留原有钓鱼参数，沿用上游构建流程。

```json
{
  "MaaPetit_InlandLakeFishing": {
    "custom_action": "maapetit.pond_flick_plus",
    "custom_action_param": {
      "cast_strategy": "flick_cast",
      "pond_boost": true
    }
  }
}
```

沿线巡塘需要可识别的白线。成功进入巡塘且确认账号后，策略使用 MaaPetit 原有的 `inland_lake` 场次记录渔获。运行效果受场景、鱼种和设备性能影响。请遵守游戏规则。

## 许可

采用 [AGPL-3.0-only](LICENSE)。鱼塘动作与识别模块沿用 MaaPetit 上游代码，修改涵盖白线寻路、斜向移动、抛竿复核和场次统计。原作者及第三方声明见 [上游项目](https://github.com/architect9331/MaaPetit)。
