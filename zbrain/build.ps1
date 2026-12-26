# 从仓库的锁文件恢复依赖，并将工作台打包为含 Python/Tk 的 Windows x64 目录发行版。
$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path $python)) {
    & uv venv --python 3.12 (Join-Path $PSScriptRoot '.venv')
    if ($LASTEXITCODE) { throw 'Python 3.12 environment failed' }
}
$env:UV_INDEX_URL = 'https://pypi.tuna.tsinghua.edu.cn/simple'
& uv pip install --python $python --require-hashes -r (Join-Path $PSScriptRoot 'requirements.lock')
if ($LASTEXITCODE) { throw 'Studio dependency installation failed' }
& $python (Join-Path $PSScriptRoot 'semantic.py')
if ($LASTEXITCODE) { throw 'Model preparation failed' }
$out = Join-Path $PSScriptRoot 'out'
# 在干净环境先生成系统 UIA 类型库，随后随发行目录一起收集，目标机器无需可写的 Python 包目录。
& $python -c "from comtypes.client import GetModule; GetModule('UIAutomationCore.dll')"
if ($LASTEXITCODE) { throw 'Windows UI Automation type library unavailable' }
& $python -m PyInstaller --noconfirm --windowed --onedir --name ZBrain --distpath $out --workpath "$out/work" --specpath $out --collect-all uiautomation --collect-submodules comtypes.gen --collect-binaries psycopg_binary --collect-binaries onnxruntime --add-data "$PSScriptRoot/schema.sql;." --add-data "$PSScriptRoot/ocr.ps1;." "$PSScriptRoot/studio.py"
if ($LASTEXITCODE) { throw 'Studio packaging failed' }
