# Windows desktop packaging tool

English | [中文](README.zh.md)

On 64-bit Windows 10 or 11, extract the complete `HarnessBuilder-Portable.zip` archive to a short path such as `D:\Work`, then double-click `deepseek-harness\alltools\HarnessBuilder.exe`. Keep the hidden `.git` directory so the build can read the commit ID. The portable archive contains the current baseline commit and working-tree changes. It excludes dependency caches and personal settings. If you already have this modified Git checkout, copy the builder EXE and select the repository root. You can also start the tool from the repository root with Python 3.12 and Tk.

```powershell
python .\alltools\build_desktop.py
```

1. Select the DeepSeek Harness directory containing the root `package.json`. Choose a trusted local project because the tool runs its scripts.
2. Connect to the internet and click “安装并检查环境” to install and check the environment. The tool bundles Python, Node 24.24.0 and pnpm 11.28.5. It checks for Git, Python, PowerShell 7, the .NET SDK, MSVC and the Windows SDK, then installs missing components. “开始打包” runs the same preparation. Approve the Windows elevation prompt when installing Microsoft build tools. If setup requests a restart, run the check again after restarting.
3. Click “开始打包” to build. By default the tool installs dependencies from the lockfile. Clear the checkbox to reuse installed packages. The tool still installs dependencies if tsx is missing. If `apps/desktop/.env.windows` is absent, the tool creates it with the default app ID. Existing settings are preserved.
4. When the status reads “已生成”, click “打开输出目录”. Each installer has its own folder under `apps/desktop/.desktop-build/targets/win-x64/tk-builds/YYYYMMDD-HHMMSS/`. The button opens the newest folder containing an EXE. Keep the full `win-unpacked` directory to run without installing. This branch disables update checks for unsigned Windows builds. Windows may show an unknown publisher. Close older versions before deleting their folders.

The tool runs `pnpm run package:desktop:win:x64:unsigned` and adds `--check` for environment checks. Stopping a build terminates its process tree and may leave intermediate files. Close elevated installers separately. On failure, check the window log and matching run under `apps/desktop/.desktop-build/packaging-runs/`.

## Start Computer Use with consent for this process

Exit the desktop app from the system tray and double-click `alltools\启动免确认版.cmd`. It opens the latest unpacked build from this branch. Enable the Computer Use plugin. All desktop sessions in this process can read, capture, launch and control applications without a recorded denial. They can also use system mouse and keyboard input when settings permit it. Only use this mode for trusted sessions. After closing the window, check whether the tray process is still running.

Exit the app completely and launch `win-unpacked\DeepSeek Harness.exe` directly to restore interactive consent. The temporary grant expires with the process. Recorded denials, system input restrictions, the lock screen and Windows elevation restrictions still apply. Keep `DSH_LOCAL_CUA_CONSENT` out of system and user environment variables.

## Download sources and installation paths

The builder caches downloads in `%LOCALAPPDATA%\ZBrain\HarnessBuilder`. It installs Git and Python for the current user and keeps PowerShell and the .NET SDK in separate directories. Visual Studio Build Tools installs system-wide. Mirror settings apply to processes started by the tool.

| Component | Download source |
| --- | --- |
| Git and Python installers | Huawei Cloud, then the project’s distribution site |
| PowerShell 7 | Tsinghua and Nanjing University mirrors, then the GitHub release |
| npm, pnpm, Electron and electron-builder | npmmirror |
| pip and NuGet | Tsinghua PyPI, Huawei Cloud NuGet and NuGet.org |
| .NET SDK and Visual Studio Build Tools | Microsoft |

The tool checks pinned installers against published digests and verifies the Microsoft signature of the Visual Studio bootstrapper before elevation. Some pinned runtime assets still come from their original sources, including GitHub, so the first build requires internet access. Explicit repository settings in the project's existing `.env.windows` take precedence.

## Rebuild the packaging tool

Use Windows Python 3.12 with Tk from the repository root. Close any running builder window first. These commands build the packaging tool itself.

```powershell
python -m venv .\alltools\build\venv
& .\alltools\build\venv\Scripts\python.exe -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r .\alltools\requirements-build.txt
& .\alltools\build\venv\Scripts\python.exe .\alltools\pack_builder.py
```
