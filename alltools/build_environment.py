"""为 Windows x64 准备构建工具，复用已有组件，仅安装缺少的部分。"""

import hashlib
import http.client
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile


CACHE = Path(os.environ["LOCALAPPDATA"]) / "ZBrain" / "HarnessBuilder"
NODE = "node-v24.24.0-win-x64"
PNPM = "pnpm-11.28.5"
NPM = "https://registry.npmmirror.com/"
ELECTRON = "https://npmmirror.com/mirrors/electron/"
BUILDER = "https://npmmirror.com/mirrors/electron-builder-binaries/"
NUGET = "https://mirrors.huaweicloud.com/repository/nuget/v3/index.json"

# 摘要来自 Node 发行清单、npm、微软 WinGet 清单、PowerShell 和 .NET 发布元数据。
# 先在国内下载，校验值始终使用官方版本。VS 引导器会更新，单独验证微软数字签名。
ASSETS = {
    NODE + ".zip": ("97cde0e6f2bfc44422cdb37ea507ca06f257b8bd70852ee532d44684e46561fc",
                    "https://npmmirror.com/mirrors/node/v24.24.0/", "https://nodejs.org/dist/v24.24.0/"),
    PNPM + ".tgz": ("484563d30b4c2ad27cb48aa94ff2b302dbcebc8ff6bf28816c2589886e146ce7f76f354f3bc1a438e6f5e9768c302aa0a6f7add8232903cd4cf81426cbc14d9e", NPM + "pnpm/-/", "https://registry.npmjs.org/pnpm/-/"),
    "Git-2.55.0-64-bit.exe": ("0c66e4a5875da5a74f9754386de7555ba301503b03bbdcdbafa69dc6464e548d",
        "https://mirrors.huaweicloud.com/git-for-windows/v2.55.0.windows.1/",
        "https://github.com/git-for-windows/git/releases/download/v2.55.0.windows.1/"),
    "python-3.12.10-amd64.exe": ("67b5635e80ea51072b87941312d00ec8927c4db9ba18938f7ad2d27b328b95fb",
        "https://mirrors.huaweicloud.com/python/3.12.10/", "https://www.python.org/ftp/python/3.12.10/"),
    "PowerShell-7.7.1-win-x64.zip": ("8f4c3878c8da9a5a599c23294fd585ab3c4269a4ec140cf18b7904cdca132a48",
        "https://mirrors.tuna.tsinghua.edu.cn/github-release/PowerShell/PowerShell/LatestRelease/",
        "https://mirrors.nju.edu.cn/github-release/PowerShell/PowerShell/LatestRelease/",
        "https://github.com/PowerShell/PowerShell/releases/download/v7.7.1/"),
    "dotnet-sdk-10.0.405-win-x64.zip": (
        "0f6f74b00a3a610520f722ae54ef00fdd5039df797eae23f42ed705a0d7d1567"
        "59ca4aedbf888f5039d60d75e9a547e330e03e3f73a567a06c519fb09237c282",
        "https://builds.dotnet.microsoft.com/dotnet/Sdk/10.0.405/",
        "https://dotnetcli.blob.core.windows.net/dotnet/Sdk/10.0.405/"),
    "vs_BuildTools.exe": (None, "https://aka.ms/vs/17/release/"),
}


def verify(path, digest):
    """安装前检查完整文件，禁止将错误页面或损坏的包交给安装程序。"""
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha512" if len(digest) == 128 else "sha256")
    if actual.hexdigest() != digest:
        raise ValueError(f"{path.name} 校验失败，请删除损坏的缓存文件 {path}")


