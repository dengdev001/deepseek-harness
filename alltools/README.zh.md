# Windows 桌面版打包工具

[English](README.md) | 中文

在 Windows 10/11 x64 上解压完整的 `HarnessBuilder-Portable.zip` 到较短的路径，例如 `D:\Work`，双击 `deepseek-harness\alltools\HarnessBuilder.exe`。请保留隐藏的 `.git` 目录，打包时会读取提交号。便携包只保留当前基线提交，源码修改仍在工作区，不含依赖缓存或个人配置。已有这份修改后的 Git 项目时，只需复制工具 EXE 并选择项目根目录。也可使用带 Tk 的 Python 3.12 在仓库根目录启动源码版。

```powershell
python .\alltools\build_desktop.py
```

1. 确认项目根目录指向包含根 `package.json` 的 DeepSeek Harness。仅选择可信的本地项目，工具会运行项目脚本。
2. 联网点击“安装并检查环境”。工具内置 Python 运行时、Node 24.24.0 和 pnpm 11.28.5。工具会为项目检测并补齐 Git、Python、PowerShell 7、.NET SDK、MSVC 和 Windows SDK。“开始打包”也会执行相同的准备工作。安装微软编译工具时按 Windows 提示确认管理员权限。如果安装程序要求重启，请重启后再运行检查。
3. 点击“开始打包”。默认用锁文件安装依赖。取消勾选可复用已有依赖，缺少 tsx 时仍会安装。没有 `apps/desktop/.env.windows` 时只写入默认应用标识，已有配置保持不变。
4. 显示“已生成”后点击“打开输出目录”。安装包在 `apps/desktop/.desktop-build/targets/win-x64/tk-builds/年月日-时分秒/`，免安装版需保留整个 `win-unpacked` 目录。此分支的 Windows 未签名包已关闭更新检查，Windows 可能显示未知发布者提示。 工具每次单独存放安装包，按钮打开最新一个含 EXE 的目录。旧版本可在退出对应程序后按需清理。

工具调用 `pnpm run package:desktop:win:x64:unsigned`，检查时追加 `--check`。停止任务会终止当前编译进程树，可能留下中间文件。已提权的安装程序需要单独关闭。失败时查看窗口日志及 `apps/desktop/.desktop-build/packaging-runs/` 中的对应记录。

## Windows 电脑操作免确认启动

先从托盘完全退出桌面版，再双击 `alltools\启动免确认版.cmd`。脚本启动由此分支编译的最新免安装版。自动电脑操作插件需要处于启用状态。此进程里的所有桌面会话均可读取、截图、启动和操作未被禁止的应用，并可在设置允许时使用系统键鼠。只在可信会话中使用，关闭窗口后请检查托盘进程是否仍在运行。

完全退出后直接运行 `win-unpacked\DeepSeek Harness.exe` 恢复常规授权。临时权限不保存到会话或永久授权列表。已有的拒绝、禁用系统键鼠、锁屏和系统提权限制仍生效。不要将 `DSH_LOCAL_CUA_CONSENT` 设成系统或用户环境变量。

## 软件源和安装位置

缓存位于 `%LOCALAPPDATA%\ZBrain\HarnessBuilder`。Git 和 Python 按当前用户安装，PowerShell 和 .NET SDK 使用独立目录。VS Build Tools 属于系统安装。国内镜像设置只影响工具启动的进程。

| 组件 | 下载来源 |
| --- | --- |
| Git、Python 安装包 | 华为云，失败后使用官方地址 |
| PowerShell 7 | 清华、南京大学镜像，失败后使用 GitHub 官方发行包 |
| npm、pnpm、Electron、electron-builder | npmmirror |
| pip、NuGet | 清华 PyPI，华为云 NuGet 与官方 NuGet |
| .NET SDK、Visual Studio 构建工具 | 微软官方源 |

工具用官方摘要校验固定版本的安装包。VS 引导器在提权前检查微软数字签名。项目锁定的部分运行时资源仍通过 GitHub 等原始地址下载，首次构建需要网络。项目已有的 `.env.windows` 中显式指定的仓库配置优先。

## 重新生成工具本身

在仓库根目录使用带 Tk 的 Windows Python 3.12。先关闭已有工具窗口。以下命令只生成打包工具。

```powershell
python -m venv .\alltools\build\venv
& .\alltools\build\venv\Scripts\python.exe -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r .\alltools\requirements-build.txt
& .\alltools\build\venv\Scripts\python.exe .\alltools\pack_builder.py
```
