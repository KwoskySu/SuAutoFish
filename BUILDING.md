# 从源码构建 SuAutoFish 0.1.7

## 环境要求

在 **Windows x64** 上需要以下工具链：
- PowerShell 5.1+
- Python 3.10+（用于运行打包脚本 `manager/bundle.py`）
- Node.js 22+ 与 pnpm `10.28+`
- Rust 工具链（`stable` x86_64-pc-windows-msvc，实测 `rustc 1.100.1`）与 Visual Studio C++ 桌面构建工具、Windows SDK、WebView2
- .NET Framework 4.8（含 `MSBuild.exe` 与 WPF 编译组件）与 .NET SDK（提供 Roslyn `csc.dll`）

`upstream8/client` 对应 [MaaPetit 0.2.6-beta.8](https://github.com/architect9331/MaaPetit/releases/tag/v0.2.6-beta.8)（提交 `04b7c36`）。`0.1.7` 仅保留并支持 `0.2.6-beta.8`。

## 准备官方便携包

两种构建模式均需要官方 `0.2.6-beta.8` Windows x64 便携包（其 SHA-256 校验值固定记录于 `manager/compatibility.json`）：

- [MaaPetit-v0.2.6-beta.8-win-x86_64.zip](https://github.com/architect9331/MaaPetit/releases/download/v0.2.6-beta.8/MaaPetit-v0.2.6-beta.8-win-x86_64.zip)

可将其放入 `support\` 目录，或在运行 `Build.ps1` 时附加 `-FetchOriginals` 自动下载并校验。构建脚本会自动从该压缩包提取匹配的 CPython 3.12 运行时编译 `extension8` 中的策略字节码。

## 构建完整界面版安装器

1. 如本机默认 `rustup` 通道与 `upstream8/rust-toolchain.toml` 不一致，可显式指定已安装的 `stable` 工具链单独预编译桌面端：

```powershell
$env:RUSTUP_TOOLCHAIN = 'stable'
Set-Location .\upstream8\client
pnpm install --frozen-lockfile
pnpm build:app
```

2. 返回仓库根目录执行完整打包（附加 `-UseBuiltDesktop` 复用刚编出的 `mxu.exe`，若尚未预编译可省略该参数）：

```powershell
.\Build.ps1 -UseBuiltDesktop
```

输出产物位于：
- 完整安装器：`plugin\SuAutoFish-0.1.7.exe`
- 纯策略版：`strategy-only\out\SuAutoFish-Strategy-0.1.7.exe`

## 仅构建纯策略工具

纯策略模式保留 MaaPetit 官方桌面程序，不需要 Node.js 或 Rust 环境：

```powershell
.\Build.ps1 -StrategyOnly -FetchOriginals
```

或提前放好 `support\MaaPetit-v0.2.6-beta.8-win-x86_64.zip` 后直接运行 `strategy-only\build.cmd`。输出位于 `strategy-only\out\SuAutoFish-Strategy-0.1.7.exe`。

## 开源许可

构建与分发产物均遵循根目录 [LICENSE](LICENSE)（GNU Affero General Public License v3.0 only）及相关第三方许可声明（[NOTICE.md](NOTICE.md)）。