def download(job, name):
    """优先使用 EXE 内置包，其次使用已验证缓存。下载失败时显示原因并切换来源。"""
    digest, *sources = ASSETS[name]
    bundled = Path(__file__).parent / "assets" / name
    target = CACHE / "downloads" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    for path in (bundled, target):
        if digest and path.is_file():
            verify(path, digest)
            return path
    for source in sources:
        if job.cancel.is_set():
            raise InterruptedError
        job.events.put(("stage", "下载 " + name))
        job.events.put(("log", source + name + "\n"))
        try:
            with tempfile.TemporaryDirectory(dir=target.parent) as folder:
                part = Path(folder) / name
                with urllib.request.urlopen(source + name, timeout=45) as response, part.open("wb") as stream:
                    if not response.url.startswith("https://") or response.headers.get_content_type() == "text/html":
                        raise ValueError("镜像没有返回 HTTPS 安装文件")
                    while block := response.read(1048576):
                        if job.cancel.is_set():
                            raise InterruptedError
                        stream.write(block)
                        if stream.tell() % (32 * 1048576) == 0:
                            job.events.put(("log", f"已下载 {stream.tell() // 1048576} MiB\n"))
                if digest:
                    verify(part, digest)
                part.replace(target)
            return target
        except InterruptedError:
            raise
        except (OSError, ValueError, http.client.HTTPException) as error:
            job.events.put(("log", f"下载失败，{error}\n"))
    raise RuntimeError(f"无法获取 {name}，请检查网络后重试。")


def unpack(archive, destination):
    """先在临时目录解压，再移动至版本目录，避免安装中断后复用不完整文件。"""
    with tempfile.TemporaryDirectory(dir=CACHE) as folder:
        if archive.suffix == ".zip":
            with zipfile.ZipFile(archive) as package:
                package.extractall(folder)
        else:
            with tarfile.open(archive) as package:
                package.extractall(folder, filter="data")
            # 项目的子进程也会按命令名调用 pnpm，必须使用配套 Node。
            shim = Path(folder) / "pnpm.cmd"
            shim.write_text('@node "%~dp0package\\bin\\pnpm.cjs" %*\n', encoding="ascii")
        Path(folder).rename(destination)


def node_runtime(job):
    """使用随工具打包的 Node、npm 和 pnpm，不修改系统 PATH。"""
    job.events.put(("stage", "准备 Node 24 和 pnpm"))
    CACHE.mkdir(parents=True, exist_ok=True)
    for name, ext in [(NODE, ".zip"), (PNPM, ".tgz")]:
        if not (CACHE / name).exists():
            unpack(download(job, name + ext), CACHE / name)
    node = CACHE / NODE / NODE
    pnpm = CACHE / PNPM
    job.env["PATH"] = os.pathsep.join([str(pnpm), str(node), job.env["PATH"]])
    return [str(node / "node.exe"), str(pnpm / "package/bin/pnpm.cjs")]


def probe(job, args):
    """按构建进程的路径检测版本，跳过 Windows 商店的 Python 占位程序。"""
    exe = shutil.which(args[0], path=job.env["PATH"])
    if not exe or "\\windowsapps\\" in exe.lower():
        return ""
    result = subprocess.run([exe, *args[1:]], env=job.env, capture_output=True,
                            creationflags=subprocess.CREATE_NO_WINDOW, timeout=30)
    if result.returncode:
        return ""
    return result.stdout.decode("utf-8", errors="replace").strip()


def missing_components(job):
    """对照桌面打包脚本要求检查 Python、Git、PowerShell、C# 14 和 Windows 编译工具。"""
    missing = []
    if not probe(job, ["git.exe", "--version"]):
        missing.append("Git")
    if not re.match(r"Python 3\.1\d\.", probe(job, ["python.exe", "--version"])):
        missing.append("Python")
    if not probe(job, ["pwsh.exe", "--version"]).startswith("PowerShell 7."):
        missing.append("PowerShell 7")
    if not re.search(r"^1\d\.", probe(job, ["dotnet.exe", "--list-sdks"]), re.M):
        missing.append(".NET SDK")
    program_files = Path(job.env["ProgramFiles(x86)"])
    vswhere = program_files / "Microsoft Visual Studio/Installer/vswhere.exe"
    compiler = probe(job, [str(vswhere), "-latest", "-products", "*", "-requires",
                           "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"])
    sdk = program_files / "Windows Kits/10/Include"
    if not compiler or not any(sdk.glob("*/um/Windows.h")):
        missing.append("MSVC 和 Windows SDK")
    return missing


