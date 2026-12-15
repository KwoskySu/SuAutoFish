# 从源码构建 SuAutoFish

## 环境

在 Windows x64 上使用 PowerShell、Python 3.10 或更新版本、.NET Framework 4.8、.NET SDK、Visual Studio C++ 桌面工具、Windows SDK 和 WebView2。桌面部分按上游锁文件构建，验证时使用 Node 24.13、pnpm 10.28 和 Rust 1.99.0 MSVC。

`upstream/client` 对应 [MaaPetit 0.2.6-beta.6](https://github.com/architect9331/MaaPetit/tree/065f35c6f3b6cb6c84cffa65d2f37b6a9ce92cec)，`upstream7/client` 对应 [MaaPetit 0.2.6-beta.7](https://github.com/architect9331/MaaPetit/tree/1afea251d5d681b987592361c75a0b015d18e454)。两个版本的桌面程序与任务注册分别编译，安装时按原版程序的版本和文件摘要匹配。资源与第三方模型由对应的官方便携包提供。

## 通用依赖

两种构建都需要下面两份官方便携包。构建脚本校验 ZIP 后将 beta.7 中的 CPython 3.12 运行组件解压到新的 `.build` 子目录，供 `manager/compile_modules.py` 生成跨目录一致的字节码。可以用 `-Python312 "D:\tools\python.exe"` 指定自己信任的同版本解释器。构建脚本仍需本机的 `python.exe` 来运行打包程序。

`manager/bundle.py` 只接受指定的 10 个策略和启动模块、两版任务配置及完整界面版所需的桌面文件。每个版本使用单独的兼容性校验清单。管理器把 XAML 编译为 BAML。策略源码直接来自 `extension` 与 `extension7`，两个安装器共用文件事务和校验代码。无需使用任何真实账号或已安装的 MaaPetit。

## 完整版

在项目根目录运行以下命令。`-FetchOriginals` 仅在缺少对应便携 ZIP 时下载。两份上游包的 SHA-256 固定在 `manager/compatibility.json`。

```powershell
.\Build.ps1 -FetchOriginals
```

也可自行下载两份官方便携包，按原文件名放在 `support` 目录后直接运行 `.\Build.ps1`。不要使用其他版本、安装向导、差分包或从正在使用的安装目录重新压缩的文件。

- [MaaPetit-v0.2.6-beta.6-win-x86_64.zip](https://github.com/architect9331/MaaPetit/releases/download/v0.2.6-beta.6/MaaPetit-v0.2.6-beta.6-win-x86_64.zip)
- [MaaPetit-v0.2.6-beta.7-win-x86_64.zip](https://github.com/architect9331/MaaPetit/releases/download/v0.2.6-beta.7/MaaPetit-v0.2.6-beta.7-win-x86_64.zip)

构建脚本对两个客户端分别执行 `pnpm install --frozen-lockfile` 和 `pnpm build:app`。如果已独立完成这两步，使用 `.\Build.ps1 -UseBuiltDesktop` 可复用两个 `client/src-tauri/target/release/mxu.exe`。`manager/bundle.py` 生成资源和校验清单，`manager/build.ps1` 用本机 Roslyn 和 .NET Framework 的 WPF 程序集编译管理器。

输出为 `plugin/SuAutoFish-0.1.4.exe`。不同的构建环境可能导致桌面二进制摘要不同。要升级其他人构建的版本，请先用相应管理器还原原版，避免混合不同校验清单。

## 纯策略工具

此模式不需要 Node、Rust 或桌面编译工具。可用 `.\Build.ps1 -StrategyOnly -FetchOriginals` 只构建纯策略版，或者准备好原包后运行 `strategy-only\build.cmd`。输出为 `strategy-only/out/SuAutoFish-Strategy-0.1.4.exe`。该工具保留官方桌面程序，部署或还原启动配置、任务定义和策略字节码。

## 开发和测试

1. 在两个客户端目录分别运行 `pnpm exec vitest run tests/suAutoFish.test.ts tests/suVersions.test.ts tests/suPipeline.test.ts tests/suStopKey.test.ts tests/suMeter.test.ts tests/suUpdateOption.test.ts tests/silentUpdater.test.ts`。
2. 需要验证真实任务参数时，在各自客户端中把 `SUAF_TEST_PIPELINE` 环境变量设置为项目根目录下 `tests/real-pipeline6.json` 或 `tests/real-pipeline7.json` 的绝对路径，再单独运行 `tests/suPipeline.test.ts`。仅对明确指定的测试输出路径写入固定测试数据。
3. 将两个原版便携 ZIP 各自完整解压到独立的测试目录。以下示例使用 beta.7 自带的解释器。beta.6 使用 `extension` 替换 `extension7`。

```powershell
& "D:\test\beta7\python\python.exe" -B -X utf8 .\tests\verify_pond.py "D:\test\beta7" .\extension7
```

验证脚本只初始化本地资源和测试动作，不启动 MaaPetit、连接控制器或操作游戏。测试样本为合成画面，构建和测试均无需个人配置、SSH 密码或在线账本。更多说明见 [来源及第三方许可](NOTICE.md)。
