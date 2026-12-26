@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
rem 只在当前脚本及本次启动的桌面进程中传递授权，不写注册表或系统环境变量。
echo 免确认模式：此桌面进程的所有会话可读取、截图和控制未被禁止的应用，并可使用系统键鼠。
echo 如需恢复逐次询问，请完全退出桌面版，再直接运行 DeepSeek Harness.exe。
rem 已有进程会复用原权限，禁止静默切换，也不自动关闭用户正在进行的任务。
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "if (Get-Process -Name 'DeepSeek Harness' -ErrorAction SilentlyContinue) { exit 1 }"
if errorlevel 1 (
    echo 请先从托盘完全退出正在运行的 DeepSeek Harness，再双击本文件。
    pause
    exit /b 1
)
rem 从工具目录启动时按日期选择已完成安装包生成的最新版本，也可将本脚本复制到输出目录。
set "app=%~dp0win-unpacked\DeepSeek Harness.exe"
if exist "%app%" goto launch
set "builds=%~dp0..\apps\desktop\.desktop-build\targets\win-x64\tk-builds"
for /f "delims=" %%D in ('dir /b /ad /o-n "%builds%\????????-??????" 2^>nul') do (
    if exist "%builds%\%%D\*.exe.blockmap" if exist "%builds%\%%D\win-unpacked\DeepSeek Harness.exe" (
        set "app=%builds%\%%D\win-unpacked\DeepSeek Harness.exe"
        goto launch
    )
)
echo 尚未找到本地构建的免安装版，请先用 HarnessBuilder.exe 打包。
pause
exit /b 1

:launch
set "DSH_LOCAL_CUA_CONSENT=1"
start "" "%app%"
endlocal