def install_vs(job):
    """提权前检查微软签名，只将安装程序交给 Windows 提权，项目构建保持当前权限。"""
    job.env["DSH_VS_INSTALLER"] = str(download(job, "vs_BuildTools.exe"))
    job.env["DSH_VSWHERE"] = str(Path(job.env["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe")
    script = r"""
$ErrorActionPreference = 'Stop'
$exe = $env:DSH_VS_INSTALLER
$signature = Get-AuthenticodeSignature -LiteralPath $exe
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'CN=Microsoft Corporation,') {
    throw 'Microsoft installer signature verification failed'
}
$options = '--wait --passive --norestart --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended'
if (Test-Path -LiteralPath $env:DSH_VSWHERE) {
    $instance = & $env:DSH_VSWHERE -latest -products Microsoft.VisualStudio.Product.BuildTools -version '[17.0,18.0)' -property installationPath
    if ($instance) { $options = 'modify --installPath "' + $instance + '" ' + $options }
}
$setup = Start-Process -FilePath $exe -ArgumentList $options -Verb RunAs -Wait -PassThru
exit $setup.ExitCode
"""
    shell = Path(job.env["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    job.command("安装 MSVC 和 Windows SDK，请确认 Windows 提权提示",
                [str(shell), "-NoProfile", "-NonInteractive", "-Command", script], CACHE)


def prepare_system(job):
    """仅安装实际缺失的组件，重新检查版本后才允许执行项目命令。"""
    git = CACHE / "Git"
    python = CACHE / "Python312"
    pwsh = CACHE / "pwsh-7.7.1"
    dotnet = CACHE / "dotnet-10.0.405"
    folders = [git / "cmd", python, pwsh, dotnet]
    job.env["PATH"] = os.pathsep.join([*(str(path) for path in folders), job.env["PATH"]])
    missing = missing_components(job)
    job.events.put(("log", ("将自动安装 " + "、".join(missing) if missing else "系统构建组件已就绪") + "\n"))
    for name in missing:
        if job.cancel.is_set():
            raise InterruptedError
        if name == "Git":
            setup = download(job, "Git-2.55.0-64-bit.exe")
            job.command("安装 Git", [str(setup), "/CURRENTUSER", "/VERYSILENT", "/NORESTART",
                        "/SP-", f"/DIR={git}"], CACHE)
        elif name == "Python":
            setup = download(job, "python-3.12.10-amd64.exe")
            job.command("安装 Python", [str(setup), "/quiet", "InstallAllUsers=0", "Include_launcher=0",
                        "Include_test=0", "PrependPath=0", f"TargetDir={python}"], CACHE)
        elif name == "PowerShell 7":
            unpack(download(job, "PowerShell-7.7.1-win-x64.zip"), pwsh)
        elif name == ".NET SDK":
            unpack(download(job, "dotnet-sdk-10.0.405-win-x64.zip"), dotnet)
        elif name == "MSVC 和 Windows SDK":
            install_vs(job)
    if dotnet.exists():
        job.env["DOTNET_ROOT"] = str(dotnet)
    pending = missing_components(job)
    if pending:
        raise RuntimeError("安装后仍未识别 " + "、".join(pending) + "，请重启电脑后重试。")
    job.env["PYTHON"] = shutil.which("python.exe", path=job.env["PATH"])


def select_mirrors(job):
    """仅给本次构建进程配置国内镜像，不修改全局 npm、pip 和 NuGet 配置。"""
    job.events.put(("stage", "选择国内软件源"))
    job.env.update({
        "npm_config_registry": NPM,
        "pnpm_config_registry": NPM,
        "DSH_DESKTOP_NPM_REGISTRY": NPM,
        "ELECTRON_MIRROR": ELECTRON,
        "ELECTRON_CUSTOM_DIR": "{{ version }}",
        "ELECTRON_BUILDER_BINARIES_MIRROR": BUILDER,
        "PIP_INDEX_URL": "https://pypi.tuna.tsinghua.edu.cn/simple",
        "RestoreSources": NUGET + ";https://api.nuget.org/v3/index.json",
    })
    job.events.put(("log", f"npm / pnpm  {NPM}\nElectron  {ELECTRON}\nNuGet  {NUGET}\nPython  清华镜像\n"))
